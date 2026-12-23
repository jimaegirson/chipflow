"""Command-line entry point for ``python3 -m chipflow``."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from typing import Sequence

from .audio.mixer import render_events
from .audio.samples import SAMPLE_RATE
from .audio.streamer import PcmStreamer, default_pattern_factory, find_player_commands
from .composer.arranger import compose_bars
from .export.wav import write_wav
from .i18n import detect_lang, normalize_lang, resolve_lang_for_terminal, t
from .stylecard import StyleCardError, list_presets, load_preset


class _EarlyPlayerFailure(RuntimeError):
    """Player failed before any PCM bytes were written (safe to fall back)."""


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chipflow",
        description="Procedural 4-channel chip music (Phase 1 slices 1-3)",
        epilog=(
            "Examples:\n"
            "  ./chipflow render --preset christmas --seed 1 --bars 8 "
            "--out out/christmas.wav\n"
            "  ./chipflow play --preset lofi-coding --seed 1\n"
            "  ./chipflow play --preset lofi-coding --patterns 4\n"
            "  ./chipflow tui --preset lofi-coding\n"
            "  PYTHONPATH=src python3 -m chipflow render --preset techno "
            "--seed 1 --bars 8 --out out/techno.wav --play"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    render = subparsers.add_parser("render", help="Render a preset to a WAV file")
    render.add_argument("--preset", required=True, help="Built-in preset name")
    render.add_argument("--seed", type=int, default=1, help="Deterministic seed (default 1)")
    render.add_argument(
        "--bars", type=int, default=8, help="Number of bars to render (default 8)"
    )
    render.add_argument("--out", required=True, help="Output WAV path (parent dirs created)")
    render.add_argument(
        "--play",
        action="store_true",
        help="Play the rendered WAV via pw-play, falling back to aplay -q",
    )
    play = subparsers.add_parser(
        "play",
        help=(
            "Endless gapless playback: stream raw PCM to pw-cat or aplay "
            "(pw-cat falls back to aplay only if it fails before audio starts)"
        ),
        description=(
            "Endless gapless playback: streams raw S16LE mono 44.1 kHz PCM to "
            "a player's stdin:\n"
            "  pw-cat -p --raw --format s16 --rate 44100 --channels 1 -\n"
            "  aplay -q -t raw -f S16_LE -r 44100 -c 1 -\n"
            "pw-cat is preferred; falls back to aplay only if pw-cat fails "
            "before any\n"
            "audio starts. A mid-stream failure stops with a clear error "
            "instead of\n"
            "resuming."
        ),
        epilog=(
            "Press Ctrl+C to stop playback cleanly. Use --patterns N to stop "
            "after N\n"
            "64-row patterns (testing/automation)."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    play.add_argument("--preset", required=True, help="Built-in preset name")
    play.add_argument("--seed", type=int, default=1, help="Deterministic seed (default 1)")
    play.add_argument(
        "--patterns",
        type=int,
        default=None,
        help="Stop after mixing N 64-row patterns (testing/automation)",
    )
    tui = subparsers.add_parser(
        "tui",
        help=(
            "Interactive curses TUI: live controls (Tempo, Key, Scale, "
            "Complexity) + load meter"
        ),
        description=(
            "Interactive keyboard-first curses TUI for endless playback with "
            "four live controls applied at the next 4-bar (64-row) pattern "
            "boundary and a 1 Hz load meter (engine/system CPU, RAM, audio "
            "queue)."
        ),
        epilog=(
            "Keys: Up/Down select | Left/Right adjust | PgUp/PgDn coarse | "
            "Esc cancel | ? help | q quit\n"
            "Requires an interactive terminal (stdin and stdout must be a TTY) "
            "of at least 80x24."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    tui.add_argument("--preset", required=True, help="Built-in preset name")
    tui.add_argument("--seed", type=int, default=1, help="Deterministic seed (default 1)")
    tui.add_argument(
        "--lang",
        choices=("sv", "en"),
        default=None,
        help="UI language (default from locale: sv else en)",
    )
    return parser


def _play_wav(path: str) -> int:
    candidates: list[tuple[str, list[str]]] = []
    pw_play = shutil.which("pw-play")
    if pw_play is not None:
        candidates.append(("pw-play", [pw_play, "--", path]))
    aplay = shutil.which("aplay")
    if aplay is not None:
        candidates.append(("aplay", [aplay, "-q", "--", path]))
    if not candidates:
        print(
            "chipflow: error: --play needs 'pw-play' or 'aplay' on PATH",
            file=sys.stderr,
        )
        return 1
    failures: list[str] = []
    for label, command in candidates:
        try:
            result = subprocess.run(command, check=False)
        except OSError as exc:
            failures.append(f"{label}: {exc}")
            continue
        if result.returncode == 0:
            return 0
        failures.append(f"{label} exited with status {result.returncode}")
    print(
        "chipflow: error: could not play audio: " + "; ".join(failures),
        file=sys.stderr,
    )
    return 1


def _cleanup_player(proc) -> None:
    if proc is None:
        return
    try:
        if proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
            try:
                proc.wait(timeout=1.0)
            except Exception:
                try:
                    proc.kill()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=1.0)
                except Exception:
                    pass
    finally:
        try:
            if proc.stdin is not None:
                proc.stdin.close()
        except OSError:
            pass


def _attempt_stream(
    command: list[str],
    card,
    seed: int,
    patterns: int | None,
) -> tuple[str, str]:
    """Run one player attempt; cleanup always runs. Returns (outcome, message)."""
    label = command[0].rsplit("/", 1)[-1]
    proc = None
    streamer = None
    bytes_sent = 0
    try:
        try:
            proc = subprocess.Popen(command, stdin=subprocess.PIPE)
        except OSError as exc:
            return ("early_failure", f"could not start {label}: {exc}")
        if proc.stdin is None:
            return ("early_failure", f"{label} stdin pipe is unavailable")

        def write_pcm(data: bytes) -> None:
            nonlocal bytes_sent
            if proc.poll() is not None:
                if bytes_sent == 0:
                    raise _EarlyPlayerFailure(
                        f"{label} exited with status {proc.returncode} "
                        "before any PCM was written"
                    )
                raise BrokenPipeError(
                    f"{label} exited with status {proc.returncode} mid-stream; "
                    "cannot resume gaplessly"
                )
            try:
                proc.stdin.write(data)
                proc.stdin.flush()
            except (BrokenPipeError, OSError) as exc:
                if bytes_sent == 0:
                    raise _EarlyPlayerFailure(
                        f"{label} failed before any PCM was written: {exc}"
                    ) from exc
                raise BrokenPipeError(
                    f"{label} failed mid-stream: {exc}; cannot resume gaplessly"
                ) from exc
            bytes_sent += len(data)

        factory = default_pattern_factory(card, seed)
        streamer = PcmStreamer(factory, write_pcm, patterns=patterns)
        streamer.run()
        try:
            proc.stdin.close()
        except OSError:
            pass
        returncode = proc.wait()
        if returncode != 0:
            return ("failure", f"{label} exited with status {returncode}")
        return ("ok", "")
    except KeyboardInterrupt:
        return ("interrupt", "")
    except _EarlyPlayerFailure as exc:
        return ("early_failure", str(exc))
    except Exception as exc:  # noqa: BLE001 - CLI convention: clear error, no traceback
        message = str(exc) or type(exc).__name__
        return ("failure", message)
    finally:
        if streamer is not None:
            streamer.stop()
        _cleanup_player(proc)


def _play_endless(card, seed: int, patterns: int | None) -> int:
    commands = find_player_commands()
    if not commands:
        print(
            "chipflow: error: play needs 'pw-cat' or 'aplay' on PATH",
            file=sys.stderr,
        )
        return 1
    early_failures: list[str] = []
    for command in commands:
        outcome, message = _attempt_stream(command, card, seed, patterns)
        if outcome == "ok":
            return 0
        if outcome == "interrupt":
            return 130
        if outcome == "early_failure":
            early_failures.append(message)
            continue
        print(f"chipflow: error: {message}", file=sys.stderr)
        return 1
    print(
        "chipflow: error: could not start audio player: " + "; ".join(early_failures),
        file=sys.stderr,
    )
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "tui":
        lang = args.lang if args.lang is not None else detect_lang()
        lang = resolve_lang_for_terminal(normalize_lang(lang))
        try:
            card = load_preset(args.preset)
        except (StyleCardError, ValueError) as exc:
            message = str(exc)
            if isinstance(exc, StyleCardError) and message.startswith(
                "unknown preset "
            ):
                available = ", ".join(list_presets()) or t(lang, "not_available")
                message = t(
                    lang,
                    "error_unknown_preset",
                    preset=args.preset,
                    available=available,
                )
            print(t(lang, "error_prefix", message=message), file=sys.stderr)
            return 1
        from .tui.app import run_tui

        return run_tui(card, args.seed, lang)
    if args.command == "play":
        if args.patterns is not None and args.patterns < 1:
            parser.error("--patterns must be >= 1")
        try:
            card = load_preset(args.preset)
        except (StyleCardError, ValueError) as exc:
            print(f"chipflow: error: {exc}", file=sys.stderr)
            return 1
        return _play_endless(card, args.seed, args.patterns)

    if args.bars < 1:
        parser.error("--bars must be >= 1")
    try:
        card = load_preset(args.preset)
        track = compose_bars(card, args.seed, args.bars)
        samples = render_events(
            card,
            track.events,
            track.total_rows,
            speed=track.speed,
        )
        out_path = write_wav(args.out, samples)
    except (StyleCardError, ValueError, OSError) as exc:
        print(f"chipflow: error: {exc}", file=sys.stderr)
        return 1

    duration = len(samples) / SAMPLE_RATE
    print(f"Wrote {out_path} ({duration:.2f} s, {SAMPLE_RATE} Hz mono 16-bit)")
    if args.play:
        return _play_wav(str(out_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
