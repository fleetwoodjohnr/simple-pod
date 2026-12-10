#!/usr/bin/python3
"""Simple Pod Bluetooth agent: accept every pairing without a PIN so a phone or laptop can
"Share → Bluetooth" a transcript to the Pi. Runs as root with the system Python
(apt install python3-dbus python3-gi). Installed by scripts/pi-setup.sh.
bluez-tools' bt-agent can't do this: without a terminal it rejects Just Works pairing."""
import dbus
import dbus.mainloop.glib
import dbus.service
from gi.repository import GLib

PATH = "/simplepod/agent"
AGENT = "org.bluez.Agent1"


class Agent(dbus.service.Object):
    def trust(self, device):
        props = dbus.Interface(bus.get_object("org.bluez", device), "org.freedesktop.DBus.Properties")
        props.Set("org.bluez.Device1", "Trusted", dbus.Boolean(True))
        print(f"paired {device}", flush=True)

    @dbus.service.method(AGENT, in_signature="o", out_signature="")
    def RequestAuthorization(self, device):
        self.trust(device)

    @dbus.service.method(AGENT, in_signature="ou", out_signature="")
    def RequestConfirmation(self, device, passkey):
        self.trust(device)

    @dbus.service.method(AGENT, in_signature="os", out_signature="")
    def AuthorizeService(self, device, uuid):
        pass

    @dbus.service.method(AGENT, in_signature="o", out_signature="s")
    def RequestPinCode(self, device):
        return "0000"

    @dbus.service.method(AGENT, in_signature="o", out_signature="u")
    def RequestPasskey(self, device):
        return dbus.UInt32(0)

    @dbus.service.method(AGENT, in_signature="", out_signature="")
    def Release(self):
        pass

    @dbus.service.method(AGENT, in_signature="", out_signature="")
    def Cancel(self):
        pass


dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
bus = dbus.SystemBus()
Agent(bus, PATH)
manager = dbus.Interface(bus.get_object("org.bluez", "/org/bluez"), "org.bluez.AgentManager1")
manager.RegisterAgent(PATH, "NoInputNoOutput")
manager.RequestDefaultAgent(PATH)
adapter = dbus.Interface(bus.get_object("org.bluez", "/org/bluez/hci0"), "org.freedesktop.DBus.Properties")
for prop in ("Powered", "Pairable", "Discoverable"):
    adapter.Set("org.bluez.Adapter1", prop, dbus.Boolean(True))
print("Bluetooth agent ready: discoverable, pairing without a PIN", flush=True)
GLib.MainLoop().run()
