# SPDX-License-Identifier: GPL-3.0-only
"""Run inside the speech venv. Read raw 16 kHz mono S16LE from stdin."""

import io
import os
import subprocess
import sys

prepare = sys.argv[1] == "prepare"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
if prepare:
    import net  # noqa: F401  (tries IPv4 first for the model download)
else:
    os.environ["HF_HUB_OFFLINE"] = "1"
# After the environment above: the Hugging Face client reads it on import.
import numpy as np  # noqa: E402
from faster_whisper import WhisperModel  # noqa: E402

model = WhisperModel("base.en", device="cpu", compute_type="int8", local_files_only=not prepare, cpu_threads=4)
if not prepare:
    if sys.argv[1] == "check":
        audio = io.BytesIO(
            subprocess.check_output(["espeak-ng", "--stdout", "-s", "135", "Please scroll down the page."])
        )
    else:
        audio = np.frombuffer(sys.stdin.buffer.read(), dtype="<i2").astype(np.float32) / 32768
        # Modest, bounded gain for quiet inputs. No unfiltered transcription.
        peak = float(np.max(np.abs(audio)))
        if 0.002 <= peak < 0.25:
            audio *= min(5.0, 0.25 / peak)

    def decode(threshold):
        segments, _ = model.transcribe(
            audio,
            language="en",
            beam_size=3,
            vad_filter=True,
            vad_parameters={"threshold": threshold},
            condition_on_previous_text=False,
        )
        return " ".join(seg.text.strip() for seg in segments).strip()

    text = decode(0.5)
    if not text and sys.argv[1] == "listen" and peak >= 0.002:
        text = decode(0.35)
    print(text)
