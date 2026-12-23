# 0004 — TUI live controls + load meter for Phase 1 slice 3

**Status:** Agreed direction · **Date:** 2026-12-23

## Context

The owner wants live steering of endless playback and an honest real-time load
meter on the CPU-only target laptop. Slice 2 provides endless raw-PCM pipe
playback (`./chipflow play`) and a cycle-seeded arranger/streamer, but there is
no interactive UI and no live control path into the engine. Adding a UI
framework or audio dependency is a human gate, and the development machine has
no `numpy`/`sounddevice`; `python3` includes the standard-library `curses`
module on Linux. A read-only design review recommended a small keyboard-first
stdlib `curses` screen with four controls applied at the next 4-bar pattern
boundary and a meter that reports real measurements instead of fake zeros.

## Decision

Implement Phase 1 slice 3 with standard-library Python only:

- **CLI and terminal handling.** Add `./chipflow tui --preset <name>
  [--seed N] [--lang sv|en]`; `render` and `play` stay unchanged. The TUI is a
  keyboard-first stdlib `curses` screen using terminal defaults, an 80x24
  minimum layout with ASCII bars, and a selected row marked by `>` plus
  reverse/bold attributes (not colour only). Terminal size is re-read every
  frame, `KEY_RESIZE` triggers a redraw, and terminals smaller than 80x24 show
  a localized short notice with the current WxH instead of silently clipping.
  Drawing clips only the last row's final column and strips trailing padding
  so writing the bottom-right cell of an exact 80x24 terminal cannot fail. If stdin or stdout
  is not a TTY, print a clear localized stderr error and exit non-zero without
  a traceback; TUI dispatch errors (unknown preset, unavailable curses) are
  localized too, while argparse-generated CLI help/usage remains English.
- **Controls.** Four rows: Tempo (`tempo_bpm` 50–200, step 1, coarse 5, clamp);
  Key (12 chromatic pitch classes C..B, step/wrap); Scale (cycles only
  `major`/`minor`/`dorian`, shown as Major/Minor/Dorian or Dur/Moll/Dorisk);
  Complexity (`feel.density` 0–1, step 0.05, coarse 0.10, clamp, shown as e.g.
  `50%` with the hint "base density, varies by section"). Keys: Up/Down select,
  Left/Right adjust (repeat works), PgUp/PgDn coarse adjust, Esc cancel pending
  edit(s), `?` help screen, `q`/Ctrl+C quit and stop playback cleanly. English
  copy is ASCII-only (`Up/Down`, `Left/Right`, `->`, `-`); Swedish uses its
  native letters and arrows and is selected only when the terminal encoding
  can render it (otherwise the UI safely falls back to English).
- **Pending/committed model.** Edits build a pending copy of the current style
  card validated through the existing `stylecard` rules (`card_with`). Rows
  show committed values and `old -> new - pending, next pattern` for pending
  changes; multiple edits accumulate; the header/Now area shows committed
  values only. The streamer producer commits a pending card at the next 4-bar
  (64-row) pattern boundary, flushes queued-but-unsent patterns rendered with
  the old card and resumes from the earliest flushed pattern index so the new
  card takes over at the very next boundary; there are no mid-pattern changes.
  The first new-card pattern is built before the old queue is flushed: if that
  build fails, the source card is restored and the old queue, card version and
  applied metadata remain intact while the error propagates clearly. `Esc`
  cancels a queued pending card; when the streamer reports the applied card,
  the header updates and a brief `Applied: ...` status line confirms the
  changed controls. The controller clears its pending request once a commit
  has been reported, and keeps card versions monotonic across early-failure
  player fallback attempts so stale pending edits are not replayed and UI
  version tracking never runs backwards.
- **Streamer seam.** `PcmStreamer` gains an optional duck-typed card source
  (`CardPatternSource`) with thread-safe `request_card`/`cancel_pending_card`,
  card-boundary commit + queue flush, rollback on failed rebuild, optional
  `card_version_start` for monotonic versions across player attempts, and a
  thread-safe `stats_snapshot()` (queue length/capacity, last mix ms,
  producer-late counter, produced/written counts and bytes, card version/
  applied card, now-playing pattern/section/energy). Generic factory-based
  streaming for `play` is unchanged; memory stays bounded and pattern output
  stays deterministic for a given seed/card sequence. Producer-late counts a
  consumer that waits on an empty queue after playback has started for a short
  grace window (0.2 s); startup waits and card-commit/flush rebuild waits are
  not counted (honest wording "producer late", not "underrun 0").
- **Load meter.** Always-visible 1 Hz row formatted as
  `Meter Engine X% (1 core) - System Y% - RAM Z MB - Audio q/3 - Mix M ms`
  (localized; the Mix segment appears when a last-mix measurement is
  available) plus one warning slot. Metrics come from injectable providers:
  engine CPU % of one core = process CPU-time delta / wall-time delta (all
  threads); system CPU % from `/proc/stat` deltas; RSS MB from
  `/proc/self/status` `VmRSS`, falling back to `/proc/self/statm`; audio
  queue/capacity, last mix ms and producer-late from the streamer snapshot.
  CPU values are smoothed over ~3 s. Percent display truncates instead of
  rounding so 29.6% never shows `30%` next to a `>30%` warning. Missing
  sources return None and render as `n/a` (or `Meter n/a` when no measurement
  exists) — never 0%. Warning priority is player stopped > producer late >
  engine over budget (>30% of one core) > RAM over budget (>=900 MB warn,
  clear <850 MB) > system CPU (>=90%, clear <85%). Engine, RAM and system
  warnings use hysteresis (engine enter >30% for 5 s, clear <25% for 10 s)
  and are labelled sustained; the cumulative producer-late warning holds for
  10 s after an increment, then clears and re-arms on a new increment. Help
  copy states the numeric thresholds plainly (>30% engine CPU, >=900 MB RAM,
  >=90% system CPU) alongside the warning timing; warnings never degrade
  audio quality silently.
- **Architecture and localization.** Split the TUI into a non-curses state/
  render/meter layer and a thin curses loop that redraws only on state
  changes, meter ticks, key input or resize; playback runs off the UI thread
  in a controller that preserves the slice-2 pw-cat -> aplay early-failure
  fallback, mid-stream clear errors and child cleanup, and checks stop before
  publishing a just-created player/streamer so an immediate stop cannot race
  into streaming (shutdown join result is checked and reported). A small
  sv/en string catalogue (`i18n.py`) is the only home for TUI copy, with
  locale detection (`LC_ALL`/`LC_MESSAGES`/`LANG` starting with `sv` -> sv else
  en) and an explicit `--lang sv|en` override; English strings are ASCII-only
  and Swedish falls back to English when the terminal encoding/locale is not
  UTF-8 capable. Key and placeholder parity, encoding fallback and 80x24 frames
  in both languages are tested.

Explicitly out of scope: stereo/mono changes, more than 4 channels or
channel-role editing, octave transpose, scales beyond major/minor/dorian,
pause/next/save, prompt/alias router/LLM director, Textual/mouse/themes,
`numpy`/`sounddevice`, schema enum changes and new dependencies.

## Consequences

- Live steered endless playback and an honest CPU/RAM/audio meter work today
  with no new dependencies; `play` and `render` remain compatible.
- Because audio is streamed through a pipe, a committed control change becomes
  audible after the current pattern and the player's buffer drain; it is never
  applied mid-pattern. The UI updates the header when the producer commits the
  card, while the audio transition follows at the pattern boundary.
- `/proc` metrics are Linux-specific; on other platforms or missing sources
  the meter degrades gracefully to `n/a`/`Meter n/a`. The load meter measures
  the current process and system, not per-thread attribution.
- Interactive curses visual/audio smoke on a real terminal still needs owner
  verification; headless/non-TTY paths, frame rendering/help/small-terminal
  notices in sv/en, control state, commit/flush/rollback, monotonic fallback
  versions, meter formatting/hysteresis/producer-late latch and playback
  cleanup are covered by stdlib tests. A PTY smoke with a fake `pw-cat`
  verified an ASCII-safe English frame under `LC_ALL=C LANG=C TERM=xterm`,
  the Swedish frame with a UTF-8 locale, clean `q`/Ctrl+C exit and the 80x23
  size notice on the dev machine. L460 CPU/RAM budgets remain unverified until
  Phase 0.
- Deferred: stereo, extra channels/roles, octave transpose, additional scales,
  pause/next/save, prompt/alias router/LLM director, Textual/mouse/themes,
  realtime `numpy`/`sounddevice` output and `.mod` export.

## Alternatives considered

- Use Textual or another TUI dependency — rejected: new dependency requires
  owner approval and the target only needs a small keyboard-first screen;
  stdlib `curses` keeps the gate dependency-free.
- Apply control changes immediately mid-pattern — rejected: changes would tear
  notes/timing mid-pattern and break 4-bar musical boundaries.
- Keep queued patterns rendered with the old card after commit — rejected:
  old settings would keep playing after the user saw "Applied"; flushing and
  resuming at the earliest flushed index keeps the change prompt and honest.
- Implement a sounddevice/PortAudio callback for the meter/controls now —
  rejected: requires `numpy`/`sounddevice` dependency approval and the realtime
  path is still unverified on the L460.
- Show `underrun 0` or `0%` when a metric is missing — rejected: dishonest;
  unavailable measurements render as `n/a`/`Meter n/a`.
