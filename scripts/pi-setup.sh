#!/usr/bin/env bash
# Set up Simple Pod on a Raspberry Pi (Zero 2 W or newer) running 64-bit Raspberry Pi OS Lite.
# Run from the repo folder as your normal user:   scripts/pi-setup.sh [--no-bluetooth] [--no-hotspot]
# Afterwards: http://simple-pod.local from any device on the same Wi-Fi.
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
sudo apt-get install -y python3-venv ffmpeg avahi-daemon
[ $BT = 1 ] && sudo apt-get install -y bluez bluez-obexd python3-dbus python3-gi

# The hostname is what makes http://simple-pod.local work (avahi announces it).
if [ "$(hostname)" != simple-pod ]; then
  sudo raspi-config nonint do_hostname simple-pod 2>/dev/null || sudo hostnamectl set-hostname simple-pod
fi

VOICES="en_US-ljspeech-medium en_US-joe-medium" scripts/install.sh
mkdir -p data/inbox

BT_NAME=""
[ $BT = 1 ] && BT_NAME="Simple Pod"
sudo tee /etc/systemd/system/simple-pod.service >/dev/null <<EOF
[Unit]
Description=Simple Pod podcast generator
After=network-online.target
Wants=network-online.target

[Service]
User=$ME
WorkingDirectory=$APP
ExecStart=$APP/.venv/bin/python -W ignore $APP/simplepod.py
Environment=PORT=80 PYTHONUNBUFFERED=1
Environment="SIMPLEPOD_BLUETOOTH=$BT_NAME"
# 512 MB of RAM: short synthesis pieces, one voice in memory, give freed memory back to the OS.
# Measured on x86 at about 270 MB peak (about 30% slower). Raise these if your Pi has headroom.
Environment=SIMPLEPOD_MAX_PHONEMES=100 SIMPLEPOD_KEEP_VOICES=1
Environment=MALLOC_ARENA_MAX=1 MALLOC_TRIM_THRESHOLD_=0 MALLOC_MMAP_THRESHOLD_=65536
AmbientCapabilities=CAP_NET_BIND_SERVICE
Nice=5
Restart=always

[Install]
WantedBy=multi-user.target
EOF
UNITS="simple-pod"

if [ $BT = 1 ]; then
  # Name the adapter and keep it discoverable and pairable (BlueZ reads these at start).
  conf=/etc/bluetooth/main.conf
  for kv in "Name=Simple Pod" "DiscoverableTimeout=0" "PairableTimeout=0"; do
    key=${kv%%=*} val=${kv#*=}
    if grep -qE "^#?\s*$key\s*=" $conf; then
      sudo sed -i -E "0,/^#?\s*$key\s*=.*/s//$key = $val/" $conf
    else
      sudo sed -i "/^\[General\]/a $key = $val" $conf
    fi
  done
  sudo usermod -aG bluetooth "$ME"
  OBEXD=$(ls /usr/libexec/bluetooth/obexd /usr/lib/bluetooth/obexd 2>/dev/null | head -1)
  sudo tee /etc/systemd/system/simple-pod-bt-agent.service >/dev/null <<EOF
[Unit]
Description=Simple Pod Bluetooth pairing (no PIN)
After=bluetooth.service
Requires=bluetooth.service

[Service]
ExecStart=/usr/bin/python3 $APP/scripts/bt-agent.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
  # OBEX Object Push: files sent over Bluetooth land in data/inbox, which Simple Pod watches.
  sudo tee /etc/systemd/system/simple-pod-obex.service >/dev/null <<EOF
[Unit]
Description=Simple Pod Bluetooth file inbox
After=bluetooth.service simple-pod-bt-agent.service
Requires=bluetooth.service

[Service]
User=$ME
ExecStart=/usr/bin/dbus-run-session -- $OBEXD --nodetach --auto-accept --root=$APP/data/inbox
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
  sudo systemctl restart bluetooth
  UNITS="$UNITS simple-pod-bt-agent simple-pod-obex"
fi

if [ $HOTSPOT = 1 ]; then
  # Own Wi-Fi when no known network is around at boot. Password is generated here, never stored in git.
  sudo install -d -m 700 /etc/simple-pod
  sudo test -f /etc/simple-pod/hotspot-password ||
    python3 -c 'import secrets; print(secrets.token_urlsafe(9))' | sudo tee /etc/simple-pod/hotspot-password >/dev/null
  sudo chmod 600 /etc/simple-pod/hotspot-password
  PASS=$(sudo cat /etc/simple-pod/hotspot-password)
  sudo nmcli connection delete simple-pod-hotspot >/dev/null 2>&1 || true
  sudo nmcli connection add type wifi ifname wlan0 con-name simple-pod-hotspot autoconnect no ssid "Simple Pod" \
    802-11-wireless.mode ap 802-11-wireless.band bg ipv4.method shared \
    wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$PASS" >/dev/null
  sudo tee /etc/systemd/system/simple-pod-hotspot.service >/dev/null <<'EOF'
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
EOF
  sudo systemctl daemon-reload
  sudo systemctl enable simple-pod-hotspot >/dev/null
fi

sudo systemctl daemon-reload
# shellcheck disable=SC2086
sudo systemctl enable --now $UNITS

echo
echo "Simple Pod is running: http://simple-pod.local"
[ $BT = 1 ] && echo "Bluetooth: pair with \"Simple Pod\" (no PIN), then Share → Bluetooth a .txt transcript."
[ $HOTSPOT = 1 ] && echo "No known Wi-Fi at boot? Join \"Simple Pod\" (password: $PASS), then open http://10.42.0.1 or http://simple-pod.local"
echo "Reboot once so the new hostname is announced everywhere."
true
