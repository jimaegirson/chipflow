# A0 Baseline Checklist

Run this before any feature work. Record exact evidence.

**Evidence 2026-12-23 (refreshed after Phase 1 slice 3):** git base commit
`c57c30f` (initial design), prior HEAD `3ae39bf` (Ai-Builder workflow) with
Phase 1 slices 1–3 committed and pushed to `origin/main` on owner request
before a computer reinstall (see git log); stdlib prototype exists
(`src/chipflow/`, `tests/`, repo-root `./chipflow` launcher); `./tools/verify.sh`
exits 0 and runs schema/preset/alias validation plus the 186-test stdlib unittest suite
on Python 3.14.10 (dev machine); all 5 presets (incl. `lofi-coding`) render
deterministic 44.1 kHz 16-bit mono WAV. Slice-3 TUI: `./chipflow tui
--preset lofi-coding [--seed N] [--lang sv|en]` (stdlib `curses`) with live
Tempo/Key/Scale/Complexity controls applied at the next 4-bar (64-row) pattern
boundary, queued old-card pattern flush, committed-only header/pending/Applied
feedback, 1 Hz Engine/System/RAM/Audio meter + warning slot with hysteresis and
`Meter n/a` fallback, sv/en string catalogue parity, and clean q/Ctrl+C player
shutdown. Verified headless/unit: non-TTY localized clear stderr error/non-zero
exit without traceback, localized TUI dispatch errors (unknown preset,
unavailable curses), 80x24 frames in sv/en including ASCII-only English and
help/23-row layout, small-terminal notice (79x24/80x23/40x10) and resize
handling, control arithmetic/key handling/schema parity, pending style-card
validation/source-label stability, commit/flush/rollback with old queue/card
retained on failed rebuild, producer-late grace/rebuild/startup exclusions and
latch clear/re-arm, provider `/proc` parsing with fake content, meter warning
priority/hysteresis/n-a/rounding/mix-ms formatting, playback early
fallback/exit-before-PCM/write-error/both-fail/mid-stream error/cleanup,
slow-Popen stop race and shutdown timeout reporting, fallback monotonic card
versions and pending clear, real `CardPatternSource` control edits, and
help/quit/idle-redraw loop paths. Interactive curses audio/visual smoke on a
real terminal is pending owner verification. Live smoke evidence: slice-1
`render --play` of `out/christmas.wav` via `pw-play` exited 0 and the owner
listened; slice-2 endless `timeout --preserve-status -s INT 4 ./chipflow play
--preset lofi-coding --seed 1` via real `pw-cat` exited 130 with empty
stdout/stderr and no leftover player (short live smoke 4 s passed on dev).
`--play` fallback paths and endless streaming internals (bounded queue,
`--patterns`, cycle variation, early-failure aplay fallback, mid-stream error,
cleanup, stop/error paths) are mock/fake-player tested. PTY smoke with a fake
`pw-cat` player confirmed the real curses loop renders the full ASCII English
frame under `LC_ALL=C LANG=C TERM=xterm`, renders the Swedish frame with
`--lang sv` under a UTF-8 locale, exits cleanly on `q` and Ctrl+C with no
leftover player, and shows the localized 80x23 size notice on resize;
interactive audio/visual smoke on a real terminal is still pending owner
verification. STATUS/log/INDEX/AGENT_WORKFLOW/BACKLOG docs-sync for slice 3
is done (2026-12-23). Not verified yet: Phase 0 L460 benchmarks/CPU/RAM,
real-time `numpy`/`sounddevice` audio path, libxmp/openmpt check, long-run
audible listening of endless `play`, and interactive audio/visual smoke of the
curses TUI.

## Repo truth

- [x] `git status` clean on `main` at baseline (bootstrap commit local; nothing pushed)
- [x] `./tools/verify.sh` exits 0 (asset validation + unittest suite)
- [x] Validator clean; stdlib runtime tests exist and pass (`tests/`, run by gate)
- [x] All language/parity tests pass (if applicable) — sv/en catalogue key and
      placeholder parity + 80x24 frame tests in both languages pass
- [ ] CI is actually green for the current `main` (if CI exists) — N/A: no CI
- [x] README claims match current build reality (Phase 1 slices 1–3 prototype;
      STATUS/log/INDEX updated by lead docs-sync)

## Backend / accounts / data (if applicable)

- [x] N/A — no backend, accounts or remote database in this project
- [x] N/A — no remote migrations/schema
- [x] N/A — no admin/curator panels

## Device / manual QA

- [ ] Install the current build — slices 1–3 run from checkout via
      `./chipflow render ...` / `./chipflow play ...` / `./chipflow tui ...`;
      no packaged build yet
- [ ] Core flows work on target device/platform — offline render smoke and a
      short 4 s live endless `play` smoke passed on dev; interactive curses TUI
      visual smoke, L460 and long-run audible listening not verified yet
- [ ] Empty/loading/error/offline states behave honestly — CLI/TUI error paths,
      silent render, early-failure fallback and mid-stream/cleanup paths are
      unittest-covered; slice-1 live `--play`/`pw-play` and slice-2 4 s
      `play`/`pw-cat` smoke runs passed on the dev machine; slice-3 TUI
      headless/non-TTY paths tested, interactive smoke pending owner
- [ ] Record result and any bug in `docs/log/YYYY-MM-DD.md` and
      `docs/STATUS.md` — slices 1–3 recorded in the 2026-12-23 log/STATUS and
      docs-sync done; long-run owner listening feedback on lo-fi 24/7 and
      interactive TUI smoke pending

## Content / domain baseline

- [x] Priority content/data list agreed: design docs, style-card schema,
      five presets (christmas, funk-pop-80s, techno, ambient, lofi-coding) and
      the Swedish/English alias table
- [x] Provenance and approval rules confirmed: samples must be synthesized
      by the project's own synthesis code (`src/chipflow/audio/samples.py`)
      and legally clean; no copied copyrighted audio; no vocals/lyrics
- [x] Queue reviewed without auto-publishing — N/A: no publishing pipeline

## Stop rule

A0 is done when verification evidence and manual QA results are logged, owner
account/role gates are done, and the content/domain baseline is done.

**Current status:** the repo-truth part is done and logged (2026-12-23), and
the Phase 1 slices 1–3 stdlib prototype (offline render + raw-PCM pipe endless
play + curses live-controls/load-meter TUI) exists with a green gate, a passing
slice-1 `--play` smoke and a passing short 4 s slice-2 `play` smoke on dev.
Still unverified: interactive curses visual smoke on a real terminal, Phase 0
hardware/audio baseline on the L460 (llama.cpp benchmarks,
`numpy`/`sounddevice` realtime path, libxmp/openmpt check, long-run audible
listening). See [roadmap.md](roadmap.md).
