# 0002 — Stdlib offline render for Phase 1 slice 1

**Status:** Agreed direction · **Date:** 2026-12-23

## Context

The owner wants to hear the engine live as soon as possible so musical quality
can be tuned before adding more scope. The development machine has Python
3.14.10 and no `numpy` or `sounddevice`, while the target runtime is Python
3.12 with those libraries planned for the real-time audio path. Adding a new
dependency is a human gate, and Phase 0 on the L460 is not done yet.

## Decision

Implement Phase 1 slice 1 as a pure-standard-library offline engine: style
card loading/validation, seeded composer, synthesized 8-bit sample bank,
Paula-style 4-channel offline mixer, deterministic 16-bit WAV export and a
render CLI. Invoke it from the repository root as:

```sh
./chipflow render --preset christmas --seed 1 --bars 8 --out out/christmas.wav --play
# equivalent without the repo-root launcher:
PYTHONPATH=src python3 -m chipflow render --preset christmas --seed 1 --bars 8 --out out/christmas.wav
```

`--play` plays the rendered WAV via `pw-play`, falling back to `aplay -q`
(including on non-zero exit/OSError), with `--` before the path and no shell.
Keep the existing schema/preset/alias validation in `tools/verify.sh` and add
the stdlib `unittest` suite to the gate. Defer `numpy`/`sounddevice`, the
real-time ring buffer and gapless streaming to the next Phase 1 slice, pending
explicit owner approval of those dependencies.

Slice 1 is deliberately strict: only `4/4`, scales `major`/`minor`/`dorian`,
the chord symbols `I ii IV V vi i III VI VII iv V7`, the style idioms used by
the four built-in presets (plus `none` where supported), the palette names in
`schema/stylecard.schema.json`, supported channel roles (no `counter`), and
section bar counts divisible by 4. Unsupported or malformed style-card values
fail fast with `StyleCardError` (no raw traceback from the CLI).

Deliberate slice-1 simplifications: mono 44.1 kHz float render normalized to
peak 0.9 and written as 16-bit PCM WAV; 32-byte single-cycle looped waveforms
with a ProTracker-style small-integer period table (C-0..B-5, PAL clock
3 546 895 Hz, playback rate `PAL_CLOCK / (2 * period)`, so A-4 period 126 is
~439.84 Hz); one-shot drums/noise at their synthesized rate; event volume comes
from the volume column (0–100) with `0xy` arpeggio effect supported, while
`Axy`/`Fxx`/`Dxx`/in-effect `Cxx` and stereo panning are not implemented; no
director patches or TUI; `--bars N` composes 64-row patterns and truncates at
the exact bar boundary.

## Consequences

- The engine is audible and testable on the development machine today with no
  new dependencies; deterministic WAV bytes give strong regression tests.
- The sample bank is synthesized in stdlib Python (30 samples, 86,438 values,
  ~86 KB as 8-bit) and stays small and legally clean; `scripts/make_samples.py`
  and MOD-compatible sample files can grow from the same definitions later.
- Playback is file-based (`--play`) rather than gapless/real-time; startup-to-
  first-sound and CPU/RAM budgets on the L460 are not measured by this slice.
- The pure-stdlib offline mix is slower than the architecture's <100 ms/pattern
  L460 target on the dev machine (~237–475 ms per 64-row pattern, while
  generation is ~0.3–3.4 ms/pattern); the planned `numpy` mixer or further
  optimization is needed for realtime headroom on the L460.
- `numpy` + `sounddevice` realtime output, TUI, director/LLM, alias router,
  `.mod` export and L460 benchmarks remain out of scope for slice 1.
- Non-4/4 meters, unsupported style-card vocabulary, section bars not
  divisible by 4 and the `counter` channel role fail fast until their
  generators/timing are added.

## Alternatives considered

- Add `numpy` + `sounddevice` now for real-time playback — rejected: needs
  owner dependency approval, the dev machine has neither package, and the
  owner wants a listenable result before the realtime path is benchmarked.
- Pipe generated PCM directly to `pw-play`/`aplay` without writing a WAV —
  rejected: offline WAV export is needed anyway, is easy to test for timing,
  clipping and deterministic bytes, and keeps `--play` simple.
- Wait for Phase 0 L460 benchmarks before writing engine code — rejected: the
  owner explicitly approved starting implementation to evaluate musical
  quality first.
