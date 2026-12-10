# Simple Pod

A private, offline podcast maker. Give it a two-speaker transcript and it reads it aloud in two voices and saves an MP3. It runs on a laptop or on a Raspberry Pi Zero 2 W, and you use it from any browser on the same Wi-Fi at **https://simple-pod.local**, or by sending the transcript over Bluetooth. Finished MP3s go back to your phone the same ways. No account, no cloud, no telemetry. Part of the Simple family of apps.

![Simple Pod: a transcript with two detected speakers, a voice picked for each, and a podcast generating in the library](docs/screenshots/main.png)

> **Early development (0.2.0).** Tested on Fedora (x86_64). The Raspberry Pi setup, Bluetooth transfers and Wi-Fi switching are written but not yet tested on hardware.

## Transcripts

Start each spoken line with the speaker's name and a colon. Anything else, such as titles, notes, chapter headings and reference lists, is skipped, and a chapter heading adds a longer pause.

```
CHAPTER 1 — WHAT IS AI?

JAMIE: Imagine I have a computer sitting on my desk…

ALEX: Not the fact that it's a computer…
```

A name counts as a speaker once it starts at least two lines, so a one-off header like `Hosts: …` is never read aloud. Each speaker gets a voice, and you can preview it before you generate. A line wrapped onto the next line, with no blank line between, stays with its speaker.

## Run it on a laptop (Linux or macOS)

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

*Settings → Updates* checks GitHub for the latest release and installs it. It can also check daily or weekly on its own (daily by default) and install while nothing is generating. Simple Pod needs Wi-Fi with internet for this, and it must have been installed with `git clone`.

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

Run the check with `python3 test_simplepod.py`.

**Releasing.** Bump `VERSION` in `simplepod.py` and the changelog, then tag with the release key and publish a GitHub release for that tag:

```bash
git -c gpg.format=ssh -c user.signingkey=$PWD/.release-keys/simple-pod-release tag -s vX.Y.Z -m "Simple Pod X.Y.Z"
git push origin main vX.Y.Z && gh release create vX.Y.Z --verify-tag --title "Simple Pod X.Y.Z" --notes-file -
```

The private key lives in `.release-keys/`, which git ignores. Keep a backup: without it, installed copies can't be updated automatically.

## License

MIT. Piper TTS (GPL-3.0) is downloaded by the install script and isn't part of this repository. The Inter font is under the SIL Open Font License (`web/OFL.txt`), and the icons are from Lucide (ISC).
