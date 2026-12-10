#!/usr/bin/env bash
# Install Simple Pod's Python environment and voices (laptop or Raspberry Pi). Needs internet once;
# after this everything runs offline.
#   VOICES="en_US-ljspeech-medium en_US-joe-medium" scripts/install.sh   # choose voices
set -euo pipefail
cd "$(dirname "$0")/.."

# Public-domain / CC0 voices (see each voice's MODEL_CARD). All are 22050 Hz, so any pair can be mixed.
VOICES=${VOICES:-"en_US-ljspeech-medium en_US-joe-medium en_US-kristin-medium en_US-john-medium"}

if [ ! -x .venv/bin/python ]; then
  if command -v uv >/dev/null; then
    # onnxruntime ships wheels for CPython 3.11-3.14 only, so don't use a newer system Python.
    uv venv --python 3.12 .venv
  else
    python3 -m venv .venv
  fi
fi
if command -v uv >/dev/null; then uv pip install --python .venv/bin/python piper-tts
else .venv/bin/pip install --upgrade piper-tts; fi

mkdir -p voices
# shellcheck disable=SC2086
.venv/bin/python -m piper_tts.download_voices --data-dir voices $VOICES

command -v ffmpeg >/dev/null || echo "Note: ffmpeg not found, podcasts will be saved as WAV instead of MP3."
echo "Done. Start it with: .venv/bin/python simplepod.py"
