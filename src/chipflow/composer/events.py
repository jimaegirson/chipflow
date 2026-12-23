"""Compact tracker event representation shared by the composer modules.

Event format follows docs/architecture.md: ``(row, channel, note, sample,
volume, effect)``. Channels are numbered 1..4 (matching ``ch1``..``ch4``),
notes are ProTracker names (``C-4``, ``C#4``, ...), percussion tokens
(``k-1``, ``s-1``, ``r-1``, ``h-1``, ``o-1``, ``n-1``) or ``---``. Sample is a
1-based sample-bank index. Volume is 0..100. Effect is a three-character
tracker effect string: ``000`` none, ``0xy`` arpeggio, ``Cxx`` set-volume
metadata (emitted on pad volume-change/cut events). The current mixer takes
volume from the event volume column and only interprets ``0xy``; ``Cxx`` is
metadata and is not parsed as an in-effect set-volume command, and
``Axy``/``Fxx``/``Dxx`` are not implemented yet.
"""

from __future__ import annotations

from typing import Iterable, NamedTuple, Optional


NOTE_OFF = "---"
CUT_EFFECT = "C00"


class Event(NamedTuple):
    row: int
    channel: int
    note: str
    sample: Optional[int]
    volume: int
    effect: str = "000"


def materialize_notes(
    channel: int,
    sample: int,
    notes: Iterable[tuple],
    end_row: int = 64,
) -> list[Event]:
    """Turn pitched/percussion note specs into tracker events plus note cuts.

    Each spec is ``(row, duration_rows, note, volume)`` or
    ``(row, duration_rows, note, volume, effect)``. A cut event is emitted at
    the end of a note when the note is shorter than the gap to the next note on
    the same channel (staccato / rests). Overlapping notes are simply replaced
    by the next note on the monophonic channel.
    """
    specs: list[tuple[int, int, str, int, str]] = []
    for spec in notes:
        if len(spec) == 4:
            row, dur, note, volume = spec
            effect = "000"
        elif len(spec) == 5:
            row, dur, note, volume, effect = spec
        else:
            raise ValueError(f"note spec must have 4 or 5 fields, got {spec!r}")
        if not isinstance(row, int) or not isinstance(dur, int):
            raise ValueError(f"note spec row/duration must be int: {spec!r}")
        if not 0 <= volume <= 100:
            raise ValueError(f"note volume out of range 0..100: {spec!r}")
        if row < 0 or row >= end_row:
            continue
        if dur < 0:
            raise ValueError(f"note duration must be >= 0: {spec!r}")
        specs.append((row, dur, str(note), int(volume), str(effect)))

    specs.sort(key=lambda item: item[0])
    seen_rows: set[int] = set()
    for row, *_ in specs:
        if row in seen_rows:
            raise ValueError(f"multiple note events on channel {channel} row {row}")
        seen_rows.add(row)

    events: list[Event] = []
    for idx, (row, dur, note, volume, effect) in enumerate(specs):
        events.append(Event(row, channel, note, sample, volume, effect))
        cut_row = row + dur
        next_row = specs[idx + 1][0] if idx + 1 < len(specs) else end_row
        if dur > 0 and cut_row < next_row and cut_row < end_row:
            events.append(Event(cut_row, channel, NOTE_OFF, None, 0, CUT_EFFECT))
    return events
