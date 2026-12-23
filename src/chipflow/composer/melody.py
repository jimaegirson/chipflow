"""Scale/chord-aware melody generators with motif memory and variation."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ..audio.samples import sample_index
from ..stylecard import StyleCard
from . import harmony
from .events import Event, materialize_notes
from .harmony import Chord, ChordSpan, note_name
from .rng import make_rng
from .variations import (
    humanize,
    invert_contour,
    rotate,
    take_every,
    transpose_degrees,
)

if TYPE_CHECKING:  # pragma: no cover
    from .arranger import SectionContext


@dataclass(frozen=True)
class _MotifNote:
    row: int
    dur: int
    degree: int
    accent: float


def _slot_accent(row: int) -> float:
    if row % 4 == 0:
        return 1.0
    if row % 2 == 0:
        return 0.78
    return 0.58


# Rhythm cells, one bar (16 rows) each: (row offset, duration).
_CAROL_CELLS: tuple[tuple[tuple[int, int], ...], ...] = (
    ((0, 4), (4, 4), (8, 4), (12, 4)),
    ((0, 4), (4, 2), (6, 2), (8, 4), (12, 2), (14, 2)),
    ((0, 2), (2, 2), (4, 4), (8, 2), (10, 2), (12, 2)),
    ((0, 4), (4, 4), (8, 2), (10, 2), (12, 4)),
    ((0, 2), (2, 2), (4, 2), (6, 2), (8, 4), (12, 4)),
    ((0, 4), (4, 2), (6, 2), (8, 2), (10, 2), (12, 2)),
)

_SYNCOPATED_CELLS: tuple[tuple[tuple[int, int], ...], ...] = (
    ((0, 2), (3, 2), (6, 1), (8, 2), (10, 1), (12, 2), (14, 2)),
    ((0, 1), (2, 2), (5, 1), (8, 1), (10, 2), (13, 1), (14, 2)),
    ((0, 2), (3, 1), (4, 2), (8, 2), (11, 1), (12, 2), (15, 1)),
    ((0, 1), (3, 2), (6, 2), (8, 2), (11, 2), (14, 2)),
)

_ARP_LEAD_CELLS: tuple[tuple[tuple[int, int], ...], ...] = (
    ((0, 1), (2, 1), (4, 1), (6, 1), (8, 1), (10, 1), (12, 1), (14, 1)),
    ((0, 1), (1, 1), (2, 1), (4, 1), (6, 1), (8, 1), (9, 1), (10, 1), (12, 1), (14, 1)),
    ((0, 1), (2, 1), (3, 1), (4, 1), (6, 1), (8, 1), (10, 1), (11, 1), (12, 1), (14, 1)),
    ((0, 1), (2, 1), (4, 1), (6, 1), (8, 1), (10, 1), (12, 1), (13, 1), (14, 1)),
)

_AMBIENT_CELLS: tuple[tuple[tuple[int, int], ...], ...] = (
    ((0, 8), (10, 6), (20, 12)),
    ((0, 12), (16, 8), (26, 6)),
    ((4, 8), (14, 8), (24, 8)),
    ((0, 6), (8, 4), (16, 6), (24, 8)),
)

# Spacious pentatonic riff cells (one bar each; gaps are intentional rests).
_PENTATONIC_CELLS: tuple[tuple[tuple[int, int], ...], ...] = (
    ((0, 3), (4, 2), (8, 3), (12, 2)),
    ((0, 2), (3, 2), (6, 2), (8, 4)),
    ((0, 3), (6, 2), (8, 2), (12, 2)),
    ((0, 2), (2, 2), (4, 3), (10, 2)),
    ((0, 4), (6, 2), (10, 2), (12, 2)),
    ((0, 2), (4, 2), (8, 4)),
    ((0, 3), (4, 2), (6, 2), (10, 3)),
)

_STYLE_BASE_VOLUME = {
    "carol-stepwise": 80,
    "syncopated-hook": 82,
    "ambient-drift": 64,
    "arp-lead": 76,
    "pentatonic-riff": 70,
}


# ---------------------------------------------------------------------------
# Motif construction
# ---------------------------------------------------------------------------


def _generate_degrees(
    count: int,
    rng,
    max_degree: int,
    style: str,
) -> list[int]:
    starts = [d for d in (2, 4, 5, 0) if d <= max_degree] or [0]
    degree = starts[rng.randrange(len(starts))]
    degrees = [degree]
    if style == "ambient-drift":
        repeat_prob = 0.22
        step_choices = (-2, -1, 1, 2, 3, -3)
        step_weights = (8, 38, 38, 10, 2, 4)
    elif style == "syncopated-hook":
        repeat_prob = 0.16
        step_choices = (-2, -1, 1, 2, 3, -3)
        step_weights = (12, 32, 32, 16, 5, 3)
    else:
        repeat_prob = 0.12
        step_choices = (-2, -1, 1, 2, 3, -3)
        step_weights = (8, 40, 40, 10, 1, 1)
    for _ in range(1, count):
        if rng.random() < repeat_prob:
            step = 0
        else:
            step = rng.choices(step_choices, weights=step_weights, k=1)[0]
        candidate = degree + step
        if candidate < 0 or candidate > max_degree:
            reflected = degree - step
            if 0 <= reflected <= max_degree:
                candidate = reflected
            else:
                candidate = max(0, min(max_degree, candidate))
        if candidate == degree and step != 0:
            if degree < max_degree:
                candidate = degree + 1
            elif degree > 0:
                candidate = degree - 1
        degree = candidate
        degrees.append(degree)
    if style != "ambient-drift" and count >= 2:
        prev = degrees[-2]
        tonics = [d for d in range(0, max_degree + 1, 7)]
        if tonics:
            degrees[-1] = min(tonics, key=lambda d: (abs(d - prev), -d))
    if count >= 3 and len(set(degrees)) == 1 and max_degree >= 2:
        degrees[-1] = min(max_degree, degrees[-1] + 2)
    return degrees


def _pentatonic_degrees(card: StyleCard) -> tuple[int, ...]:
    """Scale-degree indices of the pentatonic subset of the card's scale."""
    if card.scale == "major":
        return (0, 1, 2, 4, 5)
    # minor and dorian share the minor-pentatonic degree positions
    return (0, 2, 3, 4, 6)


def _pentatonic_step_to_degree(card: StyleCard, step: int) -> int:
    penta = _pentatonic_degrees(card)
    octave, index = divmod(step, len(penta))
    return 7 * octave + penta[index]


def _max_pentatonic_step(card: StyleCard) -> int:
    max_degree = harmony.max_degree_for(card)
    step = 0
    while step < 24 and _pentatonic_step_to_degree(card, step + 1) <= max_degree:
        step += 1
    return step


def _generate_pentatonic_steps(count: int, rng, max_step: int) -> list[int]:
    starts = [step for step in (1, 2, 3) if step <= max_step] or [0]
    step = starts[rng.randrange(len(starts))]
    steps = [step]
    choices = (-2, -1, 0, 1, 2, 3, -3)
    weights = (12, 30, 12, 30, 14, 3, 3)
    for _ in range(1, count):
        delta = rng.choices(choices, weights=weights, k=1)[0]
        candidate = step + delta
        if candidate < 0 or candidate > max_step:
            reflected = step - delta
            if 0 <= reflected <= max_step:
                candidate = reflected
            else:
                candidate = max(0, min(max_step, candidate))
        if candidate == step and delta != 0:
            if step < max_step:
                candidate = step + 1
            elif step > 0:
                candidate = step - 1
        step = candidate
        steps.append(step)
    if count >= 2:
        prev = steps[-2]
        tonics = list(range(0, max_step + 1, 5))
        if tonics:
            steps[-1] = min(tonics, key=lambda value: (abs(value - prev), -value))
    if count >= 3 and len(set(steps)) == 1 and max_step >= 2:
        steps[-1] = min(max_step, steps[-1] + 2)
    return steps


def _pentatonic_neighbor(
    card: StyleCard, degree: int, direction: int, max_degree: int
) -> int:
    penta = set(_pentatonic_degrees(card))
    for attempt in range(2):
        step_dir = direction if attempt == 0 else -direction
        candidate = degree + step_dir
        while 0 <= candidate <= max_degree and (candidate % 7) not in penta:
            candidate += step_dir
        if 0 <= candidate <= max_degree and candidate != degree and (candidate % 7) in penta:
            return candidate
    candidates = [
        d for d in range(0, max_degree + 1) if (d % 7) in penta and d != degree
    ]
    if candidates:
        return min(candidates, key=lambda d: (abs(d - degree), d))
    return degree


def _build_base_motif(card: StyleCard, seed: int, style: str) -> tuple[_MotifNote, ...]:
    rng = make_rng(seed, "hook", style)
    max_degree = harmony.max_degree_for(card)
    if style == "ambient-drift":
        cell = _AMBIENT_CELLS[rng.randrange(len(_AMBIENT_CELLS))]
        slots = list(cell)
        degrees = _generate_degrees(len(slots), rng, max_degree, style)
    elif style == "pentatonic-riff":
        cell0 = _PENTATONIC_CELLS[rng.randrange(len(_PENTATONIC_CELLS))]
        cell1 = _PENTATONIC_CELLS[rng.randrange(len(_PENTATONIC_CELLS))]
        slots = list(cell0) + [(row + 16, dur) for row, dur in cell1]
        max_step = _max_pentatonic_step(card)
        steps = _generate_pentatonic_steps(len(slots), rng, max_step)
        degrees = [_pentatonic_step_to_degree(card, step) for step in steps]
    else:
        cells = _CAROL_CELLS if style == "carol-stepwise" else _SYNCOPATED_CELLS
        cell0 = cells[rng.randrange(len(cells))]
        cell1 = cells[rng.randrange(len(cells))]
        slots = list(cell0) + [(row + 16, dur) for row, dur in cell1]
        degrees = _generate_degrees(len(slots), rng, max_degree, style)
    return tuple(
        _MotifNote(
            row=row,
            dur=dur,
            degree=degree,
            accent=_slot_accent(row),
        )
        for (row, dur), degree in zip(slots, degrees)
    )


def _answer_variation(
    motif: tuple[_MotifNote, ...],
    max_degree: int,
) -> tuple[_MotifNote, ...]:
    """Second phrase: same hook shape with an altered ending."""
    if not motif:
        return ()
    notes = list(motif)
    last = notes[-1]
    delta = 1 if (last.degree + 1) <= max_degree else -1
    if last.degree + delta < 0:
        delta = 1
    notes[-1] = replace(last, degree=last.degree + delta, accent=max(0.45, last.accent - 0.1))
    return tuple(notes)


def _snap_degree_to_pentatonic(card: StyleCard, degree: int, max_degree: int) -> int:
    penta = set(_pentatonic_degrees(card))
    candidates = [d for d in range(0, max_degree + 1) if (d % 7) in penta]
    if not candidates:
        return degree
    return min(candidates, key=lambda d: (abs(d - degree), d))


def _constrain_pentatonic(
    motif: tuple[_MotifNote, ...], card: StyleCard, max_degree: int
) -> tuple[_MotifNote, ...]:
    return tuple(
        replace(note, degree=_snap_degree_to_pentatonic(card, note.degree, max_degree))
        for note in motif
    )


def _contrast_variation(
    motif: tuple[_MotifNote, ...],
    card: StyleCard,
    style: str,
    max_degree: int,
) -> tuple[_MotifNote, ...]:
    """B-section contrast derived from the hook: inverted and lifted."""
    degrees = [note.degree for note in motif]
    pivot = max_degree // 2
    inverted = invert_contour(degrees, pivot, 0, max_degree)
    lifted = transpose_degrees(inverted, 1, 0, max_degree)
    result = tuple(
        replace(note, degree=degree, accent=max(0.5, note.accent - 0.05))
        for note, degree in zip(motif, lifted)
    )
    if style == "pentatonic-riff":
        result = _constrain_pentatonic(result, card, max_degree)
    return result


def _thin_motif(motif: tuple[_MotifNote, ...]) -> tuple[_MotifNote, ...]:
    thinned = take_every(motif, 2)
    if not thinned and motif:
        return (motif[0],)
    return thinned


def _apply_ornament(
    motif: tuple[_MotifNote, ...],
    card: StyleCard,
    ctx: "SectionContext",
    style: str,
    max_degree: int,
    phrase_index: int,
) -> tuple[_MotifNote, ...]:
    """Guaranteed-recurring variation: split one note with a passing neighbour.

    Adjacent patterns pick different notes (or alternate the neighbour on the
    beat), so two patterns can never be exact event loops while the hook stays
    recognisable.
    """
    if not motif:
        return ()
    if style == "syncopated-hook":
        min_dur, grace_dur = 2, 1
    elif style == "pentatonic-riff":
        min_dur, grace_dur = 2, 1
    else:
        min_dur, grace_dur = 4, 2
    eligible = [idx for idx, note in enumerate(motif) if note.dur >= min_dur]
    if not eligible:
        return motif
    target = eligible[(ctx.section_index + phrase_index) % len(eligible)]
    note = motif[target]
    first_dur = note.dur - grace_dur
    if first_dur <= 0:
        return motif
    direction = 1 if (ctx.section_index + phrase_index) % 2 == 0 else -1
    if style == "pentatonic-riff":
        neighbor = _pentatonic_neighbor(card, note.degree, direction, max_degree)
    else:
        neighbor = note.degree + direction
        if neighbor < 0:
            neighbor = note.degree + 1
        if neighbor > max_degree:
            neighbor = note.degree - 1
        if neighbor == note.degree:
            if note.degree < max_degree:
                neighbor += 1
            elif note.degree > 0:
                neighbor -= 1
    grace = _MotifNote(
        row=note.row + first_dur,
        dur=grace_dur,
        degree=neighbor,
        accent=0.55,
    )
    notes = list(motif)
    notes[target] = replace(note, dur=first_dur)
    notes.insert(target + 1, grace)
    return tuple(notes)


def _phrase_motifs(
    card: StyleCard,
    ctx: "SectionContext",
    style: str,
    base: tuple[_MotifNote, ...],
) -> list[tuple[int, tuple[_MotifNote, ...]]]:
    max_degree = harmony.max_degree_for(card)
    section = ctx.section_name

    if section == "intro":
        phrase1 = _apply_ornament(base, card, ctx, style, max_degree, 1)
        return [(32, phrase1)]
    if section == "break":
        thinned = _thin_motif(base)
        return [
            (0, _apply_ornament(thinned, card, ctx, style, max_degree, 0)),
            (32, ()),
        ]
    if section == "outro":
        phrase0 = _apply_ornament(base, card, ctx, style, max_degree, 0)
        tonic_degree = 7 if max_degree >= 7 else 0
        final = (_MotifNote(row=0, dur=24, degree=tonic_degree, accent=0.7),)
        return [(0, phrase0), (32, final)]
    def answer_for(motif: tuple[_MotifNote, ...]) -> tuple[_MotifNote, ...]:
        answer = _answer_variation(motif, max_degree)
        if style == "pentatonic-riff":
            answer = _constrain_pentatonic(answer, card, max_degree)
        return answer

    if section in ("B", "bridge"):
        contrast = _contrast_variation(base, card, style, max_degree)
        phrase0 = _apply_ornament(contrast, card, ctx, style, max_degree, 0)
        phrase1 = _apply_ornament(
            answer_for(contrast),
            card,
            ctx,
            style,
            max_degree,
            1,
        )
        return [(0, phrase0), (32, phrase1)]

    # A / A' / A'' and any unrecognised future section names.
    phrase0 = _apply_ornament(base, card, ctx, style, max_degree, 0)
    phrase1 = _apply_ornament(answer_for(base), card, ctx, style, max_degree, 1)
    return [(0, phrase0), (32, phrase1)]


def _materialize_melody(
    card: StyleCard,
    ctx: "SectionContext",
    schedule: tuple[ChordSpan, ...],
    channel: int,
    sample_idx: int,
    style: str,
    phrases: list[tuple[int, tuple[_MotifNote, ...]]],
    seed: int,
) -> list[Event]:
    rng = make_rng(seed, "melody-vel", style, ctx.section_index)
    base_volume = _STYLE_BASE_VOLUME.get(style, 76)
    if ctx.section_name in ("intro", "outro"):
        base_volume -= 6
    energy_factor = 0.80 + 0.28 * ctx.energy
    specs: list[tuple[int, int, str, int]] = []
    for offset, motif in phrases:
        if not motif:
            continue
        phrase_end = offset + 32
        for idx, note in enumerate(motif):
            row = offset + note.row
            if row < 0 or row >= 64:
                continue
            dur = min(note.dur, 64 - row, phrase_end - row)
            if dur <= 0:
                continue
            midi = harmony.degree_to_midi(card, note.degree)
            chord = harmony.chord_at(schedule, row)
            is_last = idx == len(motif) - 1
            strong = (row % 4 == 0) or is_last or (dur >= 4 and row % 2 == 0)
            if strong:
                midi = harmony.snap_to_chord(midi, chord, low=48, high=harmony.MIDI_MAX)
            accent_factor = 0.88 + 0.16 * note.accent
            volume = humanize(
                rng,
                int(round(base_volume * energy_factor * accent_factor)),
                spread=2,
                min_value=12,
                max_value=100,
            )
            specs.append((row, dur, note_name(midi), volume))
    return materialize_notes(channel, sample_idx, specs, end_row=64)


# ---------------------------------------------------------------------------
# arp-lead (techno lead playing a hooky chord arpeggio)
# ---------------------------------------------------------------------------


def _arp_tones_for_chord(chord: Chord) -> tuple[int, int, int, int]:
    base = 60 + chord.root_pc
    return (
        base,
        base + chord.third_interval,
        base + chord.fifth_interval,
        base + 12,
    )


def _generate_arp_contour(count: int, rng) -> tuple[int, ...]:
    index = rng.randrange(4)
    contour: list[int] = []
    choices = (-2, -1, 1, 2, 0, 0)
    weights = (10, 28, 28, 10, 12, 12)
    for _ in range(count):
        contour.append(index)
        step = rng.choices(choices, weights=weights, k=1)[0]
        candidate = index + step
        if candidate < 0:
            candidate = min(3, -candidate)
        elif candidate > 3:
            candidate = max(0, 6 - candidate)
        index = max(0, min(3, candidate))
    if len(set(contour)) == 1 and count >= 2:
        contour[1] = 1 if contour[0] != 1 else 2
    return tuple(contour)


def _compose_arp_lead(
    card: StyleCard,
    ctx: "SectionContext",
    schedule: tuple[ChordSpan, ...],
    channel: int,
    seed: int,
) -> list[Event]:
    hook_rng = make_rng(seed, "hook", "arp-lead-rhythm")
    contour_rng = make_rng(seed, "hook", "arp-lead-contour")
    cell0 = _ARP_LEAD_CELLS[hook_rng.randrange(len(_ARP_LEAD_CELLS))]
    cell1 = _ARP_LEAD_CELLS[hook_rng.randrange(len(_ARP_LEAD_CELLS))]
    slots = list(cell0) + [(row + 16, dur) for row, dur in cell1]
    base_contour = _generate_arp_contour(len(slots), contour_rng)
    base_rotation = ctx.section_index % len(base_contour)
    contour0 = rotate(base_contour, base_rotation)
    contour1 = rotate(base_contour, base_rotation + 1)
    contour1 = contour1[:-1] + (((contour1[-1] + 1) % 4),)

    section = ctx.section_name
    if section == "intro":
        phrase_specs = [(32, slots, contour1)]
    elif section == "break":
        thin_slots = take_every(slots, 2)
        thin_contour = take_every(contour0, 2)
        phrase_specs = [(0, list(thin_slots), thin_contour), (32, [], ())]
    elif section == "outro":
        phrase_specs = [(0, slots, contour0), (32, [(0, 24)], (contour0[0],))]
    elif section in ("B", "bridge"):
        inverted = tuple(3 - value for value in contour0)
        inverted1 = tuple(3 - value for value in contour1)
        phrase_specs = [(0, slots, inverted), (32, slots, inverted1)]
    else:
        phrase_specs = [(0, slots, contour0), (32, slots, contour1)]

    rng = make_rng(seed, "melody-vel", "arp-lead", ctx.section_index)
    base_volume = _STYLE_BASE_VOLUME["arp-lead"]
    if section in ("intro", "outro", "break"):
        base_volume -= 8
    energy_factor = 0.80 + 0.28 * ctx.energy
    specs: list[tuple[int, int, str, int]] = []
    for offset, phrase_slots, contour in phrase_specs:
        if not phrase_slots:
            continue
        for idx, (slot_row, slot_dur) in enumerate(phrase_slots):
            row = offset + slot_row
            if row < 0 or row >= 64:
                continue
            dur = min(slot_dur, 64 - row, offset + 32 - row)
            if dur <= 0:
                continue
            chord = harmony.chord_at(schedule, row)
            tones = _arp_tones_for_chord(chord)
            tone_index = contour[idx % len(contour)] if contour else 0
            midi = tones[tone_index % len(tones)]
            accent = 1.0 if row % 4 == 0 else (0.78 if row % 2 == 0 else 0.58)
            volume = humanize(
                rng,
                int(round(base_volume * energy_factor * (0.88 + 0.16 * accent))),
                spread=2,
                min_value=12,
                max_value=100,
            )
            specs.append((row, dur, note_name(midi), volume))
    sample_idx = sample_index(card.palette["lead"])
    return materialize_notes(channel, sample_idx, specs, end_row=64)


def compose_melody(
    card: StyleCard,
    ctx: "SectionContext",
    schedule: tuple[ChordSpan, ...],
    channel: int,
    seed: int,
) -> list[Event]:
    style = card.styles["melody"]
    if style == "none":
        return []
    if style == "arp-lead":
        return _compose_arp_lead(card, ctx, schedule, channel, seed)
    if style not in (
        "carol-stepwise",
        "syncopated-hook",
        "ambient-drift",
        "pentatonic-riff",
    ):
        raise ValueError(f"unsupported melody style {style!r}")
    base = _build_base_motif(card, seed, style)
    phrases = _phrase_motifs(card, ctx, style, base)
    sample_idx = sample_index(card.palette["lead"])
    return _materialize_melody(
        card, ctx, schedule, channel, sample_idx, style, phrases, seed
    )
