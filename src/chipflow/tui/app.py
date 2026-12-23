"""Thin stdlib-curses loop for the live-controls + load-meter TUI."""

from __future__ import annotations

import sys
import time
from typing import Optional

try:  # pragma: no cover - platform independent guard
    import curses
except Exception:  # pragma: no cover
    curses = None  # type: ignore[assignment]

from ..audio.streamer import find_player_commands
from ..composer.arranger import endless_context
from ..i18n import normalize_lang, resolve_lang_for_terminal, t
from ..stylecard import StyleCard
from .meter import MeterModel, MeterSampler
from .playback import TuiPlayback
from .render import render_frame
from .state import (
    KEY_DOWN,
    KEY_ESCAPE,
    KEY_HELP,
    KEY_LEFT,
    KEY_PAGE_DOWN,
    KEY_PAGE_UP,
    KEY_QUIT,
    KEY_RIGHT,
    KEY_UP,
    TuiState,
    handle_key,
    mark_applied,
    update_now_playing,
)


def _is_tty(stream) -> bool:
    try:
        return bool(stream.isatty())
    except Exception:  # noqa: BLE001 - non-file streams are not TTYs
        return False


def draw_frame(stdscr, frame, width: int, height: int, attr_selected: int = 0) -> None:
    """Draw a rendered frame, withholding only the bottom-right terminal cell.

    Curses can fail when writing the last cell of the last row on an exact
    80x24 terminal, so only that one cell is clipped; all other rows keep
    their full width (the worst-case meter line is exactly 80 columns).
    """
    for row, line in enumerate(frame.lines[:height]):
        attr = attr_selected if row == frame.selected_line else 0
        limit = max(0, width - 1) if row == height - 1 else width
        text = line[:limit].rstrip()
        if not text:
            continue
        try:
            stdscr.addstr(row, 0, text, attr)
        except Exception:  # noqa: BLE001 - terminal smaller than the frame
            break


def map_key(code: int) -> Optional[str]:
    """Map a curses/ASCII key code to a logical TUI key string."""
    if code == -1:
        return None
    if curses is not None:
        mapping = {
            curses.KEY_UP: KEY_UP,
            curses.KEY_DOWN: KEY_DOWN,
            curses.KEY_LEFT: KEY_LEFT,
            curses.KEY_RIGHT: KEY_RIGHT,
            curses.KEY_PPAGE: KEY_PAGE_UP,
            curses.KEY_NPAGE: KEY_PAGE_DOWN,
        }
        if code in mapping:
            return mapping[code]
    if code == ord("?"):
        return KEY_HELP
    if code in (ord("q"), ord("Q")):
        return KEY_QUIT
    if code == 27:
        return KEY_ESCAPE
    if code == 3:  # Ctrl+C delivered as a key instead of SIGINT
        return KEY_QUIT
    return None


def run_loop(
    stdscr,
    state: TuiState,
    playback,
    sampler: MeterSampler,
    model: MeterModel,
    lang: str,
    *,
    clock=time.monotonic,
    meter_interval: float = 1.0,
) -> tuple[int, Optional[str]]:
    """Curses main loop; separated so headless tests can inject a fake screen.

    The frame is only redrawn on state changes, meter ticks, key input or
    terminal resizes so an idle TUI does not spend CPU redrawing.
    """
    width = 0
    height = 0
    dirty = True
    next_meter = 0.0
    applied_until: Optional[float] = None
    resize_key = (
        getattr(curses, "KEY_RESIZE", None) if curses is not None else None
    )

    while True:
        now = clock()
        try:
            max_y, max_x = stdscr.getmaxyx()
            new_width = max(1, int(max_x))
            new_height = max(1, int(max_y))
        except Exception:  # noqa: BLE001 - keep the last known size
            new_width = width or 80
            new_height = height or 24
        if (new_width, new_height) != (width, height):
            width = new_width
            height = new_height
            dirty = True

        try:
            stats = playback.stats()
        except Exception:  # noqa: BLE001
            stats = None
        if stats is not None:
            applied = getattr(stats, "applied_card", None)
            version = getattr(stats, "card_version", 0)
            if applied is not None and (
                version > state.applied_version
                or (version == state.applied_version and applied != state.card)
            ):
                if applied != state.card:
                    changed = mark_applied(state, applied)
                    dirty = True
                    if changed:
                        applied_until = now + 4.0
                elif state.pending_card == applied:
                    state.pending_card = None
                    dirty = True
                if version != state.applied_version:
                    state.applied_version = version
                    dirty = True
            if version < state.applied_version:
                # Defensive: a fresh streamer attempt must not leave the UI
                # version ahead of the producer (controller keeps versions
                # monotonic across attempts, so this should be rare).
                state.applied_version = version
                dirty = True
            section = getattr(stats, "now_playing_section", None)
            energy = getattr(stats, "now_playing_energy", None)
            old_section = state.section_name
            old_energy = state.energy
            if section or energy is not None:
                update_now_playing(state, section, energy)
            if state.section_name != old_section or state.energy != old_energy:
                dirty = True

        if applied_until is not None and now >= applied_until:
            if state.status_message is not None:
                state.status_message = None
                dirty = True
            applied_until = None

        if now >= next_meter:
            try:
                sample = sampler.read(stats, playback.player_running)
                state.meter = model.update(now, sample)
            except Exception:  # noqa: BLE001 - measurement failure -> n/a
                state.meter = None
            next_meter = now + meter_interval
            dirty = True

        if dirty:
            frame = render_frame(state, lang, width=width, height=height)
            try:
                stdscr.erase()
            except Exception:  # noqa: BLE001
                pass
            attr_selected = (
                (curses.A_REVERSE | curses.A_BOLD) if curses is not None else 0
            )
            draw_frame(stdscr, frame, width, height, attr_selected)
            try:
                stdscr.refresh()
            except Exception:  # noqa: BLE001
                pass
            dirty = False

        if playback.finished:
            outcome, message = playback.result()
            if outcome in ("ok", "stopped"):
                return 0, None
            if outcome == "interrupt":
                return 130, None
            return 1, message

        try:
            code = stdscr.getch()
        except KeyboardInterrupt:
            raise
        except Exception:  # noqa: BLE001
            code = -1
        if resize_key is not None and code == resize_key:
            dirty = True
            continue
        if code != -1:
            key = map_key(code)
            if key is not None:
                result = handle_key(state, key)
                if result.changed or result.pending_changed:
                    dirty = True
                if result.pending_changed:
                    if state.pending_card is not None:
                        playback.request_card(state.pending_card)
                    else:
                        playback.cancel_pending_card()
                if result.quit:
                    return 0, None


def _curses_main(stdscr, state, playback, sampler, model, lang):
    window_encoding = getattr(stdscr, "encoding", None)
    if window_encoding:
        safe_lang = resolve_lang_for_terminal(
            lang, env={}, encoding=window_encoding
        )
        if safe_lang != lang:
            lang = safe_lang
            state.lang = safe_lang
            set_lang = getattr(playback, "set_lang", None)
            if callable(set_lang):
                set_lang(safe_lang)
    try:
        curses.curs_set(0)
    except Exception:  # noqa: BLE001 - cursor hiding is best-effort
        pass
    try:
        stdscr.keypad(True)
        stdscr.timeout(50)
    except Exception:  # noqa: BLE001
        pass
    return run_loop(stdscr, state, playback, sampler, model, lang)


def run_tui(card: StyleCard, seed: int, lang: str) -> int:
    """Entry point for ``./chipflow tui``; returns process exit code."""
    lang = normalize_lang(lang)
    lang = resolve_lang_for_terminal(lang)
    if not _is_tty(sys.stdin) or not _is_tty(sys.stdout):
        print(t(lang, "error_not_a_tty"), file=sys.stderr)
        return 1
    if curses is None:
        print(
            t(
                lang,
                "error_curses_unavailable",
                detail=t(lang, "error_curses_import_failed"),
            ),
            file=sys.stderr,
        )
        return 1
    commands = find_player_commands()
    if not commands:
        print(t(lang, "error_no_player"), file=sys.stderr)
        return 1

    context = endless_context(card, seed, 0)
    state = TuiState(
        card=card,
        lang=lang,
        section_name=context.section_name,
        energy=context.energy,
    )
    sampler = MeterSampler()
    sampler.prime()
    model = MeterModel()
    playback = TuiPlayback(commands, card, seed, lang)
    exit_code = 1
    error_message: Optional[str] = None
    try:
        playback.start()
        try:
            exit_code, error_message = curses.wrapper(
                lambda stdscr: _curses_main(
                    stdscr, state, playback, sampler, model, lang
                )
            )
        except KeyboardInterrupt:
            exit_code, error_message = 130, None
        except Exception as exc:  # noqa: BLE001 - never print a TUI traceback
            exit_code = 1
            error_message = t(
                lang,
                "error_unexpected",
                detail=str(exc) or type(exc).__name__,
            )
    finally:
        stopped = playback.stop()
    if stopped is False and error_message is None:
        error_message = t(lang, "error_playback_stop_timeout")
        if exit_code == 0:
            exit_code = 1
    if error_message:
        print(t(lang, "error_prefix", message=error_message), file=sys.stderr)
    return exit_code
