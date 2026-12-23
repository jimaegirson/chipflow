"""Testable non-curses TUI control/pending/applied state layer.

The state layer owns the committed style card, the pending edit copy and all
keyboard semantics. Rendering and the curses loop are separate thin layers.
Pending edits are always validated as full style cards via the existing
``stylecard`` rules; the header shows committed values only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ..i18n import normalize_lang, t
from ..stylecard import (
    DENSITY_MAX,
    DENSITY_MIN,
    KEY_PITCH_CLASSES,
    SCALE_INTERVALS,
    TEMPO_MAX,
    TEMPO_MIN,
    StyleCard,
    card_with,
    stylecard_to_dict,
)
from .meter import MeterSnapshot

CONTROL_IDS = ("tempo", "key", "scale", "complexity")

TEMPO_STEP = 1
TEMPO_COARSE = 5

PITCH_CLASSES = tuple(KEY_PITCH_CLASSES.keys())

SUPPORTED_SCALES = tuple(SCALE_INTERVALS.keys())

DENSITY_STEP = 0.05
DENSITY_COARSE = 0.10

PENDING_SOURCE_SUFFIX = " (tui pending)"

KEY_UP = "up"
KEY_DOWN = "down"
KEY_LEFT = "left"
KEY_RIGHT = "right"
KEY_PAGE_UP = "page_up"
KEY_PAGE_DOWN = "page_down"
KEY_ESCAPE = "escape"
KEY_HELP = "help"
KEY_QUIT = "quit"

_CONTROL_LABEL_KEYS = {
    "tempo": "tempo_label",
    "key": "key_label",
    "scale": "scale_label",
    "complexity": "complexity_label",
}


@dataclass(frozen=True)
class KeyResult:
    """Outcome flags from one logical key press."""

    handled: bool = False
    quit: bool = False
    changed: bool = False
    pending_changed: bool = False


@dataclass
class TuiState:
    card: StyleCard
    lang: str = "en"
    pending_card: Optional[StyleCard] = None
    selected: int = 0
    help_open: bool = False
    status_message: Optional[str] = None
    section_name: str = ""
    energy: float = 0.0
    meter: Optional[MeterSnapshot] = None
    applied_version: int = 0

    def __post_init__(self) -> None:
        self.lang = normalize_lang(self.lang)
        self.selected = int(self.selected) % len(CONTROL_IDS)

    # ------------------------------------------------------------------
    # Display helpers (localized)
    # ------------------------------------------------------------------
    @property
    def selected_control(self) -> str:
        return CONTROL_IDS[self.selected]


def scale_display(lang: str, scale: str) -> str:
    if scale in SUPPORTED_SCALES:
        return t(lang, f"scale_{scale}")
    return scale


def tempo_display(lang: str, bpm: int) -> str:
    return t(lang, "tempo_display", bpm=bpm)


def percent_display(lang: str, fraction: float) -> str:
    percent = int(round(max(0.0, min(1.0, fraction)) * 100))
    return t(lang, "percent_display", value=percent)


def control_label(lang: str, control: str) -> str:
    if control not in _CONTROL_LABEL_KEYS:
        raise ValueError(f"unknown control {control!r}")
    return t(lang, _CONTROL_LABEL_KEYS[control])


def control_value(card: StyleCard, control: str, lang: str) -> str:
    if control == "tempo":
        return tempo_display(lang, card.tempo_bpm)
    if control == "key":
        return card.key
    if control == "scale":
        return scale_display(lang, card.scale)
    if control == "complexity":
        return percent_display(lang, card.feel.density)
    raise ValueError(f"unknown control {control!r}")


def describe_card_changes(old: StyleCard, new: StyleCard, lang: str) -> str:
    """Localized summary of changed controls between two cards."""
    parts: list[str] = []
    if old.tempo_bpm != new.tempo_bpm:
        parts.append(
            t(
                lang,
                "change_tempo",
                old=tempo_display(lang, old.tempo_bpm),
                new=tempo_display(lang, new.tempo_bpm),
            )
        )
    if old.key != new.key:
        parts.append(t(lang, "change_key", old=old.key, new=new.key))
    if old.scale != new.scale:
        parts.append(
            t(
                lang,
                "change_scale",
                old=scale_display(lang, old.scale),
                new=scale_display(lang, new.scale),
            )
        )
    if old.feel.density != new.feel.density:
        parts.append(
            t(
                lang,
                "change_complexity",
                old=percent_display(lang, old.feel.density),
                new=percent_display(lang, new.feel.density),
            )
        )
    return t(lang, "change_separator").join(parts)


# ---------------------------------------------------------------------------
# Pending edit operations
# ---------------------------------------------------------------------------


def _changes_for_value(control: str, value) -> dict:
    if control == "tempo":
        return {"tempo_bpm": value}
    if control == "key":
        return {"key": value}
    if control == "scale":
        return {"scale": value}
    if control == "complexity":
        return {"feel": {"density": value}}
    raise ValueError(f"unknown control {control!r}")


def _pending_source_label(source: str) -> str:
    base = source
    while base.endswith(PENDING_SOURCE_SUFFIX):
        base = base[: -len(PENDING_SOURCE_SUFFIX)]
    return base + PENDING_SOURCE_SUFFIX


def set_control_value(state: TuiState, control: str, value) -> bool:
    """Set a control value in the pending card, validating via stylecard.

    Invalid edits raise ``StyleCardError`` and leave state untouched.
    Returns True when the pending card changed.
    """
    changes = _changes_for_value(control, value)
    base = state.pending_card if state.pending_card is not None else state.card
    validated = card_with(
        base, changes, source=_pending_source_label(state.card.source)
    )
    if stylecard_to_dict(validated) == stylecard_to_dict(state.card):
        new_pending = None
    else:
        new_pending = validated
    before = state.pending_card
    if (
        new_pending is before
        or (
            new_pending is not None
            and before is not None
            and stylecard_to_dict(new_pending) == stylecard_to_dict(before)
        )
    ):
        return False
    if new_pending is None and before is None:
        return False
    state.pending_card = new_pending
    state.status_message = None
    return True


def adjust_control(
    state: TuiState,
    control: str,
    direction: int,
    *,
    coarse: bool = False,
) -> bool:
    """Adjust ``control`` by one step/coarse step into the pending card."""
    if control not in CONTROL_IDS:
        raise ValueError(f"unknown control {control!r}")
    if not isinstance(direction, int) or isinstance(direction, bool):
        raise TypeError("direction must be an integer")
    if direction == 0:
        return False
    base = state.pending_card if state.pending_card is not None else state.card
    if control == "tempo":
        step = TEMPO_COARSE if coarse else TEMPO_STEP
        value = max(TEMPO_MIN, min(TEMPO_MAX, base.tempo_bpm + direction * step))
    elif control == "key":
        index = PITCH_CLASSES.index(base.key)
        value = PITCH_CLASSES[(index + direction) % len(PITCH_CLASSES)]
    elif control == "scale":
        index = SUPPORTED_SCALES.index(base.scale)
        value = SUPPORTED_SCALES[(index + direction) % len(SUPPORTED_SCALES)]
    else:  # complexity
        step = DENSITY_COARSE if coarse else DENSITY_STEP
        raw = base.feel.density + direction * step
        value = round(max(DENSITY_MIN, min(DENSITY_MAX, raw)), 2)
    return set_control_value(state, control, value)


def cancel_pending(state: TuiState) -> bool:
    """Discard all pending edits; returns True if anything was pending."""
    if state.pending_card is None:
        return False
    state.pending_card = None
    return True


# ---------------------------------------------------------------------------
# Applied / now-playing updates
# ---------------------------------------------------------------------------


def mark_applied(state: TuiState, new_card: StyleCard) -> bool:
    """Commit an applied card from the streamer and set the status message."""
    if not isinstance(new_card, StyleCard):
        raise TypeError(f"expected StyleCard, got {type(new_card).__name__}")
    old_card = state.card
    summary = describe_card_changes(old_card, new_card, state.lang)
    state.card = new_card
    if state.pending_card == new_card:
        state.pending_card = None
    if not summary:
        return False
    state.status_message = t(state.lang, "applied_status", changes=summary)
    return True


def update_now_playing(
    state: TuiState,
    section_name: Optional[str],
    energy: Optional[float],
) -> None:
    if section_name:
        state.section_name = section_name
    if energy is not None:
        state.energy = max(0.0, min(1.0, float(energy)))


# ---------------------------------------------------------------------------
# Keyboard handling
# ---------------------------------------------------------------------------


def handle_key(state: TuiState, key: str) -> KeyResult:
    """Handle one logical key press; returns KeyResult flags."""
    if key == KEY_QUIT:
        return KeyResult(handled=True, quit=True)
    if state.help_open:
        if key in (KEY_HELP, KEY_ESCAPE):
            state.help_open = False
            return KeyResult(handled=True, changed=True)
        return KeyResult(handled=False)
    if key == KEY_HELP:
        state.help_open = True
        return KeyResult(handled=True, changed=True)
    if key in (KEY_UP, KEY_DOWN):
        delta = -1 if key == KEY_UP else 1
        state.selected = (state.selected + delta) % len(CONTROL_IDS)
        return KeyResult(handled=True, changed=True)
    if key in (KEY_LEFT, KEY_RIGHT, KEY_PAGE_UP, KEY_PAGE_DOWN):
        direction = -1 if key in (KEY_LEFT, KEY_PAGE_UP) else 1
        coarse = key in (KEY_PAGE_UP, KEY_PAGE_DOWN)
        pending_changed = adjust_control(
            state, state.selected_control, direction, coarse=coarse
        )
        return KeyResult(
            handled=True,
            changed=pending_changed,
            pending_changed=pending_changed,
        )
    if key == KEY_ESCAPE:
        cancelled = cancel_pending(state)
        return KeyResult(handled=True, changed=cancelled, pending_changed=cancelled)
    return KeyResult()
