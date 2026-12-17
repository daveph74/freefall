# SPDX-License-Identifier: GPL-3.0-only
"""Run inside the speech venv. Read raw 16 kHz mono S16LE from stdin."""
import io
import os
import subprocess
import sys

prepare = sys.argv[1] == "prepare"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
if not prepare:
    os.environ["HF_HUB_OFFLINE"] = "1"
import numpy as np
from faster_whisper import WhisperModel

model = WhisperModel("base.en", device="cpu", compute_type="int8",
                     local_files_only=not prepare, cpu_threads=4)
if not prepare:
    if sys.argv[1] == "check":
        audio = io.BytesIO(subprocess.check_output(["espeak-ng", "--stdout", "-s", "135",
                                                    "Please scroll down the page."]))
    else:
        audio = np.frombuffer(sys.stdin.buffer.read(), dtype="<i2").astype(np.float32) / 32768
    segments, _ = model.transcribe(audio, language="en", beam_size=3,
                                  vad_filter=True, condition_on_previous_text=False)
    print(" ".join(seg.text.strip() for seg in segments).strip())
