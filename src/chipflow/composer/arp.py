"""Arpeggio, comping/chord and pad generators."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..audio.samples import sample_index
from ..stylecard import StyleCard
from .events import Event, NOTE_OFF, materialize_notes
from .harmony import (
    Chord,
    ChordSpan,
    bar_chord_slices,
    note_name,
)
from .rng import make_rng
from .variations import humanize, rotate

if TYPE_CHECKING:  # pragma: no cover
    from .arranger import SectionContext


def _vol(ctx: "SectionContext", base: float) -> int:
    factor = 0.78 + 0.30 * ctx.energy
    return int(round(base * factor))


def _arp_tones(chord: Chord) -> tuple[int, int, int, int]:
    """Four-note arpeggio voicing (root, third, fifth, octave)."""
    base = 60 + chord.root_pc
    return (
        base,
        base + chord.third_interval,
        base + chord.fifth_interval,
        base + 12,
    )


_BELL_ORDERS: tuple[tuple[int, ...], ...] = (
    (0, 1, 2, 3, 2, 1, 2, 3),
    (0, 2, 1, 3, 2, 3, 1, 2),
    (3, 2, 1, 0, 1, 2, 3, 2),
    (0, 1, 2, 3, 3, 2, 1, 0),
    (0, 2, 3, 2, 1, 3, 2, 1),
)

_PLUCK_ORDERS: tuple[tuple[int, ...], ...] = (
    (0, 1, 2, 3, 2, 1, 2, 3, 0, 1, 2, 3, 2, 1, 2, 3),
    (0, 2, 1, 3, 0, 2, 1, 3, 3, 1, 2, 0, 3, 1, 2, 0),
    (3, 2, 1, 0, 1, 2, 3, 2, 3, 2, 1, 0, 1, 2, 3, 2),
    (0, 3, 1, 2, 0, 3, 1, 2, 2, 1, 3, 0, 2, 1, 3, 0),
    (0, 1, 2, 3, 1, 2, 3, 2, 0, 1, 2, 3, 3, 2, 1, 0),
)


def _bell_arpeggio(
    card: StyleCard,
    ctx: "SectionContext",
    slices: list[tuple[int, int, int, Chord]],
    seed: int,
    channel: int,
) -> list[Event]:
    hook_rng = make_rng(seed, "arp-hook", "bell-arpeggio")
    base_order = _BELL_ORDERS[hook_rng.randrange(len(_BELL_ORDERS))]
    rng = make_rng(seed, "arp", ctx.section_index)
    specs: list[tuple[int, int, str, int]] = []
    for bar, start, end, chord in slices:
        length = end - start
        tones = _arp_tones(chord)
        order = rotate(base_order, ctx.section_index + bar)
        slots = list(range(0, length, 2))
        for slot_idx, offset in enumerate(slots):
            # Keep the bar downbeat; thin intro/outro/break gently.
            if offset != 0:
                omit_prob = 0.12
                if ctx.section_name in ("intro", "outro", "break"):
                    omit_prob = 0.38
                if rng.random() < omit_prob:
                    continue
            tone = tones[order[slot_idx % len(order)]]
            row = start + offset
            accent = 1.0 if row % 4 == 0 else 0.72
            volume = humanize(rng, _vol(ctx, 42 + 8 * accent), 2)
            specs.append((row, 1, note_name(tone), volume))
    sample_idx = sample_index(card.palette["arp"])
    return materialize_notes(channel, sample_idx, specs, end_row=64)


def _pluck_arp(
    card: StyleCard,
    ctx: "SectionContext",
    slices: list[tuple[int, int, int, Chord]],
    seed: int,
    channel: int,
) -> list[Event]:
    hook_rng = make_rng(seed, "arp-hook", "pluck-arp")
    base_order = _PLUCK_ORDERS[hook_rng.randrange(len(_PLUCK_ORDERS))]
    rng = make_rng(seed, "arp", ctx.section_index)
    specs: list[tuple[int, int, str, int]] = []
    for bar, start, end, chord in slices:
        length = end - start
        tones = _arp_tones(chord)
        order = rotate(base_order, ctx.section_index * 3 + bar)
        for offset in range(length):
            if offset != 0 and rng.random() < 0.11:
                continue
            tone = tones[order[offset % len(order)]]
            row = start + offset
            if row % 4 == 0:
                accent = 1.0
                base_volume = 46
            elif row % 2 == 0:
                accent = 0.8
                base_volume = 40
            else:
                accent = 0.65
                base_volume = 35
            if ctx.section_name in ("intro", "outro", "break"):
                base_volume -= 4
                accent *= 0.9
            volume = humanize(rng, _vol(ctx, base_volume), 2)
            specs.append((row, 1, note_name(tone), volume))
    sample_idx = sample_index(card.palette["arp"])
    return materialize_notes(channel, sample_idx, specs, end_row=64)


def compose_arp(
    card: StyleCard,
    ctx: "SectionContext",
    schedule: tuple[ChordSpan, ...],
    channel: int,
    seed: int,
) -> list[Event]:
    style = card.styles.get("arp", "none")
    if style == "none":
        return []
    slices = bar_chord_slices(schedule)
    if style == "bell-arpeggio":
        return _bell_arpeggio(card, ctx, slices, seed, channel)
    if style == "pluck-arp":
        return _pluck_arp(card, ctx, slices, seed, channel)
    raise ValueError(f"unsupported arp style {style!r}")


# ---------------------------------------------------------------------------
# Chords / stabs / pad
# ---------------------------------------------------------------------------


def _stab_root_midi(chord: Chord) -> int:
    """Root of the chord in the clean mid register E-3..D#4 (MIDI 52..63)."""
    return 52 + ((chord.root_pc - 52) % 12)


def _stab_effect(chord: Chord) -> str:
    if chord.symbol == "V7":
        # root + major third + minor seventh (dominant colour)
        return "04A"
    return f"0{chord.third_interval:X}{chord.fifth_interval:X}"


def _offbeat_stabs(
    card: StyleCard,
    ctx: "SectionContext",
    slices: list[tuple[int, int, int, Chord]],
    seed: int,
    channel: int,
) -> list[Event]:
    rng = make_rng(seed, "chords", ctx.section_index)
    specs: list[tuple[int, int, str, int, str]] = []
    for bar, start, end, chord in slices:
        length = end - start
        if length >= 16:
            slots = [2, 6, 10, 14]
            if ctx.section_name in ("intro", "outro", "break"):
                slots = [6, 14]
            if ctx.density > 0.65 and ctx.section_index % 2 == 1:
                slots = sorted(set(slots + [3, 11]))
        else:
            slots = [o for o in (2, 6, 10, 14) if o < length]
        octave_shift = 12 if ctx.section_index % 2 == 1 else 0
        midi = _stab_root_midi(chord) + octave_shift
        note = note_name(midi)
        effect = _stab_effect(chord)
        for offset in slots:
            if offset >= length:
                continue
            row = start + offset
            base_volume = 52 if ctx.section_name in ("intro", "outro") else 56
            volume = humanize(rng, _vol(ctx, base_volume), 2)
            specs.append((row, 1, note, volume, effect))
    sample_idx = sample_index(card.palette["chords"])
    return materialize_notes(channel, sample_idx, specs, end_row=64)


_BLOCK_TEMPLATES: tuple[tuple[tuple[int, int], ...], ...] = (
    ((0, 2), (6, 2), (10, 3)),
    ((0, 3), (8, 2), (12, 2)),
    ((0, 2), (4, 3), (10, 2)),
    ((0, 3), (6, 2), (12, 3)),
)

_BLOCK_SPARSE_TEMPLATES: tuple[tuple[tuple[int, int], ...], ...] = (
    ((0, 3), (8, 2)),
    ((0, 2), (6, 3)),
    ((0, 3), (10, 2)),
    ((0, 2), (8, 2)),
)


def _block_chords(
    card: StyleCard,
    ctx: "SectionContext",
    slices: list[tuple[int, int, int, Chord]],
    seed: int,
    channel: int,
) -> list[Event]:
    """Warm rhythmic chord blocks with rests, voiced in a clean mid register."""
    rng = make_rng(seed, "chords", ctx.section_index)
    templates = (
        _BLOCK_SPARSE_TEMPLATES
        if ctx.section_name in ("intro", "outro", "break")
        else _BLOCK_TEMPLATES
    )
    specs: list[tuple[int, int, str, int, str]] = []
    for bar, start, end, chord in slices:
        length = end - start
        template = templates[(ctx.section_index + bar) % len(templates)]
        midi = _stab_root_midi(chord)
        note = note_name(midi)
        effect = _stab_effect(chord)
        for slot_index, (offset, dur) in enumerate(template):
            if offset >= length:
                continue
            clipped = min(dur, length - offset)
            if clipped <= 0:
                continue
            row = start + offset
            if ctx.section_name in ("intro", "outro"):
                base_volume = 42 if slot_index == 0 else 38
            else:
                base_volume = 50 if slot_index == 0 else 44
            volume = humanize(rng, _vol(ctx, base_volume), 2)
            specs.append((row, clipped, note, volume, effect))
    sample_idx = sample_index(card.palette["chords"])
    return materialize_notes(channel, sample_idx, specs, end_row=64)


def _pad_tones(chord: Chord) -> tuple[int, int, int]:
    base = 60 + chord.root_pc
    return (base, base + chord.third_interval, base + chord.fifth_interval)


def _volume_effect(volume: int) -> str:
    cxx = min(64, max(0, int(round(volume * 64 / 100))))
    return f"C{cxx:02X}"


def _pad_swell(
    card: StyleCard,
    ctx: "SectionContext",
    schedule: tuple[ChordSpan, ...],
    seed: int,
    channel: int,
) -> list[Event]:
    rng = make_rng(seed, "pad", ctx.section_index)
    sample_idx = sample_index(card.palette["chords"])
    events: list[Event] = []
    for span_idx, span in enumerate(schedule):
        start = span.start_row
        end = min(span.end_row, 64)
        length = end - start
        if length <= 0:
            continue
        tones = _pad_tones(span.chord)
        # Cycle through close-position chord tones across patterns and chords;
        # gives the pad a slow voice-led movement and guarantees variation.
        midi = tones[(ctx.section_index + span_idx) % len(tones)]
        base = 24.0 + 18.0 * ctx.energy
        if ctx.section_name in ("intro", "outro"):
            base *= 0.88
        v0 = humanize(rng, int(round(base)), 2, min_value=10, max_value=90)
        v1 = min(96, v0 + 8)
        v2 = min(98, v0 + 16)
        v3 = min(96, v0 + 11)
        events.append(Event(start, channel, note_name(midi), sample_idx, v0, "000"))
        offsets = []
        for frac_num, volume in ((1, v1), (2, v2), (3, v3)):
            row = start + (length * frac_num) // 4
            if row < end and row not in (o[0] for o in offsets) and row != start:
                offsets.append((row, volume))
        for row, volume in offsets:
            events.append(
                Event(row, channel, NOTE_OFF, None, volume, _volume_effect(volume))
            )
    events.sort(key=lambda ev: ev.row)
    return events


def compose_chords(
    card: StyleCard,
    ctx: "SectionContext",
    schedule: tuple[ChordSpan, ...],
    channel: int,
    seed: int,
) -> list[Event]:
    style = card.styles.get("chords", "none")
    if style == "none":
        return []
    if style == "offbeat-stabs":
        return _offbeat_stabs(card, ctx, bar_chord_slices(schedule), seed, channel)
    if style == "block-chords":
        return _block_chords(card, ctx, bar_chord_slices(schedule), seed, channel)
    if style == "pad-swell":
        return _pad_swell(card, ctx, schedule, seed, channel)
    raise ValueError(f"unsupported chords style {style!r}")


def compose_pad(
    card: StyleCard,
    ctx: "SectionContext",
    schedule: tuple[ChordSpan, ...],
    channel: int,
    seed: int,
) -> list[Event]:
    style = card.styles.get("chords", "pad-swell")
    if style == "none":
        return []
    return _pad_swell(card, ctx, schedule, seed, channel)
