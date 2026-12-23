"""Small Swedish/English string catalogue for the TUI.

The catalogue is the single home for user-facing TUI copy. Both languages must
stay in parity: same keys and same ``str.format`` placeholders. English copy is
ASCII-only so it renders safely under non-UTF-8 locales (for example
``LC_ALL=C``); Swedish copy uses its native letters and is only selected when
the terminal encoding can render it. Locale detection uses the usual POSIX
variables (LC_ALL > LC_MESSAGES > LANG); any value starting with ``sv`` selects
Swedish, everything else English.
"""

from __future__ import annotations

import locale
import os
from typing import Mapping

SUPPORTED_LANGS = ("sv", "en")
DEFAULT_LANG = "en"


STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "app_title": "chipflow - live controls + load meter",
        "now_heading": "NOW",
        "controls_heading": "CONTROLS",
        "title_label": "Title",
        "key_label": "Key",
        "scale_label": "Scale",
        "tempo_label": "Tempo",
        "complexity_label": "Complexity",
        "section_label": "Section",
        "energy_label": "Energy",
        "channels_label": "Channels",
        "now_title_line": "  {title_label}: {title}",
        "now_music_line": "  {key_label}: {key} - {scale_label}: {scale} - {tempo_label}: {tempo}",
        "now_section_line": "  {section_label}: {section} - {energy_label}: {energy} {bar}",
        "now_channels_line": "  {channels_label}: {channels}",
        "tempo_display": "{bpm} BPM",
        "percent_display": "{value}%",
        "pending_value": "{old} -> {new} - {pending_note}",
        "pending_note": "pending, next pattern",
        "pending_hint": "Changes apply at the next pattern boundary.",
        "complexity_hint": "base density, varies by section",
        "scale_major": "Major",
        "scale_minor": "Minor",
        "scale_dorian": "Dorian",
        "applied_status": "Applied: {changes}",
        "change_tempo": "Tempo {old} -> {new}",
        "change_key": "Key {old} -> {new}",
        "change_scale": "Scale {old} -> {new}",
        "change_complexity": "Complexity {old} -> {new}",
        "change_separator": ", ",
        "meter_line": "Meter Engine {engine} (1 core) - System {system} - RAM {ram} - Audio {audio}",
        "meter_line_with_mix": "Meter Engine {engine} (1 core) - System {system} - RAM {ram} - Audio {audio} - Mix {mix}",
        "meter_unavailable": "Meter n/a",
        "not_available": "n/a",
        "ram_display": "{mb} MB",
        "audio_display": "{queued}/{capacity}",
        "mix_display": "{ms} ms",
        "warning_prefix": "Warning: {warning}",
        "warning_player_stopped": "player stopped",
        "warning_producer_late": "producer late",
        "warning_engine_budget": "engine over budget (>30% of 1 core, sustained)",
        "warning_ram_budget": "RAM over budget (>=900 MB, sustained)",
        "warning_system_cpu": "system CPU >=90% (sustained)",
        "help_title": "Help - live controls & load meter",
        "help_keys_heading": "Keys",
        "help_up_down": "Up/Down  Select control",
        "help_left_right": "Left/Right  Adjust selected control",
        "help_page": "PgUp/PgDn  Coarse adjust",
        "help_escape": "Esc  Cancel pending edits",
        "help_help": "?  Toggle this help",
        "help_quit": "q / Ctrl+C  Quit and stop playback",
        "help_controls_heading": "Controls",
        "help_tempo_text": "Tempo: 50-200 BPM, step 1, coarse 5 (clamped).",
        "help_key_text": "Key: 12 pitch classes C..B (wraps).",
        "help_scale_text": "Scale: cycles Major, Minor, Dorian.",
        "help_complexity_text": "Complexity: base density 0-100%, step 5%, coarse 10%.",
        "help_pending_text": "Edits are pending and apply at the next 4-bar pattern boundary; queued old patterns are flushed.",
        "help_meter_text": "Meter 1 Hz: engine CPU (1 core), system CPU, RAM, audio queue/mix. Warnings: >30% engine CPU, >=900 MB RAM, >=90% system CPU; 5 s over / 10 s under thresholds (~3 s CPU avg); producer-late clears after 10 s without new waits.",
        "help_close_hint": "Press ? or Esc to close help.",
        "hint_select": "Up/Down select",
        "hint_adjust": "Left/Right adjust",
        "hint_coarse": "PgUp/PgDn coarse",
        "hint_cancel": "Esc cancel",
        "hint_help": "? help",
        "hint_quit": "q quit",
        "hint_separator": " | ",
        "terminal_too_small": "Terminal must be at least 80x24 (now {width}x{height}); press q to quit",
        "error_not_a_tty": "chipflow: error: tui requires an interactive terminal (stdin and stdout must be a TTY)",
        "error_no_player": "chipflow: error: tui needs 'pw-cat' or 'aplay' on PATH",
        "error_prefix": "chipflow: error: {message}",
        "error_curses_unavailable": "chipflow: error: curses is unavailable: {detail}",
        "error_curses_import_failed": "import failed",
        "error_unknown_preset": "unknown preset {preset!r} (available: {available})",
        "error_playback_stop_timeout": "playback did not stop cleanly",
        "error_player_start": "could not start {label}: {detail}",
        "error_player_stdin": "{label} stdin pipe is unavailable",
        "error_player_early_exit": "{label} exited with status {status} before any PCM was written",
        "error_player_early_write": "{label} failed before any PCM was written: {detail}",
        "error_player_mid_exit": "{label} exited with status {status} mid-stream; cannot resume gaplessly",
        "error_player_mid_write": "{label} failed mid-stream: {detail}; cannot resume gaplessly",
        "error_player_exit": "{label} exited with status {status}",
        "error_no_player_command": "could not start audio player: {failures}",
        "error_unexpected": "unexpected error: {detail}",
    },
    "sv": {
        "app_title": "chipflow · livekontroller + lastmätare",
        "now_heading": "NU",
        "controls_heading": "KONTROLLER",
        "title_label": "Titel",
        "key_label": "Tonart",
        "scale_label": "Skala",
        "tempo_label": "Tempo",
        "complexity_label": "Komplexitet",
        "section_label": "Sektion",
        "energy_label": "Energi",
        "channels_label": "Kanaler",
        "now_title_line": "  {title_label}: {title}",
        "now_music_line": "  {key_label}: {key} · {scale_label}: {scale} · {tempo_label}: {tempo}",
        "now_section_line": "  {section_label}: {section} · {energy_label}: {energy} {bar}",
        "now_channels_line": "  {channels_label}: {channels}",
        "tempo_display": "{bpm} BPM",
        "percent_display": "{value}%",
        "pending_value": "{old} → {new} · {pending_note}",
        "pending_note": "väntar, nästa mönster",
        "pending_hint": "Ändringar tillämpas vid nästa mönstergräns.",
        "complexity_hint": "grunddensitet, varierar per sektion",
        "scale_major": "Dur",
        "scale_minor": "Moll",
        "scale_dorian": "Dorisk",
        "applied_status": "Tillämpat: {changes}",
        "change_tempo": "Tempo {old} → {new}",
        "change_key": "Tonart {old} → {new}",
        "change_scale": "Skala {old} → {new}",
        "change_complexity": "Komplexitet {old} → {new}",
        "change_separator": ", ",
        "meter_line": "Mätare Motor {engine} (1 kärna) · System {system} · RAM {ram} · Ljud {audio}",
        "meter_line_with_mix": "Mätare Motor {engine} (1 kärna) · System {system} · RAM {ram} · Ljud {audio} · Mix {mix}",
        "meter_unavailable": "Mätare n/a",
        "not_available": "n/a",
        "ram_display": "{mb} MB",
        "audio_display": "{queued}/{capacity}",
        "mix_display": "{ms} ms",
        "warning_prefix": "Varning: {warning}",
        "warning_player_stopped": "spelaren stoppad",
        "warning_producer_late": "producenten är sen",
        "warning_engine_budget": "motorn över budget (>30 % av 1 kärna, ihållande)",
        "warning_ram_budget": "RAM över budget (>=900 MB, ihållande)",
        "warning_system_cpu": "system-CPU >=90 % (ihållande)",
        "help_title": "Hjälp — livekontroller & lastmätare",
        "help_keys_heading": "Tangenter",
        "help_up_down": "↑/↓  Välj kontroll",
        "help_left_right": "←/→  Justera vald kontroll",
        "help_page": "PgUp/PgDn  Grovjustera",
        "help_escape": "Esc  Avbryt väntande ändringar",
        "help_help": "?  Växla denna hjälp",
        "help_quit": "q / Ctrl+C  Avsluta och stoppa uppspelningen",
        "help_controls_heading": "Kontroller",
        "help_tempo_text": "Tempo: 50–200 BPM, steg 1, grovsteg 5 (begränsat).",
        "help_key_text": "Tonart: 12 halvtoner C…B (rullar runt).",
        "help_scale_text": "Skala: växlar Dur, Moll, Dorisk.",
        "help_complexity_text": "Komplexitet: grunddensitet 0–100%, steg 5%, grovsteg 10%.",
        "help_pending_text": "Ändringar väntar och tillämpas vid nästa 4-taktsmönstergräns; köade gamla mönster kastas.",
        "help_meter_text": "Mätare 1 Hz: processens CPU på en kärna, system-CPU, RAM, ljudkö/mix. Gränser: >30 % motor-CPU, >=900 MB RAM, >=90 % system-CPU; 5 s över / 10 s under trösklar (~3 s CPU-medel); producent-sen rensas efter 10 s utan nya väntor.",
        "help_close_hint": "Tryck ? eller Esc för att stänga hjälpen.",
        "hint_select": "↑/↓ välj",
        "hint_adjust": "←/→ justera",
        "hint_coarse": "PgUp/PgDn grovsteg",
        "hint_cancel": "Esc avbryt",
        "hint_help": "? hjälp",
        "hint_quit": "q avsluta",
        "hint_separator": " · ",
        "terminal_too_small": "Terminalen måste vara minst 80x24 (nu {width}x{height}); tryck q för att avsluta",
        "error_not_a_tty": "chipflow: fel: tui kräver en interaktiv terminal (stdin och stdout måste vara en TTY)",
        "error_no_player": "chipflow: fel: tui behöver 'pw-cat' eller 'aplay' i PATH",
        "error_prefix": "chipflow: fel: {message}",
        "error_curses_unavailable": "chipflow: fel: curses är inte tillgängligt: {detail}",
        "error_curses_import_failed": "importen misslyckades",
        "error_unknown_preset": "okänd preset {preset!r} (tillgängliga: {available})",
        "error_playback_stop_timeout": "uppspelningen stoppades inte rent",
        "error_player_start": "kunde inte starta {label}: {detail}",
        "error_player_stdin": "{label} saknar stdin-rör",
        "error_player_early_exit": "{label} avslutades med status {status} innan någon PCM skrevs",
        "error_player_early_write": "{label} misslyckades innan någon PCM skrevs: {detail}",
        "error_player_mid_exit": "{label} avslutades med status {status} mitt i strömmen; kan inte återuppta sömlöst",
        "error_player_mid_write": "{label} misslyckades mitt i strömmen: {detail}; kan inte återuppta sömlöst",
        "error_player_exit": "{label} avslutades med status {status}",
        "error_no_player_command": "kunde inte starta ljudspelaren: {failures}",
        "error_unexpected": "oväntat fel: {detail}",
    },
}


def normalize_lang(value: str | None) -> str:
    """Validate/convert an explicit language code (``sv`` or ``en``)."""
    if value is None:
        return DEFAULT_LANG
    normalized = str(value).strip().lower()
    if normalized not in SUPPORTED_LANGS:
        raise ValueError(f"unsupported language {value!r} (use sv or en)")
    return normalized


def detect_lang(env: Mapping[str, str] | None = None) -> str:
    """Detect TUI language from LC_ALL/LC_MESSAGES/LANG.

    The first non-empty variable wins. A locale starting with ``sv`` selects
    Swedish; any other explicit locale selects English; with no locale set the
    default is English.
    """
    source = os.environ if env is None else env
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = source.get(name)
        if not value:
            continue
        normalized = str(value).strip().lower()
        if normalized.startswith("sv"):
            return "sv"
        return "en"
    return DEFAULT_LANG


def preferred_encoding() -> str:
    """Best-effort terminal/stdout encoding for language fallback decisions."""
    try:
        encoding = locale.getpreferredencoding(False)
    except Exception:  # noqa: BLE001 - missing locale info -> ASCII default
        encoding = None
    return encoding or "ascii"


def can_encode_lang(lang: str, encoding: str | None) -> bool:
    """Return True when every catalogue string for ``lang`` encodes safely."""
    catalog = STRINGS.get(lang)
    if catalog is None:
        return False
    if encoding is None:
        return True
    try:
        for value in catalog.values():
            value.encode(encoding)
    except (LookupError, UnicodeEncodeError):
        return False
    return True


def resolve_lang_for_terminal(
    lang: str,
    *,
    env: Mapping[str, str] | None = None,
    encoding: str | None = None,
) -> str:
    """Return a UI language that can be safely rendered by this terminal.

    English copy is ASCII-only and always safe. Swedish is kept only when the
    terminal encoding can encode the whole Swedish catalogue and the locale
    environment looks UTF-8 capable; otherwise it falls back to English so the
    curses screen never breaks mid-frame on a non-UTF-8 terminal.
    """
    normalized = normalize_lang(lang)
    if normalized != "sv":
        return normalized
    effective_encoding = preferred_encoding() if encoding is None else encoding
    if effective_encoding and not can_encode_lang("sv", effective_encoding):
        return "en"
    source = os.environ if env is None else env
    # POSIX precedence for character encoding: LC_ALL > LC_CTYPE > LANG.
    active_locale = ""
    for name in ("LC_ALL", "LC_CTYPE", "LANG"):
        value = source.get(name)
        if value:
            active_locale = str(value).strip()
            break
    if active_locale and "utf" not in active_locale.lower():
        return "en"
    return "sv"


def t(lang: str, name: str, **kwargs) -> str:
    """Translate string ``name`` for ``lang`` and format placeholders."""
    catalog = STRINGS.get(lang)
    if catalog is None:
        raise ValueError(f"unsupported language {lang!r}")
    template = catalog[name]
    if kwargs:
        return template.format(**kwargs)
    return template
