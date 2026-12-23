"""Stdlib-only 16-bit PCM WAV writer (deterministic bytes)."""

from __future__ import annotations

import wave
from pathlib import Path
from typing import Sequence

from ..audio.pcm import pcm16_bytes
from ..audio.samples import SAMPLE_RATE


def write_wav(
    path: str | Path,
    samples: Sequence[float],
    sample_rate: int = SAMPLE_RATE,
) -> Path:
    """Write mono 16-bit PCM WAV, creating parent directories if needed."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    frames = pcm16_bytes(samples)
    with wave.open(str(out_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(int(sample_rate))
        handle.writeframes(frames)
    return out_path
