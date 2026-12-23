import array
import contextlib
import io
import json
import math
import os
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

from chipflow.__main__ import _play_wav, main
from chipflow.audio.mixer import bars_seconds, bars_to_samples, render_events
from chipflow.composer.arranger import compose_bars
from chipflow.export.wav import write_wav
from chipflow.stylecard import list_presets, load_preset, repo_root


def _render_to_wav(card, seed, bars, path):
    track = compose_bars(card, seed, bars)
    samples = render_events(card, track.events, track.total_rows, speed=track.speed)
    write_wav(path, samples)
    return samples, track


def _read_wav(path):
    with wave.open(str(path), "rb") as handle:
        params = handle.getparams()
        frames = handle.readframes(handle.getnframes())
    pcm = array.array("h")
    pcm.frombytes(frames)
    return params, pcm


class RenderSmokeTests(unittest.TestCase):
    def test_all_presets_render_8_bars_deterministically(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            for name in list_presets():
                with self.subTest(preset=name):
                    card = load_preset(name)
                    first_path = tmp_path / f"{name}-1.wav"
                    samples, track = _render_to_wav(card, 1, 8, first_path)
                    self.assertEqual(len(samples), bars_to_samples(8, card.tempo_bpm))
                    self.assertEqual(track.total_rows, 8 * 16)

                    params, pcm = _read_wav(first_path)
                    self.assertEqual(params.nchannels, 1)
                    self.assertEqual(params.sampwidth, 2)
                    self.assertEqual(params.framerate, 44100)
                    self.assertEqual(params.nframes, len(samples))
                    duration = params.nframes / params.framerate
                    expected = bars_seconds(8, card.tempo_bpm)
                    self.assertAlmostEqual(duration, expected, delta=0.05)

                    peak = max(abs(value) for value in pcm) / 32768.0
                    rms = math.sqrt(sum(value * value for value in pcm) / len(pcm)) / 32768.0
                    self.assertLess(peak, 1.0)
                    self.assertGreater(peak, 0.1)
                    self.assertGreater(rms, 0.01)

                    second_path = tmp_path / f"{name}-2.wav"
                    _render_to_wav(card, 1, 8, second_path)
                    self.assertEqual(first_path.read_bytes(), second_path.read_bytes())

    def test_non_multiple_of_four_bars_is_truncated_cleanly(self):
        card = load_preset("christmas")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "two-bars.wav"
            samples, track = _render_to_wav(card, 5, 2, path)
            self.assertEqual(track.patterns, 1)
            self.assertEqual(track.total_rows, 32)
            self.assertEqual(len(samples), bars_to_samples(2, card.tempo_bpm))
            params, pcm = _read_wav(path)
            self.assertEqual(params.framerate, 44100)
            self.assertEqual(params.sampwidth, 2)
            self.assertEqual(params.nframes, bars_to_samples(2, card.tempo_bpm))
            self.assertAlmostEqual(
                params.nframes / params.framerate,
                bars_seconds(2, card.tempo_bpm),
                delta=0.05,
            )
            self.assertGreater(max(abs(value) for value in pcm), 0)


class CliTests(unittest.TestCase):
    def test_unknown_preset_returns_nonzero_with_stderr(self):
        with tempfile.TemporaryDirectory() as tmp:
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = main(
                    [
                        "render",
                        "--preset",
                        "does-not-exist",
                        "--seed",
                        "1",
                        "--bars",
                        "1",
                        "--out",
                        str(Path(tmp) / "x.wav"),
                    ]
                )
            self.assertNotEqual(code, 0)
            self.assertIn("unknown preset", stderr.getvalue())
            self.assertIn("christmas", stderr.getvalue())

    def test_bad_bars_argument_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as caught:
                    main(
                        [
                            "render",
                            "--preset",
                            "christmas",
                            "--bars",
                            "0",
                            "--out",
                            str(Path(tmp) / "x.wav"),
                        ]
                    )
            self.assertNotEqual(caught.exception.code, 0)
            self.assertIn("--bars", stderr.getvalue())

    def test_malformed_style_card_reports_error_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = json.loads((repo_root() / "presets" / "christmas.json").read_text(encoding="utf-8"))
            bad["genre"] = ["christmas"]
            (Path(tmp) / "broken.json").write_text(json.dumps(bad), encoding="utf-8")
            stderr = io.StringIO()
            with mock.patch(
                "chipflow.stylecard.default_presets_dir", return_value=Path(tmp)
            ):
                with contextlib.redirect_stderr(stderr):
                    code = main(
                        [
                            "render",
                            "--preset",
                            "broken",
                            "--bars",
                            "1",
                            "--out",
                            str(Path(tmp) / "x.wav"),
                        ]
                    )
            self.assertNotEqual(code, 0)
            message = stderr.getvalue()
            self.assertIn("invalid style card", message)
            self.assertNotIn("Traceback", message)

    def test_cli_render_creates_parent_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "nested" / "dir" / "chipflow-test.wav"
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = main(
                    [
                        "render",
                        "--preset",
                        "christmas",
                        "--seed",
                        "2",
                        "--bars",
                        "1",
                        "--out",
                        str(out_path),
                    ]
                )
            self.assertEqual(code, 0, stderr.getvalue())
            self.assertTrue(out_path.is_file())
            self.assertIn("Wrote", stdout.getvalue())
            params, pcm = _read_wav(out_path)
            self.assertEqual((params.nchannels, params.sampwidth, params.framerate), (1, 2, 44100))
            self.assertEqual(params.nframes, bars_to_samples(1, 110))
            self.assertGreater(max(abs(value) for value in pcm), 0)


class PlayCommandTests(unittest.TestCase):
    def test_play_prefers_pw_play_and_uses_no_shell(self):
        calls = []

        def fake_which(name):
            return "/usr/bin/pw-play" if name == "pw-play" else "/usr/bin/aplay"

        def fake_run(command, check=False):
            calls.append((command, check))

            class Result:
                returncode = 0

            return Result()

        with mock.patch("chipflow.__main__.shutil.which", side_effect=fake_which):
            with mock.patch("chipflow.__main__.subprocess.run", side_effect=fake_run):
                code = _play_wav("out.wav")
        self.assertEqual(code, 0)
        self.assertEqual(calls, [(["/usr/bin/pw-play", "--", "out.wav"], False)])

    def test_play_falls_back_to_aplay_q(self):
        calls = []

        def fake_which(name):
            return "/usr/bin/aplay" if name == "aplay" else None

        def fake_run(command, check=False):
            calls.append((command, check))

            class Result:
                returncode = 0

            return Result()

        with mock.patch("chipflow.__main__.shutil.which", side_effect=fake_which):
            with mock.patch("chipflow.__main__.subprocess.run", side_effect=fake_run):
                code = _play_wav("out.wav")
        self.assertEqual(code, 0)
        self.assertEqual(calls, [(["/usr/bin/aplay", "-q", "--", "out.wav"], False)])

    def test_play_falls_back_when_pw_play_exits_nonzero(self):
        calls = []

        def fake_which(name):
            return f"/usr/bin/{name}"

        def fake_run(command, check=False):
            calls.append(command)

            class Result:
                returncode = 1 if "pw-play" in command[0] else 0

            return Result()

        with mock.patch("chipflow.__main__.shutil.which", side_effect=fake_which):
            with mock.patch("chipflow.__main__.subprocess.run", side_effect=fake_run):
                code = _play_wav("out.wav")
        self.assertEqual(code, 0)
        self.assertEqual(
            calls,
            [
                ["/usr/bin/pw-play", "--", "out.wav"],
                ["/usr/bin/aplay", "-q", "--", "out.wav"],
            ],
        )

    def test_play_falls_back_when_pw_play_raises_oserror(self):
        calls = []

        def fake_which(name):
            return f"/usr/bin/{name}"

        def fake_run(command, check=False):
            calls.append(command)
            if "pw-play" in command[0]:
                raise OSError("no audio server")

            class Result:
                returncode = 0

            return Result()

        with mock.patch("chipflow.__main__.shutil.which", side_effect=fake_which):
            with mock.patch("chipflow.__main__.subprocess.run", side_effect=fake_run):
                code = _play_wav("out.wav")
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1], ["/usr/bin/aplay", "-q", "--", "out.wav"])

    def test_play_without_player_is_clear_error(self):
        stderr = io.StringIO()
        with mock.patch("chipflow.__main__.shutil.which", return_value=None):
            with contextlib.redirect_stderr(stderr):
                code = _play_wav("out.wav")
        self.assertEqual(code, 1)
        self.assertIn("--play needs", stderr.getvalue())

    def test_play_all_players_failing_is_clear_error(self):
        stderr = io.StringIO()

        def fake_which(name):
            return f"/usr/bin/{name}"

        def fake_run(command, check=False):
            class Result:
                returncode = 2

            return Result()

        with mock.patch("chipflow.__main__.shutil.which", side_effect=fake_which):
            with mock.patch("chipflow.__main__.subprocess.run", side_effect=fake_run):
                with contextlib.redirect_stderr(stderr):
                    code = _play_wav("out.wav")
        self.assertEqual(code, 1)
        message = stderr.getvalue()
        self.assertIn("could not play audio", message)
        self.assertIn("pw-play exited with status 2", message)
        self.assertIn("aplay exited with status 2", message)


class LauncherTests(unittest.TestCase):
    def test_repo_root_launcher_is_executable_and_renders(self):
        launcher = repo_root() / "chipflow"
        self.assertTrue(launcher.is_file())
        self.assertTrue(os.access(launcher, os.X_OK))
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "nested" / "launch.wav"
            result = subprocess.run(
                [
                    str(launcher),
                    "render",
                    "--preset",
                    "christmas",
                    "--seed",
                    "2",
                    "--bars",
                    "1",
                    "--out",
                    str(out_path),
                ],
                cwd=tmp,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(out_path.is_file())
            self.assertIn("Wrote", result.stdout)
            params, pcm = _read_wav(out_path)
            self.assertEqual((params.nchannels, params.sampwidth, params.framerate), (1, 2, 44100))
            self.assertEqual(params.nframes, bars_to_samples(1, 110))
            self.assertGreater(max(abs(value) for value in pcm), 0)


if __name__ == "__main__":
    unittest.main()
