# 0003 — Endless PCM pipe playback for Phase 1 slice 2

**Status:** Agreed direction · **Date:** 2026-12-23

## Context

The owner approved the next Phase 1 slice: "Lo-fi coding-radio 24/7" — a
mellow lo-fi coding preset and an endless `./chipflow play --preset
lofi-coding` mode that can run continuously without gaps or exact loop
repetition. New dependencies (`numpy`/`sounddevice`) remain out of scope until
explicit owner approval, and existing Linux audio tools (`pw-cat`, `aplay`)
can play raw S16LE PCM from stdin. The L460 hardware benchmarks are still
unverified.

## Decision

Implement Phase 1 slice 2 with standard-library Python only:

- Add `presets/lofi-coding.json` (84 BPM, D dorian, boom-bap drums, walking
  bass, block-chords comping, pentatonic-riff melody, triangle/warm_pad/
  tri_bass/soft_kick/snare1/hat1/shaker palette) and matching alias terms in
  `data/aliases.json` (the alias router itself remains unimplemented).
- Implement the new slice-2 composer idioms (`boom-bap`, `walking`,
  `block-chords`, `pentatonic-riff`) at the same deterministic quality bar.
- Add endless playback as `./chipflow play --preset <name> [--seed 1]
  [--patterns N]`: a background producer thread composes and mixes 64-row
  patterns ahead into a small bounded queue (default max 3 pattern buffers),
  and the main consumer writes raw S16LE mono 44.1 kHz PCM to
  `pw-cat -p --raw --format s16 --rate 44100 --channels 1 -` when available,
  else `aplay -q -t raw -f S16_LE -r 44100 -c 1 -`. (`--raw` is required on
  pw-cat 1.6 so stdin is not probed as a container file.) Arguments are passed
  as a list, never `shell=True`. Backpressure blocks the producer when the
  queue is full, so memory stays bounded and no pattern history is kept.
- Runtime player fallback: if `pw-cat` fails to start, exits non-zero or
  breaks its stdin before the first pattern write completes, playback retries
  with `aplay` from pattern 0 with the same seed. If a player fails after a
  pattern write has completed (mid-stream), the CLI reports a clear error
  saying it cannot resume gaplessly and exits non-zero; it never silently restarts
  mid-track. Child-player cleanup always runs in `finally`; unexpected
  producer/writer exceptions produce `chipflow: error: ...` without a raw
  traceback.
- The arranger cycles sections endlessly with a fresh derived seed per section
  cycle (cycle 0 uses the supplied seed directly), so no exact loop repeats
  across cycles while a given seed produces the same first N patterns. The
  global pattern index and real cycle index are exposed through
  `endless_context`/`SectionContext`. `--patterns N` stops after N mixed
  patterns for tests/automation. Ctrl+C/SIGINT stops the producer, terminates
  the child player and exits cleanly (130) without a traceback; missing/failing
  players produce a clear stderr error.

`numpy`/`sounddevice` realtime output and a PortAudio ring buffer remain a
later goal pending explicit owner dependency approval; this slice is an
interim pipe-based playback path, not a sounddevice callback.

## Consequences

- Lo-fi coding radio works with no new dependencies and bounded memory;
  patterns stream as contiguous raw PCM with no silence gap between 64-row
  buffers. Short live smoke (4 s) via real `pw-cat` on the dev machine passed:
  `timeout --preserve-status -s INT 4 ./chipflow play --preset lofi-coding
  --seed 1` exited 130 with empty stdout/stderr and no leftover player.
  Long-run audible listening and L460 verification are still pending.
- Deterministic composer and streamer tests run without a sound device via an
  injected player/fake writer; playback prefers `pw-cat` with early-failure
  fallback to `aplay` and clear mid-stream errors.
- CPU cost on the dev machine is dominated by pure-stdlib per-pattern mixing
  (~0.47–0.54 s per 11.4 s lo-fi pattern); startup-to-first-sound (~0.47 s on
  dev) and realtime headroom on the L460 are not yet verified.
- Playback is still file/pipe-based rather than a sounddevice callback; TUI,
  alias router, LLM director and `.mod` export remain planned.
- Pattern buffers are independently normalized/faded, so boundaries are
  gapless in time but not sample-continuous across every note tail; acceptable
  for the interim pipe path.

## Alternatives considered

- Add `numpy` + `sounddevice` and a realtime ring buffer now — rejected: new
  dependencies need owner approval, the dev machine has neither package, and
  the owner asked for a working 24/7 lo-fi radio first.
- Generate an unbounded track in memory or write huge temporary WAV files —
  rejected: unbounded memory/disk and poor 24/7 behaviour.
- Stream through a shell pipeline (`pw-cat ... < file` / `sh -c`) — rejected:
  `shell=True`/shell pipelines are disallowed and error handling is worse.
- Block the main thread generating one pattern at a time — rejected: audible
  gaps whenever generation takes longer than playback.
