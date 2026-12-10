#!/usr/bin/python3
"""Bluetooth for Simple Pod on a Raspberry Pi. System Python with python3-dbus and python3-gi.

  bluetooth.py agent               (root) pairing agent; pairing works only while a window is open
  bluetooth.py pair SECONDS        open a pairing window (Settings → Bluetooth → Pair a phone)
  bluetooth.py list                paired devices, as JSON
  bluetooth.py remove ADDRESS      forget a device
  bluetooth.py obex INBOX BUSFILE  receive transcripts from paired devices only (run under dbus-run-session)
  bluetooth.py send ADDRESS FILE   push a file to a phone; needs DBUS_SESSION_BUS_ADDRESS of the obex bus

Bluetooth pairing here is "Just Works": encrypted, but nobody confirms a code, because the Pi has no
screen. That's why pairing is only possible during a short window opened from the signed-in web page.
"""
import json
import os
import subprocess
import sys
import time

import dbus
import dbus.mainloop.glib
import dbus.service
from gi.repository import GLib

BLUEZ, OBEX = "org.bluez", "org.bluez.obex"
PROPS = "org.freedesktop.DBus.Properties"
MAX_BYTES = 2 * 1024 * 1024


def objects(bus):
    return dbus.Interface(bus.get_object(BLUEZ, "/"), "org.freedesktop.DBus.ObjectManager").GetManagedObjects()


def adapter(bus):
    path = next((p for p, ifs in objects(bus).items() if "org.bluez.Adapter1" in ifs), None)
    if not path:
        sys.exit("No Bluetooth adapter found.")
    return path, dbus.Interface(bus.get_object(BLUEZ, path), PROPS)


def paired(bus):
    devices = (ifs["org.bluez.Device1"] for ifs in objects(bus).values() if "org.bluez.Device1" in ifs)
    return [{"address": str(d["Address"]), "name": str(d.get("Alias", d["Address"])), "connected": bool(d.get("Connected"))}
            for d in devices if d.get("Paired")]


class PairingAgent(dbus.service.Object):
    def trust(self, device):
        dbus.Interface(self.connection.get_object(BLUEZ, device), PROPS).Set("org.bluez.Device1", "Trusted", True)
        print(f"paired {device}", flush=True)

    @dbus.service.method("org.bluez.Agent1", in_signature="o", out_signature="")
    def RequestAuthorization(self, device):
        self.trust(device)

    @dbus.service.method("org.bluez.Agent1", in_signature="ou", out_signature="")
    def RequestConfirmation(self, device, passkey):
        self.trust(device)

    @dbus.service.method("org.bluez.Agent1", in_signature="os", out_signature="")
    def AuthorizeService(self, device, uuid):
        pass

    @dbus.service.method("org.bluez.Agent1", in_signature="o", out_signature="s")
    def RequestPinCode(self, device):
        return "0000"

    @dbus.service.method("org.bluez.Agent1", in_signature="o", out_signature="u")
    def RequestPasskey(self, device):
        return dbus.UInt32(0)

    @dbus.service.method("org.bluez.Agent1", in_signature="", out_signature="")
    def Release(self):
        pass

    @dbus.service.method("org.bluez.Agent1", in_signature="", out_signature="")
    def Cancel(self):
        pass


def agent():
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    PairingAgent(bus, "/simplepod/agent")
    manager = dbus.Interface(bus.get_object(BLUEZ, "/org/bluez"), "org.bluez.AgentManager1")
    manager.RegisterAgent("/simplepod/agent", "NoInputNoOutput")
    manager.RequestDefaultAgent("/simplepod/agent")
    _, props = adapter(bus)
    props.Set("org.bluez.Adapter1", "Powered", True)
    props.Set("org.bluez.Adapter1", "Discoverable", False)  # closed until Settings opens a window
    props.Set("org.bluez.Adapter1", "Pairable", False)
    print("Bluetooth agent ready; pairing is closed", flush=True)
    GLib.MainLoop().run()


def pair(seconds):
    _, props = adapter(dbus.SystemBus())
    for prop in ("PairableTimeout", "DiscoverableTimeout"):
        props.Set("org.bluez.Adapter1", prop, dbus.UInt32(seconds))
    props.Set("org.bluez.Adapter1", "Pairable", True)
    props.Set("org.bluez.Adapter1", "Discoverable", True)


def remove(address):
    bus = dbus.SystemBus()
    path, _ = adapter(bus)
    device = next((p for p, ifs in objects(bus).items()
                   if str(ifs.get("org.bluez.Device1", {}).get("Address", "")).upper() == address.upper()), None)
    if not device:
        sys.exit("That device isn't paired.")
    dbus.Interface(bus.get_object(BLUEZ, path), "org.bluez.Adapter1").RemoveDevice(device)


class Rejected(dbus.DBusException):
    _dbus_error_name = "org.bluez.obex.Error.Rejected"


class ObexAgent(dbus.service.Object):
    """obexd asks before accepting any pushed file; only paired devices and small transcripts get through."""

    def __init__(self, bus, path, system, inbox):
        super().__init__(bus, path)
        self.system, self.inbox = system, inbox

    @dbus.service.method("org.bluez.obex.Agent1", in_signature="o", out_signature="s")
    def AuthorizePush(self, transfer):
        t = dbus.Interface(self.connection.get_object(OBEX, transfer), PROPS).GetAll("org.bluez.obex.Transfer1")
        s = dbus.Interface(self.connection.get_object(OBEX, t["Session"]), PROPS).GetAll("org.bluez.obex.Session1")
        sender = str(s["Destination"]).upper()
        if sender not in {d["address"].upper() for d in paired(self.system)}:
            print(f"rejected a push from unpaired {sender}", flush=True)
            raise Rejected("Pair with Simple Pod first.")
        name = os.path.basename(str(t.get("Name", ""))) or "transcript.txt"
        if not name.lower().endswith((".txt", ".md")) or int(t.get("Size", 0)) > MAX_BYTES:
            raise Rejected("Simple Pod only accepts .txt or .md transcripts under 2 MB.")
        return os.path.join(self.inbox, name)

    @dbus.service.method("org.bluez.obex.Agent1", in_signature="", out_signature="")
    def Release(self):
        pass

    @dbus.service.method("org.bluez.obex.Agent1", in_signature="", out_signature="")
    def Cancel(self):
        pass


def obex(inbox, busfile):
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    session, system = dbus.SessionBus(), dbus.SystemBus()
    fd = os.open(busfile, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # Simple Pod reads this to send files
    os.write(fd, os.environ["DBUS_SESSION_BUS_ADDRESS"].encode())
    os.close(fd)
    obexd = next(p for p in ("/usr/libexec/bluetooth/obexd", "/usr/lib/bluetooth/obexd") if os.path.exists(p))
    proc = subprocess.Popen([obexd, "--nodetach", f"--root={os.path.abspath(inbox)}"])  # no --auto-accept
    for _ in range(50):
        if session.name_has_owner(OBEX):
            break
        time.sleep(0.2)
    else:
        sys.exit("obexd didn't start.")
    ObexAgent(session, "/simplepod/obex", system, os.path.abspath(inbox))
    dbus.Interface(session.get_object(OBEX, "/org/bluez/obex"), "org.bluez.obex.AgentManager1").RegisterAgent("/simplepod/obex")
    print("Bluetooth inbox ready; accepting transcripts from paired devices", flush=True)
    loop = GLib.MainLoop()
    GLib.timeout_add_seconds(5, lambda: proc.poll() is None or loop.quit())
    loop.run()
    sys.exit("obexd stopped.")


def send(address, path):
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    client = dbus.Interface(bus.get_object(OBEX, "/org/bluez/obex"), "org.bluez.obex.Client1")
    session = client.CreateSession(address, {"Target": "opp"}, timeout=60)
    result = {"error": "The transfer timed out."}
    loop = GLib.MainLoop()

    def changed(interface, changes, invalidated):
        if "Transferred" in changes:
            print(f"progress {int(changes['Transferred'])}", flush=True)
        if changes.get("Status") == "complete":
            result["error"] = None
            loop.quit()
        elif changes.get("Status") == "error":
            result["error"] = "The phone declined the file or the connection dropped."
            loop.quit()

    try:
        transfer, _ = dbus.Interface(bus.get_object(OBEX, session), "org.bluez.obex.ObjectPush1").SendFile(path)
        bus.add_signal_receiver(changed, "PropertiesChanged", PROPS, OBEX, transfer)
        GLib.timeout_add_seconds(3 * 3600, loop.quit)
        loop.run()
    finally:
        try:
            client.RemoveSession(session)
        except dbus.DBusException:
            pass
    if result["error"]:
        sys.exit(result["error"])


if __name__ == "__main__":
    cmd, args = (sys.argv[1:2] or [""])[0], sys.argv[2:]
    commands = {"agent": agent, "pair": lambda s: pair(int(s)), "list": lambda: print(json.dumps(paired(dbus.SystemBus()))),
                "remove": remove, "obex": obex, "send": send}
    if cmd not in commands:
        sys.exit(__doc__)
    try:
        commands[cmd](*args)
    except dbus.DBusException as e:
        sys.exit(e.get_dbus_message() or str(e))
