"""Paula-style 4-channel offline mixer and ProTracker timing math.

PAL clock is 3 546 895 Hz. ProTracker timing rules:

    tick rate  = BPM * 2 / 5 Hz        (50 Hz at 125 BPM)
    row length = speed * 2.5 / BPM s   (0.12 s at speed 6, BPM 125)
    pattern    = 64 rows               (7.68 s at speed 6, BPM 125)

Notes use ProTracker names C-0..B-5, with C-4 = middle C and A-4 ~ 440 Hz.
The mixer uses a ProTracker-style finetune-0 small-integer period table for
all 72 notes. For a period ``P`` Paula's sample playback rate is
``PAL_CLOCK / (2 * P)`` Hz; the output step advances through the sample by
``playback_rate / output_sample_rate`` bytes. Pitched samples are 32-byte
single-cycle loops, so the tone frequency is ``playback_rate / 32``
(A-4 period 126 -> 439.84 Hz, C-4 period 212 -> 261.42 Hz). The output is mono
44.1 kHz float samples; the WAV exporter converts to 16-bit PCM. A simple
odd-16th swing offset from the style card's ``feel.swing`` is applied to event
onsets without changing the row/pattern duration.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

from ..composer.events import Event, NOTE_OFF
from ..stylecard import StyleCard
from .samples import CYCLE_LEN, SAMPLE_RATE, Sample, sample_by_index

PAL_CLOCK = 3_546_895
DEFAULT_SPEED = 6
BEATS_PER_BAR = 4
SAMPLE_LOOP_LEN = CYCLE_LEN  # shared with samples.py: bytes per single-cycle waveform

PERCUSSION_TOKENS = frozenset({"k-1", "s-1", "r-1", "h-1", "o-1", "n-1"})

ROLE_GAIN: dict[str, float] = {
    "lead": 0.50,
    "arp": 0.36,
    "chords": 0.42,
    "pad": 0.38,
    "bass": 0.62,
    "drums": 0.78,
    "rest": 0.0,
}

ATTACK_SAMPLES = 64  # ~1.5 ms looped-note fade-in (click-free starts)
RELEASE_SAMPLES = 128  # ~2.9 ms fade-out on cuts / note changes
ONESHOT_RELEASE = 64
TARGET_PEAK = 0.9


# ---------------------------------------------------------------------------
# ProTracker timing math
# ---------------------------------------------------------------------------


def tick_rate_hz(bpm: float) -> float:
    return bpm * 2.0 / 5.0


def tick_seconds(bpm: float) -> float:
    return 5.0 / (2.0 * bpm)


def row_seconds(speed: int, bpm: float) -> float:
    return speed * 2.5 / bpm


def pattern_seconds(speed: int = DEFAULT_SPEED, bpm: float = 125, rows: int = 64) -> float:
    return rows * row_seconds(speed, bpm)


def bar_seconds(bpm: float, beats_per_bar: int = BEATS_PER_BAR) -> float:
    return beats_per_bar * 60.0 / bpm


def bars_seconds(bars: int, bpm: float, beats_per_bar: int = BEATS_PER_BAR) -> float:
    return bars * beats_per_bar * 60.0 / bpm


def bars_to_samples(
    bars: int,
    bpm: float,
    sample_rate: int = SAMPLE_RATE,
    beats_per_bar: int = BEATS_PER_BAR,
) -> int:
    return int(round(bars_seconds(bars, bpm, beats_per_bar) * sample_rate))


# ---------------------------------------------------------------------------
# ProTracker-style period table and Paula sample-rate semantics
# ---------------------------------------------------------------------------

# Literal tuned ProTracker-style equal-tempered period table for C-0..B-5,
# grouped by octave. Values are the nearest whole periods for the PAL clock
# and 32-byte single-cycle loops (equal-tempered target rounded to integer
# periods), tuned so A-4/C-4 stay on pitch on PAL rather than ~15 cents flat.
# It is a ProTracker-style table, not a claim of literal equivalence to the
# classic finetune-0 table in every register.
NOTE_NAMES_IN_OCTAVE = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
NOTE_ORDER: tuple[str, ...] = tuple(
    (f"{name}-{octave}" if len(name) == 1 else f"{name}{octave}")
    for octave in range(6)
    for name in NOTE_NAMES_IN_OCTAVE
)
PROTRACKER_PERIODS: tuple[int, ...] = (
    # C-0..B-0
    3389, 3199, 3020, 2850, 2690, 2539, 2397, 2262, 2135, 2015, 1902, 1795,
    # C-1..B-1
    1695, 1600, 1510, 1425, 1345, 1270, 1198, 1131, 1068, 1008, 951, 898,
    # C-2..B-2
    847, 800, 755, 713, 673, 635, 599, 566, 534, 504, 476, 449,
    # C-3..B-3
    424, 400, 377, 356, 336, 317, 300, 283, 267, 252, 238, 224,
    # C-4..B-4
    212, 200, 189, 178, 168, 159, 150, 141, 133, 126, 119, 112,
    # C-5..B-5
    106, 100, 94, 89, 84, 79, 75, 71, 67, 63, 59, 56,
)
PROTRACKER_PERIOD_TABLE: dict[str, int] = dict(zip(NOTE_ORDER, PROTRACKER_PERIODS))


def note_to_period(note: str) -> int:
    """Look up the ProTracker-style integer period for a note name."""
    try:
        return PROTRACKER_PERIOD_TABLE[note]
    except KeyError as exc:
        raise ValueError(f"invalid or out-of-range ProTracker note {note!r}") from exc


def playback_rate_hz(period: float) -> float:
    """Paula sample playback rate in Hz for a period register value."""
    if period <= 0:
        raise ValueError(f"period must be positive, got {period!r}")
    return PAL_CLOCK / (2.0 * period)


def period_to_frequency(period: float, sample_length: int = SAMPLE_LOOP_LEN) -> float:
    """Tone frequency in Hz for a looped single-cycle sample of given length."""
    if sample_length <= 0:
        raise ValueError(f"sample_length must be positive, got {sample_length!r}")
    return playback_rate_hz(period) / sample_length


def note_frequency(note: str, sample_length: int = SAMPLE_LOOP_LEN) -> float:
    """Tone frequency in Hz for a note played with a 32-byte single cycle."""
    return period_to_frequency(note_to_period(note), sample_length)


_ARP_FACTORS = tuple(2.0 ** (semitone / 12.0) for semitone in range(16))


def _parse_arp_effect(effect: str) -> tuple[int, int] | None:
    if effect == "000":
        return None
    if len(effect) == 3 and effect[0] == "0":
        try:
            x = int(effect[1], 16)
            y = int(effect[2], 16)
        except ValueError as exc:
            raise ValueError(f"invalid arpeggio effect {effect!r}") from exc
        if x == 0 and y == 0:
            return None
        return (x, y)
    if len(effect) == 3 and effect[0] == "C":
        return None  # volume effect handled by event volume column
    raise ValueError(f"unsupported effect {effect!r}")


# ---------------------------------------------------------------------------
# Mixer internals
# ---------------------------------------------------------------------------


@dataclass
class _ActiveNote:
    start: int
    end: int
    sample: Sample
    step: float
    arp: tuple[int, int] | None
    role_gain: float
    volume_points: list[tuple[int, int]]


def _render_const(
    buf: list[float],
    data: tuple[float, ...],
    length: int,
    loop: bool,
    phase: float,
    step: float,
    i0: int,
    i1: int,
    amp: float,
) -> float:
    i = i0
    if loop:
        while i < i1:
            buf[i] += data[int(phase)] * amp
            phase += step
            if phase >= length:
                phase %= length
            i += 1
    else:
        while i < i1:
            idx = int(phase)
            if idx >= length:
                break
            buf[i] += data[idx] * amp
            phase += step
            i += 1
    return phase


def _render_ramp(
    buf: list[float],
    data: tuple[float, ...],
    length: int,
    loop: bool,
    phase: float,
    step: float,
    i0: int,
    i1: int,
    amp0: float,
    amp1: float,
) -> float:
    n = i1 - i0
    if n <= 0:
        return phase
    i = i0
    tick = 0
    delta = (amp1 - amp0) / n
    if loop:
        while i < i1:
            amp = amp0 + delta * tick
            buf[i] += data[int(phase)] * amp
            phase += step
            if phase >= length:
                phase %= length
            i += 1
            tick += 1
    else:
        while i < i1:
            idx = int(phase)
            if idx >= length:
                break
            amp = amp0 + delta * tick
            buf[i] += data[idx] * amp
            phase += step
            i += 1
            tick += 1
    return phase


def _render_chunk(
    buf: list[float],
    data: tuple[float, ...],
    length: int,
    loop: bool,
    phase: float,
    step: float,
    i0: int,
    i1: int,
    amp: float,
    is_first: bool,
    is_last: bool,
    attack: int,
    release: int,
) -> float:
    n = i1 - i0
    if n <= 0:
        return phase
    a_len = 0
    r_len = 0
    if is_first and is_last:
        a_len = min(attack, n // 2) if attack > 0 else 0
        r_len = min(release, n - a_len) if release > 0 else 0
    else:
        if is_first and attack > 0:
            a_len = min(attack, n)
        if is_last and release > 0:
            r_len = min(release, n - a_len)
    pos = i0
    if a_len > 0:
        phase = _render_ramp(buf, data, length, loop, phase, step, pos, pos + a_len, 0.0, amp)
        pos += a_len
    mid_end = i1 - r_len
    if mid_end > pos:
        phase = _render_const(buf, data, length, loop, phase, step, pos, mid_end, amp)
        pos = mid_end
    if r_len > 0:
        phase = _render_ramp(buf, data, length, loop, phase, step, pos, i1, amp, 0.0)
    return phase


def _volume_intervals(note: _ActiveNote) -> list[tuple[int, int, int]]:
    points = sorted(note.volume_points, key=lambda item: item[0])
    cleaned: list[tuple[int, int]] = [(note.start, 0)]
    for pos, volume in points:
        if pos <= note.start:
            cleaned = [(note.start, volume)]
        elif pos < note.end:
            if cleaned[-1][0] == pos:
                cleaned[-1] = (pos, volume)
            else:
                cleaned.append((pos, volume))
    if not cleaned or cleaned[0][0] > note.start:
        cleaned.insert(0, (note.start, 0))
    intervals: list[tuple[int, int, int]] = []
    for idx, (start, volume) in enumerate(cleaned):
        end = cleaned[idx + 1][0] if idx + 1 < len(cleaned) else note.end
        if end > start:
            intervals.append((start, end, volume))
    return intervals


def _render_note(
    buf: list[float],
    note: _ActiveNote,
    bpm: float,
    sample_rate: int,
) -> None:
    data = note.sample.data
    length = len(data)
    loop = note.sample.loop
    intervals = _volume_intervals(note)
    if not intervals or length <= 0:
        return
    if loop:
        attack = ATTACK_SAMPLES
        release = RELEASE_SAMPLES
    else:
        attack = 0
        release = ONESHOT_RELEASE
    phase = 0.0
    if note.arp is None:
        for idx, (seg_start, seg_end, volume) in enumerate(intervals):
            if not loop and phase >= length:
                break
            amp = note.role_gain * (volume / 100.0)
            phase = _render_chunk(
                buf,
                data,
                length,
                loop,
                phase,
                note.step,
                seg_start,
                seg_end,
                amp,
                is_first=idx == 0,
                is_last=idx == len(intervals) - 1,
                attack=attack,
                release=release,
            )
        return

    tick_frames = tick_seconds(bpm) * sample_rate
    x, y = note.arp
    offsets = (0, x, y)
    tick_index = 0
    pos = note.start
    interval_index = 0
    while pos < note.end and (loop or phase < length):
        while interval_index + 1 < len(intervals) and pos >= intervals[interval_index][1]:
            interval_index += 1
        seg_start, seg_end, volume = intervals[interval_index]
        if pos < seg_start:
            pos = seg_start
        tick_end = note.start + int(round((tick_index + 1) * tick_frames))
        if tick_end <= pos:
            tick_index += 1
            continue
        chunk_end = min(note.end, seg_end, tick_end)
        if chunk_end <= pos:
            pos += 1
            continue
        semitone = offsets[tick_index % 3]
        step = note.step * _ARP_FACTORS[semitone]
        amp = note.role_gain * (volume / 100.0)
        phase = _render_chunk(
            buf,
            data,
            length,
            loop,
            phase,
            step,
            pos,
            chunk_end,
            amp,
            is_first=pos == note.start,
            is_last=chunk_end == note.end,
            attack=attack,
            release=release,
        )
        pos = chunk_end
        if pos >= tick_end:
            tick_index += 1


def _collect_channel_notes(
    card: StyleCard,
    events: Sequence[Event],
    channel: int,
    total_rows: int,
    total_samples: int,
    row_to_sample,
    sample_rate: int,
) -> list[_ActiveNote]:
    role = card.channels.get(f"ch{channel}")
    if role is None:
        raise ValueError(f"event on unknown channel {channel}")
    role_gain = ROLE_GAIN.get(role)
    if role_gain is None:
        raise ValueError(f"unsupported channel role {role!r}")
    closed: list[_ActiveNote] = []
    active: _ActiveNote | None = None

    def close(at: int) -> None:
        nonlocal active
        if active is not None:
            end = min(max(at, active.start), total_samples)
            if end > active.start:
                active.end = end
                closed.append(active)
            active = None

    ordered = sorted(events, key=lambda ev: ev.row)
    for ev in ordered:
        if not isinstance(ev.row, int) or not 0 <= ev.row < total_rows:
            if isinstance(ev.row, int) and ev.row >= total_rows:
                continue
            raise ValueError(f"event row out of range: {ev!r}")
        if not isinstance(ev.channel, int) or not 1 <= ev.channel <= 4:
            raise ValueError(f"event channel out of range: {ev!r}")
        if not isinstance(ev.volume, int) or not 0 <= ev.volume <= 100:
            raise ValueError(f"event volume out of range 0..100: {ev!r}")
        if not isinstance(ev.effect, str) or len(ev.effect) != 3:
            raise ValueError(f"event effect must be a 3-character string: {ev!r}")
        t = row_to_sample(ev.row)
        if t < 0:
            t = 0
        if t > total_samples:
            t = total_samples
        if ev.note == NOTE_OFF:
            if ev.volume == 0:
                close(t)
            elif active is not None and t > active.start and t < total_samples:
                active.volume_points.append((t, ev.volume))
            continue
        if ev.sample is None:
            raise ValueError(f"note event has no sample: {ev!r}")
        if t >= total_samples:
            continue
        sample = sample_by_index(ev.sample)
        if active is not None:
            close(t)
        if sample.loop:
            if ev.note in PERCUSSION_TOKENS or ev.note == NOTE_OFF:
                raise ValueError(f"looped sample requires a pitched note: {ev!r}")
            # Paula semantics: playback_rate = PAL_CLOCK / (2 * period);
            # step is bytes per output sample, pitch comes from loop length.
            rate = playback_rate_hz(note_to_period(ev.note))
            step = rate / sample_rate
        else:
            if ev.note in PERCUSSION_TOKENS:
                step = SAMPLE_RATE / sample_rate
            else:
                base = playback_rate_hz(note_to_period("C-4"))
                rate = playback_rate_hz(note_to_period(ev.note))
                step = (rate / base) * (SAMPLE_RATE / sample_rate)
        arp = _parse_arp_effect(ev.effect)
        active = _ActiveNote(
            start=t,
            end=total_samples,
            sample=sample,
            step=step,
            arp=arp,
            role_gain=role_gain,
            volume_points=[(t, ev.volume)],
        )
    if active is not None:
        close(total_samples)
    return closed


def render_events(
    card: StyleCard,
    events: Iterable[Event],
    total_rows: int,
    *,
    speed: int = DEFAULT_SPEED,
    sample_rate: int = SAMPLE_RATE,
) -> list[float]:
    """Render tracker events to mono float samples in [-1, 1]."""
    if not isinstance(total_rows, int) or isinstance(total_rows, bool) or total_rows < 1:
        raise ValueError("total_rows must be a positive integer")
    if sample_rate <= 0:
        raise ValueError("sample_rate must be positive")
    if speed <= 0:
        raise ValueError("speed must be positive")
    bpm = card.tempo_bpm
    row_sec = row_seconds(speed, bpm)
    total_samples = int(round(total_rows * row_sec * sample_rate))
    buf = [0.0] * total_samples
    swing = card.feel.swing
    if not 0.0 <= swing <= 0.5:
        raise ValueError(f"swing out of range 0..0.5: {swing!r}")

    def row_to_sample(row: int) -> int:
        t = row * row_sec
        if row % 2 == 1:
            t += swing * 0.5 * row_sec
        return int(round(t * sample_rate))

    by_channel: dict[int, list[Event]] = {1: [], 2: [], 3: [], 4: []}
    for ev in events:
        if ev.channel in by_channel:
            by_channel[ev.channel].append(ev)
        else:
            raise ValueError(f"event channel out of range: {ev!r}")

    for channel in (1, 2, 3, 4):
        if not by_channel[channel]:
            continue
        notes = _collect_channel_notes(
            card,
            by_channel[channel],
            channel,
            total_rows,
            total_samples,
            row_to_sample,
            sample_rate,
        )
        for note in notes:
            _render_note(buf, note, bpm, sample_rate)

    peak = max((abs(value) for value in buf), default=0.0)
    if peak > 0.0:
        scale = TARGET_PEAK / peak
        buf = [value * scale for value in buf]
    return buf
