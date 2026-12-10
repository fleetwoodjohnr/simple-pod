#!/usr/bin/env python3
"""Simple Pod: turn a two-speaker transcript into a podcast, offline, with Piper TTS."""
import collections
import io
import json
import os
import queue
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
VOICES = Path(os.environ.get("SIMPLEPOD_VOICES", ROOT / "voices"))
DATA = Path(os.environ.get("SIMPLEPOD_DATA", ROOT / "data"))
PODS, INBOX = DATA / "podcasts", DATA / "inbox"
PORT = int(os.environ.get("PORT", 8080))
NAME = "simple-pod"
BLUETOOTH = os.environ.get("SIMPLEPOD_BLUETOOTH", "")  # adapter name, set by pi-setup.sh
DEFAULTS = os.environ.get("SIMPLEPOD_DEFAULT_VOICES", "en_US-ljspeech-medium,en_US-joe-medium").split(",")
MAX_BODY = 2 * 1024 * 1024
FFMPEG = shutil.which("ffmpeg")
# Tuning knobs (seconds), the ear is the judge here.
SENTENCE_PAUSE, CHAPTER_PAUSE = 0.12, 1.2
# Memory knobs. Piper's RAM grows with sentence length (a 245-phoneme sentence peaked at 1.2 GB),
# so long sentences are cut at punctuation. The Pi sets 100 and keeps 1 voice loaded (~270 MB peak).
MAX_PHONEMES = int(os.environ.get("SIMPLEPOD_MAX_PHONEMES", 160))
KEEP_VOICES = int(os.environ.get("SIMPLEPOD_KEEP_VOICES", 2))

LABEL = re.compile(r"^\s*([A-Za-z][\w .'-]{0,30}?)\s*:\s+(\S.*)$")


def parse(text):
    """Return (speakers, turns). A speaker is a `NAME: text` label used at least twice,
    so one-off header lines like `Hosts:` are skipped. Unlabeled lines right after a
    turn continue it; other non-blank lines between turns (chapter headings) add a pause."""
    lines = text.splitlines()
    labels = [m[1].strip() for line in lines if (m := LABEL.match(line))]
    counts = collections.Counter(labels)
    speakers = [s for s in dict.fromkeys(labels) if counts[s] >= 2]
    turns, cur, gap = [], None, False
    for line in lines:
        m = LABEL.match(line)
        if m and m[1].strip() in speakers:
            cur = {"speaker": m[1].strip(), "text": m[2].strip(), "chapter": gap}
            turns.append(cur)
            gap = False
        elif not line.strip():
            cur = None
        elif cur:
            cur["text"] += " " + line.strip()
        elif turns:
            gap = True
    return speakers, turns


MONEY = re.compile(r"\$(\d[\d,]*)(?:\.(\d+))?(\s+(?:thousand|million|billion|trillion)\b)?")


def _money(m):
    whole, dec, scale = m[1], m[2], m[3] or ""
    if dec and len(dec) != 2:  # $0.002 → "0.002 dollars"
        return f"{whole}.{dec}{scale} dollars"
    out = f"{whole}{scale} {'dollar' if whole == '1' and not scale else 'dollars'}"
    return out + (f" and {int(dec)} cents" if dec and int(dec) else "")


def speakable(text):
    """espeak reads "$225,000" as "dollar two hundred…"; say the amount first."""
    return MONEY.sub(_money, text)


# ---- voices ---------------------------------------------------------------

def voices():
    out = {}
    for f in sorted(VOICES.glob("*.onnx")):
        cfg = json.loads(Path(f"{f}.json").read_text())
        lang, name, quality = (f.stem.split("-", 2) + ["", ""])[:3]
        out[f.stem] = {"id": f.stem, "name": name.replace("_", " ").title(),
                       "lang": lang, "quality": quality, "rate": cfg["audio"]["sample_rate"]}
    return out


def default_voices(installed):
    ids = [v for v in DEFAULTS if v in installed]
    return (ids + [v for v in installed if v not in ids])[:2]


_loaded = {}
TTS_LOCK = threading.Lock()  # one synthesis at a time: espeak-ng isn't thread-safe and RAM is tight


def get_voice(vid):
    """Call with TTS_LOCK held."""
    if vid not in _loaded:
        import onnxruntime as ort  # heavy imports stay here so `parse` is testable without piper
        from piper_tts import PiperConfig, PiperVoice
        if len(_loaded) >= KEEP_VOICES:
            _loaded.clear()
        opts = ort.SessionOptions()
        opts.enable_cpu_mem_arena = opts.enable_mem_pattern = False  # measured ~90 MB lower peak
        path = VOICES / f"{vid}.onnx"
        _loaded[vid] = PiperVoice(config=PiperConfig.from_dict(json.loads(Path(f"{path}.json").read_text())),
                                  session=ort.InferenceSession(str(path), sess_options=opts,
                                                               providers=["CPUExecutionProvider"]))
    return _loaded[vid]


def split_phonemes(ph, limit):
    """Cut a sentence's phonemes into pieces of at most `limit`, at punctuation if possible, else a word gap."""
    out = []
    while len(ph) > limit:
        cut = max((i for i in range(limit) if ph[i] in ",;:"), default=-1)
        if cut < limit // 3:
            cut = max((i for i in range(limit) if ph[i] == " "), default=limit - 1)
        out.append(ph[: cut + 1])
        ph = ph[cut + 1:]
    return out + [ph] if ph else out


def speak(vid, text, length_scale=1.0):
    """Return 16-bit mono PCM for `text`."""
    import numpy as np
    from piper_tts import SynthesisConfig
    cfg = SynthesisConfig(length_scale=length_scale)
    out = []
    with TTS_LOCK:
        voice = get_voice(vid)
        for sentence in voice.phonemize(speakable(text)):
            for piece in split_phonemes(sentence, MAX_PHONEMES):
                audio = voice.phoneme_ids_to_audio(voice.phonemes_to_ids(piece), cfg)
                audio = audio / max(float(np.abs(audio).max()), 1e-8)  # Piper normalizes per sentence too
                out.append((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
        rate = voice.config.sample_rate
    return silence(rate, SENTENCE_PAUSE).join(out)


def silence(rate, seconds):
    return b"\0\0" * int(rate * seconds)


# ---- jobs -------------------------------------------------------------------

JOBS, CANCEL, META_LOCK = queue.Queue(), set(), threading.Lock()


def save_meta(m):
    with META_LOCK:
        if m["id"] in CANCEL:
            return
        tmp = PODS / f"{m['id']}.json.tmp"
        tmp.write_text(json.dumps(m))
        tmp.replace(PODS / f"{m['id']}.json")


def list_meta():
    out = []
    for f in PODS.glob("*.json"):
        try:
            out.append(json.loads(f.read_text()))
        except (OSError, ValueError):
            pass
    return sorted(out, key=lambda m: m["created"], reverse=True)


def create_job(title, text, chosen=None, length_scale=1.0, pause_ms=350):
    speakers, turns = parse(text)
    if not speakers:
        raise ValueError("No speakers found. Label each line like `ALEX: Hello there`.")
    installed = voices()
    if not installed:
        raise ValueError("No voices installed. Run scripts/install.sh.")
    dv = default_voices(installed)
    chosen = chosen if isinstance(chosen, dict) else {}
    vmap = {s: chosen.get(s) if chosen.get(s) in installed else dv[i % len(dv)] for i, s in enumerate(speakers)}
    if len({installed[v]["rate"] for v in vmap.values()}) > 1:
        raise ValueError("Pick voices of the same quality (their sample rates differ).")
    m = {"id": uuid.uuid4().hex[:12], "title": (str(title or "").strip() or "Untitled podcast")[:120],
         "created": time.time(), "status": "queued", "voices": vmap,
         "length_scale": min(max(float(length_scale), 0.5), 2.0),
         "pause_ms": min(max(int(pause_ms), 0), 3000),
         "done": 0, "total": len(turns), "eta": None, "duration": 0, "file": None, "error": None}
    (PODS / f"{m['id']}.txt").write_text(text, encoding="utf-8")
    save_meta(m)
    JOBS.put(m["id"])
    return m


def delete_job(pid):
    with META_LOCK:
        CANCEL.add(pid)
        for f in PODS.glob(f"{pid}.*"):
            if ".part." not in f.name:  # the worker removes its own part file
                f.unlink(missing_ok=True)


class Sink:
    """PCM in, MP3 out via ffmpeg when available, else WAV."""

    def __init__(self, path, rate):
        if path.suffix == ".mp3":
            self.proc = subprocess.Popen(
                [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "s16le", "-ar", str(rate), "-ac", "1",
                 "-i", "-", "-c:a", "libmp3lame", "-b:a", "64k", str(path)], stdin=subprocess.PIPE)
            self.write = self.proc.stdin.write
        else:
            self.proc, self.wav = None, wave.open(str(path), "wb")
            self.wav.setnchannels(1), self.wav.setsampwidth(2), self.wav.setframerate(rate)
            self.write = self.wav.writeframes

    def close(self):
        if self.proc:
            self.proc.stdin.close()
            if self.proc.wait():
                raise RuntimeError("ffmpeg failed to encode the MP3")
        else:
            self.wav.close()


def generate(pid):
    try:
        m = json.loads((PODS / f"{pid}.json").read_text())
        text = (PODS / f"{pid}.txt").read_text(encoding="utf-8")
    except OSError:
        return  # deleted while queued
    _, turns = parse(text)
    ext = "mp3" if FFMPEG else "wav"
    part = PODS / f"{pid}.part.{ext}"
    sink = None
    try:
        rate = voices()[next(iter(m["voices"].values()))]["rate"]
        sink = Sink(part, rate)
        m.update(status="generating", done=0, started=time.time())
        save_meta(m)
        samples = 0
        for i, t in enumerate(turns):
            if pid in CANCEL:
                raise InterruptedError
            pcm = speak(m["voices"][t["speaker"]], t["text"], m["length_scale"])
            if i:
                pcm = silence(rate, CHAPTER_PAUSE if t["chapter"] else m["pause_ms"] / 1000) + pcm
            sink.write(pcm)
            samples += len(pcm) // 2
            elapsed = time.time() - m["started"]
            m.update(done=i + 1, duration=samples / rate, eta=elapsed / (i + 1) * (len(turns) - i - 1))
            save_meta(m)
        sink.close()
        sink = None
        part.replace(PODS / f"{pid}.{ext}")
        m.update(status="done", file=f"{pid}.{ext}", eta=0)
    except InterruptedError:
        pass
    except Exception as e:  # keep the worker alive; surface the reason in the UI
        m.update(status="failed", error=str(e))
    finally:
        if sink:
            try:
                sink.close()
            except Exception:
                pass
        if m["status"] != "done":
            part.unlink(missing_ok=True)
    save_meta(m)


def worker():
    while True:
        generate(JOBS.get())


def resume_jobs():
    # ponytail: interrupted jobs restart from turn 0; resume from the last finished turn if Pi restarts bite.
    for m in sorted(list_meta(), key=lambda m: m["created"]):
        if m["status"] in ("queued", "generating"):
            for f in PODS.glob(f"{m['id']}.part.*"):
                f.unlink()
            m.update(status="queued", done=0, eta=None)
            save_meta(m)
            JOBS.put(m["id"])


def watch_inbox():
    """Bluetooth (OBEX) drops files here; each .txt/.md becomes a job with default voices."""
    failed = INBOX / "failed"
    failed.mkdir(parents=True, exist_ok=True)
    while True:
        for f in INBOX.iterdir():
            try:
                st = f.stat()
                if not f.is_file() or time.time() - st.st_mtime < 10:  # still arriving
                    continue
                if f.suffix.lower() not in (".txt", ".md") or st.st_size > MAX_BODY:
                    raise ValueError("only .txt/.md files under 2 MB")
                create_job(f.stem.replace("_", " "), f.read_text(encoding="utf-8", errors="replace"))
                f.unlink()
                print(f"inbox: queued {f.name}", flush=True)
            except Exception as e:
                print(f"inbox: rejected {f.name}: {e}", flush=True)
                try:
                    f.replace(failed / f.name)
                except OSError:
                    pass
        time.sleep(5)


# ---- network --------------------------------------------------------------

def lan_ip():
    if os.environ.get("SIMPLEPOD_IP"):
        return os.environ["SIMPLEPOD_IP"]
    # The main table's default route names the Wi-Fi/Ethernet source address even when a VPN
    # captures traffic through policy routing.
    try:
        out = subprocess.run(["ip", "-4", "route", "show", "default"], capture_output=True, text=True).stdout
        if m := re.search(r"\bsrc (\d+\.\d+\.\d+\.\d+)", out):
            return m[1]
        # No default route, e.g. the Pi's own hotspot (10.42.0.1).
        return subprocess.run(["hostname", "-I"], capture_output=True, text=True).stdout.split()[0]
    except (OSError, IndexError):
        return "127.0.0.1"


def publish_alias(ip):
    """Make simple-pod.local resolve on a machine with another hostname (the laptop)."""
    if socket.gethostname().split(".")[0] == NAME or not shutil.which("avahi-publish"):
        return None
    return subprocess.Popen(["avahi-publish", "-a", "-R", f"{NAME}.local", ip],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def urls():
    port = "" if PORT == 80 else f":{PORT}"
    return [f"http://{NAME}.local{port}", f"http://{lan_ip()}{port}"]


# ---- HTTP -----------------------------------------------------------------

STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/app.css": ("app.css", "text/css"),
          "/app.js": ("app.js", "text/javascript"), "/icon.svg": ("icon.svg", "image/svg+xml"),
          "/inter.woff2": ("inter.woff2", "font/woff2")}
AUDIO = re.compile(r"/api/podcasts/([0-9a-f]{12})/audio")
POD = re.compile(r"/api/podcasts/([0-9a-f]{12})")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        if not self.path.startswith("/api/podcasts") or self.command != "GET":  # skip polling noise
            super().log_message(fmt, *args)

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 <= n <= MAX_BODY:
            raise ValueError("Transcript is larger than 2 MB.")
        data = json.loads(self.rfile.read(n) or b"{}")
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object.")
        return data

    def send_file(self, path, ctype, filename=None):
        size = path.stat().st_size
        start, end = 0, size - 1
        r = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
        if r and (r[1] or r[2]):
            start, end = (int(r[1]), int(r[2]) if r[2] else size - 1) if r[1] else (max(size - int(r[2]), 0), size - 1)
            end = min(end, size - 1)
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            try:
                while left > 0 and (chunk := f.read(min(65536, left))):
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except ConnectionError:
                pass  # the player seeked or closed

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in STATIC:
            name, ctype = STATIC[url.path]
            return self.send_file(WEB / name, ctype)
        if url.path == "/api/status":
            installed = voices()
            return self.send_json({"voices": list(installed.values()), "defaults": default_voices(installed),
                                   "urls": urls(), "format": "mp3" if FFMPEG else "wav", "bluetooth": BLUETOOTH})
        if url.path == "/api/podcasts":
            return self.send_json(list_meta())
        if m := AUDIO.fullmatch(url.path):
            meta = next((x for x in list_meta() if x["id"] == m[1] and x["file"]), None)
            if not meta:
                return self.send_json({"error": "Not found"}, 404)
            ext = meta["file"].rsplit(".", 1)[1]
            name = None
            if "download" in parse_qs(url.query):
                name = (re.sub(r"[^A-Za-z0-9 ._-]+", "", meta["title"]).strip() or "podcast") + f".{ext}"  # headers are latin-1
            return self.send_file(PODS / meta["file"], "audio/mpeg" if ext == "mp3" else "audio/wav", name)
        self.send_json({"error": "Not found"}, 404)

    def do_POST(self):
        try:
            data = self.read_json()
            if self.path == "/api/parse":
                speakers, turns = parse(str(data.get("transcript", "")))
                words = collections.Counter()
                for t in turns:
                    words[t["speaker"]] += len(t["text"].split())
                first = {}
                for t in turns:
                    first.setdefault(t["speaker"], t["text"])
                return self.send_json({"speakers": [{"name": s, "turns": sum(t["speaker"] == s for t in turns),
                                                     "words": words[s], "sample": first[s][:200]} for s in speakers],
                                       "turns": len(turns), "minutes": round(sum(words.values()) / 155, 1)})
            if self.path == "/api/podcasts":
                m = create_job(data.get("title"), str(data.get("transcript", "")), data.get("voices"),
                               data.get("length_scale", 1.0), data.get("pause_ms", 350))
                return self.send_json(m, 201)
            if self.path == "/api/preview":
                vid = str(data.get("voice", ""))
                if vid not in voices():
                    raise ValueError("Unknown voice.")
                text = str(data.get("text") or "Hi there, welcome to the show. This is how I sound.")[:300]
                pcm = speak(vid, text, float(data.get("length_scale", 1.0)))
                buf = io.BytesIO()
                with wave.open(buf, "wb") as w:
                    w.setnchannels(1), w.setsampwidth(2), w.setframerate(voices()[vid]["rate"])
                    w.writeframes(pcm)
                body = buf.getvalue()
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                return self.wfile.write(body)
            self.send_json({"error": "Not found"}, 404)
        except (ValueError, TypeError) as e:
            self.send_json({"error": str(e)}, 400)

    def do_DELETE(self):
        if m := POD.fullmatch(urlparse(self.path).path):
            delete_job(m[1])
            return self.send_json({"ok": True})
        self.send_json({"error": "Not found"}, 404)


def main():
    PODS.mkdir(parents=True, exist_ok=True)
    INBOX.mkdir(parents=True, exist_ok=True)
    resume_jobs()
    threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=watch_inbox, daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # so `finally` stops the mDNS alias
    alias = publish_alias(lan_ip())
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print("Simple Pod is running:\n  " + "\n  ".join([f"http://localhost:{PORT}"] + urls()), flush=True)
    try:
        server.serve_forever()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        if alias:
            alias.terminate()


if __name__ == "__main__":
    main()
