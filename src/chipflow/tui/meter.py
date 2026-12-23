"""Real-time load meter for Phase 1 slice 3.

Metrics are collected through injectable providers so tests never depend on
real ``/proc`` content or wall-clock timing:

- engine CPU % of one core: process CPU time delta / wall delta (all threads)
- system CPU %: ``/proc/stat`` deltas (aggregate across cores)
- RSS MB: ``/proc/self/status`` VmRSS, falling back to ``/proc/self/statm``
- audio: queue length/capacity, last mix ms and producer-late from the streamer

Missing sources return ``None`` and render as ``n/a`` (or the whole line as
``Meter n/a`` when no measurement is available), never as 0%.
"""

from __future__ import annotations

import os
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from ..audio.streamer import StreamStats
from ..i18n import t

PROC_STAT_PATH = Path("/proc/stat")
PROC_SELF_STATUS_PATH = Path("/proc/self/status")
PROC_SELF_STATM_PATH = Path("/proc/self/statm")

CPU_SMOOTH_WINDOW_S = 3.0

ENGINE_HIGH_PCT = 30.0
ENGINE_LOW_PCT = 25.0
ENGINE_ENTER_S = 5.0
ENGINE_CLEAR_S = 10.0

RAM_WARN_MB = 900.0
RAM_CLEAR_MB = 850.0
RAM_ENTER_S = 5.0
RAM_CLEAR_S = 10.0

SYSTEM_HIGH_PCT = 90.0
SYSTEM_LOW_PCT = 85.0
SYSTEM_ENTER_S = 5.0
SYSTEM_CLEAR_S = 10.0

# Cumulative producer-late count clears from the warning slot after this many
# seconds without a new increment; a new increment re-arms the warning.
PRODUCER_LATE_CLEAR_S = 10.0

WARNING_PLAYER_STOPPED = "player_stopped"
WARNING_PRODUCER_LATE = "producer_late"
WARNING_ENGINE_BUDGET = "engine_budget"
WARNING_RAM_BUDGET = "ram_budget"
WARNING_SYSTEM_CPU = "system_cpu"


def _read_text(path: Path | str) -> Optional[str]:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def parse_proc_stat(text: Optional[str]) -> Optional[tuple[float, float]]:
    """Parse aggregate ``cpu`` line from /proc/stat -> (busy, total) ticks."""
    if not text:
        return None
    for line in text.splitlines():
        if not line.startswith("cpu "):
            continue
        fields = line.split()
        if len(fields) < 5:
            return None
        try:
            values = [int(value) for value in fields[1:]]
        except ValueError:
            return None
        if len(values) < 4:
            return None
        # user nice system idle iowait irq softirq steal [guest guest_nice]
        core = values[:8]
        total = sum(core)
        if total <= 0:
            return None
        idle_all = values[3] + (values[4] if len(values) > 4 else 0)
        busy = total - idle_all
        if busy < 0:
            return None
        return float(busy), float(total)
    return None


def parse_vm_rss_mb(status_text: Optional[str]) -> Optional[float]:
    """Parse ``VmRSS: ... kB`` from /proc/self/status content into MB."""
    if not status_text:
        return None
    for line in status_text.splitlines():
        if line.startswith("VmRSS:"):
            parts = line.split()
            if len(parts) < 2:
                return None
            try:
                kb = float(parts[1])
            except ValueError:
                return None
            if kb < 0:
                return None
            return kb / 1024.0
    return None


def parse_statm_rss_mb(statm_text: Optional[str], page_size: int) -> Optional[float]:
    """Parse resident pages (second field) from /proc/self/statm into MB."""
    if not statm_text or page_size <= 0:
        return None
    parts = statm_text.split()
    if len(parts) < 2:
        return None
    try:
        pages = int(parts[1])
    except ValueError:
        return None
    if pages < 0:
        return None
    return pages * page_size / (1024.0 * 1024.0)


def _default_page_size() -> Optional[int]:
    try:
        return int(os.sysconf("SC_PAGE_SIZE"))
    except (AttributeError, OSError, ValueError):
        return None


class EngineCpuProvider:
    """Process CPU % of one core from CPU-time/wall-time deltas (all threads)."""

    def __init__(
        self,
        cpu_time_fn: Callable[[], float] = time.process_time,
        wall_time_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._cpu_time_fn = cpu_time_fn
        self._wall_time_fn = wall_time_fn
        self._previous: Optional[tuple[float, float]] = None

    def sample(self) -> Optional[float]:
        try:
            cpu_time = float(self._cpu_time_fn())
            wall_time = float(self._wall_time_fn())
        except Exception:  # noqa: BLE001 - measurement failure -> n/a
            self._previous = None
            return None
        previous = self._previous
        self._previous = (cpu_time, wall_time)
        if previous is None:
            return None
        previous_cpu, previous_wall = previous
        delta_cpu = cpu_time - previous_cpu
        delta_wall = wall_time - previous_wall
        if delta_wall <= 0 or delta_cpu < 0:
            return None
        return max(0.0, (delta_cpu / delta_wall) * 100.0)


class SystemCpuProvider:
    """Aggregate system CPU % from /proc/stat deltas."""

    def __init__(
        self,
        read_stat_fn: Optional[Callable[[], Optional[str]]] = None,
        *,
        path: Path | str = PROC_STAT_PATH,
    ) -> None:
        self._read_stat_fn = read_stat_fn or (lambda: _read_text(path))
        self._previous: Optional[tuple[float, float]] = None

    def sample(self) -> Optional[float]:
        try:
            text = self._read_stat_fn()
        except Exception:  # noqa: BLE001 - measurement failure -> n/a
            self._previous = None
            return None
        parsed = parse_proc_stat(text)
        if parsed is None:
            self._previous = None
            return None
        busy, total = parsed
        previous = self._previous
        self._previous = (busy, total)
        if previous is None:
            return None
        delta_busy = busy - previous[0]
        delta_total = total - previous[1]
        if delta_total <= 0 or delta_busy < 0:
            return None
        return max(0.0, min(100.0, 100.0 * delta_busy / delta_total))


class RssProvider:
    """Resident set size in MB from /proc/self/status, then /proc/self/statm."""

    def __init__(
        self,
        read_status_fn: Optional[Callable[[], Optional[str]]] = None,
        read_statm_fn: Optional[Callable[[], Optional[str]]] = None,
        page_size_fn: Optional[Callable[[], Optional[int]]] = None,
        *,
        status_path: Path | str = PROC_SELF_STATUS_PATH,
        statm_path: Path | str = PROC_SELF_STATM_PATH,
    ) -> None:
        self._read_status_fn = read_status_fn or (lambda: _read_text(status_path))
        self._read_statm_fn = read_statm_fn or (lambda: _read_text(statm_path))
        self._page_size_fn = page_size_fn or _default_page_size

    def sample(self) -> Optional[float]:
        try:
            status_text = self._read_status_fn()
        except Exception:  # noqa: BLE001 - measurement failure -> n/a
            status_text = None
        rss = parse_vm_rss_mb(status_text)
        if rss is not None:
            return rss
        try:
            statm_text = self._read_statm_fn()
            page_size = self._page_size_fn()
        except Exception:  # noqa: BLE001 - measurement failure -> n/a
            return None
        if page_size is None:
            return None
        try:
            page_size = int(page_size)
        except (TypeError, ValueError):
            return None
        return parse_statm_rss_mb(statm_text, page_size)


def _sample_provider(provider) -> Optional[float]:
    if provider is None:
        return None
    try:
        if hasattr(provider, "sample"):
            value = provider.sample()
        elif callable(provider):
            value = provider()
        else:
            return None
    except Exception:  # noqa: BLE001 - measurement failure -> n/a
        return None
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")) or number < 0:
        return None
    return number


@dataclass(frozen=True)
class MetricSample:
    """One raw metric reading before smoothing/warning evaluation."""

    engine_cpu: Optional[float] = None
    system_cpu: Optional[float] = None
    rss_mb: Optional[float] = None
    last_mix_ms: Optional[float] = None
    queue_len: Optional[int] = None
    queue_capacity: Optional[int] = None
    producer_late: Optional[int] = None
    player_running: Optional[bool] = None


class MeterSampler:
    """Reads providers + streamer stats into a MetricSample."""

    def __init__(
        self,
        engine_cpu_provider=None,
        system_cpu_provider=None,
        rss_provider=None,
    ) -> None:
        self.engine_cpu_provider = (
            engine_cpu_provider if engine_cpu_provider is not None else EngineCpuProvider()
        )
        self.system_cpu_provider = (
            system_cpu_provider if system_cpu_provider is not None else SystemCpuProvider()
        )
        self.rss_provider = rss_provider if rss_provider is not None else RssProvider()

    def prime(self) -> None:
        """Establish CPU baselines so the first timed sample has a delta."""
        _sample_provider(self.engine_cpu_provider)
        _sample_provider(self.system_cpu_provider)

    def read(
        self,
        stats: Optional[StreamStats] = None,
        player_running: Optional[bool] = None,
    ) -> MetricSample:
        engine = _sample_provider(self.engine_cpu_provider)
        system = _sample_provider(self.system_cpu_provider)
        rss = _sample_provider(self.rss_provider)
        last_mix_ms = stats.last_mix_ms if stats is not None else None
        queue_len = stats.queue_len if stats is not None else None
        queue_capacity = stats.queue_capacity if stats is not None else None
        producer_late = stats.producer_late if stats is not None else None
        return MetricSample(
            engine_cpu=engine,
            system_cpu=system,
            rss_mb=rss,
            last_mix_ms=last_mix_ms,
            queue_len=queue_len,
            queue_capacity=queue_capacity,
            producer_late=producer_late,
            player_running=player_running,
        )


class _WindowAverage:
    """Arithmetic mean of samples within the last ``window_s`` seconds."""

    def __init__(self, window_s: float) -> None:
        self.window_s = window_s
        self._samples: "deque[tuple[float, float]]" = deque()

    def add(self, now: float, value: Optional[float]) -> Optional[float]:
        cutoff = now - self.window_s
        while self._samples and self._samples[0][0] < cutoff:
            self._samples.popleft()
        if value is not None:
            self._samples.append((now, value))
        if not self._samples:
            return None
        return sum(sample for _, sample in self._samples) / len(self._samples)


class Hysteresis:
    """Threshold latch with separate enter/clear conditions and delays."""

    def __init__(
        self,
        enter: Callable[[float], bool],
        clear: Callable[[float], bool],
        *,
        enter_delay: float,
        clear_delay: float,
    ) -> None:
        self._enter = enter
        self._clear = clear
        self.enter_delay = enter_delay
        self.clear_delay = clear_delay
        self.active = False
        self._enter_since: Optional[float] = None
        self._clear_since: Optional[float] = None

    def update(self, now: float, value: Optional[float]) -> bool:
        if value is None:
            self.active = False
            self._enter_since = None
            self._clear_since = None
            return False
        if not self.active:
            if self._enter(value):
                if self._enter_since is None:
                    self._enter_since = now
                if now - self._enter_since >= self.enter_delay:
                    self.active = True
                    self._clear_since = None
            else:
                self._enter_since = None
        else:
            if self._clear(value):
                if self._clear_since is None:
                    self._clear_since = now
                if now - self._clear_since >= self.clear_delay:
                    self.active = False
                    self._enter_since = None
            else:
                self._clear_since = None
        return self.active


class _ProducerLateLatch:
    """Hold the producer-late warning for a clear window after an increment."""

    def __init__(self, clear_delay: float) -> None:
        self.clear_delay = clear_delay
        self.active = False
        self._last_count: Optional[int] = None
        self._changed_at: Optional[float] = None

    def update(self, now: float, count: Optional[int]) -> bool:
        if count is None:
            # Keep the last count so an unchanged cumulative value does not
            # re-arm the warning when stats return.
            self.active = False
            self._changed_at = None
            return False
        count = int(count)
        if self._last_count is None:
            self._last_count = count
            if count > 0:
                self.active = True
                self._changed_at = now
            return self.active
        if count > self._last_count:
            self._last_count = count
            self.active = True
            self._changed_at = now
        elif count < self._last_count:
            self._last_count = count
            self.active = False
            self._changed_at = None
        elif (
            self.active
            and self._changed_at is not None
            and now - self._changed_at >= self.clear_delay
        ):
            self.active = False
            self._changed_at = None
        return self.active


@dataclass(frozen=True)
class MeterSnapshot:
    """Smoothed readings + at most one warning id for the meter row."""

    engine_cpu: Optional[float] = None
    system_cpu: Optional[float] = None
    rss_mb: Optional[float] = None
    last_mix_ms: Optional[float] = None
    queue_len: Optional[int] = None
    queue_capacity: Optional[int] = None
    producer_late: Optional[int] = None
    player_running: Optional[bool] = None
    warning: Optional[str] = None

    @property
    def measurement_available(self) -> bool:
        return any(
            value is not None
            for value in (self.engine_cpu, self.system_cpu, self.rss_mb)
        )


def _choose_warning(
    player_running: Optional[bool],
    producer_late_active: bool,
    engine_over: bool,
    ram_over: bool,
    system_high: bool,
) -> Optional[str]:
    if player_running is False:
        return WARNING_PLAYER_STOPPED
    if producer_late_active:
        return WARNING_PRODUCER_LATE
    if engine_over:
        return WARNING_ENGINE_BUDGET
    if ram_over:
        return WARNING_RAM_BUDGET
    if system_high:
        return WARNING_SYSTEM_CPU
    return None


class MeterModel:
    """1 Hz meter state: ~3 s CPU smoothing, hysteresis and warning priority."""

    def __init__(self) -> None:
        self._engine_average = _WindowAverage(CPU_SMOOTH_WINDOW_S)
        self._system_average = _WindowAverage(CPU_SMOOTH_WINDOW_S)
        self._engine_hysteresis = Hysteresis(
            lambda value: value > ENGINE_HIGH_PCT,
            lambda value: value < ENGINE_LOW_PCT,
            enter_delay=ENGINE_ENTER_S,
            clear_delay=ENGINE_CLEAR_S,
        )
        self._system_hysteresis = Hysteresis(
            lambda value: value >= SYSTEM_HIGH_PCT,
            lambda value: value < SYSTEM_LOW_PCT,
            enter_delay=SYSTEM_ENTER_S,
            clear_delay=SYSTEM_CLEAR_S,
        )
        self._ram_hysteresis = Hysteresis(
            lambda value: value >= RAM_WARN_MB,
            lambda value: value < RAM_CLEAR_MB,
            enter_delay=RAM_ENTER_S,
            clear_delay=RAM_CLEAR_S,
        )
        self._producer_late = _ProducerLateLatch(PRODUCER_LATE_CLEAR_S)

    def update(self, now: float, sample: MetricSample) -> MeterSnapshot:
        engine = self._engine_average.add(now, sample.engine_cpu)
        system = self._system_average.add(now, sample.system_cpu)
        rss = sample.rss_mb
        if rss is not None:
            rss = max(0.0, float(rss))
        engine_over = self._engine_hysteresis.update(now, engine)
        ram_over = self._ram_hysteresis.update(now, rss)
        system_high = self._system_hysteresis.update(now, system)
        producer_late_active = self._producer_late.update(now, sample.producer_late)
        warning = _choose_warning(
            sample.player_running,
            producer_late_active,
            engine_over,
            ram_over,
            system_high,
        )
        return MeterSnapshot(
            engine_cpu=engine,
            system_cpu=system,
            rss_mb=rss,
            last_mix_ms=sample.last_mix_ms,
            queue_len=sample.queue_len,
            queue_capacity=sample.queue_capacity,
            producer_late=sample.producer_late,
            player_running=sample.player_running,
            warning=warning,
        )


def _format_percent(value: float) -> str:
    # Truncate rather than round so 29.6% never displays as "30%" next to a
    # ">30%" warning threshold that has not been crossed.
    return f"{int(max(0.0, value))}%"


def format_meter_line(snapshot: Optional[MeterSnapshot], lang: str) -> str:
    """Render the localized meter row (or ``Meter n/a`` when unavailable)."""
    if snapshot is None or not snapshot.measurement_available:
        return t(lang, "meter_unavailable")
    na = t(lang, "not_available")
    engine = (
        na if snapshot.engine_cpu is None else _format_percent(snapshot.engine_cpu)
    )
    system = (
        na if snapshot.system_cpu is None else _format_percent(snapshot.system_cpu)
    )
    ram = (
        na
        if snapshot.rss_mb is None
        else t(
            lang,
            "ram_display",
            # Truncate like percent so 899.6 MB never displays as 900 MB
            # next to a >=900 MB warning threshold not yet crossed.
            mb=str(int(max(0.0, snapshot.rss_mb))),
        )
    )
    if snapshot.queue_len is None or snapshot.queue_capacity is None:
        audio = na
    else:
        audio = t(
            lang,
            "audio_display",
            queued=snapshot.queue_len,
            capacity=snapshot.queue_capacity,
        )
    if snapshot.last_mix_ms is None:
        return t(
            lang,
            "meter_line",
            engine=engine,
            system=system,
            ram=ram,
            audio=audio,
        )
    mix = t(
        lang,
        "mix_display",
        ms=str(int(round(max(0.0, snapshot.last_mix_ms)))),
    )
    return t(
        lang,
        "meter_line_with_mix",
        engine=engine,
        system=system,
        ram=ram,
        audio=audio,
        mix=mix,
    )


def format_warning(snapshot: Optional[MeterSnapshot], lang: str) -> str:
    """Render the single warning slot, or an empty string when all clear."""
    if snapshot is None or snapshot.warning is None:
        return ""
    key = f"warning_{snapshot.warning}"
    return t(lang, "warning_prefix", warning=t(lang, key))
