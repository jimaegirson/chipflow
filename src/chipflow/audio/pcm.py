"""Raw PCM conversion shared by WAV export and endless raw-pipe playback."""

from __future__ import annotations

import sys
from array import array
from typing import Sequence


def pcm16_bytes(samples: Sequence[float]) -> bytes:
    """Convert float samples in [-1, 1] to little-endian signed 16-bit PCM."""
    pcm = array(
        "h",
        (
            int(round(max(-1.0, min(1.0, value)) * 32767.0))
            for value in samples
        ),
    )
    if sys.byteorder != "little":
        pcm.byteswap()
    return pcm.tobytes()
