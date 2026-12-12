#!/usr/bin/env python3
"""Simple Pod: turn a two-speaker transcript into a podcast, offline, with Piper TTS."""
import collections
import hashlib
import hmac
import http.cookies
import io
import ipaddress
import json
import os
import queue
import re
import secrets
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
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
VERSION = "0.5.0"
REPO = os.environ.get("SIMPLEPOD_REPO", "fleetwoodjohnr/simple-pod")  # where releases come from
PORT = int(os.environ.get("PORT", 8080))  # plain HTTP: the app for this computer, a redirect for others
HTTPS_PORT = int(os.environ.get("HTTPS_PORT", 8443))
NAME = "simple-pod"
BLUETOOTH = os.environ.get("SIMPLEPOD_BLUETOOTH", "")  # adapter name; set by pi-setup.sh, turns Bluetooth on
MANAGE_WIFI = os.environ.get("SIMPLEPOD_MANAGE_WIFI") == "1"  # Pi only: Settings may change the network
# Installed from a package or AppImage: the release asset that matches this install, e.g. ".x86_64.rpm".
# Written by packaging/build.sh; a git clone has none and updates itself with git instead.
PACKAGED = (ROOT / "packaged").read_text().strip() if (ROOT / "packaged").exists() else None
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


def busy():
    return (any(m["status"] in ("queued", "generating") for m in list_meta())
            or any(s["state"] == "sending" for s in SENDS.values()))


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


ALIAS = None  # avahi-publish process, so simple-pod.local works on the laptop too


def publish_alias(ip):
    """Make simple-pod.local resolve on a machine with another hostname (the laptop)."""
    if socket.gethostname().split(".")[0] == NAME or not shutil.which("avahi-publish"):
        return None
    return subprocess.Popen(["avahi-publish", "-a", "-R", f"{NAME}.local", ip],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def urls():
    port = "" if HTTPS_PORT == 443 else f":{HTTPS_PORT}"
    return [f"https://{NAME}.local{port}", f"https://{lan_ip()}{port}"]


# ---- security: HTTPS with a local CA, and an access code --------------------

TLS = DATA / "tls"
SECRETS = DATA / "secrets.json"
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 8 of these = 40 bits, no 0/O or 1/I mix-ups
COOKIE = "sp_session"
AUTH_LOCK = threading.Lock()
FAILS = {}  # ip -> (failures, locked until)
LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}


def openssl(*args):
    subprocess.run(["openssl", *map(str, args)], check=True, capture_output=True)


def ensure_tls():
    """A local CA (install it on a phone to remove the warning) and a server certificate it signs."""
    TLS.mkdir(parents=True, exist_ok=True)
    TLS.chmod(0o700)
    ca_key, ca, key, csr, crt = (TLS / n for n in ("ca.key", "ca.crt", "server.key", "server.csr", "server.crt"))
    if not ca.exists():
        openssl("req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", 3650,
                "-keyout", ca_key, "-out", ca, "-subj", "/CN=Simple Pod local CA",
                "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign")
        crt.unlink(missing_ok=True)
    expiring = not crt.exists() or subprocess.run(
        ["openssl", "x509", "-checkend", str(30 * 86400), "-noout", "-in", str(crt)], capture_output=True).returncode
    if expiring:
        san = ",".join([f"DNS:{NAME}.local", "DNS:localhost"] + [f"IP:{ip}" for ip in sorted({"127.0.0.1", "10.42.0.1", lan_ip()})])
        openssl("req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-keyout", key,
                "-out", csr, "-subj", f"/CN={NAME}.local", "-addext", f"subjectAltName={san}",
                "-addext", "extendedKeyUsage=serverAuth", "-addext", "basicConstraints=critical,CA:FALSE")
        # 825 days is the longest validity iPhones accept for a server certificate.
        openssl("x509", "-req", "-in", csr, "-CA", ca, "-CAkey", ca_key, "-set_serial", secrets.randbits(63),
                "-days", 825, "-copy_extensions", "copyall", "-out", crt)
        csr.unlink()
    ca_key.chmod(0o600)
    key.chmod(0o600)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(crt, key)
    return ctx


def fingerprint():
    der = ssl.PEM_cert_to_DER_cert((TLS / "ca.crt").read_text())
    return ":".join(f"{b:02X}" for b in hashlib.sha256(der).digest())


def save_secrets(s):
    tmp = SECRETS.with_suffix(".tmp")
    tmp.touch(mode=0o600)
    tmp.write_text(json.dumps(s))
    tmp.replace(SECRETS)


def load_secrets():
    try:
        return json.loads(SECRETS.read_text())
    except (OSError, ValueError):
        s = {"code": new_code(), "sessions": {}}
        save_secrets(s)
        return s


def new_code():
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))


def fmt_code(code):
    return f"{code[:4]}-{code[4:]}"


def norm_code(code):
    return re.sub(r"[^A-Z0-9]", "", str(code).upper())


def token_id(token):
    return hashlib.sha256(token.encode()).hexdigest()


def device_name(ua):
    system = next((n for k, n in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Mac OS", "Mac"),
                                  ("Windows", "Windows"), ("Linux", "Linux")) if k in ua), "a device")
    browser = next((n for k, n in (("Edg/", "Edge"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"),
                                   ("Safari/", "Safari")) if k in ua), "Browser")
    return f"{browser} on {system}"


def login(ip, code, ua):
    """Return a new session token, or raise PermissionError (locked out) / ValueError (wrong code)."""
    with AUTH_LOCK:
        fails, until = FAILS.get(ip, (0, 0))
        if time.time() < until:
            raise PermissionError(f"Too many tries. Wait {int(until - time.time()) + 1} seconds.")
        s = load_secrets()
        if not hmac.compare_digest(norm_code(code), s["code"]):
            fails += 1
            FAILS[ip] = (fails, time.time() + (min(60 * 2 ** (fails - 5), 3600) if fails >= 5 else 0))
            raise ValueError("That code isn't right.")
        FAILS.pop(ip, None)
        token = secrets.token_urlsafe(32)
        s["sessions"][token_id(token)] = {"name": device_name(ua), "created": time.time(), "seen": time.time()}
        save_secrets(s)
        return token


# ---- Bluetooth (Pi): runs scripts/bluetooth.py with the system Python, which has dbus ----

BT_HELPER = ROOT / "scripts" / "bluetooth.py"
OBEX_BUS = DATA / "obex-bus"  # address of obexd's private D-Bus, written by `bluetooth.py obex`
ADDR = re.compile(r"[0-9A-F]{2}(?::[0-9A-F]{2}){5}")
SENDS = {}  # podcast id -> Bluetooth transfer state, shown in the library
PAIRING = {"until": 0}


def bt(*args, timeout=30):
    r = subprocess.run(["/usr/bin/python3", str(BT_HELPER), *args], capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError((r.stderr.strip().splitlines() or ["Bluetooth isn't responding."])[-1])
    return r.stdout


def bt_devices():
    return json.loads(bt("list")) if BLUETOOTH else []


def safe_name(title):
    return " ".join(re.sub(r"[^A-Za-z0-9 ._-]+", "", title).split()).strip(" .") or "podcast"  # also for headers, which are latin-1


def bt_send(pid, addr):
    meta = json.loads((PODS / f"{pid}.json").read_text())
    src = PODS / meta["file"]
    state = SENDS[pid] = {"device": addr, "state": "sending", "sent": 0, "size": src.stat().st_size, "error": None}
    out = DATA / "outbox"
    out.mkdir(exist_ok=True)
    link = out / f"{safe_name(meta['title'])}{src.suffix}"  # the phone saves the file under this name
    try:
        link.unlink(missing_ok=True)
        os.link(src, link)
        env = {**os.environ, "DBUS_SESSION_BUS_ADDRESS": OBEX_BUS.read_text().strip()}
        proc = subprocess.Popen(["/usr/bin/python3", str(BT_HELPER), "send", addr, str(link)], env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        last = ""
        for line in proc.stdout:
            if line.startswith("progress "):
                state["sent"] = int(line.split()[1])
            elif line.strip():
                last = line.strip()
        if proc.wait():
            raise RuntimeError(last or "The phone didn't accept the file.")
        state.update(state="done", sent=state["size"])
    except Exception as e:
        state.update(state="failed", error=str(e))
    finally:
        link.unlink(missing_ok=True)


# ---- Simple Vault: a finished podcast handed to it, from this computer only ---------------

VAULT_PLACES = ("/usr/bin/simple-vault", "/usr/local/bin/simple-vault", str(Path.home() / ".local/bin/simple-vault"))


def vault_env(env):
    """This environment without what belongs to Simple Pod's own bundle (its AppImage and libraries): Simple Vault
    would take the AppImage for its own, and the libraries could break Simple Vault's."""
    appdir = env.get("APPDIR")
    drop = {"APPIMAGE", "APPDIR", "ARGV0", "OWD", "LD_LIBRARY_PATH", "LD_PRELOAD"}
    return {k: v for k, v in env.items() if k not in drop and not (appdir and appdir in v)}


def send_to_vault(path):
    """Starts `simple-vault --to-vault <path>`: a running Simple Vault takes the file, otherwise one starts. It
    adds the file to a vault, after unlocking it if need be."""
    exe = shutil.which("simple-vault") or next((p for p in VAULT_PLACES if os.access(p, os.X_OK)), None)
    if not exe:
        raise Fail(404, "Simple Vault isn't installed. Get it from github.com/fleetwoodjohnr/simple-vault/releases.")
    proc = subprocess.Popen([exe, "--to-vault", str(path)], env=vault_env(os.environ), start_new_session=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    threading.Thread(target=proc.wait, daemon=True).start()  # it hands the file over and exits: no zombie


def vault_link(meta):
    """A hard link to the podcast named after its title, which Simple Vault keeps as the file's name. Its own folder:
    a Bluetooth send removes its outbox link when done, and Simple Vault may read this one minutes later.
    ponytail: links stay until the next send of the same title (no extra space; Simple Vault offers to delete
    originals after adding). Sweep the folder if a deleted podcast must not live on here."""
    src = PODS / meta["file"]
    out = DATA / "to-vault"
    out.mkdir(exist_ok=True)
    link = out / f"{safe_name(meta['title'])}{src.suffix}"
    link.unlink(missing_ok=True)
    os.link(src, link)
    return link


# ---- Wi-Fi (Pi): NetworkManager via nmcli; a polkit rule from pi-setup.sh allows it -------

HOTSPOT = "simple-pod-hotspot"
WIFI_IF = os.environ.get("SIMPLEPOD_WIFI_IF", "wlan0")
NET = {"message": None}


def nmcli(*args, timeout=60):
    return subprocess.run(["nmcli", *args], capture_output=True, text=True, timeout=timeout)


def terse(line, n):
    """Fields of one `nmcli -t` line. Colons inside values arrive escaped as \\:."""
    fields = [f.replace("\\:", ":").replace("\\\\", "\\") for f in re.split(r"(?<!\\):", line)]
    return (fields + [""] * n)[:n]


def wifi_status():
    pw = DATA / "hotspot-password"  # written by pi-setup.sh
    st = {"mode": "offline", "ssid": None, "saved": [], "message": NET["message"],
          "hotspot_password": pw.read_text().strip() if pw.exists() else None}
    for line in nmcli("-t", "-f", "TYPE,STATE,CONNECTION", "device").stdout.splitlines():
        typ, state, conn = terse(line, 3)
        if typ == "wifi":
            st["mode"] = "hotspot" if conn == HOTSPOT else "wifi" if state == "connected" else "offline"
            st["ssid"] = conn or None
            break
    for line in nmcli("-t", "-f", "NAME,TYPE", "connection", "show").stdout.splitlines():
        name, typ = terse(line, 2)
        if typ == "802-11-wireless" and name != HOTSPOT:
            st["saved"].append(name)
    return st


def wifi_scan():
    nets = {}
    for line in nmcli("-t", "-f", "SSID,SIGNAL,SECURITY", "device", "wifi", "list", "--rescan", "yes").stdout.splitlines():
        ssid, strength, security = terse(line, 3)
        strength = int(strength) if strength.isdigit() else 0
        if ssid and strength > nets.get(ssid, {}).get("signal", -1):
            nets[ssid] = {"ssid": ssid, "signal": strength, "secure": security not in ("", "--")}
    return sorted(nets.values(), key=lambda n: -n["signal"])


def wifi_switch(ssid=None, password=""):
    """Background job: the page that asked loses its connection as soon as the radio changes mode."""
    time.sleep(2)
    if ssid is None:
        r = nmcli("connection", "up", HOTSPOT)
        NET["message"] = r.returncode and f"Couldn't start the hotspot: {r.stderr.strip()}" or None
        return
    saved = ssid in wifi_status()["saved"]
    # ponytail: the password is briefly visible to other local users in the process list; the Pi has one user.
    security = ["wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", password] if password else []
    if not saved:
        nmcli("connection", "add", "type", "wifi", "ifname", WIFI_IF, "con-name", ssid, "ssid", ssid, *security)
    elif password:
        nmcli("connection", "modify", ssid, *security)
    r = nmcli("--wait", "45", "connection", "up", ssid, timeout=90)
    if r.returncode:
        if not saved:
            nmcli("connection", "delete", ssid)
        nmcli("connection", "up", HOTSPOT)  # never leave the Pi unreachable
        NET["message"] = f"Couldn't join “{ssid}”, so the hotspot is back on. {r.stderr.strip()}"
    else:
        NET["message"] = None


# ---- updates: signed tags from GitHub Releases ------------------------------

SETTINGS = DATA / "settings.json"
UPDATE = {"state": "idle", "latest": None, "available": False, "error": None, "file": None, "progress": None}
SIGNERS = ROOT / "release-signers"  # the trusted key comes from the version running now, never from a download
SUMS_SIGNED_AS = "simple-pod-release"  # the release key signs SHA256SUMS-X.Y.Z under this namespace; tags under "git"


def load_settings():
    s = {"auto_update": "daily", "last_check": 0}
    try:
        s.update(json.loads(SETTINGS.read_text()))
    except (OSError, ValueError):
        pass
    return s


def save_settings(s):
    tmp = SETTINGS.with_suffix(".tmp")
    tmp.write_text(json.dumps(s))
    tmp.replace(SETTINGS)


def vtuple(tag):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(tag))
    return tuple(map(int, m.groups())) if m else None


def git(*args, timeout=120):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, timeout=timeout)


def check_update():
    s = load_settings()
    s["last_check"] = time.time()
    save_settings(s)
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                 headers={"User-Agent": "simple-pod-updater", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            rel = json.load(r)
    except urllib.error.HTTPError as e:  # 404: nothing released yet
        UPDATE.update(state="idle", available=False, error=None if e.code == 404 else f"GitHub answered {e.code}; try again later.")
        return UPDATE
    except (OSError, ValueError):
        UPDATE.update(state="offline", error="Can't reach GitHub. Connect Simple Pod to Wi-Fi with internet.")
        return UPDATE
    tag = str(rel.get("tag_name", ""))
    sums, assets = f"SHA256SUMS-{tag.removeprefix('v')}", rel.get("assets")
    UPDATE.update(state="idle", error=None, available=bool(vtuple(tag) and vtuple(tag) > vtuple(VERSION)),
                  latest={"tag": tag, "name": rel.get("name") or tag, "notes": str(rel.get("body") or "")[:4000],
                          "url": rel.get("html_url"), "asset": pick_asset(assets, PACKAGED),
                          "sums": pick_asset(assets, sums), "sig": pick_asset(assets, f"{sums}.sig")})
    return UPDATE


def pick_asset(assets, suffix):
    """The download for this kind of install (package format and CPU), from a GitHub release."""
    return next(({"name": a["name"], "url": a["browser_download_url"]} for a in assets or ()
                 if suffix and str(a.get("name", "")).endswith(suffix)), None)


def download(url, dest, limit, progress=None):
    """Stream a release download to `dest` and return its SHA-256."""
    h, done = hashlib.sha256(), 0
    req = urllib.request.Request(url, headers={"User-Agent": "simple-pod-updater"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        size = int(r.headers.get("Content-Length") or 0)
        while chunk := r.read(1 << 20):
            done += len(chunk)
            if done > limit:
                raise RuntimeError("The download is larger than any Simple Pod release.")
            h.update(chunk)
            f.write(chunk)
            if progress and size:
                progress(done / size)
    return h.hexdigest()


def fetch_package(latest, folder, progress=None):
    """Download this install's file from a release and check it against SHA256SUMS-X.Y.Z, which must be
    signed with the release key in release-signers. Returns the file's path."""
    version, asset, sums, sig = latest["tag"].removeprefix("v"), latest.get("asset"), latest.get("sums"), latest.get("sig")
    if not (vtuple(version) and vtuple(version) > vtuple(VERSION)):
        raise ValueError("There's nothing newer to install.")
    if not (asset and sums and sig):
        raise RuntimeError("This release has no signed download for this kind of install. Get it from the release page.")
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(mode=0o700, parents=True)
    download(sums["url"], folder / "SHA256SUMS", 1 << 20)
    download(sig["url"], folder / "SHA256SUMS.sig", 1 << 16)
    try:
        with open(folder / "SHA256SUMS", "rb") as f:
            verified = subprocess.run(["ssh-keygen", "-Y", "verify", "-f", str(SIGNERS), "-I", "simple-pod-release",
                                       "-n", SUMS_SIGNED_AS, "-s", str(folder / "SHA256SUMS.sig")],
                                      stdin=f, capture_output=True, timeout=30).returncode == 0
    except FileNotFoundError:
        raise RuntimeError("Checking the update needs ssh-keygen: install the OpenSSH client.") from None
    if not verified:
        raise RuntimeError(f"{latest['tag']} isn't signed with the Simple Pod release key, so it wasn't installed.")
    # The signed list names the file, and the name carries the version: an older release's list can't stand in.
    name = asset["name"]
    want = next((line.split()[0] for line in (folder / "SHA256SUMS").read_text().splitlines() if line.split()[1:] == [name]), None)
    if not want or version not in name or Path(name).name != name:
        raise RuntimeError("The signed checksums don't list this download, so it wasn't installed.")
    path = folder / name
    if download(asset["url"], path, 2 << 30, progress) != want:
        path.unlink()
        raise RuntimeError("The download doesn't match the signed checksums, so it wasn't installed.")
    return path


def replace_appimage(new):
    """An AppImage is a single file: the new one takes its place and runs from the next start."""
    image = os.environ.get("APPIMAGE")
    if not image:
        raise RuntimeError("Couldn't find this AppImage: start the new file instead.")
    tmp = Path(image).with_name(f".{Path(image).name}.new")
    shutil.copyfile(new, tmp)
    tmp.chmod(0o755)
    tmp.replace(image)
    new.unlink()


def run_package_update(latest):
    """Installed from a package or AppImage. Packages need root, so the desktop window installs the checked
    file (`state` "ready"): pkexec needs the desktop session's password dialog, which this service lacks."""
    try:
        path = fetch_package(latest, DATA / "update", lambda f: UPDATE.update(progress=round(f * 100)))
        if PACKAGED.endswith(".AppImage"):
            replace_appimage(path)
            UPDATE.update(state="reopen", progress=None)
        else:
            UPDATE.update(state="ready", file=str(path), progress=None)
    except Exception as e:
        UPDATE.update(state="idle", error=str(e), progress=None)


def install_update(tag):
    """Fetch a release tag, check it's signed by the release key, and fast-forward to it."""
    if not vtuple(tag) or vtuple(tag) <= vtuple(VERSION):
        raise ValueError("There's nothing newer to install.")
    if not (ROOT / ".git").exists():
        raise RuntimeError("Updates need a git clone of Simple Pod (see the README).")
    if git("status", "--porcelain", "--untracked-files=no").stdout.strip():
        raise RuntimeError("This copy has local changes, so it isn't updated automatically.")
    ref = f"refs/tags/{tag}"
    if git("fetch", "--quiet", "--no-tags", "origin", f"+{ref}:{ref}").returncode:
        raise RuntimeError("Couldn't download the update.")
    # The trusted key comes from the version running now, never from the download.
    verified = git("-c", f"gpg.ssh.allowedSignersFile={SIGNERS}", "verify-tag", ref).returncode == 0
    named = re.search(rf"^tag {re.escape(tag)}$", git("cat-file", "tag", ref).stdout, re.M)  # no replayed old tags
    if not (verified and named):
        git("tag", "-d", tag)
        raise RuntimeError(f"{tag} isn't signed with the Simple Pod release key, so it wasn't installed.")
    old = git("rev-parse", "HEAD").stdout.strip()
    new = git("rev-parse", f"{ref}^{{commit}}").stdout.strip()
    if git("merge-base", "--is-ancestor", old, new).returncode:
        raise RuntimeError("This copy's history differs from the release; update it with git.")
    on_branch = git("symbolic-ref", "-q", "HEAD").returncode == 0
    r = git("merge", "--ff-only", "--quiet", new) if on_branch else git("checkout", "--quiet", "--detach", new)
    if r.returncode:
        raise RuntimeError(f"Couldn't switch to {tag}: {r.stderr.strip()}")
    shutil.rmtree(ROOT / "__pycache__", ignore_errors=True)  # same size + same-second mtime reuses stale bytecode
    if git("diff", "--quiet", old, new, "--", "scripts/install.sh").returncode:
        subprocess.run([str(ROOT / "scripts" / "install.sh")], check=True, env={**os.environ, "VOICES": " ".join(voices())})


QUIT = threading.Event()  # the desktop window closed: stop once idle, unless a page opens again


def quit_when_idle():
    time.sleep(0.5)  # after the reply is out
    while QUIT.is_set() and busy():
        time.sleep(5)
    if QUIT.is_set():
        os.kill(os.getpid(), signal.SIGTERM)


def restart_when_idle():
    while busy():
        time.sleep(10)
    if ALIAS:
        ALIAS.terminate()
    os.execv(sys.executable, [sys.executable, *sys.orig_argv[1:]])


def run_update(tag):
    UPDATE.update(state="installing", error=None)
    try:
        install_update(tag)
    except Exception as e:
        UPDATE.update(state="idle", error=str(e))
        return
    UPDATE.update(state="restarting")
    restart_when_idle()


def updater():
    time.sleep(300)  # let the device settle after boot
    while True:
        s = load_settings()
        period = {"daily": 86400, "weekly": 7 * 86400}.get(s["auto_update"])
        if period and time.time() - s["last_check"] >= period and UPDATE["state"] == "idle":
            if check_update()["available"] and not PACKAGED:  # packages are updated by the package manager
                run_update(UPDATE["latest"]["tag"])
        time.sleep(3600)


def watch_upgrade():
    """A package upgrade replaces these files in place: restart into the new version once it's done."""
    me = ROOT / "simplepod.py"
    start = me.stat().st_mtime
    while me.stat().st_mtime == start:  # stops (raises) if the package is removed
        time.sleep(15)
    time.sleep(15)  # let the package manager finish
    restart_when_idle()


# ---- HTTP -----------------------------------------------------------------

STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/app.css": ("app.css", "text/css"),
          "/app.js": ("app.js", "text/javascript"), "/icon.svg": ("icon.svg", "image/svg+xml"),
          "/inter.woff2": ("inter.woff2", "font/woff2")}
PUBLIC = set(STATIC) | {"/ca.crt", "/api/session", "/api/login"}
ID = "([0-9a-f]{12})"


class Fail(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Handler(BaseHTTPRequestHandler):
    timeout = 60
    server_version = "SimplePod"
    sys_version = ""
    ROUTES = [  # (method, path pattern, handler name)
        ("GET", "/api/session", "get_session"), ("POST", "/api/login", "post_login"),
        ("POST", "/api/logout", "post_logout"), ("GET", "/api/status", "get_status"),
        ("GET", "/api/podcasts", "get_podcasts"), ("POST", "/api/podcasts", "post_podcast"),
        ("GET", f"/api/podcasts/{ID}/audio", "get_audio"), ("DELETE", f"/api/podcasts/{ID}", "delete_podcast"),
        ("POST", f"/api/podcasts/{ID}/bluetooth", "post_send"), ("POST", f"/api/podcasts/{ID}/vault", "post_vault"), ("POST", "/api/parse", "post_parse"),
        ("POST", "/api/preview", "post_preview"), ("GET", "/api/settings", "get_settings"),
        ("POST", "/api/settings", "post_settings"), ("POST", "/api/code", "post_code"),
        ("DELETE", "/api/sessions/([0-9a-f]{16})", "delete_session"), ("POST", "/api/update/check", "post_check"),
        ("POST", "/api/update/install", "post_install"), ("GET", "/api/wifi/scan", "get_scan"),
        ("POST", "/api/wifi", "post_wifi"), ("POST", "/api/bluetooth/pair", "post_pair"),
        ("GET", "/api/bluetooth/devices", "get_devices"), ("POST", "/api/quit", "post_quit"),
        ("DELETE", f"/api/bluetooth/devices/({ADDR.pattern})", "delete_device"),
    ]

    def log_message(self, fmt, *args):
        if self.command != "GET" or not self.path.startswith("/api/"):  # skip polling noise
            super().log_message(fmt, *args)

    # -- plumbing --
    def send_json(self, obj, code=200, headers=()):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in headers:
            self.send_header(k, v)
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
            except (ConnectionError, TimeoutError):
                pass  # the player seeked or closed

    def is_local(self):
        """This computer's own browser: a loopback peer with a loopback Host (which blocks DNS rebinding)."""
        host = re.sub(r":\d+$", "", self.headers.get("Host") or "")
        return ipaddress.ip_address(self.client_address[0]).is_loopback and host in LOCAL_HOSTS

    def session_id(self):
        cookie = http.cookies.SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie") or "")
        except http.cookies.CookieError:
            return None
        if COOKIE not in cookie:
            return None
        sid = token_id(cookie[COOKIE].value)
        with AUTH_LOCK:
            s = load_secrets()
            if sid not in s["sessions"]:
                return None
            if time.time() - s["sessions"][sid]["seen"] > 600:
                s["sessions"][sid]["seen"] = time.time()
                save_secrets(s)
        return sid

    def do_GET(self):
        url = urlparse(self.path)
        tls = isinstance(self.connection, ssl.SSLSocket)
        local = self.is_local()
        if not tls and not local:  # everyone but this computer gets HTTPS
            host = re.sub(r":\d+$", "", self.headers.get("Host") or f"{NAME}.local")
            port = "" if HTTPS_PORT == 443 else f":{HTTPS_PORT}"
            self.send_response(308)
            self.send_header("Location", f"https://{host}{port}{self.path}")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if self.command == "GET" and url.path in STATIC:
            name, ctype = STATIC[url.path]
            return self.send_file(WEB / name, ctype)
        if self.command == "GET" and url.path == "/ca.crt":
            return self.send_file(TLS / "ca.crt", "application/x-x509-ca-cert", "simple-pod-ca.crt")
        if url.path not in PUBLIC and not (local or self.session_id()):
            return self.send_json({"error": "Sign in with the access code."}, 401)
        if self.command == "POST" and not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self.send_json({"error": "Expected JSON."}, 415)  # stops cross-site form posts
        self.url, self.tls, self.local = url, tls, local
        try:
            for method, pattern, name in self.ROUTES:
                if method == self.command and (m := re.fullmatch(pattern, url.path)):
                    return getattr(self, name)(*m.groups())
            self.send_json({"error": "Not found"}, 404)
        except Fail as e:
            self.send_json({"error": str(e)}, e.code)
        except (ValueError, TypeError, RuntimeError, KeyError) as e:
            self.send_json({"error": str(e)}, 400)
        except subprocess.TimeoutExpired:
            self.send_json({"error": "The device took too long to answer."}, 504)

    do_POST = do_DELETE = do_GET

    # -- access --
    def get_session(self):
        if self.local:
            QUIT.clear()  # Simple Pod opened again on this computer: keep running
        self.send_json({"authed": self.local or bool(self.session_id()), "local": self.local, "version": VERSION})

    def post_login(self):
        data = self.read_json()
        try:
            token = login(self.client_address[0], data.get("code", ""), self.headers.get("User-Agent") or "")
        except PermissionError as e:
            raise Fail(429, str(e))
        except ValueError as e:
            raise Fail(401, str(e))
        cookie = f"{COOKIE}={token}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict" + ("; Secure" if self.tls else "")
        self.send_json({"ok": True}, headers=[("Set-Cookie", cookie)])

    def post_logout(self):
        if sid := self.session_id():
            with AUTH_LOCK:
                s = load_secrets()
                s["sessions"].pop(sid, None)
                save_secrets(s)
        self.send_json({"ok": True}, headers=[("Set-Cookie", f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict")])

    # -- podcasts --
    def get_status(self):
        installed = voices()
        self.send_json({"voices": list(installed.values()), "defaults": default_voices(installed), "urls": urls(),
                        "format": "mp3" if FFMPEG else "wav", "bluetooth": BLUETOOTH, "version": VERSION})

    def get_podcasts(self):
        self.send_json([{**m, "send": SENDS.get(m["id"])} for m in list_meta()])

    def get_audio(self, pid):
        meta = next((x for x in list_meta() if x["id"] == pid and x["file"]), None)
        if not meta:
            raise Fail(404, "Not found")
        ext = meta["file"].rsplit(".", 1)[1]
        name = f"{safe_name(meta['title'])}.{ext}" if "download" in parse_qs(self.url.query) else None
        self.send_file(PODS / meta["file"], "audio/mpeg" if ext == "mp3" else "audio/wav", name)

    def post_parse(self):
        speakers, turns = parse(str(self.read_json().get("transcript", "")))
        words, first = collections.Counter(), {}
        for t in turns:
            words[t["speaker"]] += len(t["text"].split())
            first.setdefault(t["speaker"], t["text"])
        self.send_json({"speakers": [{"name": s, "turns": sum(t["speaker"] == s for t in turns), "words": words[s],
                                      "sample": first[s][:200]} for s in speakers],
                        "turns": len(turns), "minutes": round(sum(words.values()) / 155, 1)})

    def post_podcast(self):
        data = self.read_json()
        m = create_job(data.get("title"), str(data.get("transcript", "")), data.get("voices"),
                       data.get("length_scale", 1.0), data.get("pause_ms", 350))
        self.send_json(m, 201)

    def post_preview(self):
        data = self.read_json()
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
        self.wfile.write(body)

    def delete_podcast(self, pid):
        delete_job(pid)
        self.send_json({"ok": True})

    def post_send(self, pid):
        addr = str(self.read_json().get("device", "")).upper()
        if not BLUETOOTH:
            raise Fail(404, "Bluetooth isn't set up on this device.")
        if addr not in {d["address"].upper() for d in bt_devices()}:
            raise ValueError("Pair that phone first (Settings → Bluetooth).")
        if any(s["state"] == "sending" for s in SENDS.values()):
            raise Fail(409, "Another Bluetooth transfer is still running.")
        if not any(m["id"] == pid and m["file"] for m in list_meta()):
            raise Fail(404, "That podcast isn't ready yet.")
        SENDS[pid] = {"device": addr, "state": "sending", "sent": 0, "size": 0, "error": None}
        threading.Thread(target=bt_send, args=(pid, addr), daemon=True).start()
        self.send_json(SENDS[pid], 202)

    def post_vault(self, pid):
        # It starts a program on this computer: never for a phone, whatever its session.
        if not self.is_local():
            raise Fail(403, "Only Simple Pod's window on this computer can save to Simple Vault.")
        meta = next((x for x in list_meta() if x["id"] == pid and x["file"]), None)
        if not meta:
            raise Fail(404, "That podcast isn't ready yet.")
        send_to_vault(vault_link(meta))
        self.send_json({"ok": True})

    # -- settings --
    def get_settings(self):
        s, sec, sid = load_settings(), load_secrets(), self.session_id()
        bluetooth = None
        if BLUETOOTH:
            try:
                devices, error = bt_devices(), None
            except (RuntimeError, ValueError, subprocess.TimeoutExpired) as e:
                devices, error = [], str(e)
            bluetooth = {"name": BLUETOOTH, "devices": devices, "error": error,
                         "pairing_left": max(0, int(PAIRING["until"] - time.time()))}
        self.send_json({
            "version": VERSION, "auto_update": s["auto_update"], "last_check": s["last_check"], "update": UPDATE,
            "packaged": PACKAGED,
            "code": fmt_code(sec["code"]), "fingerprint": fingerprint(), "urls": urls(), "local": self.local,
            "sessions": [{"id": k[:16], "name": v["name"], "created": v["created"], "seen": v["seen"],
                          "current": k == sid} for k, v in sec["sessions"].items()],
            "wifi": wifi_status() if MANAGE_WIFI else None, "bluetooth": bluetooth})

    def post_settings(self):
        data = self.read_json()
        s = load_settings()
        if data.get("auto_update") not in ("off", "daily", "weekly"):
            raise ValueError("Automatic updates must be off, daily or weekly.")
        s["auto_update"] = data["auto_update"]
        save_settings(s)
        self.send_json({"ok": True})

    def post_code(self):
        with AUTH_LOCK:
            s = load_secrets()
            s["code"] = new_code()
            save_secrets(s)
        self.send_json({"code": fmt_code(s["code"])})

    def delete_session(self, short):
        with AUTH_LOCK:
            s = load_secrets()
            s["sessions"] = {k: v for k, v in s["sessions"].items() if not k.startswith(short)}
            save_secrets(s)
        self.send_json({"ok": True})

    def post_check(self):
        if UPDATE["state"] not in ("idle", "offline"):
            raise Fail(409, "An update is already being installed.")
        self.send_json(check_update())

    def post_install(self):
        if not UPDATE["available"] or UPDATE["state"] != "idle":
            raise Fail(409, "Check for updates first.")
        if PACKAGED:
            if not self.local:
                raise Fail(403, "Install it on the computer that runs Simple Pod.")
            UPDATE.update(state="downloading", error=None, file=None, progress=0)  # before the thread: one at a time
            threading.Thread(target=run_package_update, args=(UPDATE["latest"],), daemon=True).start()
        else:
            threading.Thread(target=run_update, args=(UPDATE["latest"]["tag"],), daemon=True).start()
        self.send_json({"ok": True}, 202)

    def get_scan(self):
        if not MANAGE_WIFI:
            raise Fail(404, "This computer manages its own network.")
        self.send_json(wifi_scan())

    def post_wifi(self):
        if not MANAGE_WIFI:
            raise Fail(404, "This computer manages its own network.")
        data = self.read_json()
        if data.get("hotspot"):
            threading.Thread(target=wifi_switch, daemon=True).start()
            return self.send_json({"ok": True}, 202)
        ssid, password = str(data.get("ssid", "")), str(data.get("password", ""))
        if not 1 <= len(ssid.encode()) <= 32:
            raise ValueError("Enter the network name.")
        if password and not 8 <= len(password) <= 63:
            raise ValueError("Wi-Fi passwords are 8 to 63 characters.")
        threading.Thread(target=wifi_switch, args=(ssid, password), daemon=True).start()
        self.send_json({"ok": True}, 202)

    def post_pair(self):
        if not BLUETOOTH:
            raise Fail(404, "Bluetooth isn't set up on this device.")
        bt("pair", "120")
        PAIRING["until"] = time.time() + 120
        self.send_json({"pairing_left": 120})

    def post_quit(self):
        """The desktop window closed: stop, after any podcast still being made or sent."""
        if not self.local:
            raise Fail(403, "Only this computer can stop Simple Pod.")
        QUIT.set()
        threading.Thread(target=quit_when_idle, daemon=True).start()
        self.send_json({"busy": busy()})

    def get_devices(self):
        self.send_json(bt_devices())

    def delete_device(self, addr):
        if not BLUETOOTH:
            raise Fail(404, "Bluetooth isn't set up on this device.")
        bt("remove", addr)
        self.send_json({"ok": True})


class TLSServer(ThreadingHTTPServer):
    def __init__(self, addr, ctx):
        super().__init__(addr, Handler)
        self.ctx = ctx

    def finish_request(self, request, client_address):
        """Handshake in the request's own thread, so a slow or idle client can't stall accept()."""
        request.settimeout(30)
        try:
            tls = self.ctx.wrap_socket(request, server_side=True)
        except (ssl.SSLError, OSError):
            return
        try:
            Handler(tls, client_address, self)
        finally:
            tls.close()


def main():
    PODS.mkdir(parents=True, exist_ok=True)
    INBOX.mkdir(parents=True, exist_ok=True)
    if "--code" in sys.argv:
        return print(fmt_code(load_secrets()["code"]))
    ctx = ensure_tls()
    resume_jobs()
    for target in (worker, watch_inbox, updater) + ((watch_upgrade,) if PACKAGED else ()):
        threading.Thread(target=target, daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # so `finally` stops the mDNS alias
    global ALIAS
    ALIAS = publish_alias(lan_ip())
    https = TLSServer(("0.0.0.0", HTTPS_PORT), ctx)
    threading.Thread(target=https.serve_forever, daemon=True).start()
    plain = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"Simple Pod {VERSION} is running.\n"
          f"  On this computer:  http://localhost:{PORT}\n"
          f"  On a phone:        {'  or  '.join(urls())}\n"
          f"  Access code:       {fmt_code(load_secrets()['code'])}\n"
          f"  Certificate:       SHA-256 {fingerprint()}", flush=True)
    try:
        plain.serve_forever()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        if ALIAS:
            ALIAS.terminate()


if __name__ == "__main__":
    main()
