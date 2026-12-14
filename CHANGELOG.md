# Changelog

## 0.5.1 (2026-12-13)

- The README is now a manual: how to use each screen, with pictures. The app itself is unchanged.

## 0.5.0 (2026-12-11)

- **Install updates from the app.** With an installer from the release page, Settings → Updates → **Install and restart** in Simple Pod's window downloads the new package, checks it, and installs it with your package manager (dnf, zypper, yum, apt-get or pacman) after your computer asks for your password; Simple Pod then restarts into it. The AppImage replaces itself, then opens as the new version next time. Before, Settings only offered the file, and in the desktop window that link could fail to open the browser. Coming from 0.4.0 or earlier, install 0.5.0 by hand once.
- Releases sign their checksums (`SHA256SUMS-X.Y.Z.sig`) with the release key, and an installed Simple Pod installs only a file those signed checksums list, for a newer version. The packages now depend on the OpenSSH client, whose `ssh-keygen` checks the signature.

## 0.4.0 (2026-12-11)

- **Save to Simple Vault** in the desktop window: a finished podcast goes into a Simple Vault vault, under its title
  (Simple Vault unlocks it first if it is locked). Only Simple Pod's window on this computer can do this, never a phone.

## 0.3.1 (2026-12-10)

- Simple Pod is a desktop app now: the installers (x86_64 and ARM) open it in its own window instead of a browser tab. Its title bar is the window's title bar, like Simple Cell and Simple Docs.
- Closing the window stops Simple Pod, after any podcast still being made or sent. A Simple Pod that was already running, such as an enabled service, keeps running for phones.

## 0.3.0 (2026-12-09)

- Linux installers: .rpm (Fedora, RHEL, openSUSE), .deb (Debian, Ubuntu, Raspberry Pi OS), Arch package and AppImage, for x86_64 and aarch64. Each includes Python, Piper and two voices, so it works offline straight away. Simple Pod appears in the app menu and runs as a systemd user service.
- When installed from a package, Settings → Updates offers the matching file for the new version, and Simple Pod restarts into it by itself once it's installed.

## 0.2.0 (2026-12-09)

- Get a finished MP3 onto a phone: **Download** from the phone's browser, or (Pi) send it over Bluetooth to a paired phone, with progress.
- Encrypted connection: phones use HTTPS with a certificate from Simple Pod's own local authority, which you can install from Settings. Sign in once with an access code; sign devices out from Settings.
- Settings page: updates, network, Bluetooth, security and theme.
- Updates from GitHub Releases, by hand or daily/weekly. Only release tags signed with the Simple Pod key are installed; Simple Pod restarts once nothing is generating.
- Pi: switch between your Wi-Fi and the Simple Pod hotspot from Settings; the hotspot comes back if joining fails.
- Pi: Bluetooth pairing is closed until you open a 2-minute window in Settings, and only paired devices can send transcripts. (0.1.0 accepted anyone nearby.) Re-run `scripts/pi-setup.sh` after updating from 0.1.0.

## 0.1.0 (2026-12-09)

- First version: paste, open or drop a two-speaker transcript, pick a Piper voice per speaker, and get an MP3 (WAV without ffmpeg). Runs offline on a laptop or a Raspberry Pi Zero 2 W, from any browser at simple-pod.local.
- Bluetooth inbox (Pi): files sent with Share → Bluetooth become podcasts. Wi-Fi hotspot when no known network is in range.
- Long sentences are synthesized in shorter pieces, so memory stays bounded. Dollar amounts are read as "225,000 dollars", not "dollar 225,000".
