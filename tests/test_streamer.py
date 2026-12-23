import array
import contextlib
import io
import struct
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

from chipflow.__main__ import main
from chipflow.audio.mixer import row_seconds
from chipflow.audio.pcm import pcm16_bytes
from chipflow.audio.streamer import (
    PcmStreamer,
    default_pattern_factory,
    find_player_command,
    find_player_commands,
)
from chipflow.composer.arranger import (
    compose_endless_pattern,
    compose_section,
    cycle_pattern_count,
)
from chipflow.stylecard import load_preset

_PW_CAT_COMMAND = [
    "/usr/bin/pw-cat",
    "-p",
    "--raw",
    "--format",
    "s16",
    "--rate",
    "44100",
    "--channels",
    "1",
    "-",
]
_APLAY_COMMAND = [
    "/usr/bin/aplay",
    "-q",
    "-t",
    "raw",
    "-f",
    "S16_LE",
    "-r",
    "44100",
    "-c",
    "1",
    "-",
]


class PlayerCommandTests(unittest.TestCase):
    def test_prefers_pw_cat_with_exact_raw_pcm_args(self):
        commands = find_player_commands(
            lambda name: "/usr/bin/pw-cat" if name == "pw-cat" else "/usr/bin/aplay"
        )
        self.assertEqual(commands, [_PW_CAT_COMMAND, _APLAY_COMMAND])
        self.assertEqual(
            find_player_command(
                lambda name: "/usr/bin/pw-cat" if name == "pw-cat" else "/usr/bin/aplay"
            ),
            _PW_CAT_COMMAND,
        )

    def test_falls_back_to_aplay_raw_stdin(self):
        commands = find_player_commands(
            lambda name: "/usr/bin/aplay" if name == "aplay" else None
        )
        self.assertEqual(commands, [_APLAY_COMMAND])
        self.assertEqual(
            find_player_command(lambda name: "/usr/bin/aplay" if name == "aplay" else None),
            _APLAY_COMMAND,
        )

    def test_returns_none_without_player(self):
        self.assertEqual(find_player_commands(lambda name: None), [])
        self.assertIsNone(find_player_command(lambda name: None))


class PcmFormatTests(unittest.TestCase):
    def test_pcm16_bytes_little_endian_known_values_and_clamping(self):
        self.assertEqual(pcm16_bytes([0.0]), b"\x00\x00")
        self.assertEqual(pcm16_bytes([1.0]), struct.pack("<h", 32767))
        self.assertEqual(pcm16_bytes([-1.0]), struct.pack("<h", -32767))
        self.assertEqual(pcm16_bytes([0.25]), struct.pack("<h", 8192))
        self.assertEqual(pcm16_bytes([-0.25]), struct.pack("<h", -8192))
        self.assertEqual(pcm16_bytes([2.0]), pcm16_bytes([1.0]))
        self.assertEqual(pcm16_bytes([-2.0]), pcm16_bytes([-1.0]))
        self.assertEqual(len(pcm16_bytes([0.0, 0.5, -0.5])), 6)
        self.assertEqual(
            struct.unpack("<hhh", pcm16_bytes([0.0, 0.5, -0.5])),
            (0, round(0.5 * 32767.0), round(-0.5 * 32767.0)),
        )


class PcmStreamerTests(unittest.TestCase):
    def test_patterns_limit_writes_exact_payloads_in_order(self):
        payloads = [bytes([index]) * (4 + index) for index in range(5)]
        received = []
        streamer = PcmStreamer(
            lambda index: payloads[index],
            received.append,
            patterns=4,
            queue_maxsize=2,
        )
        written = streamer.run()
        self.assertEqual(written, 4)
        self.assertEqual(streamer.patterns_written, 4)
        self.assertEqual(streamer.patterns_produced, 4)
        self.assertEqual(received, payloads[:4])
        self.assertEqual(streamer.bytes_written, sum(len(p) for p in payloads[:4]))

    def test_stream_is_deterministic_for_same_factory(self):
        def run_once():
            received = []
            streamer = PcmStreamer(
                lambda index: f"pattern-{index}".encode("ascii"),
                received.append,
                patterns=5,
            )
            streamer.run()
            return received

        self.assertEqual(run_once(), run_once())

    def test_default_lofi_factory_writes_expected_pcm_byte_count(self):
        card = load_preset("lofi-coding")
        received = []
        streamer = PcmStreamer(
            default_pattern_factory(card, 1),
            received.append,
            patterns=1,
        )
        written = streamer.run()
        self.assertEqual(written, 1)
        self.assertEqual(len(received), 1)
        expected_samples = round(64 * row_seconds(6, card.tempo_bpm) * 44100)
        self.assertEqual(expected_samples, 504_000)
        self.assertEqual(len(received[0]), expected_samples * 2)
        self.assertEqual(streamer.bytes_written, expected_samples * 2)
        pcm = array.array("h")
        pcm.frombytes(received[0])
        if sys.byteorder != "little":
            pcm.byteswap()
        self.assertEqual(len(pcm), expected_samples)
        self.assertGreater(max(abs(value) for value in pcm), 0)

    def test_real_stream_default_factory_is_deterministic_for_n2(self):
        card = load_preset("lofi-coding")
        expected_samples = round(64 * row_seconds(6, card.tempo_bpm) * 44100)

        def run_once():
            received = []
            streamer = PcmStreamer(
                default_pattern_factory(card, 1),
                received.append,
                patterns=2,
            )
            written = streamer.run()
            self.assertEqual(written, 2)
            return received

        first = run_once()
        second = run_once()
        self.assertEqual(first, second)
        self.assertEqual(len(first), 2)
        self.assertEqual(sum(len(chunk) for chunk in first), 2 * expected_samples * 2)

    def test_endless_patterns_vary_across_cycle_boundary_and_are_deterministic(self):
        card = load_preset("lofi-coding")
        cycle_len = cycle_pattern_count(card)
        self.assertEqual(cycle_len, 10)
        patterns = [tuple(compose_endless_pattern(card, 1, index)) for index in range(20)]
        self.assertEqual(len(set(patterns)), 20)
        # Same local section at the start of the next cycle is not an exact loop.
        self.assertNotEqual(patterns[0], patterns[cycle_len])
        self.assertNotEqual(patterns[cycle_len - 1], patterns[2 * cycle_len - 1])
        # First cycle matches direct compose_section; deterministic per seed.
        self.assertEqual(patterns[0], tuple(compose_section(card, 1, 0)))
        self.assertEqual(patterns[3], tuple(compose_endless_pattern(card, 1, 3)))
        # Repeated call for a cycle-1 pattern is identical.
        self.assertEqual(
            patterns[cycle_len],
            tuple(compose_endless_pattern(card, 1, cycle_len)),
        )
        self.assertEqual(patterns[0], tuple(compose_endless_pattern(card, 1, 0)))
        self.assertNotEqual(patterns[1], tuple(compose_endless_pattern(card, 2, 1)))

    def test_backpressure_keeps_buffer_bounded(self):
        lock = threading.Lock()
        produced = 0
        consumed = 0
        max_outstanding = 0
        queue_maxsize = 2
        total = 8

        def factory(index):
            nonlocal produced
            with lock:
                produced += 1
            return bytes([index]) * 4

        def slow_write(_data):
            nonlocal consumed, max_outstanding
            time.sleep(0.02)
            with lock:
                consumed += 1
                max_outstanding = max(max_outstanding, produced - consumed)

        streamer = PcmStreamer(
            factory, slow_write, patterns=total, queue_maxsize=queue_maxsize
        )
        thread = threading.Thread(target=streamer.run)
        thread.start()
        while thread.is_alive():
            with lock:
                max_outstanding = max(max_outstanding, produced - consumed)
            time.sleep(0.002)
        thread.join(timeout=5.0)
        self.assertFalse(thread.is_alive())
        self.assertEqual(streamer.patterns_written, total)
        self.assertEqual(produced, total)
        # At most queue_maxsize buffered + one in-flight + one being written.
        self.assertLessEqual(max_outstanding, queue_maxsize + 2)
        self.assertGreater(max_outstanding, 0)

    def test_stop_while_producer_blocked_on_full_queue(self):
        lock = threading.Lock()
        factory_calls = 0
        writer_entered = threading.Event()
        release_writer = threading.Event()

        def factory(index):
            nonlocal factory_calls
            with lock:
                factory_calls += 1
            return bytes([index]) * 4

        def blocking_write(_data):
            writer_entered.set()
            release_writer.wait(2.0)

        streamer = PcmStreamer(factory, blocking_write, queue_maxsize=2)
        thread = threading.Thread(target=streamer.run)
        thread.start()
        self.assertTrue(writer_entered.wait(2.0))
        deadline = time.time() + 2.0
        while time.time() < deadline:
            with lock:
                calls = factory_calls
            if calls >= 4:
                break
            time.sleep(0.005)
        with lock:
            calls = factory_calls
        self.assertGreaterEqual(calls, 4)  # queue full (2) + in-flight + consumed
        self.assertLessEqual(calls, 5)
        streamer.stop()
        release_writer.set()
        thread.join(timeout=3.0)
        self.assertFalse(thread.is_alive())
        self.assertIsNone(streamer.error)

    def test_stop_is_clean_for_infinite_stream(self):
        started = threading.Event()
        writes = 0

        def write(_data):
            nonlocal writes
            writes += 1
            started.set()

        streamer = PcmStreamer(lambda index: bytes([index % 256]) * 8, write)
        thread = threading.Thread(target=streamer.run)
        thread.start()
        self.assertTrue(started.wait(2.0))
        streamer.stop()
        thread.join(timeout=3.0)
        self.assertFalse(thread.is_alive())
        self.assertGreaterEqual(streamer.patterns_written, writes)
        self.assertIsNone(streamer.error)

    def test_keyboard_interrupt_from_writer_stops_producer_cleanly(self):
        def write(_data):
            raise KeyboardInterrupt

        streamer = PcmStreamer(lambda index: b"\x01\x02", write, patterns=10)
        with self.assertRaises(KeyboardInterrupt):
            streamer.run()
        self.assertTrue(streamer.stop_event.is_set())
        self.assertFalse(
            any(
                thread.name == "chipflow-pcm-producer" and thread.is_alive()
                for thread in threading.enumerate()
            )
        )

    def test_writer_error_stops_stream_and_propagates(self):
        calls = 0

        def write(_data):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise BrokenPipeError("player pipe closed")

        streamer = PcmStreamer(lambda index: b"\x01\x02", write, patterns=20)
        with self.assertRaises(BrokenPipeError):
            streamer.run()
        self.assertEqual(streamer.patterns_written, 1)

    def test_pattern_factory_error_propagates(self):
        def factory(index):
            if index == 2:
                raise ValueError("bad pattern")
            return b"\x00\x01"

        streamer = PcmStreamer(factory, lambda _data: None, patterns=5)
        with self.assertRaises(ValueError):
            streamer.run()

    def test_invalid_arguments_raise(self):
        with self.assertRaises(ValueError):
            PcmStreamer(lambda i: b"", lambda d: None, patterns=0)
        with self.assertRaises(ValueError):
            PcmStreamer(lambda i: b"", lambda d: None, queue_maxsize=0)
        with self.assertRaises(TypeError):
            PcmStreamer("not callable", lambda d: None)


class FakeStdin:
    def __init__(self, fail_write=None):
        self.data = bytearray()
        self.closed = False
        self.fail_write = fail_write
        self.flushes = 0
        self.write_count = 0
        self.after_write = None

    def write(self, chunk):
        if self.fail_write is not None:
            raise self.fail_write
        self.data.extend(chunk)
        self.write_count += 1
        if self.after_write is not None:
            self.after_write(self.write_count)
        return len(chunk)

    def flush(self):
        self.flushes += 1

    def close(self):
        self.closed = True


class FakeProcess:
    def __init__(self, returncode=0, fail_write=None, running=True, exit_after_writes=None):
        self.stdin = FakeStdin(fail_write)
        self.returncode = returncode
        self.running = running
        self.terminated = False
        self.killed = False
        self.waited = False
        if exit_after_writes is not None:
            def after_write(count):
                if count >= exit_after_writes:
                    self.running = False

            self.stdin.after_write = after_write

    def poll(self):
        return None if self.running else self.returncode

    def wait(self, timeout=None):
        self.waited = True
        self.running = False
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.running = False

    def kill(self):
        self.killed = True
        self.running = False


class CliPlayTests(unittest.TestCase):
    def _run_play(
        self,
        *,
        commands,
        popen,
        factory=None,
        args=None,
    ):
        args = ["play", "--preset", "lofi-coding", "--seed", "1", "--patterns", "2"] + (
            args or []
        )
        patches = [
            mock.patch("chipflow.__main__.find_player_commands", return_value=commands),
            mock.patch("chipflow.__main__.subprocess.Popen", popen),
        ]
        if factory is not None:
            patches.append(
                mock.patch("chipflow.__main__.default_pattern_factory", return_value=factory)
            )
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = main(args)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_cli_dispatches_play_and_writes_pcm(self):
        payloads = {0: b"\x10\x20\x30\x40", 1: b"\x50\x60\x70\x80"}
        fake_proc = FakeProcess()
        popen = mock.Mock(return_value=fake_proc)
        code, _stdout, stderr = self._run_play(
            commands=[_PW_CAT_COMMAND],
            popen=popen,
            factory=lambda index: payloads[index],
        )
        self.assertEqual(code, 0, stderr)
        self.assertEqual(bytes(fake_proc.stdin.data), payloads[0] + payloads[1])
        self.assertTrue(fake_proc.stdin.closed)
        self.assertTrue(fake_proc.waited)
        popen.assert_called_once()
        call_args, call_kwargs = popen.call_args
        self.assertEqual(call_args[0], _PW_CAT_COMMAND)
        self.assertEqual(call_kwargs.get("stdin"), subprocess.PIPE)
        self.assertNotIn("shell", call_kwargs)

    def test_cli_missing_player_is_clear_error_without_traceback(self):
        stderr = io.StringIO()
        with mock.patch("chipflow.__main__.find_player_commands", return_value=[]):
            with contextlib.redirect_stderr(stderr):
                code = main(["play", "--preset", "lofi-coding", "--patterns", "1"])
        self.assertNotEqual(code, 0)
        message = stderr.getvalue()
        self.assertIn("pw-cat", message)
        self.assertIn("aplay", message)
        self.assertNotIn("Traceback", message)

    def test_cli_player_nonzero_exit_is_clear_error(self):
        fake_proc = FakeProcess(returncode=2)
        popen = mock.Mock(return_value=fake_proc)
        code, _stdout, stderr = self._run_play(
            commands=[_APLAY_COMMAND],
            popen=popen,
            factory=lambda index: b"\x00\x01",
        )
        self.assertEqual(code, 1)
        self.assertIn("aplay exited with status 2", stderr)
        self.assertNotIn("Traceback", stderr)
        self.assertTrue(fake_proc.stdin.closed)

    def test_cli_falls_back_to_aplay_when_pw_cat_fails_to_start(self):
        payloads = {0: b"\x01\x02\x03\x04", 1: b"\x05\x06\x07\x08"}
        aplay_proc = FakeProcess()
        popen = mock.Mock(side_effect=[OSError("no pw-cat binary"), aplay_proc])
        code, _stdout, stderr = self._run_play(
            commands=[_PW_CAT_COMMAND, _APLAY_COMMAND],
            popen=popen,
            factory=lambda index: payloads[index],
        )
        self.assertEqual(code, 0, stderr)
        self.assertEqual(bytes(aplay_proc.stdin.data), payloads[0] + payloads[1])
        self.assertTrue(aplay_proc.waited)
        self.assertEqual(popen.call_count, 2)
        self.assertEqual(popen.call_args_list[0].args[0], _PW_CAT_COMMAND)
        self.assertEqual(popen.call_args_list[1].args[0], _APLAY_COMMAND)

    def test_cli_falls_back_to_aplay_when_pw_cat_exits_before_pcm(self):
        payloads = {0: b"\x01\x02", 1: b"\x03\x04"}
        dead_pw_cat = FakeProcess(returncode=4, running=False)
        aplay_proc = FakeProcess()
        popen = mock.Mock(side_effect=[dead_pw_cat, aplay_proc])
        code, _stdout, stderr = self._run_play(
            commands=[_PW_CAT_COMMAND, _APLAY_COMMAND],
            popen=popen,
            factory=lambda index: payloads[index],
        )
        self.assertEqual(code, 0, stderr)
        self.assertEqual(dead_pw_cat.stdin.data, b"")
        self.assertTrue(dead_pw_cat.stdin.closed)
        self.assertEqual(bytes(aplay_proc.stdin.data), payloads[0] + payloads[1])
        self.assertEqual(popen.call_count, 2)

    def test_cli_falls_back_to_aplay_when_first_pw_cat_write_breaks(self):
        payloads = {0: b"\x01\x02", 1: b"\x03\x04"}
        broken_pw_cat = FakeProcess(fail_write=BrokenPipeError("pipe closed early"))
        aplay_proc = FakeProcess()
        popen = mock.Mock(side_effect=[broken_pw_cat, aplay_proc])
        code, _stdout, stderr = self._run_play(
            commands=[_PW_CAT_COMMAND, _APLAY_COMMAND],
            popen=popen,
            factory=lambda index: payloads[index],
        )
        self.assertEqual(code, 0, stderr)
        self.assertTrue(broken_pw_cat.terminated)
        self.assertTrue(broken_pw_cat.stdin.closed)
        self.assertEqual(bytes(aplay_proc.stdin.data), payloads[0] + payloads[1])
        self.assertEqual(popen.call_count, 2)

    def test_cli_mid_stream_failure_errors_without_fallback(self):
        payloads = {0: b"\x01\x02", 1: b"\x03\x04"}
        exiting_pw_cat = FakeProcess(returncode=3, exit_after_writes=1)
        aplay_proc = FakeProcess()
        popen = mock.Mock(side_effect=[exiting_pw_cat, aplay_proc])
        code, _stdout, stderr = self._run_play(
            commands=[_PW_CAT_COMMAND, _APLAY_COMMAND],
            popen=popen,
            factory=lambda index: payloads[index],
        )
        self.assertEqual(code, 1)
        self.assertEqual(popen.call_count, 1)
        self.assertIn("pw-cat exited with status 3 mid-stream", stderr)
        self.assertIn("cannot resume gaplessly", stderr)
        self.assertNotIn("Traceback", stderr)
        self.assertEqual(bytes(exiting_pw_cat.stdin.data), payloads[0])
        self.assertTrue(exiting_pw_cat.stdin.closed)

    def test_cli_broken_pipe_early_with_no_fallback_is_clear_error(self):
        fake_proc = FakeProcess(fail_write=BrokenPipeError("broken pipe"))
        popen = mock.Mock(return_value=fake_proc)
        code, _stdout, stderr = self._run_play(
            commands=[_PW_CAT_COMMAND],
            popen=popen,
            factory=lambda index: b"\x00\x01",
        )
        self.assertEqual(code, 1)
        self.assertIn("pw-cat", stderr)
        self.assertIn("broken pipe", stderr)
        self.assertNotIn("Traceback", stderr)
        self.assertTrue(fake_proc.terminated)
        self.assertTrue(fake_proc.stdin.closed)

    def test_cli_unexpected_producer_exception_cleans_up_without_traceback(self):
        fake_proc = FakeProcess()
        popen = mock.Mock(return_value=fake_proc)

        def bad_factory(_index):
            raise RuntimeError("producer exploded")

        code, _stdout, stderr = self._run_play(
            commands=[_PW_CAT_COMMAND, _APLAY_COMMAND],
            popen=popen,
            factory=bad_factory,
        )
        self.assertEqual(code, 1)
        self.assertIn("chipflow: error: producer exploded", stderr)
        self.assertNotIn("Traceback", stderr)
        self.assertEqual(popen.call_count, 1)  # failures are not retried silently
        self.assertTrue(fake_proc.terminated)
        self.assertTrue(fake_proc.stdin.closed)

    def test_cli_unexpected_writer_exception_cleans_up_without_traceback(self):
        fake_proc = FakeProcess(fail_write=RuntimeError("writer exploded"))
        popen = mock.Mock(return_value=fake_proc)
        code, _stdout, stderr = self._run_play(
            commands=[_PW_CAT_COMMAND, _APLAY_COMMAND],
            popen=popen,
            factory=lambda index: b"\x00\x01",
        )
        self.assertEqual(code, 1)
        self.assertIn("chipflow: error: writer exploded", stderr)
        self.assertNotIn("Traceback", stderr)
        self.assertEqual(popen.call_count, 1)
        self.assertTrue(fake_proc.terminated)
        self.assertTrue(fake_proc.stdin.closed)

    def test_cli_stdin_keyboard_interrupt_exits_cleanly_and_terminates_player(self):
        fake_proc = FakeProcess(fail_write=KeyboardInterrupt())
        popen = mock.Mock(return_value=fake_proc)
        code, _stdout, stderr = self._run_play(
            commands=[_PW_CAT_COMMAND],
            popen=popen,
            factory=lambda index: b"\x00\x01",
        )
        self.assertEqual(code, 130)
        self.assertTrue(fake_proc.terminated)
        self.assertTrue(fake_proc.stdin.closed)
        self.assertNotIn("Traceback", stderr)

    def test_cli_sigint_exits_cleanly_and_terminates_player(self):
        fake_proc = FakeProcess()
        with mock.patch(
            "chipflow.__main__.find_player_commands", return_value=[_PW_CAT_COMMAND]
        ):
            with mock.patch("chipflow.__main__.subprocess.Popen", return_value=fake_proc):
                with mock.patch("chipflow.__main__.PcmStreamer.run", side_effect=KeyboardInterrupt):
                    stderr = io.StringIO()
                    with contextlib.redirect_stderr(stderr):
                        code = main(["play", "--preset", "lofi-coding"])
        self.assertEqual(code, 130)
        self.assertTrue(fake_proc.terminated)
        self.assertTrue(fake_proc.stdin.closed)
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_cli_play_rejects_non_positive_patterns(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as caught:
                main(["play", "--preset", "lofi-coding", "--patterns", "0"])
        self.assertNotEqual(caught.exception.code, 0)
        self.assertIn("--patterns", stderr.getvalue())

    def test_cli_play_unknown_preset_is_clear_error(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = main(["play", "--preset", "no-such-preset", "--patterns", "1"])
        self.assertNotEqual(code, 0)
        self.assertIn("unknown preset", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
