"""Pure 80x24 frame rendering for the TUI (no curses dependency)."""

from __future__ import annotations

import textwrap
from dataclasses import dataclass

from ..i18n import t
from .meter import format_meter_line, format_warning
from .state import (
    CONTROL_IDS,
    TuiState,
    control_label,
    control_value,
    percent_display,
    scale_display,
    tempo_display,
)

FRAME_WIDTH = 80
FRAME_HEIGHT = 24
ENERGY_BAR_WIDTH = 20


@dataclass(frozen=True)
class Frame:
    """Rendered frame: fixed-size text lines plus optional selected row index."""

    lines: tuple[str, ...]
    selected_line: int | None = None


def ascii_bar(fraction: float, width: int = ENERGY_BAR_WIDTH) -> str:
    """ASCII progress/energy bar using '#' and '-' (never Unicode blocks)."""
    clamped = max(0.0, min(1.0, float(fraction)))
    filled = int(round(clamped * width))
    filled = max(0, min(width, filled))
    return "[" + ("#" * filled) + ("-" * (width - filled)) + "]"


def _rule(width: int) -> str:
    return "-" * width


def _fit_line(line: str, width: int) -> str:
    if width <= 0:
        return ""
    if len(line) > width:
        line = line[:width]
    return line.ljust(width)


def _wrap_indented(text: str, width: int, indent: str = "  ") -> list[str]:
    available = max(1, width - len(indent))
    parts = textwrap.wrap(text, width=available) or [""]
    return [indent + part for part in parts]


def _pad_frame(
    lines: list[str],
    width: int,
    height: int,
    selected_line: int | None,
) -> Frame:
    fitted = [_fit_line(line, width) for line in lines[:height]]
    while len(fitted) < height:
        fitted.append(_fit_line("", width))
    if selected_line is not None and not (0 <= selected_line < height):
        selected_line = None
    return Frame(lines=tuple(fitted), selected_line=selected_line)


def render_size_notice(lang: str, width: int, height: int) -> Frame:
    """Render a short localized notice when the terminal is smaller than 80x24."""
    message = t(lang, "terminal_too_small", width=width, height=height)
    lines = textwrap.wrap(message, width=max(1, width)) or [""]
    return _pad_frame(lines, width, height, None)


def render_help_frame(
    lang: str,
    width: int = FRAME_WIDTH,
    height: int = FRAME_HEIGHT,
) -> Frame:
    lines: list[str] = [
        t(lang, "help_title"),
        _rule(width),
        "",
        t(lang, "help_keys_heading"),
        "  " + t(lang, "help_up_down"),
        "  " + t(lang, "help_left_right"),
        "  " + t(lang, "help_page"),
        "  " + t(lang, "help_escape"),
        "  " + t(lang, "help_help"),
        "  " + t(lang, "help_quit"),
        "",
        t(lang, "help_controls_heading"),
    ]
    for key in (
        "help_tempo_text",
        "help_key_text",
        "help_scale_text",
        "help_complexity_text",
    ):
        lines.extend(_wrap_indented(t(lang, key), width))
    lines.append("")
    lines.extend(_wrap_indented(t(lang, "help_pending_text"), width))
    lines.extend(_wrap_indented(t(lang, "help_meter_text"), width))
    lines.append("  " + t(lang, "help_close_hint"))
    return _pad_frame(lines, width, height, None)


def render_frame(
    state: TuiState,
    lang: str | None = None,
    width: int = FRAME_WIDTH,
    height: int = FRAME_HEIGHT,
) -> Frame:
    """Render the normal TUI screen (or the help screen when open)."""
    active_lang = lang or state.lang
    if width < FRAME_WIDTH or height < FRAME_HEIGHT:
        return render_size_notice(active_lang, width, height)
    if state.help_open:
        return render_help_frame(active_lang, width, height)

    card = state.card  # committed values only in header/Now
    lines: list[str] = [
        t(active_lang, "app_title"),
        _rule(width),
        t(active_lang, "now_heading"),
        t(
            active_lang,
            "now_title_line",
            title_label=t(active_lang, "title_label"),
            title=card.title,
        ),
        t(
            active_lang,
            "now_music_line",
            key_label=t(active_lang, "key_label"),
            key=card.key,
            scale_label=t(active_lang, "scale_label"),
            scale=scale_display(active_lang, card.scale),
            tempo_label=t(active_lang, "tempo_label"),
            tempo=tempo_display(active_lang, card.tempo_bpm),
        ),
        t(
            active_lang,
            "now_section_line",
            section_label=t(active_lang, "section_label"),
            section=state.section_name or "-",
            energy_label=t(active_lang, "energy_label"),
            energy=percent_display(active_lang, state.energy),
            bar=ascii_bar(state.energy),
        ),
        t(
            active_lang,
            "now_channels_line",
            channels_label=t(active_lang, "channels_label"),
            channels=" / ".join(
                role
                for role in (
                    card.channels.get("ch1", ""),
                    card.channels.get("ch2", ""),
                    card.channels.get("ch3", ""),
                    card.channels.get("ch4", ""),
                )
                if role and role != "rest"
            )
            or "-",
        ),
        _rule(width),
        t(active_lang, "controls_heading"),
    ]

    control_start = len(lines)  # line 9
    for index, control in enumerate(CONTROL_IDS):
        marker = ">" if index == state.selected else " "
        label = control_label(active_lang, control)
        committed = control_value(card, control, active_lang)
        pending_value = None
        if state.pending_card is not None:
            pending_display = control_value(state.pending_card, control, active_lang)
            if pending_display != committed:
                pending_value = pending_display
        if pending_value is not None:
            value_text = t(
                active_lang,
                "pending_value",
                old=committed,
                new=pending_value,
                pending_note=t(active_lang, "pending_note"),
            )
        else:
            value_text = committed
            if control == "complexity":
                value_text = f"{committed}  {t(active_lang, 'complexity_hint')}"
        lines.append(f"{marker} {label:<12} {value_text}")

    lines.append(_rule(width))

    status_lines: list[str] = []
    if state.status_message:
        status_lines = textwrap.wrap(
            state.status_message, width=max(1, width - 2)
        )[:2]
    line_status = "  " + status_lines[0] if status_lines else ""
    if len(status_lines) > 1:
        line_pending = "  " + status_lines[1]
    elif state.pending_card is not None:
        line_pending = "  " + t(active_lang, "pending_hint")
    else:
        line_pending = ""
    lines.append(line_status)
    lines.append(line_pending)
    lines.append(_rule(width))

    lines.append(format_meter_line(state.meter, active_lang))
    lines.append(format_warning(state.meter, active_lang))
    lines.append(_rule(width))

    sep = t(active_lang, "hint_separator")
    lines.append(
        sep.join(
            (
                t(active_lang, "hint_select"),
                t(active_lang, "hint_adjust"),
                t(active_lang, "hint_coarse"),
                t(active_lang, "hint_cancel"),
            )
        )
    )
    lines.append(
        sep.join((t(active_lang, "hint_help"), t(active_lang, "hint_quit")))
    )

    selected_line = control_start + state.selected
    return _pad_frame(lines, width, height, selected_line)
