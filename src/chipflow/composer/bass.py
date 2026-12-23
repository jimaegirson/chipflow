"""Bass-line generators for the supported bass idioms."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..audio.samples import sample_index
from ..stylecard import KEY_PITCH_CLASSES, SCALE_INTERVALS, StyleCard
from .events import Event, materialize_notes
from .harmony import (
    Chord,
    ChordSpan,
    bar_chord_slices,
    note_name,
)
from .rng import make_rng
from .variations import humanize

if TYPE_CHECKING:  # pragma: no cover
    from .arranger import SectionContext


def _bass_root(chord: Chord) -> int:
    """Chord root in octave 2 (C-2..B-2 = 36..47)."""
    return 36 + chord.root_pc


def _vol(ctx: "SectionContext", base: float) -> int:
    factor = 0.84 + 0.22 * ctx.energy
    return int(round(base * factor))


# Syncopated octave-funk cells: (row offset in bar, semitone offset, accent, dur).
_FUNK_A = (
    (0, 0, 1.0, 2),
    (2, 0, 0.7, 1),
    (3, 12, 0.9, 1),
    (6, 0, 0.8, 1),
    (8, 0, 1.0, 2),
    (10, 12, 0.85, 1),
    (11, 7, 0.7, 1),
    (14, 12, 0.85, 1),
)
_FUNK_B = (
    (0, 0, 1.0, 2),
    (3, 12, 0.9, 1),
    (4, 0, 0.8, 1),
    (7, 12, 0.85, 1),
    (8, 0, 1.0, 2),
    (10, 0, 0.75, 1),
    (11, 12, 0.85, 1),
    (13, 7, 0.7, 1),
    (14, 12, 0.8, 1),
)


def _root_fifth(
    ctx: "SectionContext",
    slices: list[tuple[int, int, int, Chord]],
    rng,
) -> list[tuple[int, int, str, int]]:
    specs: list[tuple[int, int, str, int]] = []
    for bar, start, end, chord in slices:
        root = _bass_root(chord)
        fifth = root + 7
        octave = root + 12
        length = end - start
        if length >= 16:
            specs.append((start, 8, note_name(root), humanize(rng, _vol(ctx, 78), 2)))
            specs.append((start + 8, 6, note_name(fifth), humanize(rng, _vol(ctx, 72), 2)))
            if ctx.energy > 0.42:
                pickup = fifth if (ctx.section_index + bar) % 2 == 0 else octave
                specs.append(
                    (start + 14, 2, note_name(pickup), humanize(rng, _vol(ctx, 66), 2))
                )
        else:
            half = max(1, length // 2)
            specs.append((start, half, note_name(root), humanize(rng, _vol(ctx, 76), 2)))
            specs.append(
                (start + half, length - half, note_name(fifth), humanize(rng, _vol(ctx, 70), 2))
            )
    return specs


def _octave_funk(
    ctx: "SectionContext",
    slices: list[tuple[int, int, int, Chord]],
    rng,
) -> list[tuple[int, int, str, int]]:
    specs: list[tuple[int, int, str, int]] = []
    for bar, start, end, chord in slices:
        root = _bass_root(chord)
        length = end - start
        template = _FUNK_A if (bar + ctx.section_index) % 2 == 0 else _FUNK_B
        hits = []
        for offset, interval, accent, dur in template:
            if offset >= length:
                continue
            if ctx.section_name in ("intro", "outro") and bar % 2 == 1 and accent < 0.82:
                continue
            clipped_dur = min(dur, length - offset)
            hit_interval = interval
            if bar == 3 and offset == template[-1][0]:
                # Deterministic pattern-level variation.
                hit_interval = 12 if ctx.section_index % 2 == 0 else 7
            volume = humanize(rng, _vol(ctx, 60 + 28 * accent), 2)
            hits.append((offset, hit_interval, volume, clipped_dur))
        # Drop exact duplicate rows if a clipped template collides (defensive).
        seen: set[int] = set()
        for offset, interval, volume, dur in hits:
            if offset in seen:
                continue
            seen.add(offset)
            midi = root + interval
            specs.append((start + offset, dur, note_name(midi), volume))
    return specs


def _driving_8ths(
    ctx: "SectionContext",
    slices: list[tuple[int, int, int, Chord]],
    rng,
) -> list[tuple[int, int, str, int]]:
    specs: list[tuple[int, int, str, int]] = []
    for bar, start, end, chord in slices:
        root = _bass_root(chord)
        length = end - start
        offsets = list(range(0, length, 2))
        if not offsets:
            continue
        last_offset = offsets[-1]
        for offset in offsets:
            if offset % 4 == 0:
                interval = 0
                volume = humanize(rng, _vol(ctx, 86), 2)
            else:
                roll = rng.random()
                if offset == last_offset:
                    interval = 12 if ctx.section_index % 2 == 0 else 7
                elif roll < 0.10:
                    # Occasional rest adds bounce without stopping the drive.
                    continue
                elif roll < 0.55:
                    interval = 0
                elif roll < 0.78:
                    interval = 7
                else:
                    interval = 12
                volume = humanize(rng, _vol(ctx, 70), 2)
            specs.append((start + offset, 1, note_name(root + interval), volume))
    return specs


def _scale_pitch_classes(card: StyleCard) -> set[int]:
    tonic = KEY_PITCH_CLASSES[card.key]
    return {(tonic + interval) % 12 for interval in SCALE_INTERVALS[card.scale]}


def _diatonic_neighbor(card: StyleCard, midi: int, direction: int) -> int:
    pcs = _scale_pitch_classes(card)
    candidate = midi + direction
    for _ in range(6):
        if candidate % 12 in pcs:
            return candidate
        candidate += direction
    return candidate


def _walking(
    card: StyleCard,
    ctx: "SectionContext",
    schedule: tuple[ChordSpan, ...],
    slices: list[tuple[int, int, int, Chord]],
    rng,
) -> list[tuple[int, int, str, int]]:
    """Walking bass: root/third/fifth/seventh and a stepwise approach note.

    For the final bar of a pattern the next bar belongs to the next composed
    pattern, whose progression may change at a section boundary; this
    cross-pattern approach is approximated with the current progression's
    first chord (the common same-progression continuation case).
    """
    specs: list[tuple[int, int, str, int]] = []
    for idx, (bar, start, end, chord) in enumerate(slices):
        length = end - start
        root = _bass_root(chord)
        third = root + chord.third_interval
        fifth = root + chord.fifth_interval
        seventh = root + chord.intervals[3] if len(chord.intervals) > 3 else None
        # Cross-pattern approximation: on the last bar, loop to progression[0].
        next_chord = slices[idx + 1][3] if idx + 1 < len(slices) else schedule[0].chord
        next_root = _bass_root(next_chord)
        below = _diatonic_neighbor(card, next_root, -1)
        above = _diatonic_neighbor(card, next_root, 1)
        approach_options = [below]
        if 24 <= above <= 55 and above != next_root:
            approach_options.append(above)
        approach = approach_options[rng.randrange(len(approach_options))]

        if seventh is not None:
            if (ctx.section_index + bar) % 2 == 0:
                beat1, beat2 = third, seventh
            else:
                beat1, beat2 = fifth, seventh
        elif (ctx.section_index + bar) % 2 == 0:
            beat1, beat2 = third, fifth
        else:
            beat1, beat2 = fifth, third

        if length >= 16:
            rows = (start, start + 4, start + 8, start + 12)
            pitches = (root, beat1, beat2, approach)
            for beat_index, (row, midi) in enumerate(zip(rows, pitches)):
                base = 80 if beat_index == 0 else (72 if beat_index == 3 else 75)
                volume = humanize(rng, _vol(ctx, base), 2)
                specs.append((row, 4, note_name(midi), volume))
        elif length >= 8:
            step = max(1, length // 4)
            pitches = (root, beat1, beat2, approach)
            for beat_index, midi in enumerate(pitches):
                row = start + beat_index * step
                if row >= end:
                    break
                dur = min(step, end - row)
                base = 78 if beat_index == 0 else (70 if beat_index == 3 else 74)
                volume = humanize(rng, _vol(ctx, base), 2)
                specs.append((row, dur, note_name(midi), volume))
        else:
            volume = humanize(rng, _vol(ctx, 78), 2)
            specs.append((start, length, note_name(root), volume))
    return specs


def _sub_drone(
    ctx: "SectionContext",
    schedule: tuple[ChordSpan, ...],
    rng,
) -> list[tuple[int, int, str, int]]:
    specs: list[tuple[int, int, str, int]] = []
    for span_idx, span in enumerate(schedule):
        start = span.start_row
        end = span.end_row
        length = end - start
        if length <= 0:
            continue
        root = _bass_root(span.chord)
        volume = humanize(rng, _vol(ctx, 68), 2)
        if length >= 16 and (ctx.section_index + span_idx) % 2 == 1:
            half = length // 2
            specs.append((start, half, note_name(root), volume))
            specs.append(
                (
                    start + half,
                    length - half,
                    note_name(root + 7),
                    humanize(rng, _vol(ctx, 64), 2),
                )
            )
        else:
            specs.append((start, length, note_name(root), volume))
    return specs


def compose_bass(
    card: StyleCard,
    ctx: "SectionContext",
    schedule: tuple[ChordSpan, ...],
    channel: int,
    seed: int,
) -> list[Event]:
    style = card.styles["bass"]
    if style == "none":
        return []
    rng = make_rng(seed, "bass", ctx.section_index)
    slices = bar_chord_slices(schedule)
    if style == "root-fifth":
        specs = _root_fifth(ctx, slices, rng)
    elif style == "octave-funk":
        specs = _octave_funk(ctx, slices, rng)
    elif style == "driving-8ths":
        specs = _driving_8ths(ctx, slices, rng)
    elif style == "walking":
        specs = _walking(card, ctx, schedule, slices, rng)
    elif style == "sub-drone":
        specs = _sub_drone(ctx, schedule, rng)
    else:  # pragma: no cover - validated by stylecard
        raise ValueError(f"unsupported bass style {style!r}")
    sample_idx = sample_index(card.palette["bass"])
    return materialize_notes(channel, sample_idx, specs, end_row=64)
