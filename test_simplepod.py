"""Run: python3 test_simplepod.py — parser check against a transcript shaped like a real episode."""
import os, tempfile, time, types
from pathlib import Path

import simplepod
from simplepod import fmt_code, norm_code, parse, pick_asset, safe_name, speakable, split_phonemes, terse, vtuple

FIXTURE = """THE SHOW TITLE
Subtitle line

Hosts: Alex (engineer) and Jamie (learner)

Production note: Chapters are for navigation only.

CHAPTER 1 — WHAT IS IT?

JAMIE: First question?

ALEX: A long answer that was
hard-wrapped onto a second line.

CHAPTER 2 — NEXT

JAMIE: Second question: with a colon inside.

ALEX: Thanks for listening.

END OF EPISODE

References:
- Somebody et al. (2017), A Paper: Subtitle. https://example.org/1
Further reading:
"""

speakers, turns = parse(FIXTURE)
assert speakers == ["JAMIE", "ALEX"], speakers
assert [t["speaker"] for t in turns] == ["JAMIE", "ALEX", "JAMIE", "ALEX"], turns
assert turns[1]["text"] == "A long answer that was hard-wrapped onto a second line.", turns[1]
assert turns[2]["text"] == "Second question: with a colon inside.", turns[2]
assert [t["chapter"] for t in turns] == [False, False, True, False], turns
spoken = " ".join(t["text"] for t in turns)
for skipped in ("Hosts", "Production note", "CHAPTER", "END OF EPISODE", "References", "Somebody"):
    assert skipped not in spoken, skipped
assert parse("Just some prose.\n\nNo labels here.") == ([], [])
ph = list("ab cd, ef gh ij kl mn")
pieces = split_phonemes(ph, 8)
assert sum(pieces, []) == ph and all(len(x) <= 8 for x in pieces), pieces
assert pieces[0] == list("ab cd,"), pieces  # prefers punctuation over a word gap
assert split_phonemes(list("x" * 20), 8) == [list("x" * 8), list("x" * 8), list("x" * 4)]
assert speakable("That's $225,000. A $1 coin, $8.76 per hour, $2 million, $5.00, $0.002") == \
    "That's 225,000 dollars. A 1 dollar coin, 8 dollars and 76 cents per hour, 2 million dollars, 5 dollars, 0.002 dollars"
# updates only move forward, and only to well-formed tags
assert vtuple("v0.2.0") == (0, 2, 0) and vtuple("0.10.1") > vtuple("v0.9.9")
assert vtuple("v1.0") is None and vtuple("v1.0.0-rc1") is None and vtuple(None) is None
# nmcli -t escapes colons inside values
assert terse(r"Cafe\: 2nd floor:82:WPA2", 3) == ["Cafe: 2nd floor", "82", "WPA2"]
assert terse("wifi:connected", 3) == ["wifi", "connected", ""]
# file names that are safe on a phone and in a latin-1 header
assert safe_name("Kitchen Science: Ep. 1 — “Heat”/Cold") == "Kitchen Science Ep. 1 HeatCold"
assert safe_name("../../") == "podcast" and safe_name(".hidden.") == "hidden" and safe_name("¿?") == "podcast"
assert norm_code(" abcd-2345 ") == "ABCD2345" and fmt_code("ABCD2345") == "ABCD-2345"
# a package install finds its own format and CPU among a release's downloads
assets = [{"name": n, "browser_download_url": f"https://x/{n}"} for n in (
    "simple-pod-0.3.0-1.x86_64.rpm", "simple-pod-0.3.0-1.aarch64.rpm", "simple-pod_0.3.0-1_amd64.deb",
    "simple-pod-0.3.0-1-x86_64.pkg.tar.zst", "Simple-Pod-0.3.0-aarch64.AppImage")]
assert pick_asset(assets, ".aarch64.rpm")["name"] == "simple-pod-0.3.0-1.aarch64.rpm"
assert pick_asset(assets, "_amd64.deb")["url"] == "https://x/simple-pod_0.3.0-1_amd64.deb"
assert pick_asset(assets, "-x86_64.AppImage") is None and pick_asset(assets, None) is None
assert pick_asset(None, ".x86_64.rpm") is None
# Simple Vault: started with --to-vault and the file, without Simple Pod's AppImage; never for a phone
assert simplepod.vault_env({"HOME": "/h", "APPDIR": "/tmp/.mount_p", "APPIMAGE": "/p.AppImage", "LD_LIBRARY_PATH": "/x",
                            "PYTHONHOME": "/tmp/.mount_p/python"}) == {"HOME": "/h"}
with tempfile.TemporaryDirectory() as tmp:
    log, fake = Path(tmp, "log"), Path(tmp, "simple-vault")
    fake.write_text(f"#!/bin/sh\nprintf '%s|%s|%s' \"$#\" \"$1\" \"$2\" > '{log}'\n")
    fake.chmod(0o755)
    path = os.environ["PATH"]
    os.environ["PATH"] = tmp
    try:
        simplepod.send_to_vault(Path("/data/to-vault/Kitchen Science.mp3"))
    finally:
        os.environ["PATH"] = path
    for _ in range(100):
        if log.exists() and log.read_text():
            break
        time.sleep(0.02)
    assert log.read_text() == "2|--to-vault|/data/to-vault/Kitchen Science.mp3", log.read_text()
phone = types.SimpleNamespace(is_local=lambda: False)
try:
    simplepod.Handler.post_vault(phone, "0123456789ab")
    raise AssertionError("a phone started Simple Vault")
except simplepod.Fail as e:
    assert e.code == 403
print("ok")
