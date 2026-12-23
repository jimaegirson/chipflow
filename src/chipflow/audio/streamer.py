"""Endless gapless raw-PCM streamer for Phase 1 slices 2-3.

A background producer composes and mixes 64-row patterns ahead into a small
bounded queue (default 3 patterns). The consumer writes each pattern's raw
S16LE mono 44.1 kHz PCM to the audio sink; when the queue is full the producer
blocks, so memory stays bounded and no pattern history is kept. Playback
cycles sections endlessly with a fresh derived seed per cycle.

Slice 3 adds dynamic style-card controls: ``request_card`` queues a validated
pending card which the producer commits at the next pattern boundary, flushing
queued-but-unsent patterns from the old card. The first new-card pattern is
built before the old queue is flushed; a failed build restores the source card
and leaves the old queue/card version/applied metadata intact while the error
propagates to the consumer. ``stats_snapshot`` exposes a thread-safe snapshot
(queue length/capacity, last mix time, producer-late counter, counters, applied
card and now-playing section metadata) for the TUI load meter. ``play`` keeps
using the unchanged generic factory path.
"""

from __future__ import annotations

import shutil
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Optional, Union

from ..composer.arranger import PATTERN_ROWS, compose_endless_pattern, endless_context
from ..stylecard import StyleCard
from .mixer import DEFAULT_SPEED, render_events
from .pcm import pcm16_bytes
from .samples import SAMPLE_RATE


@dataclass(frozen=True)
class PatternChunk:
    """One pattern buffer plus optional now-playing metadata."""

    data: bytes
    section_name: Optional[str] = None
    energy: Optional[float] = None


PatternFactory = Callable[[int], Union[bytes, bytearray, PatternChunk]]

_STOP = object()
_END = object()

# A consumer must wait at least this long on an empty queue after playback has
# started before it counts as producer-late; short scheduling/flush gaps do not.
PRODUCER_LATE_GRACE_S = 0.2


@dataclass(frozen=True)
class StreamStats:
    """Immutable stats snapshot safe to hand to another thread."""

    queue_len: int
    queue_capacity: int
    last_mix_ms: Optional[float]
    producer_late: int
    patterns_produced: int
    patterns_written: int
    bytes_written: int
    card_version: int
    applied_card: Optional[StyleCard]
    applied_at_pattern: Optional[int]
    now_playing_index: Optional[int]
    now_playing_section: Optional[str]
    now_playing_energy: Optional[float]


@dataclass
class _QueuedPattern:
    index: int
    version: int
    data: bytes
    section_name: Optional[str]
    energy: Optional[float]


def find_player_commands(
    which: Callable[[str], Optional[str]] = shutil.which,
) -> list[list[str]]:
    """Return raw-PCM stdin player commands in preference order.

    pw-cat is preferred (with ``--raw`` so stdin is read as raw PCM rather than
    probed as a container file), followed by aplay. The CLI may safely retry
    the next command from the start only if the previous player fails before
    any PCM bytes were written; mid-stream failures cannot resume gaplessly.
    """
    commands: list[list[str]] = []
    pw_cat = which("pw-cat")
    if pw_cat:
        commands.append(
            [
                pw_cat,
                "-p",
                "--raw",
                "--format",
                "s16",
                "--rate",
                str(SAMPLE_RATE),
                "--channels",
                "1",
                "-",
            ]
        )
    aplay = which("aplay")
    if aplay:
        commands.append(
            [
                aplay,
                "-q",
                "-t",
                "raw",
                "-f",
                "S16_LE",
                "-r",
                str(SAMPLE_RATE),
                "-c",
                "1",
                "-",
            ]
        )
    return commands


def find_player_command(
    which: Callable[[str], Optional[str]] = shutil.which,
) -> Optional[list[str]]:
    """Return the preferred raw-PCM stdin player command, or None."""
    commands = find_player_commands(which)
    return commands[0] if commands else None


def default_pattern_factory(card: StyleCard, seed: int) -> PatternFactory:
    """Return a pattern-index -> raw S16LE PCM factory for endless play."""

    def build(pattern_index: int) -> bytes:
        events = compose_endless_pattern(card, seed, pattern_index)
        samples = render_events(card, events, PATTERN_ROWS, speed=DEFAULT_SPEED)
        return pcm16_bytes(samples)

    return build


class CardPatternSource:
    """Pattern source whose current style card can be replaced at boundaries.

    The source is intentionally small and duck-typed for the streamer:
    ``build(pattern_index) -> PatternChunk`` and ``set_card(card)``. The
    streamer calls ``set_card`` from its producer thread when a pending card is
    committed; ``build`` takes a snapshot of the current card under a lock so a
    single pattern is always rendered with one whole card (no mid-pattern
    changes).
    """

    def __init__(self, card: StyleCard, seed: int) -> None:
        if not isinstance(card, StyleCard):
            raise TypeError(f"card must be a StyleCard, got {type(card).__name__}")
        if not isinstance(seed, int) or isinstance(seed, bool):
            raise ValueError("seed must be an integer")
        self._lock = threading.Lock()
        self._card = card
        self._seed = seed

    @property
    def card(self) -> StyleCard:
        with self._lock:
            return self._card

    def set_card(self, card: StyleCard) -> None:
        if not isinstance(card, StyleCard):
            raise TypeError(f"card must be a StyleCard, got {type(card).__name__}")
        with self._lock:
            self._card = card

    def build(self, pattern_index: int) -> PatternChunk:
        with self._lock:
            card = self._card
            seed = self._seed
        events = compose_endless_pattern(card, seed, pattern_index)
        samples = render_events(card, events, PATTERN_ROWS, speed=DEFAULT_SPEED)
        data = pcm16_bytes(samples)
        context = endless_context(card, seed, pattern_index)
        return PatternChunk(
            data=data,
            section_name=context.section_name,
            energy=context.energy,
        )


class PcmStreamer:
    """Bounded producer-thread pattern mixer streaming to a byte sink."""

    def __init__(
        self,
        pattern_factory: PatternFactory,
        write: Callable[[bytes], None],
        *,
        patterns: Optional[int] = None,
        queue_maxsize: int = 3,
        start_pattern: int = 0,
        card_source=None,
        card_version_start: int = 0,
    ) -> None:
        if not callable(pattern_factory):
            raise TypeError("pattern_factory must be callable")
        if not callable(write):
            raise TypeError("write must be callable")
        if card_source is not None and (
            not callable(getattr(card_source, "build", None))
            or not callable(getattr(card_source, "set_card", None))
        ):
            raise TypeError("card_source must provide build() and set_card()")
        if patterns is not None and (
            not isinstance(patterns, int) or isinstance(patterns, bool) or patterns < 1
        ):
            raise ValueError("patterns must be a positive integer or None")
        if (
            not isinstance(queue_maxsize, int)
            or isinstance(queue_maxsize, bool)
            or queue_maxsize < 1
        ):
            raise ValueError("queue_maxsize must be a positive integer")
        if (
            not isinstance(start_pattern, int)
            or isinstance(start_pattern, bool)
            or start_pattern < 0
        ):
            raise ValueError("start_pattern must be a non-negative integer")
        if (
            not isinstance(card_version_start, int)
            or isinstance(card_version_start, bool)
            or card_version_start < 0
        ):
            raise ValueError("card_version_start must be a non-negative integer")
        self._pattern_factory = pattern_factory
        self._write = write
        self._limit = patterns
        self._start_pattern = start_pattern
        self._card_source = card_source
        self._cond = threading.Condition()
        self._items: "deque[_QueuedPattern]" = deque()
        self._stop_event = threading.Event()
        self._thread = threading.Thread(
            target=self._produce,
            name="chipflow-pcm-producer",
            daemon=True,
        )
        self._started = False
        self._producer_done = False
        self._pending_card: Optional[StyleCard] = None
        self._card_version = card_version_start
        self._rebuilding = False
        self._applied_card: Optional[StyleCard] = None
        self._applied_at_pattern: Optional[int] = None
        self._last_mix_ms: Optional[float] = None
        self._producer_late = 0
        self._now_playing_index: Optional[int] = None
        self._now_playing_section: Optional[str] = None
        self._now_playing_energy: Optional[float] = None
        self.error: Optional[BaseException] = None
        self.queue_maxsize = queue_maxsize
        self.patterns_produced = 0
        self.patterns_written = 0
        self.bytes_written = 0

    @property
    def stop_event(self) -> threading.Event:
        return self._stop_event

    def stop(self) -> None:
        self._stop_event.set()
        with self._cond:
            self._cond.notify_all()

    def request_card(self, card: StyleCard) -> None:
        """Queue a pending card; committed at the next pattern boundary."""
        if self._card_source is None:
            raise RuntimeError("streamer was created without a card_source")
        if not isinstance(card, StyleCard):
            raise TypeError("card must be a StyleCard")
        with self._cond:
            self._pending_card = card
            self._cond.notify_all()

    def cancel_pending_card(self) -> None:
        """Cancel a queued pending card request that has not been committed."""
        if self._card_source is None:
            raise RuntimeError("streamer was created without a card_source")
        with self._cond:
            self._pending_card = None
            self._cond.notify_all()

    def stats_snapshot(self) -> StreamStats:
        """Return a thread-safe snapshot of streamer counters and metadata."""
        with self._cond:
            return StreamStats(
                queue_len=len(self._items),
                queue_capacity=self.queue_maxsize,
                last_mix_ms=self._last_mix_ms,
                producer_late=self._producer_late,
                patterns_produced=self.patterns_produced,
                patterns_written=self.patterns_written,
                bytes_written=self.bytes_written,
                card_version=self._card_version,
                applied_card=self._applied_card,
                applied_at_pattern=self._applied_at_pattern,
                now_playing_index=self._now_playing_index,
                now_playing_section=self._now_playing_section,
                now_playing_energy=self._now_playing_energy,
            )

    def _build_chunk(self, index: int) -> PatternChunk:
        raw = self._pattern_factory(index)
        if isinstance(raw, PatternChunk):
            if not isinstance(raw.data, (bytes, bytearray)):
                raise TypeError(
                    "pattern factory PatternChunk.data must be bytes, "
                    f"got {type(raw.data).__name__}"
                )
            return PatternChunk(
                data=bytes(raw.data),
                section_name=raw.section_name,
                energy=raw.energy,
            )
        if isinstance(raw, (bytes, bytearray)):
            return PatternChunk(data=bytes(raw))
        raise TypeError(
            "pattern factory must return bytes or PatternChunk, "
            f"got {type(raw).__name__}"
        )

    def _put_pattern(self, item: _QueuedPattern) -> str:
        """Enqueue a pattern; returns ok, stopped or cancel (pending card)."""
        with self._cond:
            while True:
                if self._stop_event.is_set():
                    return "stopped"
                if self._pending_card is not None and self._card_source is not None:
                    return "cancel"
                if len(self._items) < self.queue_maxsize:
                    self._items.append(item)
                    self._cond.notify_all()
                    return "ok"
                self._cond.wait(timeout=0.05)

    def _restore_source_card(self, source, old_card) -> None:
        if old_card is None:
            return
        try:
            source.set_card(old_card)
        except Exception:  # noqa: BLE001 - rollback is best-effort cleanup
            pass

    def _commit_pending_card(self, index: int):
        """Commit a pending card at a pattern boundary.

        Builds the first new-card pattern before flushing the old queue so a
        failed build can restore the source card and leave the old queue,
        card version and applied metadata untouched. Returns
        ``(next_index, prebuilt_item_or_None, mix_ms_or_None)``; on success the
        prebuilt item is already appended to the (cleared) queue.
        """
        with self._cond:
            if self._pending_card is None or self._card_source is None:
                return index, None, None
            card = self._pending_card
            self._pending_card = None
            source = self._card_source
            target = index
            if self._items and self._items[0].index < target:
                target = self._items[0].index
            try:
                old_card = getattr(source, "card", None)
            except Exception:  # noqa: BLE001 - duck-typed source without card
                old_card = None
            # Hold the consumer on the old queue while the new-card pattern is
            # built; waiting here is a rebuild wait, not producer starvation.
            self._rebuilding = True
            self._cond.notify_all()

        started = time.perf_counter()
        try:
            source.set_card(card)
            chunk = self._build_chunk(target)
            mix_ms = (time.perf_counter() - started) * 1000.0
        except BaseException:
            self._restore_source_card(source, old_card)
            with self._cond:
                self._rebuilding = False
                if self._pending_card is None:
                    self._pending_card = card
                self._cond.notify_all()
            raise

        if self._stop_event.is_set():
            self._restore_source_card(source, old_card)
            with self._cond:
                self._rebuilding = False
                if self._pending_card is None:
                    self._pending_card = card
                self._cond.notify_all()
            return index, None, None

        with self._cond:
            new_version = self._card_version + 1
            if self._items:
                earliest = self._items[0].index
                if earliest < target:
                    target = earliest
                # Drop every queued-but-unsent pattern rendered with the old
                # card and resume from the earliest of those pattern indices so
                # the new card takes over at the very next boundary.
                self._items.clear()
            self._card_version = new_version
            self._applied_card = card
            self._applied_at_pattern = target
            self._last_mix_ms = mix_ms
            item = _QueuedPattern(
                index=target,
                version=new_version,
                data=chunk.data,
                section_name=chunk.section_name,
                energy=chunk.energy,
            )
            self._items.append(item)
            self._rebuilding = False
            self._cond.notify_all()
            return target, item, mix_ms

    def _produce(self) -> None:
        index = self._start_pattern
        produced = 0
        try:
            while True:
                if self._stop_event.is_set():
                    return
                if self._limit is not None and produced >= self._limit:
                    break
                index, prebuilt, mix_ms = self._commit_pending_card(index)
                if self._stop_event.is_set():
                    return
                if prebuilt is not None:
                    produced += 1
                    with self._cond:
                        self.patterns_produced = produced
                        if mix_ms is not None:
                            self._last_mix_ms = mix_ms
                    index += 1
                    continue
                started = time.perf_counter()
                chunk = self._build_chunk(index)
                mix_ms = (time.perf_counter() - started) * 1000.0
                item = _QueuedPattern(
                    index=index,
                    version=self._card_version,
                    data=chunk.data,
                    section_name=chunk.section_name,
                    energy=chunk.energy,
                )
                status = self._put_pattern(item)
                if status == "stopped":
                    return
                if status == "cancel":
                    # A pending card arrived while this old-card pattern was
                    # being prepared; commit it and rebuild this index.
                    continue
                produced += 1
                with self._cond:
                    self.patterns_produced = produced
                    self._last_mix_ms = mix_ms
                index += 1
        except BaseException as exc:  # propagate generation errors to consumer
            with self._cond:
                self.error = exc
                self._producer_done = True
                self._cond.notify_all()
            return
        with self._cond:
            self._producer_done = True
            self._cond.notify_all()

    def _next_item(self):
        """Wait for the next usable pattern item; returns item, _END or _STOP."""
        grace_started: Optional[float] = None
        counted = False
        with self._cond:
            while True:
                if self._stop_event.is_set():
                    return _STOP
                if self._rebuilding:
                    # Card commit/rebuild waits are not producer starvation.
                    grace_started = None
                    counted = False
                    self._cond.wait(timeout=0.05)
                    continue
                if self._items:
                    item = self._items.popleft()
                    if item.version < self._card_version:
                        # Stale old-card item (defensive; commit flushes too).
                        self._cond.notify_all()
                        continue
                    self._cond.notify_all()
                    return item
                if self.error is not None:
                    raise self.error
                if self._producer_done:
                    return _END
                # Startup wait before the first pattern is not playback
                # starvation. Once audio has started, require a short grace
                # window before counting an empty-queue wait as producer-late.
                if self.patterns_written > 0 and not counted:
                    now = time.monotonic()
                    if grace_started is None:
                        grace_started = now
                    elif now - grace_started >= PRODUCER_LATE_GRACE_S:
                        self._producer_late += 1
                        counted = True
                self._cond.wait(timeout=0.05)

    def run(self) -> int:
        """Consume queued patterns into the sink until done/stopped; return count."""
        if self._started:
            raise RuntimeError("PcmStreamer.run() can only be called once")
        self._started = True
        self._thread.start()
        try:
            while True:
                item = self._next_item()
                if item is _STOP or item is _END:
                    break
                with self._cond:
                    if self._stop_event.is_set():
                        break
                    self._now_playing_index = item.index
                    self._now_playing_section = item.section_name
                    self._now_playing_energy = item.energy
                self._write(item.data)
                with self._cond:
                    self.patterns_written += 1
                    self.bytes_written += len(item.data)
        finally:
            self._stop_event.set()
            with self._cond:
                self._cond.notify_all()
            self._thread.join(timeout=5.0)
        if self.error is not None:
            raise self.error
        return self.patterns_written
