# Simple Pod

A private, offline podcast maker. Give it a two-speaker transcript and it reads it aloud in two voices and saves an MP3. It runs on a laptop or on a Raspberry Pi Zero 2 W, and you use it from any browser on the same Wi-Fi at **https://simple-pod.local**, or by sending the transcript over Bluetooth. Finished MP3s go back to your phone the same ways. No account, no cloud, no telemetry. Part of the Simple family of apps.

![Simple Pod: a transcript with two detected speakers, a voice picked for each, and a podcast generating in the library](docs/screenshots/main.png)

> **Early development (0.5.x).** Tested on Fedora (x86_64); the x86_64 installers were tested on Fedora, Debian, Arch and Gentoo. The Raspberry Pi setup, Bluetooth transfers and Wi-Fi switching are written but not yet tested on hardware.

## Using Simple Pod

1. **Add a transcript.** Type or paste it into **Transcript**, drop a `.txt` or `.md` file on the window, or click **Open transcript**. Give it a **Title**. The line under the box counts the speakers and lines it found.
2. **Choose voices.** Each speaker appears on the right with a voice; the ▷ button previews it.
3. **Set the pacing.** **Speed** (0.7× to 1.4×) and **Pause between speakers**.
4. **Generate podcast.** It is made in the background, so you can close the page. Progress and the time left are shown.
5. **Listen and keep it.** Pick it in the **Library** to play it, **Download** the MP3, **Save to Simple Vault** (desktop window, with Simple Vault installed) or **Delete** it.

![A finished podcast with its player and Download button](docs/screenshots/player.png)

**Settings** (the gear at the top right) has updates (**Check now**, and automatic updates off, daily or weekly), the addresses phones can use, the access code (**New code** replaces it), Bluetooth and Wi-Fi on a Raspberry Pi, and the theme.

![Settings: updates, network addresses, Bluetooth and the access code](docs/screenshots/settings.png)

## Transcripts

Start each spoken line with the speaker's name and a colon. Anything else, such as titles, notes, chapter headings and reference lists, is skipped, and a chapter heading adds a longer pause.

```
CHAPTER 1 — WHAT IS AI?

JAMIE: Imagine I have a computer sitting on my desk…

ALEX: Not the fact that it's a computer…
```

A name counts as a speaker once it starts at least two lines, so a one-off header like `Hosts: …` is never read aloud. Each speaker gets a voice, and you can preview it before you generate. A line wrapped onto the next line, with no blank line between, stays with its speaker.

## Install on Linux

Download the installer for your distro from the [latest release](https://github.com/fleetwoodjohnr/simple-pod/releases/latest). Each one includes Python, Piper and two voices, so it works offline straight away. They need a 64-bit distro with glibc 2.28 or newer (most distros since 2019), on Intel/AMD (`x86_64`, `amd64`) or ARM (`aarch64`, `arm64`, such as a Raspberry Pi with 64-bit Raspberry Pi OS).

| Distro | Download | Install it with |
|---|---|---|
| Fedora, RHEL, openSUSE | `simple-pod-0.5.1-1.x86_64.rpm` | `sudo dnf install ./simple-pod-0.5.1-1.x86_64.rpm` (openSUSE: `sudo zypper install ./…`) |
| Debian, Ubuntu, Mint, Raspberry Pi OS | `simple-pod_0.5.1-1_amd64.deb` | `sudo apt install ./simple-pod_0.5.1-1_amd64.deb` |
| Arch, Manjaro, EndeavourOS | `simple-pod-0.5.1-1-x86_64.pkg.tar.zst` | `sudo pacman -U simple-pod-0.5.1-1-x86_64.pkg.tar.zst` |
| Any other | `Simple-Pod-0.5.1-x86_64.AppImage` | `chmod +x`, then run it. It needs libfuse2; without it, run it with `--appimage-extract` and start `squashfs-root/AppRun` |

`SHA256SUMS-0.5.1` lists each file's checksum, and `SHA256SUMS-0.5.1.sig` is its signature by the release key. Alpine and other musl-based distros, and 32-bit systems, aren't supported, because onnxruntime doesn't run there.

Then open **Simple Pod** from your app menu. It opens in its own window, like the other Simple apps. On a machine without a screen, it tells you the address to open in a browser. From a terminal, `simple-pod` does the same, and `simple-pod code` prints the access code for phones. Closing the window stops Simple Pod, after any podcast still being made. If Simple Pod was already running when you opened the window, it keeps running. With the packages, Simple Pod runs as a systemd user service: `systemctl --user enable simple-pod` keeps it running from login, so phones can always reach it, and `systemctl --user stop simple-pod` stops it. Your podcasts and settings are in `~/.local/share/simple-pod`.

MP3 output needs ffmpeg. On Fedora, Debian and Ubuntu the package installs it as a recommended package. On Arch run `sudo pacman -S ffmpeg`, and on openSUSE install ffmpeg yourself. Without it you get WAV.

On a machine you reach over SSH, such as a Raspberry Pi, the user service stops when you log out. Run `loginctl enable-linger` once to keep it running. With less than 1 GB of RAM, Simple Pod switches to the same low-memory settings the Pi setup uses. On a Pi without a desktop, install the .deb with `sudo apt install --no-install-recommends ./simple-pod_…_arm64.deb ffmpeg avahi-utils` to skip the desktop window's libraries. For the Pi's hotspot and Bluetooth, use the Pi setup below rather than the package.

## Run it from source (Linux or macOS)

```bash
git clone https://github.com/fleetwoodjohnr/simple-pod.git
cd simple-pod
scripts/install.sh               # once, needs internet: Python env, Piper, 4 voices (~250 MB)
.venv/bin/python simplepod.py    # then open http://localhost:8080
```

You need Python 3.11 to 3.14 (or [uv](https://docs.astral.sh/uv/)), OpenSSL 3 or newer for the HTTPS certificates, and `ffmpeg` for MP3 output. macOS ships LibreSSL instead, so there run `brew install openssl@3` and put it first on your `PATH`; the Mac is untested. Without ffmpeg you get WAV. On the laptop itself, http://localhost:8080 needs no sign-in. Phones use the HTTPS address the server prints, such as `https://simple-pod.local:8443`, with the access code it prints. On Linux with Avahi the server also announces `simple-pod.local`.

To reach it from your phone, the laptop's firewall must allow port 8443 and mDNS. On Fedora, for this session only:

```bash
sudo firewall-cmd --add-port=8443/tcp --add-service=mdns
```

Also open 8080 if you want `http://` links to redirect phones to HTTPS.

A VPN can block local traffic too; allow LAN access in its settings.

## Run it on a Raspberry Pi Zero 2 W

1. Flash **Raspberry Pi OS Lite (64-bit)** with Raspberry Pi Imager, and set your Wi-Fi and SSH there. 32-bit won't work.
2. Then on the Pi:
   ```bash
   sudo apt install -y git
   git clone https://github.com/fleetwoodjohnr/simple-pod.git
   cd simple-pod
   scripts/pi-setup.sh      # add --no-bluetooth or --no-hotspot to skip those
   sudo reboot
   ```
3. Open **https://simple-pod.local** on any device on the same Wi-Fi and sign in with the access code that setup printed.

The setup script names the Pi `simple-pod` and starts Simple Pod at boot. It also sets up:

- **Bluetooth.** The Pi is called **Simple Pod**. Pairing is closed until you open it from *Settings → Bluetooth → Pair a phone*, which allows pairing for 2 minutes. A paired Android phone or laptop can send a `.txt` or `.md` transcript with *Share → Bluetooth → Simple Pod*. The transcript is generated with the default voices and appears in the library. iPhones can't send or receive files over Bluetooth, so use the web page instead.
- **Wi-Fi.** *Settings → Network* joins another Wi-Fi network or switches to the Pi's own hotspot, **Simple Pod**. If joining fails, the hotspot comes back by itself, so the Pi is never stranded. The hotspot also starts at boot when no known network is in range after 60 seconds. Its password is generated on the Pi, printed at the end of setup, shown in *Settings → Network*, and kept in `/etc/simple-pod/hotspot-password`. On the hotspot, open https://10.42.0.1.

**How long it takes.** On a 4-core laptop a 2½-hour episode (19,700 words) took 24 minutes. A Pi Zero 2 W is much slower; expect several hours for an episode that long. The library shows progress and time left, and you can close the page while it works. To fit in 512 MB of RAM the Pi keeps one voice in memory at a time and reads long sentences in shorter pieces. Those settings are in `/etc/systemd/system/simple-pod.service`.

## Getting the MP3 onto your phone

- **From the browser on the phone.** Open Simple Pod on the phone, choose the podcast, and tap **Download**. The file comes over the encrypted connection. This works on iPhone and Android, with the laptop or the Pi.
- **Over Bluetooth (Pi, Android).** Pair the phone once (*Settings → Bluetooth*), then on the podcast choose the phone under *Send to a phone*. The phone asks you to accept the file.

## Security

- **Encrypted connection.** Phones talk to Simple Pod over HTTPS. On first start Simple Pod makes its own certificate authority, in `data/tls/`. Browsers warn about it once, because no public authority signed it. To get rid of the warning, download the certificate from *Settings → Security* and install it on the phone (the steps are on that page). Check that its fingerprint matches the one the server printed at start. The plain-HTTP port serves the app only to the computer it runs on and redirects everyone else to HTTPS.
- **Access code.** Other devices sign in once with an 8-character code, and then stay signed in. *Settings → Security* shows the code, makes a new one, and signs devices out. After 5 wrong tries, sign-in from that address is locked for a minute, doubling each time. To see the code from a terminal: `.venv/bin/python simplepod.py --code`.
- **Bluetooth.** Only paired devices can send or receive files, and pairing only happens while a signed-in user has opened the 2-minute window. Pairing uses "Just Works" (the Pi has no screen to show a PIN), so pair somewhere no one is likely to slip in during those 2 minutes. Incoming files must be `.txt` or `.md` and under 2 MB.

## Updates

With an installer from the release page (0.5.0 or later), *Settings → Updates* tells you when there's a new version, and **Install and restart** in Simple Pod's window downloads it, checks it, and installs it: your computer asks for your password, then Simple Pod restarts into the new version. The AppImage replaces itself instead; open Simple Pod again to use the new version. In a plain browser or on a phone, Settings offers the right file for your distro and the command to install it.

Before installing, Simple Pod checks the download against the release's `SHA256SUMS-X.Y.Z`, whose signature must match `release-signers` from the version that's already installed (with `ssh-keygen`, from the OpenSSH client). It refuses unsigned or wrongly signed checksums, files they don't list, and files from an older release.

With a `git clone` (from source, or the Raspberry Pi setup), *Settings → Updates* checks GitHub for the latest release and installs it. It can also check daily or weekly on its own (daily by default) and install while nothing is generating. Simple Pod needs Wi-Fi with internet for this, and Simple Pod must have been installed with `git clone`.

Every release tag is signed. Before installing, Simple Pod checks the signature against `release-signers` from the version that's already installed, and it refuses unsigned or wrongly signed tags, old tags under a new name, and copies with local changes. Then it fast-forwards, reinstalls the Python packages if `scripts/install.sh` changed, and restarts.

## Voices

The voices are [Piper](https://github.com/OHF-Voice/piper1-gpl) voices: `ljspeech`, `kristin` (public domain), `john` (public domain) and `joe` (CC0). The two speakers must use voices of the same quality, because their sample rates have to match. To add another voice, browse the [voice samples](https://rhasspy.github.io/piper-samples/) and check its licence in its `MODEL_CARD`, then:

```bash
.venv/bin/python -m piper_tts.download_voices --data-dir voices en_US-kristin-medium
```

## Where things are

| Path | What |
|---|---|
| `data/podcasts/` | Your podcasts: `<id>.mp3`, the transcript `<id>.txt`, and `<id>.json` |
| `data/inbox/` | Drop a transcript here (that's what Bluetooth does) to queue it |
| `data/tls/`, `data/secrets.json` | The HTTPS certificates, the access code and signed-in devices. Keep them private |
| `release-signers` | The public key that update signatures are checked against |
| `scripts/bluetooth.py` | Bluetooth on the Pi: pairing, receiving transcripts, sending podcasts |
| `voices/` | Piper voice models |
| `simplepod.py` | The whole server: parser, speech, job queue, web API |
| `web/` | The browser UI (plain HTML, CSS and JS) |
| `packaging/` | Builds the Linux installers; `simple-pod` is the launcher they install |

Run the check with `python3 test_simplepod.py`.

**Releasing.** Bump `VERSION` in `simplepod.py` and the changelog, then tag with the release key and publish a GitHub release for that tag:

```bash
git -c gpg.format=ssh -c user.signingkey=$PWD/.release-keys/simple-pod-release tag -s vX.Y.Z -m "Simple Pod X.Y.Z"
git push origin main vX.Y.Z && gh release create vX.Y.Z --verify-tag --title "Simple Pod X.Y.Z" --notes-file -
```

Then build the installers and attach them to the release. This needs uv, podman, mksquashfs and the AppImage runtime electron-builder keeps in `~/.cache/electron-builder`. The build signs `SHA256SUMS-X.Y.Z` with the release key (`SHA256SUMS-X.Y.Z.sig`); installed copies refuse an update without it:

```bash
packaging/build.sh                                # both CPUs, about 20 minutes; files go to dist/
gh release upload vX.Y.Z dist/*X.Y.Z*
```

The private key lives in `.release-keys/`, which git ignores. Keep a backup: without it, installed copies can't be updated automatically.

## License

MIT. Piper TTS (GPL-3.0) is downloaded by the install script and isn't part of this repository. The Inter font is under the SIL Open Font License (`web/OFL.txt`), and the icons are from Lucide (ISC).
