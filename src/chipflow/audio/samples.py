"""Deterministic, stdlib-only 8-bit sample bank for Phase 1 slices 1–2.

All samples are synthesized from simple math: looped single-cycle waveforms
for pitched channels and one-shot 8-bit drum/noise hits. Values are quantized
to 8-bit levels (quantization preserved as floats in [-1, 1]) so the mix has a
chip flavour without shipping any audio files.
"""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass
from functools import lru_cache

SAMPLE_RATE = 44100
CYCLE_LEN = 32  # single-cycle loop length (Paula plays one cycle per note period)

# Names in deterministic sample-bank slot order (1..30, leaving slot 31 free
# for future use / MOD export compatibility).
SAMPLE_NAMES: tuple[str, ...] = (
    # lead
    "bell",
    "pulse12",
    "pulse25",
    "pulse50",
    "saw",
    "triangle",
    "sine",
    "organ",
    # bass
    "tri_bass",
    "saw_bass",
    "pulse_bass",
    "sub_sine",
    # arp
    "bell_hi",
    "pluck",
    "pulse12_hi",
    "saw_hi",
    # chords / pad
    "warm_pad",
    "strings",
    # drums
    "kick1",
    "kick2",
    "soft_kick",
    "snare1",
    "snare2",
    "rim",
    "hat1",
    "hat2",
    "open_hat",
    # noise
    "sleigh",
    "noise_hit",
    "shaker",
)

LOOPED_SAMPLES = frozenset(
    {
        "bell",
        "pulse12",
        "pulse25",
        "pulse50",
        "saw",
        "triangle",
        "sine",
        "organ",
        "tri_bass",
        "saw_bass",
        "pulse_bass",
        "sub_sine",
        "bell_hi",
        "pluck",
        "pulse12_hi",
        "saw_hi",
        "warm_pad",
        "strings",
    }
)

@dataclass(frozen=True)
class Sample:
    name: str
    index: int  # 1-based bank slot
    loop: bool
    data: tuple[float, ...]


def _quantize(value: float) -> float:
    value = max(-1.0, min(1.0, value))
    q = int(round(value * 127.0))
    return q / 127.0


def _normalize_loop(values: list[float], peak: float = 0.9) -> list[float]:
    """Scale a looped single-cycle waveform; never break its wrap point."""
    current = max((abs(v) for v in values), default=0.0)
    if current <= 0.0:
        return values
    scale = peak / current
    return [v * scale for v in values]


def _normalize_oneshot(values: list[float], peak: float = 0.9) -> list[float]:
    """Scale a one-shot sample and fade its tail to a clean zero ending."""
    current = max((abs(v) for v in values), default=0.0)
    if current <= 0.0:
        return values
    scale = peak / current
    out = [v * scale for v in values]
    n = len(out)
    if n:
        fade = min(64, n // 4)
        if fade > 0:
            start = n - fade
            for idx in range(start, n):
                factor = (n - 1 - idx) / fade
                out[idx] *= factor
        out[-1] = 0.0
    return out


def _quantize_values(values: list[float]) -> tuple[float, ...]:
    return tuple(_quantize(v) for v in values)


# ---------------------------------------------------------------------------
# Single-cycle waveforms
# ---------------------------------------------------------------------------


def _remove_dc(values: list[float]) -> list[float]:
    mean = sum(values) / len(values)
    return [v - mean for v in values]


def _pulse(duty: float, peak: float = 0.9) -> list[float]:
    raw = [1.0 if (i / CYCLE_LEN) < duty else -1.0 for i in range(CYCLE_LEN)]
    raw = _remove_dc(raw)
    return _normalize_loop(raw, peak)


def _triangle(peak: float = 0.9) -> list[float]:
    raw = [1.0 - 4.0 * abs((i / CYCLE_LEN) - 0.5) for i in range(CYCLE_LEN)]
    return _normalize_loop(raw, peak)


def _saw(peak: float = 0.9) -> list[float]:
    raw = [2.0 * (i / CYCLE_LEN) - 1.0 for i in range(CYCLE_LEN)]
    return _normalize_loop(raw, peak)


def _sine(peak: float = 0.9) -> list[float]:
    raw = [math.sin(2.0 * math.pi * i / CYCLE_LEN) for i in range(CYCLE_LEN)]
    return _normalize_loop(raw, peak)


def _additive(partials: tuple[tuple[int, float], ...], peak: float = 0.9) -> list[float]:
    raw = []
    for i in range(CYCLE_LEN):
        t = i / CYCLE_LEN
        value = 0.0
        for harmonic, amp in partials:
            value += amp * math.sin(2.0 * math.pi * harmonic * t)
        raw.append(value)
    return _normalize_loop(raw, peak)


def _mix_waves(
    waves: tuple[tuple[list[float], float], ...], peak: float = 0.9
) -> list[float]:
    raw = []
    for i in range(CYCLE_LEN):
        value = 0.0
        for wave, amp in waves:
            value += wave[i] * amp
        raw.append(value)
    return _normalize_loop(raw, peak)


def _make_looped(name: str) -> tuple[float, ...]:
    if name == "bell":
        wave = _additive(((1, 1.0), (2, 0.45), (3, 0.25), (4, 0.12), (5, 0.05)))
    elif name == "bell_hi":
        wave = _additive(
            ((1, 1.0), (2, 0.55), (3, 0.38), (4, 0.24), (5, 0.14), (6, 0.08), (8, 0.04))
        )
    elif name == "pulse12":
        wave = _pulse(0.125)
    elif name == "pulse25":
        wave = _pulse(0.25)
    elif name == "pulse50":
        wave = _pulse(0.5)
    elif name == "saw":
        wave = _saw()
    elif name == "triangle":
        wave = _triangle()
    elif name == "sine":
        wave = _sine()
    elif name == "organ":
        wave = _additive(((1, 1.0), (2, 0.5), (3, 0.28), (4, 0.14), (6, 0.08)))
    elif name == "tri_bass":
        wave = _triangle(0.95)
    elif name == "saw_bass":
        wave = _saw(0.95)
    elif name == "pulse_bass":
        wave = _pulse(0.5, 0.95)
    elif name == "sub_sine":
        wave = _sine(0.95)
    elif name == "pluck":
        wave = _mix_waves(((_saw(0.9), 0.55), (_sine(0.9), 0.3), (_triangle(0.9), 0.25)))
    elif name == "pulse12_hi":
        wave = _pulse(0.125, 0.85)
    elif name == "saw_hi":
        wave = _saw(0.85)
    elif name == "warm_pad":
        wave = _mix_waves(((_sine(0.9), 0.65), (_triangle(0.9), 0.35)), peak=0.85)
    elif name == "strings":
        wave = _mix_waves(
            ((_saw(0.9), 0.5), (_pulse(0.5, 0.9), 0.25), (_sine(0.9), 0.25))
        )
    else:  # pragma: no cover - guarded by SAMPLE_NAMES
        raise ValueError(f"no waveform for sample {name!r}")
    return _quantize_values(wave)


# ---------------------------------------------------------------------------
# One-shot drums and noise
# ---------------------------------------------------------------------------


def _seed_for(name: str) -> int:
    digest = hashlib.sha256(f"chipflow-sample:{name}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _make_kick(
    rng: random.Random,
    f_start: float,
    f_end: float,
    duration: float,
    amp_decay: float,
    click: float,
) -> list[float]:
    n = int(duration * SAMPLE_RATE)
    out: list[float] = []
    phase = 0.0
    prev_noise = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        sweep = math.exp(-t / 0.045)
        freq = f_end + (f_start - f_end) * sweep
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        attack = min(1.0, t / 0.0015)
        amp = math.exp(-t / amp_decay) * attack
        value = math.sin(phase) * amp
        if click > 0.0 and t < 0.006:
            noise = rng.uniform(-1.0, 1.0)
            value += (noise - prev_noise) * click * math.exp(-t / 0.002)
            prev_noise = noise
        out.append(value)
    return _normalize_oneshot(out, 0.92)


def _make_snare(
    rng: random.Random,
    duration: float,
    noise_decay: float,
    tone_hz: float,
    tone_mix: float,
    bright: float,
) -> list[float]:
    n = int(duration * SAMPLE_RATE)
    out: list[float] = []
    prev = 0.0
    prev2 = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        noise = rng.uniform(-1.0, 1.0)
        hp = noise - bright * prev
        prev = noise
        if bright > 1.0:
            hp = hp - (bright - 1.0) * prev2
            prev2 = noise
        env = math.exp(-t / noise_decay) * min(1.0, t / 0.001)
        tone = math.sin(2.0 * math.pi * tone_hz * t) * math.exp(-t / (noise_decay * 0.55))
        out.append(hp * env * 0.75 + tone * tone_mix * env)
    return _normalize_oneshot(out, 0.88)


def _make_rim(rng: random.Random) -> list[float]:
    duration = 0.05
    n = int(duration * SAMPLE_RATE)
    out: list[float] = []
    prev = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.exp(-t / 0.011) * min(1.0, t / 0.0008)
        tone = (
            math.sin(2.0 * math.pi * 880.0 * t)
            + 0.6 * math.sin(2.0 * math.pi * 1260.0 * t)
            + 0.35 * math.sin(2.0 * math.pi * 1720.0 * t)
        )
        noise = rng.uniform(-1.0, 1.0)
        click = (noise - prev) * math.exp(-t / 0.003)
        prev = noise
        out.append((tone * 0.5 + click * 0.8) * env)
    return _normalize_oneshot(out, 0.85)


def _make_hat(rng: random.Random, duration: float, decay: float, bright: int) -> list[float]:
    n = int(duration * SAMPLE_RATE)
    out: list[float] = []
    prev = 0.0
    prev2 = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        noise = rng.uniform(-1.0, 1.0)
        # First difference high-passes; second difference brightens further.
        hp = noise - prev
        if bright >= 2:
            hp = hp - (noise - 2.0 * prev + prev2)
        prev2 = prev
        prev = noise
        env = math.exp(-t / decay) * min(1.0, t / 0.0006)
        metallic = math.sin(2.0 * math.pi * 6300.0 * t) * 0.25
        out.append((hp * 0.8 + metallic) * env)
    return _normalize_oneshot(out, 0.82)


def _make_sleigh(rng: random.Random) -> list[float]:
    duration = 0.3
    n = int(duration * SAMPLE_RATE)
    out: list[float] = [0.0] * n
    # A handful of high, inharmonic bell pings + high-passed jingle noise.
    ping_freqs = (2450.0, 3170.0, 3890.0, 4630.0, 5410.0)
    ping_times = (0.0, 0.035, 0.07, 0.105, 0.14, 0.18)
    for offset, start in enumerate(ping_times):
        freq = ping_freqs[(offset + rng.randrange(len(ping_freqs))) % len(ping_freqs)]
        phase0 = rng.uniform(0.0, 2.0 * math.pi)
        start_i = int(start * SAMPLE_RATE)
        for i in range(start_i, n):
            t = (i - start_i) / SAMPLE_RATE
            if t > 0.12:
                break
            env = math.exp(-t / 0.032) * min(1.0, t / 0.001)
            jingle = math.sin(2.0 * math.pi * freq * t + phase0)
            jingle += 0.5 * math.sin(2.0 * math.pi * freq * 1.317 * t + phase0 * 0.5)
            out[i] += jingle * env * 0.42
    prev = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        noise = rng.uniform(-1.0, 1.0)
        hp = noise - prev
        prev = noise
        flutter = 0.5 + 0.5 * math.sin(2.0 * math.pi * 27.0 * t)
        out[i] += hp * 0.28 * flutter * math.exp(-t / 0.12)
    return _normalize_oneshot(out, 0.82)


def _make_noise_hit(rng: random.Random) -> list[float]:
    duration = 0.24
    n = int(duration * SAMPLE_RATE)
    out: list[float] = []
    prev = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        noise = rng.uniform(-1.0, 1.0)
        hp = noise * 0.75 + (noise - prev) * 0.35
        prev = noise
        env = math.exp(-t / 0.075) * min(1.0, t / 0.001)
        out.append(hp * env)
    return _normalize_oneshot(out, 0.88)


def _make_shaker(rng: random.Random) -> list[float]:
    duration = 0.085
    n = int(duration * SAMPLE_RATE)
    out: list[float] = []
    prev = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        noise = rng.uniform(-1.0, 1.0)
        hp = noise - 0.8 * prev
        prev = noise
        attack = min(1.0, t / 0.006)
        env = attack * math.exp(-t / 0.024)
        out.append(hp * env)
    return _normalize_oneshot(out, 0.75)


def _make_oneshot(name: str) -> tuple[float, ...]:
    rng = random.Random(_seed_for(name))
    if name == "kick1":
        raw = _make_kick(rng, 155.0, 48.0, 0.22, 0.075, 0.5)
    elif name == "kick2":
        raw = _make_kick(rng, 195.0, 55.0, 0.20, 0.06, 0.8)
    elif name == "soft_kick":
        raw = _make_kick(rng, 105.0, 42.0, 0.20, 0.11, 0.0)
    elif name == "snare1":
        raw = _make_snare(rng, 0.18, 0.055, 185.0, 0.5, 0.9)
    elif name == "snare2":
        raw = _make_snare(rng, 0.16, 0.042, 210.0, 0.35, 1.4)
    elif name == "rim":
        raw = _make_rim(rng)
    elif name == "hat1":
        raw = _make_hat(rng, 0.05, 0.014, 1)
    elif name == "hat2":
        raw = _make_hat(rng, 0.042, 0.010, 2)
    elif name == "open_hat":
        raw = _make_hat(rng, 0.22, 0.075, 1)
    elif name == "sleigh":
        raw = _make_sleigh(rng)
    elif name == "noise_hit":
        raw = _make_noise_hit(rng)
    elif name == "shaker":
        raw = _make_shaker(rng)
    else:  # pragma: no cover - guarded by SAMPLE_NAMES
        raise ValueError(f"no one-shot for sample {name!r}")
    return _quantize_values(raw)


@lru_cache(maxsize=1)
def _build_bank() -> tuple[Sample, ...]:
    samples: list[Sample] = []
    for index, name in enumerate(SAMPLE_NAMES, start=1):
        looped = name in LOOPED_SAMPLES
        data = _make_looped(name) if looped else _make_oneshot(name)
        samples.append(Sample(name=name, index=index, loop=looped, data=data))
    return tuple(samples)


def get_bank() -> tuple[Sample, ...]:
    """Return the deterministic cached sample bank."""
    return _build_bank()


@lru_cache(maxsize=1)
def _bank_by_name() -> dict[str, Sample]:
    return {sample.name: sample for sample in _build_bank()}


@lru_cache(maxsize=1)
def _bank_by_index() -> dict[int, Sample]:
    return {sample.index: sample for sample in _build_bank()}


def sample_by_name(name: str) -> Sample:
    try:
        return _bank_by_name()[name]
    except KeyError as exc:
        raise ValueError(f"unknown sample name {name!r}") from exc


def sample_by_index(index: int) -> Sample:
    try:
        return _bank_by_index()[int(index)]
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"unknown sample index {index!r}") from exc


def sample_index(name: str) -> int:
    return sample_by_name(name).index
