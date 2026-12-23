"""Procedural pattern composer: harmony, bass, melody, drums, arp/chords."""

from .arranger import (
    PATTERN_ROWS,
    SectionContext,
    Track,
    compose_bars,
    compose_endless_pattern,
    compose_section,
    context_for,
    cycle_pattern_count,
    endless_context,
)
from .events import Event

__all__ = [
    "Event",
    "PATTERN_ROWS",
    "SectionContext",
    "Track",
    "compose_bars",
    "compose_endless_pattern",
    "compose_section",
    "context_for",
    "cycle_pattern_count",
    "endless_context",
]
