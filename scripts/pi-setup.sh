#!/usr/bin/env bash
# Set up Simple Pod on a Raspberry Pi (Zero 2 W or newer) running 64-bit Raspberry Pi OS Lite.
# Run from the repo folder as your normal user:   scripts/pi-setup.sh [--no-bluetooth] [--no-hotspot]
# Afterwards: https://simple-pod.local from any device on the same Wi-Fi (sign in with the access code).
# Safe to run again.
set -euo pipefail
cd "$(dirname "$0")/.."
APP=$(pwd)
ME=$(id -un)
BT=1
HOTSPOT=1
for arg in "$@"; do
  case $arg in
    --no-bluetooth) BT=0 ;;
    --no-hotspot) HOTSPOT=0 ;;
    *) echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

[ "$(uname -m)" = aarch64 ] || { echo "Simple Pod needs 64-bit Raspberry Pi OS (aarch64): onnxruntime has no 32-bit ARM build." >&2; exit 1; }
[ "$(id -u)" != 0 ] || { echo "Run this as your normal user; it calls sudo when it needs to." >&2; exit 1; }

sudo apt-get update
# openssl: HTTPS certificates. openssh-client: ssh-keygen checks update signatures. polkitd: Wi-Fi settings.
sudo apt-get install -y python3-venv ffmpeg avahi-daemon git openssl openssh-client polkitd
[ $BT = 1 ] && sudo apt-get install -y bluez bluez-obexd python3-dbus python3-gi

# The hostname is what makes simple-pod.local work (avahi announces it).
if [ "$(hostname)" != simple-pod ]; then
  sudo raspi-config nonint do_hostname simple-pod 2>/dev/null || sudo hostnamectl set-hostname simple-pod
fi

VOICES="en_US-ljspeech-medium en_US-joe-medium" scripts/install.sh
mkdir -p data/inbox

BT_NAME=""
[ $BT = 1 ] && BT_NAME="Simple Pod"
sudo tee /etc/systemd/system/simple-pod.service >/dev/null <<UNIT
[Unit]
Description=Simple Pod podcast generator
After=network-online.target
Wants=network-online.target

[Service]
User=$ME
WorkingDirectory=$APP
ExecStart=$APP/.venv/bin/python -W ignore $APP/simplepod.py
Environment=PORT=80 HTTPS_PORT=443 PYTHONUNBUFFERED=1 SIMPLEPOD_MANAGE_WIFI=1
Environment="SIMPLEPOD_BLUETOOTH=$BT_NAME"
# 512 MB of RAM: short synthesis pieces, one voice in memory, give freed memory back to the OS.
# Measured on x86 at about 260 MB peak (about 30% slower). Raise these if your Pi has headroom.
Environment=SIMPLEPOD_MAX_PHONEMES=100 SIMPLEPOD_KEEP_VOICES=1
Environment=MALLOC_ARENA_MAX=1 MALLOC_TRIM_THRESHOLD_=0 MALLOC_MMAP_THRESHOLD_=65536
AmbientCapabilities=CAP_NET_BIND_SERVICE
Nice=5
Restart=always

[Install]
WantedBy=multi-user.target
UNIT
UNITS="simple-pod"

if [ $BT = 1 ]; then
  # Name the adapter. Pairing stays closed until someone signed in to Settings opens a 2-minute window.
  conf=/etc/bluetooth/main.conf
  if grep -qE "^#?\s*Name\s*=" $conf; then
    sudo sed -i -E "0,/^#?\s*Name\s*=.*/s//Name = Simple Pod/" $conf
  else
    sudo sed -i "/^\[General\]/a Name = Simple Pod" $conf
  fi
  sudo sed -i -E "/^(DiscoverableTimeout|PairableTimeout) = 0$/d" $conf  # 0.1.0 kept pairing open forever
  sudo usermod -aG bluetooth "$ME"
  sudo tee /etc/systemd/system/simple-pod-bt-agent.service >/dev/null <<UNIT
[Unit]
Description=Simple Pod Bluetooth pairing agent
After=bluetooth.service
Requires=bluetooth.service

[Service]
ExecStart=/usr/bin/python3 $APP/scripts/bluetooth.py agent
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
  # OBEX Object Push both ways: transcripts from paired phones land in data/inbox, and podcasts
  # go out to phones. bluetooth.py approves each incoming file (paired senders only).
  sudo tee /etc/systemd/system/simple-pod-obex.service >/dev/null <<UNIT
[Unit]
Description=Simple Pod Bluetooth file transfer
After=bluetooth.service simple-pod-bt-agent.service
Requires=bluetooth.service

[Service]
User=$ME
ExecStart=/usr/bin/dbus-run-session -- /usr/bin/python3 $APP/scripts/bluetooth.py obex $APP/data/inbox $APP/data/obex-bus
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
  sudo systemctl restart bluetooth
  UNITS="$UNITS simple-pod-bt-agent simple-pod-obex"
fi

# Settings → Network may join a Wi-Fi network or start the hotspot.
sudo tee /etc/polkit-1/rules.d/50-simple-pod.rules >/dev/null <<RULES
// Simple Pod's Settings page may change Wi-Fi: join a network or start the hotspot.
polkit.addRule(function (action, subject) {
  if (subject.user == "$ME" && action.id.indexOf("org.freedesktop.NetworkManager.") == 0) {
    return polkit.Result.YES;
  }
});
RULES

# The hotspot profile always exists: Settings can switch to it, and it comes back by itself when
# joining a Wi-Fi network fails. --no-hotspot only skips starting it at boot.
# The password is generated here and never stored in git.
sudo install -d -m 700 /etc/simple-pod
sudo test -f /etc/simple-pod/hotspot-password ||
  python3 -c 'import secrets; print(secrets.token_urlsafe(9))' | sudo tee /etc/simple-pod/hotspot-password >/dev/null
sudo chmod 600 /etc/simple-pod/hotspot-password
PASS=$(sudo cat /etc/simple-pod/hotspot-password)
# A copy Simple Pod can read, so Settings shows it before switching to the hotspot.
(umask 077 && printf '%s\n' "$PASS" > data/hotspot-password)
sudo nmcli connection delete simple-pod-hotspot >/dev/null 2>&1 || true
sudo nmcli connection add type wifi ifname wlan0 con-name simple-pod-hotspot autoconnect no ssid "Simple Pod" \
  802-11-wireless.mode ap 802-11-wireless.band bg ipv4.method shared \
  wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$PASS" >/dev/null

if [ $HOTSPOT = 1 ]; then
  sudo tee /etc/systemd/system/simple-pod-hotspot.service >/dev/null <<'UNIT'
[Unit]
Description=Simple Pod Wi-Fi hotspot when no known network is in range
After=NetworkManager.service
Wants=NetworkManager.service

[Service]
# simple, not oneshot: the 60 s wait must not hold up boot
Type=simple
ExecStart=/bin/sh -c 'sleep 60; nmcli -t -f TYPE,STATE device | grep -q "^wifi:connected" || nmcli connection up simple-pod-hotspot'

[Install]
WantedBy=multi-user.target
UNIT
  UNITS="$UNITS simple-pod-hotspot"
fi

sudo systemctl daemon-reload
# shellcheck disable=SC2086
sudo systemctl enable $UNITS
sudo systemctl restart simple-pod
[ $BT = 1 ] && sudo systemctl restart simple-pod-bt-agent simple-pod-obex

echo
echo "Simple Pod is running: https://simple-pod.local"
echo "Access code, to sign in from a phone: $(.venv/bin/python simplepod.py --code)"
echo "  (find it again with: cd $APP && .venv/bin/python simplepod.py --code)"
echo "Browsers warn about the certificate once; to stop that, install it from Settings → Security."
[ $BT = 1 ] && echo "Bluetooth: Settings → Bluetooth → Pair a phone, then pair with \"Simple Pod\" on the phone."
echo "Hotspot \"Simple Pod\", password $PASS: then open https://10.42.0.1"
[ $HOTSPOT = 1 ] && echo "  It starts by itself when no known Wi-Fi is in range at boot."
echo "Reboot once so the new hostname is announced everywhere."
true
