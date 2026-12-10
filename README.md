# Simple Pod

A private, offline podcast maker. Give it a two-speaker transcript and it reads it aloud in two voices and saves an MP3. It runs on a laptop or on a Raspberry Pi Zero 2 W, and you use it from any browser on the same Wi-Fi at **http://simple-pod.local**, or by sending the transcript over Bluetooth. No account, no cloud, no telemetry. Part of the Simple family of apps.

![Simple Pod: a transcript with two detected speakers, a voice picked for each, and a podcast generating in the library](docs/screenshots/main.png)

> **Early development (0.1.0).** Tested on Fedora (x86_64). The Raspberry Pi setup, Bluetooth inbox and hotspot are written but not yet tested on hardware.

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

You need Python 3.11 to 3.14 (or [uv](https://docs.astral.sh/uv/)) and `ffmpeg` for MP3 output; without ffmpeg you get WAV. The server prints the addresses phones can use. On Linux with Avahi it also announces `simple-pod.local`.

To reach it from your phone, the laptop's firewall must allow port 8080 and mDNS. On Fedora, for this session only:

```bash
sudo firewall-cmd --add-port=8080/tcp --add-service=mdns
```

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
3. Open **http://simple-pod.local** on any device on the same Wi-Fi.

The setup script names the Pi `simple-pod` and starts Simple Pod at boot. It also:

- **Bluetooth.** Makes the Pi discoverable as **Simple Pod**, with pairing that needs no PIN. On Android or a laptop, use *Share → Bluetooth → Simple Pod* on a `.txt` or `.md` file. It's generated with the default voices and appears in the library. iPhones can't send files over Bluetooth, so use the web page instead.
- **Hotspot fallback.** If no known Wi-Fi is in range 60 seconds after boot, the Pi starts its own network **Simple Pod**. The password is generated on the Pi and printed at the end of setup; it's also stored in `/etc/simple-pod/hotspot-password`. Join it and open http://simple-pod.local or http://10.42.0.1. Reboot near your home Wi-Fi to go back.

**How long it takes.** On a 4-core laptop a 2½-hour episode (19,700 words) took 24 minutes. A Pi Zero 2 W is much slower; expect several hours for an episode that long. The library shows progress and time left, and you can close the page while it works. To fit in 512 MB of RAM the Pi keeps one voice in memory at a time and reads long sentences in shorter pieces. Those settings are in `/etc/systemd/system/simple-pod.service`.

**Bluetooth is open by design.** While it's on, anyone nearby can pair and send a text file, which then becomes a podcast. Only `.txt`/`.md` files under 2 MB are accepted, and anything else goes to `data/inbox/failed/`. Use `--no-bluetooth` if that isn't what you want. Likewise, anyone on the same Wi-Fi can use the web page.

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
| `voices/` | Piper voice models |
| `simplepod.py` | The whole server: parser, speech, job queue, web API |
| `web/` | The browser UI (plain HTML, CSS and JS) |

Run the check with `python3 test_simplepod.py`.

## License

MIT. Piper TTS (GPL-3.0) is downloaded by the install script and isn't part of this repository. The Inter font is under the SIL Open Font License (`web/OFL.txt`), and the icons are from Lucide (ISC).
