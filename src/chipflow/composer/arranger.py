"""Section plan, endless form and pattern composition."""

from __future__ import annotations

from dataclasses import dataclass

from ..stylecard import StyleCard
from . import arp, bass, drums, harmony, melody
from .events import Event
from .rng import derive_seed, make_rng
from .variations import clamp

PATTERN_ROWS = 64
ROWS_PER_BAR = 16  # 4/4 at ProTracker speed 6
BARS_PER_PATTERN = 4


@dataclass(frozen=True)
class SectionContext:
    section_index: int  # zero-based 4-bar pattern index in the endless track
    cycle_index: int
    section_ordinal: int
    section_name: str
    pattern_in_section: int
    patterns_in_section: int
    is_last_pattern: bool
    progression_index: int
    section_energy: float
    energy: float  # effective energy = average of card feel and section energy
    density: float  # effective density from feel, modulated by section energy


@dataclass(frozen=True)
class Track:
    events: tuple[Event, ...]
    bars: int
    patterns: int
    total_rows: int
    speed: int = 6


def context_for(card: StyleCard, seed: int, section_index: int) -> SectionContext:
    if not isinstance(section_index, int) or isinstance(section_index, bool) or section_index < 0:
        raise ValueError("section_index must be a non-negative integer")
    cycle_bars = sum(section.bars for section in card.sections)
    if cycle_bars <= 0:
        raise ValueError("style card has no playable sections")
    offset_bars = section_index * BARS_PER_PATTERN
    cycle_index, bar_in_cycle = divmod(offset_bars, cycle_bars)
    ordinal = 0
    local_bar = 0
    section = card.sections[0]
    cursor = 0
    for idx, candidate in enumerate(card.sections):
        if bar_in_cycle < cursor + candidate.bars:
            ordinal = idx
            local_bar = bar_in_cycle - cursor
            section = candidate
            break
        cursor += candidate.bars
    patterns_in_section = max(1, section.bars // BARS_PER_PATTERN)
    pattern_in_section = local_bar // BARS_PER_PATTERN
    progression_rng = make_rng(seed, "progression", cycle_index, ordinal)
    progression_index = progression_rng.randrange(len(card.progression))
    energy = clamp(0.5 * card.feel.energy + 0.5 * section.energy, 0.0, 1.0)
    density = clamp(card.feel.density * (0.75 + 0.5 * section.energy), 0.0, 1.0)
    return SectionContext(
        section_index=section_index,
        cycle_index=cycle_index,
        section_ordinal=ordinal,
        section_name=section.name,
        pattern_in_section=pattern_in_section,
        patterns_in_section=patterns_in_section,
        is_last_pattern=pattern_in_section == patterns_in_section - 1,
        progression_index=progression_index,
        section_energy=section.energy,
        energy=energy,
        density=density,
    )


def compose_section(
    card: StyleCard,
    seed: int,
    section_index: int,
) -> list[Event]:
    """Compose one 64-row (4-bar) pattern for the given section index.

    Deterministic for ``(card, seed, section_index)``: all RNG streams are
    derived from the seed and section/pattern tags, never global random state.
    """
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ValueError("seed must be an integer")
    ctx = context_for(card, seed, section_index)
    progression = card.progression[ctx.progression_index]
    schedule = harmony.build_schedule(card, progression, PATTERN_ROWS)
    events: list[Event] = []
    for channel_num, ch_key in enumerate(("ch1", "ch2", "ch3", "ch4"), start=1):
        role = card.channels[ch_key]
        if role == "lead":
            events.extend(
                melody.compose_melody(card, ctx, schedule, channel_num, seed)
            )
        elif role == "arp":
            events.extend(arp.compose_arp(card, ctx, schedule, channel_num, seed))
        elif role == "chords":
            events.extend(arp.compose_chords(card, ctx, schedule, channel_num, seed))
        elif role == "pad":
            events.extend(arp.compose_pad(card, ctx, schedule, channel_num, seed))
        elif role == "bass":
            events.extend(bass.compose_bass(card, ctx, schedule, channel_num, seed))
        elif role == "drums":
            events.extend(drums.compose_drums(card, ctx, channel_num, seed))
        elif role == "rest":
            continue
        else:  # pragma: no cover - validated by stylecard
            raise ValueError(f"unsupported channel role {role!r}")
    events.sort(key=lambda ev: (ev.row, ev.channel, ev.note, ev.sample or 0, ev.volume, ev.effect))
    seen: set[tuple[int, int]] = set()
    for ev in events:
        key = (ev.row, ev.channel)
        if key in seen:
            raise RuntimeError(f"duplicate event cell at row {ev.row} channel {ev.channel}")
        seen.add(key)
    return events


def cycle_pattern_count(card: StyleCard) -> int:
    """Number of 64-row (4-bar) patterns in one pass through the sections."""
    total_bars = sum(section.bars for section in card.sections)
    if total_bars <= 0 or total_bars % BARS_PER_PATTERN != 0:
        raise ValueError("style card sections must total a multiple of 4 bars")
    return total_bars // BARS_PER_PATTERN


def _endless_inputs(card: StyleCard, seed: int, pattern_index: int) -> tuple[int, int]:
    if not isinstance(pattern_index, int) or isinstance(pattern_index, bool) or pattern_index < 0:
        raise ValueError("pattern_index must be a non-negative integer")
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ValueError("seed must be an integer")
    cycle_len = cycle_pattern_count(card)
    cycle_index = pattern_index // cycle_len
    cycle_seed = seed if cycle_index == 0 else derive_seed(seed, "endless-cycle", cycle_index)
    return cycle_seed, cycle_index


def endless_context(card: StyleCard, seed: int, pattern_index: int) -> SectionContext:
    """Return the SectionContext for endless ``pattern_index`` with real cycle index."""
    cycle_seed, cycle_index = _endless_inputs(card, seed, pattern_index)
    ctx = context_for(card, cycle_seed, pattern_index)
    if ctx.cycle_index != cycle_index:
        raise RuntimeError("endless cycle index mismatch in SectionContext")
    return ctx


def compose_endless_pattern(
    card: StyleCard,
    seed: int,
    pattern_index: int,
) -> list[Event]:
    """Compose pattern ``pattern_index`` of the endless form.

    The first cycle uses ``seed`` directly (so it matches ``compose_section``
    pattern-for-pattern). Each subsequent cycle derives a fresh cycle seed from
    ``(seed, cycle_index)``; the global pattern index is passed through to
    ``context_for`` so ``SectionContext.cycle_index`` reports the real cycle.
    Sections/variations recycle endlessly without ever looping the same events.
    Deterministic for a given ``(card, seed)``.
    """
    cycle_seed, _cycle_index = _endless_inputs(card, seed, pattern_index)
    return compose_section(card, cycle_seed, pattern_index)


def compose_bars(card: StyleCard, seed: int, bars: int) -> Track:
    """Compose ``bars`` bars of music as sequential 64-row patterns.

    Patterns are generated in 64-row (4-bar) units. If ``bars`` is not a
    multiple of 4, the final pattern is composed normally and events past the
    requested bar boundary are truncated here; the mixer also truncates audio
    at the exact bar boundary.
    """
    if not isinstance(bars, int) or isinstance(bars, bool) or bars < 1:
        raise ValueError("bars must be a positive integer")
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ValueError("seed must be an integer")
    total_rows = bars * ROWS_PER_BAR
    pattern_count = (bars + BARS_PER_PATTERN - 1) // BARS_PER_PATTERN
    events: list[Event] = []
    for pattern_index in range(pattern_count):
        for ev in compose_section(card, seed, pattern_index):
            global_row = pattern_index * PATTERN_ROWS + ev.row
            if global_row < total_rows:
                events.append(ev._replace(row=global_row))
    events.sort(key=lambda ev: (ev.row, ev.channel, ev.note, ev.sample or 0, ev.volume, ev.effect))
    return Track(
        events=tuple(events),
        bars=bars,
        patterns=pattern_count,
        total_rows=total_rows,
        speed=6,
    )
