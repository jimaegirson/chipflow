"""Background playback controller for the curses TUI.

Runs the raw-PCM player subprocess and ``PcmStreamer`` off the UI thread so the
curses loop can keep reading keys. Preserves the slice-2 semantics: pw-cat
preferred with early-failure fallback to aplay from pattern 0, mid-stream
failures are clear errors without silent restart, and cleanup always runs.
"""

from __future__ import annotations

import subprocess
import threading
from typing import Callable, Optional

from ..audio.streamer import CardPatternSource, PcmStreamer
from ..i18n import t
from ..stylecard import StyleCard


class _EarlyPlayerFailure(RuntimeError):
    """Player failed before any PCM bytes were written (safe to fall back)."""


class TuiPlayback:
    """Owns the background playback thread and exposes controls/stats."""

    def __init__(
        self,
        commands: list[list[str]],
        card: StyleCard,
        seed: int,
        lang: str = "en",
        *,
        popen: Optional[Callable] = None,
        source_factory: Optional[Callable[[StyleCard, int], object]] = None,
    ) -> None:
        self._commands = [list(command) for command in commands]
        self._lang = lang
        self._popen = popen if popen is not None else subprocess.Popen
        self._source_factory = source_factory or CardPatternSource
        self._source = self._source_factory(card, seed)
        self._lock = threading.Lock()
        self._cleanup_lock = threading.Lock()
        self._streamer: Optional[PcmStreamer] = None
        self._proc = None
        self._pending_card: Optional[StyleCard] = None
        self._card_version_base = 0
        self._stop_event = threading.Event()
        self._finished = threading.Event()
        self._started = False
        self._outcome: Optional[str] = None
        self._message = ""
        self._thread = threading.Thread(
            target=self._run,
            name="chipflow-tui-playback",
            daemon=True,
        )

    def start(self) -> None:
        if self._started:
            raise RuntimeError("TuiPlayback.start() can only be called once")
        self._started = True
        self._thread.start()

    def set_lang(self, lang: str) -> None:
        """Update the language used for playback error messages."""
        self._lang = lang

    @property
    def finished(self) -> bool:
        return self._finished.is_set()

    @property
    def player_running(self) -> Optional[bool]:
        if not self._started:
            return None
        return not self._finished.is_set() and not self._stop_event.is_set()

    def result(self) -> tuple[Optional[str], str]:
        with self._lock:
            return self._outcome, self._message

    def wait(self, timeout: Optional[float] = None) -> bool:
        return self._finished.wait(timeout)

    def stats(self):
        with self._lock:
            streamer = self._streamer
        if streamer is None:
            return None
        snapshot = streamer.stats_snapshot()
        applied = snapshot.applied_card
        if applied is not None:
            with self._lock:
                pending = self._pending_card
                if pending is not None and pending == applied:
                    # The commit has been reported through stats; do not replay
                    # this stale pending card into a fallback player attempt.
                    self._pending_card = None
        return snapshot

    def request_card(self, card: StyleCard) -> None:
        with self._lock:
            self._pending_card = card
            streamer = self._streamer
        if streamer is not None:
            streamer.request_card(card)

    def cancel_pending_card(self) -> None:
        with self._lock:
            self._pending_card = None
            streamer = self._streamer
        if streamer is not None:
            streamer.cancel_pending_card()

    def stop(self, timeout: float = 3.0) -> bool:
        """Stop playback and wait for the background thread; True if stopped."""
        self._stop_event.set()
        with self._lock:
            streamer = self._streamer
            proc = self._proc
        if streamer is not None:
            try:
                streamer.stop()
            except Exception:  # noqa: BLE001 - cleanup must not raise
                pass
        self._cleanup_proc(proc)
        if (
            self._thread.is_alive()
            and threading.current_thread() is not self._thread
        ):
            self._thread.join(timeout=timeout)
        if self._thread.is_alive():
            return False
        return True

    def _finish(self, outcome: str, message: str) -> None:
        with self._lock:
            self._outcome = outcome
            self._message = message
        self._finished.set()

    def _cleanup_proc(self, proc) -> None:
        if proc is None:
            return
        with self._cleanup_lock:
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
                except Exception:  # noqa: BLE001 - cleanup must not raise
                    pass

    def _apply_pending_to_streamer(self, streamer: PcmStreamer) -> None:
        with self._lock:
            pending = self._pending_card
        if pending is None:
            return
        streamer.request_card(pending)

    def _attempt(self, command: list[str]) -> tuple[str, str]:
        lang = self._lang
        label = command[0].rsplit("/", 1)[-1]
        proc = None
        streamer = None
        bytes_sent = 0
        if self._stop_event.is_set():
            return ("stopped", "")
        try:
            try:
                proc = self._popen(
                    command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except OSError as exc:
                return (
                    "early_failure",
                    t(lang, "error_player_start", label=label, detail=str(exc)),
                )
            with self._lock:
                stopped_before_publish = self._stop_event.is_set()
                if not stopped_before_publish:
                    self._proc = proc
            if stopped_before_publish:
                # stop() ran while Popen was still in flight; do not publish
                # or stream to this just-created player.
                return ("stopped", "")
            if proc.stdin is None:
                return ("early_failure", t(lang, "error_player_stdin", label=label))

            def write_pcm(data: bytes) -> None:
                nonlocal bytes_sent
                if proc.poll() is not None:
                    if bytes_sent == 0:
                        raise _EarlyPlayerFailure(
                            t(
                                lang,
                                "error_player_early_exit",
                                label=label,
                                status=proc.returncode,
                            )
                        )
                    raise BrokenPipeError(
                        t(
                            lang,
                            "error_player_mid_exit",
                            label=label,
                            status=proc.returncode,
                        )
                    )
                try:
                    proc.stdin.write(data)
                    proc.stdin.flush()
                except (BrokenPipeError, OSError) as exc:
                    if bytes_sent == 0:
                        raise _EarlyPlayerFailure(
                            t(
                                lang,
                                "error_player_early_write",
                                label=label,
                                detail=str(exc),
                            )
                        ) from exc
                    raise BrokenPipeError(
                        t(
                            lang,
                            "error_player_mid_write",
                            label=label,
                            detail=str(exc),
                        )
                    ) from exc
                bytes_sent += len(data)

            if self._stop_event.is_set():
                return ("stopped", "")
            with self._lock:
                version_start = self._card_version_base
            streamer = PcmStreamer(
                self._source.build,
                write_pcm,
                card_source=self._source,
                card_version_start=version_start,
            )
            with self._lock:
                stopped_before_publish = self._stop_event.is_set()
                if not stopped_before_publish:
                    self._streamer = streamer
            if stopped_before_publish:
                streamer.stop()
                return ("stopped", "")
            self._apply_pending_to_streamer(streamer)
            if self._stop_event.is_set():
                return ("stopped", "")
            streamer.run()
            if self._stop_event.is_set():
                return ("stopped", "")
            try:
                proc.stdin.close()
            except OSError:
                pass
            returncode = proc.wait()
            if returncode != 0:
                return (
                    "failure",
                    t(lang, "error_player_exit", label=label, status=returncode),
                )
            return ("ok", "")
        except KeyboardInterrupt:
            return ("interrupt", "")
        except _EarlyPlayerFailure as exc:
            if self._stop_event.is_set():
                return ("stopped", "")
            return ("early_failure", str(exc))
        except Exception as exc:  # noqa: BLE001 - CLI/TUI convention: clear error
            if self._stop_event.is_set():
                return ("stopped", "")
            return ("failure", str(exc) or type(exc).__name__)
        finally:
            final_version = 0
            if streamer is not None:
                try:
                    final_version = streamer.stats_snapshot().card_version
                except Exception:  # noqa: BLE001 - cleanup must not raise
                    final_version = 0
                streamer.stop()
            with self._lock:
                if final_version > self._card_version_base:
                    self._card_version_base = final_version
                if self._streamer is streamer:
                    self._streamer = None
            self._cleanup_proc(proc)
            with self._lock:
                if self._proc is proc:
                    self._proc = None

    def _run(self) -> None:
        try:
            early_failures: list[str] = []
            for command in self._commands:
                if self._stop_event.is_set():
                    self._finish("stopped", "")
                    return
                outcome, message = self._attempt(command)
                if self._stop_event.is_set() and outcome != "interrupt":
                    self._finish("stopped", "")
                    return
                if outcome == "ok":
                    self._finish("ok", "")
                    return
                if outcome == "stopped":
                    self._finish("stopped", "")
                    return
                if outcome == "interrupt":
                    self._finish("interrupt", "")
                    return
                if outcome == "early_failure":
                    early_failures.append(message)
                    continue
                self._finish("failure", message)
                return
            self._finish(
                "failure",
                t(
                    self._lang,
                    "error_no_player_command",
                    failures="; ".join(early_failures),
                ),
            )
        except BaseException as exc:  # noqa: BLE001 - never leak a thread traceback
            if self._stop_event.is_set():
                self._finish("stopped", "")
            else:
                self._finish("failure", str(exc) or type(exc).__name__)
