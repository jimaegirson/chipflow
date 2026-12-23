"""Keys, scales, chords, progressions and note-name helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

from ..stylecard import (
    KEY_PITCH_CLASSES,
    SCALE_INTERVALS,
    SUPPORTED_PROGRESSION_SYMBOLS,
    StyleCard,
    StyleCardError,
)

NOTE_PC_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")

# Roman numeral -> (scale degree 1..7, chord intervals in semitones).
# Only the vocabulary used by the presets (plus 'none' handled by callers) is
# implemented currently; anything else fails fast during validation.
CHORD_SPECS: dict[str, tuple[int, tuple[int, ...]]] = {
    "I": (1, (0, 4, 7)),
    "ii": (2, (0, 3, 7)),
    "IV": (4, (0, 4, 7)),
    "V": (5, (0, 4, 7)),
    "vi": (6, (0, 3, 7)),
    "i": (1, (0, 3, 7)),
    "III": (3, (0, 4, 7)),
    "VI": (6, (0, 4, 7)),
    "VII": (7, (0, 4, 7)),
    "iv": (4, (0, 3, 7)),
    "V7": (5, (0, 4, 7, 10)),
}

MIDI_MIN = 12  # C-0
MIDI_MAX = 83  # B-5


def tonic_pc(card: StyleCard) -> int:
    return KEY_PITCH_CLASSES[card.key]


def scale_intervals(card: StyleCard) -> tuple[int, ...]:
    return SCALE_INTERVALS[card.scale]


def note_name(midi: int) -> str:
    """Convert MIDI note number to ProTracker name (C-4, C#4, ...)."""
    midi = int(midi)
    if not MIDI_MIN <= midi <= MIDI_MAX:
        raise ValueError(f"MIDI note {midi} outside ProTracker range C-0..B-5")
    octave = midi // 12 - 1
    pc_name = NOTE_PC_NAMES[midi % 12]
    if len(pc_name) == 1:
        return f"{pc_name}-{octave}"
    return f"{pc_name}{octave}"


def note_to_midi(name: str) -> int:
    """Parse a ProTracker note name (C-4, C#4) to MIDI (C-4 = 60)."""
    if not isinstance(name, str) or len(name) != 3:
        raise ValueError(f"invalid note name {name!r}")
    letter = name[0].upper()
    if letter not in "ABCDEFG":
        raise ValueError(f"invalid note name {name!r}")
    if name[1] == "-":
        accidental = 0
    elif name[1] == "#":
        accidental = 1
    else:
        raise ValueError(f"invalid note name {name!r}")
    octave_text = name[2]
    if not octave_text.isdigit():
        raise ValueError(f"invalid note name {name!r}")
    octave = int(octave_text)
    pc = (NOTE_PC_NAMES.index(letter) + accidental) % 12
    midi = 12 * (octave + 1) + pc
    if not MIDI_MIN <= midi <= MIDI_MAX:
        raise ValueError(f"note {name!r} outside ProTracker range C-0..B-5")
    return midi


@dataclass(frozen=True)
class Chord:
    symbol: str
    root_pc: int
    intervals: tuple[int, ...]

    def pitch_classes(self) -> tuple[int, ...]:
        return tuple(sorted({(self.root_pc + interval) % 12 for interval in self.intervals}))

    @property
    def third_interval(self) -> int:
        return self.intervals[1]

    @property
    def fifth_interval(self) -> int:
        return self.intervals[2]


class ChordSpan(NamedTuple):
    start_row: int
    end_row: int
    chord: Chord


def parse_chord(symbol: str, card: StyleCard) -> Chord:
    if symbol not in SUPPORTED_PROGRESSION_SYMBOLS or symbol not in CHORD_SPECS:
        raise StyleCardError(
            f"unsupported chord symbol {symbol!r} "
            f"(supported: {', '.join(sorted(SUPPORTED_PROGRESSION_SYMBOLS))})"
        )
    degree, intervals = CHORD_SPECS[symbol]
    scale = scale_intervals(card)
    root_semitone = scale[(degree - 1) % len(scale)]
    root_pc = (tonic_pc(card) + root_semitone) % 12
    return Chord(symbol=symbol, root_pc=root_pc, intervals=intervals)


def build_schedule(
    card: StyleCard,
    progression: tuple[str, ...] | list[str],
    total_rows: int = 64,
) -> tuple[ChordSpan, ...]:
    """Distribute a progression's chords across the pattern rows."""
    chords = [parse_chord(symbol, card) for symbol in progression]
    if not chords:
        raise StyleCardError("progression must not be empty")
    n = len(chords)
    spans: list[ChordSpan] = []
    for idx, chord in enumerate(chords):
        start = (idx * total_rows) // n
        end = ((idx + 1) * total_rows) // n
        if end > start:
            spans.append(ChordSpan(start, end, chord))
    return tuple(spans)


def bar_chord_slices(
    schedule: tuple[ChordSpan, ...],
    bars: int = 4,
    rows_per_bar: int = 16,
) -> list[tuple[int, int, int, Chord]]:
    """Return ``(bar, start_row, end_row, chord)`` slices clipped to each bar."""
    result: list[tuple[int, int, int, Chord]] = []
    for bar in range(bars):
        bar_start = bar * rows_per_bar
        bar_end = bar_start + rows_per_bar
        for span in schedule:
            start = max(bar_start, span.start_row)
            end = min(bar_end, span.end_row)
            if end > start:
                result.append((bar, start, end, span.chord))
    return result


def chord_at(schedule: tuple[ChordSpan, ...], row: int) -> Chord:
    for span in schedule:
        if span.start_row <= row < span.end_row:
            return span.chord
    return schedule[-1].chord


def scale_semitones(card: StyleCard, degree: int) -> int:
    """Semitone offset of an arbitrary (possibly negative) scale degree."""
    scale = scale_intervals(card)
    octave, idx = divmod(degree, len(scale))
    return 12 * octave + scale[idx]


def tonic_base_midi(card: StyleCard) -> int:
    """Tonic in octave 4 (C-4..B-4 = 60..71), the lead register anchor."""
    return 60 + tonic_pc(card)


def degree_to_midi(
    card: StyleCard,
    degree: int,
    low: int = 48,
    high: int = MIDI_MAX,
) -> int:
    """Map a scale degree relative to the tonic anchor into a MIDI note."""
    midi = tonic_base_midi(card) + scale_semitones(card, degree)
    while midi > high:
        midi -= 12
    while midi < low:
        midi += 12
    return midi


def max_degree_for(card: StyleCard, high: int = MIDI_MAX) -> int:
    """Largest scale degree that still fits below ``high`` from the anchor."""
    base = tonic_base_midi(card)
    max_degree = 0
    for degree in range(0, 24):
        if base + scale_semitones(card, degree) <= high:
            max_degree = degree
        else:
            break
    return max_degree


def chord_tones_in_range(chord: Chord, low: int, high: int) -> list[int]:
    pcs = set(chord.pitch_classes())
    return [midi for midi in range(max(low, MIDI_MIN), min(high, MIDI_MAX) + 1) if midi % 12 in pcs]


def snap_to_chord(
    midi: int,
    chord: Chord,
    low: int = 48,
    high: int = MIDI_MAX,
) -> int:
    """Return ``midi`` if it is a chord tone, else the closest chord tone."""
    pcs = set(chord.pitch_classes())
    if midi % 12 in pcs and low <= midi <= high:
        return midi
    candidates = chord_tones_in_range(chord, max(low, midi - 12), min(high, midi + 12))
    if not candidates:
        candidates = chord_tones_in_range(chord, low, high)
    if not candidates:
        return midi
    return min(candidates, key=lambda candidate: (abs(candidate - midi), candidate))
