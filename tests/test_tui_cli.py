import contextlib
import io
import os
import sys
import threading
import time
import unittest
from unittest import mock

import curses

from chipflow.__main__ import main
from chipflow.audio.streamer import PatternChunk, StreamStats
from chipflow.stylecard import card_with, load_preset
from chipflow.tui.app import map_key, run_loop, run_tui
from chipflow.tui.meter import MeterModel, MeterSampler
from chipflow.tui.playback import TuiPlayback
from chipflow.tui.state import (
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
)


class FakeStream:
    def __init__(self, tty):
        self._tty = tty

    def isatty(self):
        return self._tty


class FakeScreen:
    def __init__(self, keys, width=80, height=24):
        self.keys = list(keys)
        self.width = width
        self.height = height
        self.current = []
        self.drawn = []

    def getmaxyx(self):
        return (self.height, self.width)

    def erase(self):
        self.current = []

    def addstr(self, row, col, text, attr=0):
        self.current.append((row, col, text, attr))

    def refresh(self):
        self.drawn.append(list(self.current))

    def getch(self):
        if self.keys:
            return self.keys.pop(0)
        return ord("q")


class FakePlayback:
    def __init__(self, stats=None):
        self.finished = False
        self.player_running = True
        self.snapshot = stats
        self.requested = []
        self.cancelled = 0

    def stats(self):
        return self.snapshot

    def result(self):
        return ("stopped", "")

    def request_card(self, card):
        self.requested.append(card)

    def cancel_pending_card(self):
        self.cancelled += 1


class FakeStdin:
    def __init__(self, proc=None, fail_write=None):
        self.data = bytearray()
        self.closed = False
        self.proc = proc
        self.after_write = None
        self.fail_write = fail_write
        self.write_count = 0

    def write(self, chunk):
        if self.closed:
            raise BrokenPipeError("closed pipe")
        if self.fail_write is not None:
            raise self.fail_write
        self.data.extend(chunk)
        self.write_count += 1
        if self.after_write is not None:
            self.after_write(self.write_count)
        return len(chunk)

    def flush(self):
        pass

    def close(self):
        self.closed = True


class FakeProcess:
    def __init__(self, returncode=0, running=True, exit_after_writes=None, fail_write=None):
        self.stdin = FakeStdin(self, fail_write)
        self.returncode = returncode
        self.running = running
        self.terminated = False
        self.killed = False
        if exit_after_writes is not None:

            def after_write(count):
                if count >= exit_after_writes:
                    self.running = False

            self.stdin.after_write = after_write

    def poll(self):
        return None if self.running else self.returncode

    def wait(self, timeout=None):
        self.running = False
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.running = False
        if not self.stdin.closed:
            self.stdin.close()

    def kill(self):
        self.killed = True
        self.running = False


class FakePlaybackSource:
    def __init__(self, card, seed):
        self._card = card
        self._seed = seed

    @property
    def card(self):
        return self._card

    def set_card(self, card):
        self._card = card

    def build(self, index):
        time.sleep(0.001)
        return PatternChunk(
            data=f"{self._card.tempo_bpm}:{index}".encode("ascii"),
            section_name="A",
            energy=0.5,
        )


@contextlib.contextmanager
def utf8_swedish_locale():
    """Pin a UTF-8 Swedish env/encoding so sv tests ignore the host locale."""
    with mock.patch.dict(
        os.environ,
        {
            "LC_ALL": "sv_SE.UTF-8",
            "LC_MESSAGES": "sv_SE.UTF-8",
            "LANG": "sv_SE.UTF-8",
        },
    ):
        with mock.patch("chipflow.i18n.preferred_encoding", return_value="utf-8"):
            yield


class CliTuiTests(unittest.TestCase):
    def test_tui_non_tty_is_clear_error_without_traceback(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(["tui", "--preset", "lofi-coding", "--lang", "en"])
        self.assertNotEqual(code, 0)
        message = stderr.getvalue()
        self.assertIn("interactive terminal", message)
        self.assertNotIn("Traceback", message)

    def test_tui_non_tty_swedish_error(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with utf8_swedish_locale():
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = main(["tui", "--preset", "lofi-coding", "--lang", "sv"])
        self.assertNotEqual(code, 0)
        self.assertIn("interaktiv terminal", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_run_tui_rejects_either_stream_not_being_tty(self):
        card = load_preset("lofi-coding")
        for stdin_tty, stdout_tty in ((False, True), (True, False), (False, False)):
            with self.subTest(stdin_tty=stdin_tty, stdout_tty=stdout_tty):
                stderr = io.StringIO()
                with mock.patch.object(sys, "stdin", FakeStream(stdin_tty)):
                    with mock.patch.object(sys, "stdout", FakeStream(stdout_tty)):
                        with contextlib.redirect_stderr(stderr):
                            code = run_tui(card, 1, "en")
                self.assertEqual(code, 1)
                self.assertIn("interactive terminal", stderr.getvalue())
                self.assertNotIn("Traceback", stderr.getvalue())

    def test_tui_unknown_preset_is_clear_error(self):
        stderr = io.StringIO()
        with utf8_swedish_locale():
            with contextlib.redirect_stderr(stderr):
                code = main(["tui", "--preset", "no-such-preset", "--lang", "sv"])
        self.assertNotEqual(code, 0)
        self.assertIn("okänd preset", stderr.getvalue())
        self.assertIn("no-such-preset", stderr.getvalue())
        self.assertIn("tillgängliga", stderr.getvalue())
        self.assertNotIn("unknown preset", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())

        en_stderr = io.StringIO()
        with contextlib.redirect_stderr(en_stderr):
            code = main(["tui", "--preset", "no-such-preset", "--lang", "en"])
        self.assertNotEqual(code, 0)
        self.assertIn("unknown preset", en_stderr.getvalue())
        self.assertNotIn("Traceback", en_stderr.getvalue())

    def test_tui_curses_unavailable_error_is_localized(self):
        card = load_preset("lofi-coding")
        for lang, expected in (
            ("en", "curses is unavailable: import failed"),
            ("sv", "curses är inte tillgängligt: importen misslyckades"),
        ):
            with self.subTest(lang=lang):
                stderr = io.StringIO()
                with utf8_swedish_locale():
                    with mock.patch("chipflow.tui.app._is_tty", return_value=True):
                        with mock.patch("chipflow.tui.app.curses", None):
                            with contextlib.redirect_stderr(stderr):
                                code = run_tui(card, 1, lang)
                self.assertEqual(code, 1)
                self.assertIn(expected, stderr.getvalue())
                self.assertNotIn("Traceback", stderr.getvalue())

    def test_tui_invalid_lang_option_fails(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as caught:
                main(["tui", "--preset", "lofi-coding", "--lang", "fr"])
        self.assertNotEqual(caught.exception.code, 0)
        self.assertIn("--lang", stderr.getvalue())

    def test_tui_missing_player_is_clear_error_in_selected_language(self):
        card = load_preset("lofi-coding")
        stderr = io.StringIO()
        with mock.patch("chipflow.tui.app._is_tty", return_value=True):
            with mock.patch("chipflow.tui.app.find_player_commands", return_value=[]):
                with contextlib.redirect_stderr(stderr):
                    code = run_tui(card, 1, "sv")
        self.assertEqual(code, 1)
        self.assertIn("pw-cat", stderr.getvalue())
        self.assertIn("aplay", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_run_tui_ctrl_c_stops_playback_cleanly(self):
        card = load_preset("lofi-coding")
        stopped = []

        class FakeController:
            def __init__(self, commands, card_arg, seed, lang):
                pass

            def start(self):
                pass

            def stop(self):
                stopped.append(True)

        with mock.patch("chipflow.tui.app._is_tty", return_value=True):
            with mock.patch(
                "chipflow.tui.app.find_player_commands",
                return_value=[["/usr/bin/pw-cat"]],
            ):
                with mock.patch("chipflow.tui.app.TuiPlayback", FakeController):
                    with mock.patch(
                        "chipflow.tui.app.curses.wrapper",
                        side_effect=KeyboardInterrupt,
                    ):
                        stderr = io.StringIO()
                        with contextlib.redirect_stderr(stderr):
                            code = run_tui(card, 1, "en")
        self.assertEqual(code, 130)
        self.assertEqual(stopped, [True])
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_run_tui_reports_playback_shutdown_timeout(self):
        card = load_preset("lofi-coding")

        class StuckController:
            def __init__(self, commands, card_arg, seed, lang):
                pass

            def start(self):
                pass

            def stop(self):
                return False

        with mock.patch("chipflow.tui.app._is_tty", return_value=True):
            with mock.patch(
                "chipflow.tui.app.find_player_commands",
                return_value=[["/usr/bin/pw-cat"]],
            ):
                with mock.patch("chipflow.tui.app.TuiPlayback", StuckController):
                    with mock.patch(
                        "chipflow.tui.app.curses.wrapper",
                        return_value=(0, None),
                    ):
                        stderr = io.StringIO()
                        with contextlib.redirect_stderr(stderr):
                            code = run_tui(card, 1, "en")
        self.assertEqual(code, 1)
        self.assertIn("playback did not stop cleanly", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_run_tui_prints_player_failure_and_stops_playback(self):
        card = load_preset("lofi-coding")
        stopped = []

        class FakeController:
            def __init__(self, commands, card_arg, seed, lang):
                pass

            def start(self):
                pass

            def stop(self):
                stopped.append(True)

        with mock.patch("chipflow.tui.app._is_tty", return_value=True):
            with mock.patch(
                "chipflow.tui.app.find_player_commands",
                return_value=[["/usr/bin/pw-cat"]],
            ):
                with mock.patch("chipflow.tui.app.TuiPlayback", FakeController):
                    with mock.patch(
                        "chipflow.tui.app.curses.wrapper",
                        return_value=(1, "pw-cat exited with status 2 mid-stream"),
                    ):
                        stderr = io.StringIO()
                        with contextlib.redirect_stderr(stderr):
                            code = run_tui(card, 1, "en")
        self.assertEqual(code, 1)
        self.assertEqual(stopped, [True])
        self.assertIn("chipflow: error:", stderr.getvalue())
        self.assertIn("mid-stream", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())


class KeyMappingTests(unittest.TestCase):
    def test_map_key_logical_keys(self):
        self.assertIsNone(map_key(-1))
        self.assertEqual(map_key(curses.KEY_UP), KEY_UP)
        self.assertEqual(map_key(curses.KEY_DOWN), KEY_DOWN)
        self.assertEqual(map_key(curses.KEY_LEFT), KEY_LEFT)
        self.assertEqual(map_key(curses.KEY_RIGHT), KEY_RIGHT)
        self.assertEqual(map_key(curses.KEY_PPAGE), KEY_PAGE_UP)
        self.assertEqual(map_key(curses.KEY_NPAGE), KEY_PAGE_DOWN)
        self.assertEqual(map_key(ord("?")), KEY_HELP)
        self.assertEqual(map_key(27), KEY_ESCAPE)
        self.assertEqual(map_key(ord("q")), KEY_QUIT)
        self.assertEqual(map_key(3), KEY_QUIT)
        self.assertIsNone(map_key(ord("x")))


class AppLoopHeadlessTests(unittest.TestCase):
    def _state(self):
        card = load_preset("lofi-coding")
        return TuiState(card=card, lang="en", section_name="intro", energy=0.38)

    def _sampler(self):
        return MeterSampler(
            engine_cpu_provider=lambda: None,
            system_cpu_provider=lambda: None,
            rss_provider=lambda: None,
        )

    def test_help_quit_and_selected_row_attribute(self):
        state = self._state()
        playback = FakePlayback()
        screen = FakeScreen([ord("?"), ord("q")])
        code, message = run_loop(
            screen,
            state,
            playback,
            self._sampler(),
            MeterModel(),
            "en",
        )
        self.assertEqual(code, 0)
        self.assertIsNone(message)
        self.assertGreaterEqual(len(screen.drawn), 2)
        first = {row: (text, attr) for row, _col, text, attr in screen.drawn[0]}
        self.assertIn("chipflow", first[0][0])
        self.assertEqual(first[9][1], curses.A_REVERSE | curses.A_BOLD)
        self.assertTrue(first[9][0].startswith("> "))
        second = "\n".join(text for _row, _col, text, _attr in screen.drawn[1])
        self.assertIn("Help", second)
        self.assertNotIn("CONTROLS", second)

    def test_arrow_edit_and_escape_sync_pending_to_playback(self):
        state = self._state()
        playback = FakePlayback()
        screen = FakeScreen([curses.KEY_RIGHT, 27, ord("q")])
        code, _ = run_loop(
            screen,
            state,
            playback,
            self._sampler(),
            MeterModel(),
            "en",
        )
        self.assertEqual(code, 0)
        self.assertEqual(len(playback.requested), 1)
        self.assertEqual(playback.requested[0].tempo_bpm, 85)
        self.assertEqual(playback.cancelled, 1)
        self.assertIsNone(state.pending_card)

    def test_applied_card_from_stats_updates_header_and_status(self):
        card = load_preset("lofi-coding")
        card_b = card_with(card, {"tempo_bpm": 95})
        state = TuiState(card=card, lang="en", section_name="intro", energy=0.38)
        stats = StreamStats(
            queue_len=1,
            queue_capacity=3,
            last_mix_ms=20.0,
            producer_late=0,
            patterns_produced=2,
            patterns_written=1,
            bytes_written=100,
            card_version=1,
            applied_card=card_b,
            applied_at_pattern=1,
            now_playing_index=0,
            now_playing_section="A",
            now_playing_energy=0.5,
        )
        playback = FakePlayback(stats=stats)
        screen = FakeScreen([ord("q")])
        code, _ = run_loop(
            screen,
            state,
            playback,
            self._sampler(),
            MeterModel(),
            "en",
        )
        self.assertEqual(code, 0)
        self.assertEqual(state.card.tempo_bpm, 95)
        self.assertEqual(state.applied_version, 1)
        self.assertTrue(state.status_message.startswith("Applied:"))
        drawn = "\n".join(text for _r, _c, text, _a in screen.drawn[0])
        self.assertIn("Tempo: 95 BPM", drawn)
        self.assertIn("Applied: Tempo 84 BPM -> 95 BPM", drawn)
        self.assertIn("Meter n/a", drawn)

    def test_extreme_meter_line_not_clipped_on_80x24(self):
        card = load_preset("lofi-coding")
        stats = StreamStats(
            queue_len=3,
            queue_capacity=3,
            last_mix_ms=1235.0,
            producer_late=0,
            patterns_produced=2,
            patterns_written=1,
            bytes_written=100,
            card_version=0,
            applied_card=None,
            applied_at_pattern=None,
            now_playing_index=0,
            now_playing_section="A",
            now_playing_energy=0.5,
        )
        for lang in ("en", "sv"):
            with self.subTest(lang=lang):
                state = TuiState(
                    card=card, lang=lang, section_name="intro", energy=0.38
                )
                sampler = MeterSampler(
                    engine_cpu_provider=lambda: 100.0,
                    system_cpu_provider=lambda: 100.0,
                    rss_provider=lambda: 9999.0,
                )
                screen = FakeScreen([ord("q")], width=80, height=24)
                code, _ = run_loop(
                    screen,
                    state,
                    FakePlayback(stats=stats),
                    sampler,
                    MeterModel(),
                    lang,
                )
                self.assertEqual(code, 0)
                rows = {
                    row: text for row, _col, text, _attr in screen.drawn[0]
                }
                meter_line = rows[17]
                self.assertEqual(len(meter_line), 80)
                self.assertTrue(meter_line.endswith("Mix 1235 ms"))

    def test_idle_loop_does_not_redraw_every_tick(self):
        state = self._state()
        playback = FakePlayback()
        screen = FakeScreen([-1, -1, -1, ord("q")])
        code, _ = run_loop(
            screen,
            state,
            playback,
            self._sampler(),
            MeterModel(),
            "en",
            clock=lambda: 0.0,
            meter_interval=10.0,
        )
        self.assertEqual(code, 0)
        self.assertEqual(len(screen.drawn), 1)

    def test_resize_event_redraws_size_notice(self):
        state = self._state()
        playback = FakePlayback()

        class ResizeScreen(FakeScreen):
            def __init__(self):
                super().__init__([curses.KEY_RESIZE, ord("q")], width=80, height=24)

            def getch(self):
                if self.keys and self.keys[0] == curses.KEY_RESIZE:
                    self.keys.pop(0)
                    self.width = 79
                    self.height = 24
                    return curses.KEY_RESIZE
                return super().getch()

        screen = ResizeScreen()
        code, _ = run_loop(
            screen,
            state,
            playback,
            self._sampler(),
            MeterModel(),
            "en",
        )
        self.assertEqual(code, 0)
        self.assertGreaterEqual(len(screen.drawn), 2)
        first = "\n".join(text for _r, _c, text, _a in screen.drawn[0])
        second = " ".join(
            " ".join(text for _r, _c, text, _a in screen.drawn[-1]).split()
        )
        self.assertIn("CONTROLS", first)
        self.assertIn("80x24", second)
        self.assertIn("79x24", second)
        self.assertNotIn("CONTROLS", second)

    def test_player_failure_exits_nonzero_with_message(self):
        state = self._state()

        class FailingPlayback(FakePlayback):
            def __init__(self):
                super().__init__()
                self.finished = True

            def result(self):
                return ("failure", "player died")

        code, message = run_loop(
            FakeScreen([]),
            state,
            FailingPlayback(),
            self._sampler(),
            MeterModel(),
            "en",
        )
        self.assertEqual(code, 1)
        self.assertEqual(message, "player died")


class PlaybackControllerTests(unittest.TestCase):
    def test_early_pw_cat_failure_falls_back_to_aplay_and_stop_cleans_up(self):
        card = load_preset("lofi-coding")
        proc = FakeProcess()
        calls = []

        def popen(command, **kwargs):
            calls.append((command, kwargs))
            if len(calls) == 1:
                raise OSError("no pw-cat binary")
            return proc

        playback = TuiPlayback(
            [["/usr/bin/pw-cat", "-p", "--raw"], ["/usr/bin/aplay", "-q", "-t", "raw"]],
            card,
            1,
            "en",
            popen=popen,
            source_factory=FakePlaybackSource,
        )
        playback.start()
        try:
            deadline = time.time() + 2.0
            while time.time() < deadline and proc.stdin.write_count < 2:
                time.sleep(0.005)
            self.assertGreaterEqual(proc.stdin.write_count, 2)
        finally:
            playback.stop()
        self.assertTrue(playback.finished)
        self.assertEqual(playback.result()[0], "stopped")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0][0], "/usr/bin/pw-cat")
        self.assertEqual(calls[1][0][0], "/usr/bin/aplay")
        self.assertEqual(calls[1][1]["stdin"], -1)
        self.assertTrue(proc.terminated)
        self.assertTrue(proc.stdin.closed)
        self.assertFalse(
            any(
                thread.name == "chipflow-tui-playback" and thread.is_alive()
                for thread in threading.enumerate()
            )
        )

    def test_mid_stream_player_failure_errors_without_fallback(self):
        card = load_preset("lofi-coding")
        proc = FakeProcess(returncode=3, exit_after_writes=1)
        calls = []

        def popen(command, **kwargs):
            calls.append(command)
            return proc

        playback = TuiPlayback(
            [["/usr/bin/pw-cat", "-p", "--raw"], ["/usr/bin/aplay", "-q", "-t", "raw"]],
            card,
            1,
            "en",
            popen=popen,
            source_factory=FakePlaybackSource,
        )
        playback.start()
        self.assertTrue(playback.wait(2.0), "playback thread did not finish")
        outcome, message = playback.result()
        self.assertEqual(outcome, "failure")
        self.assertIn("pw-cat exited with status 3 mid-stream", message)
        self.assertIn("cannot resume gaplessly", message)
        self.assertEqual(len(calls), 1)
        self.assertTrue(proc.stdin.closed)

    def test_stop_reports_timeout_while_popen_is_still_blocked(self):
        card = load_preset("lofi-coding")
        proc = FakeProcess()
        entered = threading.Event()
        release = threading.Event()

        def popen(command, **kwargs):
            entered.set()
            release.wait(2.0)
            return proc

        playback = TuiPlayback(
            [["/usr/bin/pw-cat", "-p", "--raw"]],
            card,
            1,
            "en",
            popen=popen,
            source_factory=FakePlaybackSource,
        )
        playback.start()
        try:
            self.assertTrue(entered.wait(2.0))
            self.assertFalse(playback.stop(timeout=0.05))
        finally:
            release.set()
        self.assertTrue(playback.stop(timeout=2.0))
        self.assertTrue(playback.finished)
        self.assertEqual(playback.result()[0], "stopped")
        self.assertTrue(proc.terminated)
        self.assertEqual(proc.stdin.write_count, 0)

    def test_stop_during_slow_popen_terminates_player_without_streaming(self):
        card = load_preset("lofi-coding")
        proc = FakeProcess()
        entered = threading.Event()
        release = threading.Event()
        calls = []

        def popen(command, **kwargs):
            calls.append(command)
            entered.set()
            release.wait(2.0)
            return proc

        playback = TuiPlayback(
            [["/usr/bin/pw-cat", "-p", "--raw"]],
            card,
            1,
            "en",
            popen=popen,
            source_factory=FakePlaybackSource,
        )
        playback.start()
        try:
            self.assertTrue(entered.wait(2.0))
            stop_result = []

            def do_stop():
                stop_result.append(playback.stop())

            stopper = threading.Thread(target=do_stop)
            stopper.start()
            time.sleep(0.05)
            release.set()
            stopper.join(2.0)
            self.assertFalse(stopper.is_alive())
            self.assertEqual(stop_result, [True])
            self.assertTrue(playback.finished)
            self.assertEqual(playback.result()[0], "stopped")
            self.assertEqual(len(calls), 1)
            self.assertTrue(proc.terminated)
            self.assertEqual(proc.stdin.write_count, 0)
            self.assertFalse(
                any(
                    thread.name == "chipflow-tui-playback" and thread.is_alive()
                    for thread in threading.enumerate()
                )
            )
        finally:
            release.set()
            playback.stop()

    def test_early_exit_before_pcm_falls_back_to_aplay(self):
        card = load_preset("lofi-coding")
        dead = FakeProcess(returncode=4, running=False)
        healthy = FakeProcess()
        calls = []

        def popen(command, **kwargs):
            calls.append(command)
            return dead if len(calls) == 1 else healthy

        playback = TuiPlayback(
            [["/usr/bin/pw-cat", "-p", "--raw"], ["/usr/bin/aplay", "-q", "-t", "raw"]],
            card,
            1,
            "en",
            popen=popen,
            source_factory=FakePlaybackSource,
        )
        playback.start()
        try:
            deadline = time.time() + 2.0
            while time.time() < deadline and healthy.stdin.write_count < 1:
                time.sleep(0.005)
            self.assertGreaterEqual(healthy.stdin.write_count, 1)
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0][0], "/usr/bin/pw-cat")
            self.assertEqual(calls[1][0], "/usr/bin/aplay")
            self.assertEqual(dead.stdin.write_count, 0)
            self.assertTrue(dead.stdin.closed)
        finally:
            playback.stop()
        self.assertEqual(playback.result()[0], "stopped")
        self.assertTrue(healthy.terminated)

    def test_early_write_error_falls_back_to_aplay(self):
        card = load_preset("lofi-coding")
        broken = FakeProcess(fail_write=BrokenPipeError("early pipe error"))
        healthy = FakeProcess()
        calls = []

        def popen(command, **kwargs):
            calls.append(command)
            return broken if len(calls) == 1 else healthy

        playback = TuiPlayback(
            [["/usr/bin/pw-cat", "-p", "--raw"], ["/usr/bin/aplay", "-q", "-t", "raw"]],
            card,
            1,
            "en",
            popen=popen,
            source_factory=FakePlaybackSource,
        )
        playback.start()
        try:
            deadline = time.time() + 2.0
            while time.time() < deadline and healthy.stdin.write_count < 1:
                time.sleep(0.005)
            self.assertGreaterEqual(healthy.stdin.write_count, 1)
            self.assertEqual(len(calls), 2)
            self.assertTrue(broken.terminated)
            self.assertTrue(broken.stdin.closed)
        finally:
            playback.stop()
        self.assertEqual(playback.result()[0], "stopped")

    def test_both_players_failing_early_reports_clear_failure(self):
        card = load_preset("lofi-coding")
        dead1 = FakeProcess(returncode=4, running=False)
        dead2 = FakeProcess(returncode=5, running=False)
        calls = []

        def popen(command, **kwargs):
            calls.append(command)
            return dead1 if len(calls) == 1 else dead2

        playback = TuiPlayback(
            [["/usr/bin/pw-cat", "-p", "--raw"], ["/usr/bin/aplay", "-q", "-t", "raw"]],
            card,
            1,
            "en",
            popen=popen,
            source_factory=FakePlaybackSource,
        )
        playback.start()
        self.assertTrue(playback.wait(2.0), "playback thread did not finish")
        outcome, message = playback.result()
        self.assertEqual(outcome, "failure")
        self.assertIn("could not start audio player", message)
        self.assertIn("pw-cat exited with status 4", message)
        self.assertIn("aplay exited with status 5", message)
        self.assertEqual(len(calls), 2)
        self.assertFalse(
            any(
                thread.name == "chipflow-tui-playback" and thread.is_alive()
                for thread in threading.enumerate()
            )
        )

    def test_fallback_after_applied_edit_clears_pending_and_keeps_version_monotonic(self):
        card_a = load_preset("lofi-coding")
        card_b = card_with(card_a, {"tempo_bpm": 95})
        holder = {}

        def source_factory(card, seed):
            source = FakePlaybackSource(card, seed)
            holder["source"] = source
            return source

        write_entered = threading.Event()
        release_write = threading.Event()

        class BlockingFailStdin(FakeStdin):
            def write(self, chunk):
                write_entered.set()
                release_write.wait(2.0)
                raise BrokenPipeError("early pipe")

        failing_pw = FakeProcess()
        failing_pw.stdin = BlockingFailStdin(failing_pw)
        healthy_aplay = FakeProcess()
        calls = []

        def popen(command, **kwargs):
            calls.append(command)
            return failing_pw if len(calls) == 1 else healthy_aplay

        playback = TuiPlayback(
            [["/usr/bin/pw-cat", "-p", "--raw"], ["/usr/bin/aplay", "-q", "-t", "raw"]],
            card_a,
            1,
            "en",
            popen=popen,
            source_factory=source_factory,
        )
        source = holder["source"]
        playback.request_card(card_b)
        playback.start()
        try:
            self.assertTrue(write_entered.wait(2.0))
            first_stats = None
            deadline = time.time() + 2.0
            while time.time() < deadline:
                stats = playback.stats()
                if (
                    stats is not None
                    and stats.card_version == 1
                    and stats.applied_card == card_b
                ):
                    first_stats = stats
                    break
                time.sleep(0.005)
            self.assertIsNotNone(first_stats)
            self.assertEqual(first_stats.card_version, 1)
            self.assertEqual(first_stats.applied_card, card_b)
            # stats() reported the commit, so the controller pending card is
            # cleared and must not be replayed into the fallback attempt.
            release_write.set()
            deadline = time.time() + 2.0
            while time.time() < deadline and healthy_aplay.stdin.write_count < 1:
                time.sleep(0.005)
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0][0], "/usr/bin/pw-cat")
            self.assertEqual(calls[1][0], "/usr/bin/aplay")
            self.assertGreaterEqual(healthy_aplay.stdin.write_count, 1)
            fallback_stats = None
            deadline = time.time() + 2.0
            while time.time() < deadline:
                stats = playback.stats()
                if (
                    stats is not None
                    and stats.card_version == 1
                    and stats.applied_card is None
                ):
                    fallback_stats = stats
                    break
                time.sleep(0.005)
            self.assertIsNotNone(fallback_stats)
            self.assertEqual(fallback_stats.card_version, 1)
            self.assertIsNone(fallback_stats.applied_card)
            self.assertEqual(source.card, card_b)

            card_c = card_with(card_b, {"key": "E"})
            playback.request_card(card_c)
            applied_stats = None
            deadline = time.time() + 2.0
            while time.time() < deadline:
                stats = playback.stats()
                if stats is not None and stats.applied_card == card_c:
                    applied_stats = stats
                    break
                time.sleep(0.005)
            self.assertIsNotNone(applied_stats)
            self.assertEqual(applied_stats.card_version, 2)
        finally:
            release_write.set()
            playback.stop()

    def test_request_card_is_forwarded_while_playing(self):
        card = load_preset("lofi-coding")
        card_b = card_with(card, {"tempo_bpm": 95})
        proc = FakeProcess()
        playback = TuiPlayback(
            [["/usr/bin/pw-cat", "-p", "--raw"]],
            card,
            1,
            "en",
            popen=lambda command, **kwargs: proc,
            source_factory=FakePlaybackSource,
        )
        playback.start()
        try:
            deadline = time.time() + 2.0
            while time.time() < deadline:
                stats = playback.stats()
                if stats is not None and stats.patterns_written >= 1:
                    break
                time.sleep(0.005)
            playback.request_card(card_b)
            deadline = time.time() + 2.0
            applied = None
            while time.time() < deadline:
                stats = playback.stats()
                if stats is not None and stats.card_version >= 1:
                    applied = stats.applied_card
                    break
                time.sleep(0.005)
            self.assertEqual(applied, card_b)
        finally:
            playback.stop()
        self.assertTrue(proc.terminated)
        self.assertTrue(proc.stdin.closed)


if __name__ == "__main__":
    unittest.main()
