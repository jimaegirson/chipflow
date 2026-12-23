# Roadmap

## Phase 0 — Validate on the target laptop

Goal: de-risk the two unknown hardware numbers before writing much code.

- [ ] Build llama.cpp (CPU) on the L460; download candidate GGUF models:
      Gemma 4 E2B Q4_K_M, LFM3-1.7B Q4_K_M, Qwen3.5-2B Q4_K_M, Qwen3.5-0.8B Q4_K_M,
      optionally Qwen3.5-4B Q4_K_M.
- [ ] Measure decode tok/s and RSS for each (short prompt, ~200 output tokens,
      `-t 2`, 4k ctx). Write results to `docs/benchmarks/l460.md`.
- [ ] Verify audio path on the laptop: Python 3.12 + `numpy` + `sounddevice`
      plays a pre-rendered 8-bit sample loop gaplessly; measure CPU%.
- [ ] Verify libxmp/openmpt-based playback of a hand-made 4-channel `.mod`
      and confirm the tooling available on the target distro.

Exit: a one-page benchmark note with the chosen default model and audio backend.

## Phase 1 — Engine MVP (no LLM)

Goal: type a preset name → endless chipmod music plays, stage/save works.

**Slice 1 (live-audible offline prototype, done on dev):** stdlib-only engine
loads/validates presets, composes deterministic 64-row patterns for the built-in
presets, synthesizes the 8-bit sample bank, renders mono 44.1 kHz 16-bit WAV
and plays it via `pw-play`/`aplay`.

**Slice 2 ("Lo-fi coding-radio 24/7", done on dev):** `lofi-coding` preset
(boom-bap, walking bass, block-chords, pentatonic-riff, triangle/warm_pad/
tri_bass/shaker palette) and endless `play` streaming raw S16LE PCM to
`pw-cat`/`aplay` through a bounded producer queue with cycle-seeded variation.
Short 4 s live smoke via real `pw-cat` passed on dev (exit 130, clean SIGINT,
no leftover player); long-run audible listening/L460 pending.

**Slice 3 ("Live controls + load meter TUI", done on dev):** stdlib `curses`
TUI `./chipflow tui --preset lofi-coding [--seed N] [--lang sv|en]` with four
live controls (Tempo, Key, Scale, Complexity) applied at the next 4-bar
(64-row) pattern boundary, queued old-card pattern flush with failed-rebuild
rollback, committed-only header + pending/Applied feedback, 1 Hz load meter
(engine/system CPU, RAM, audio queue + mix ms, producer-late; hysteresis and
a 10 s producer-late latch; `Meter n/a` when missing), localized dispatch
errors, ASCII-safe English with UTF-8 Swedish fallback, 80x24 small-terminal
notice/resize handling, sv/en catalog parity, non-TTY error, and clean
q/Ctrl+C player shutdown with monotonic fallback versions. Headless/unit tests
pass, and a PTY smoke with a fake `pw-cat` passed for en under `LC_ALL=C`, sv
under UTF-8, q/Ctrl+C exit and the 80x23 notice; interactive curses
audio/visual smoke on a real terminal is pending owner verification. See
ADR 0004.

- [x] `stylecard.py`: load presets + strict validation (required
      fields/types/enums, clear errors); slice-2 vocabulary added; slice 3 adds
      validated `card_with` copies for pending TUI edits. Remaining:
      director deep-merge patches.
- [x] Sample bank synthesized in stdlib `src/chipflow/audio/samples.py`
      (32-byte single-cycle waveforms incl. triangle, kick/snare/rim/hat,
      noise/sleigh/shaker). Remaining: `scripts/make_samples.py` / file-based
      sample loading.
- [x] `composer/`: harmony, bass, melody, drums, arp/chords, variations,
      arranger with section plan and endless variation cycle. Slice 2 adds
      `boom-bap`, `walking`, `block-chords`, `pentatonic-riff` and
      cycle-seeded endless patterns. Slice 3 keeps deterministic pattern
      generation for committed live-control cards. Remaining: other schema
      styles/idioms and director patch boundaries.
- [ ] `audio/`: offline Paula-style 4-channel mixer and WAV export implemented
      (mono, stdlib); slice 2 endless raw-PCM pipe playback via producer
      thread + bounded queue implemented; slice 3 adds dynamic card commit/
      flush and thread-safe streamer stats. Remaining: sounddevice/PortAudio
      callback, lock-free ring buffer, stereo and effects beyond `0xy`
      arpeggio/volume (deps need owner approval; L460 CPU/RAM unverified).
- [ ] Alias router: slice 2 adds `lofi-coding` terms to `data/aliases.json`;
      the router itself is still not implemented.
- [x] TUI live controls + load meter (slice 3): committed header/now section,
      energy ASCII bar, channel roles, Tempo/Key/Scale/Complexity pending edits
      applied at the next 4-bar pattern boundary, `?` help, `q`/Ctrl+C quit,
      1 Hz Engine/System/RAM/Audio meter + warning slot with hysteresis, sv/en
      parity, non-TTY clear error (ADR 0004).
- [ ] TUI extras: prompt input (preset lookup only), pause, next section, save
      WAV/`.mod`, director status line; interactive visual smoke/L460 pending.
- [x] Determinism tests: same `(card, seed, section)` → identical events;
      adjacent/non-adjacent pattern uniqueness; global-RNG independence;
      streamed first-N-pattern determinism and cycle variation; card-source
      determinism for a control sequence.
- [x] Export WAV; tests for pattern length/timing math (7.68 s at speed 6 /
      125 BPM), audio pitch/period semantics, lofi idioms, streaming
      `--patterns` byte counts, backpressure/stop/error paths, dynamic
      card/flush, meter/hysteresis and deterministic bytes.

Exit (acceptance): "christmas" or "julmusik" starts Christmas chip music in
<1 s; a 10-minute session never gaps, never repeats identically, stays under
30 % CPU and 1 GB RAM on the L460; audio sounds like 4-channel chip tracker
music.

## Phase 2 — Director (LLM) + MOD export

Goal: free-text prompts and live steering; save `.mod`.

- [ ] `director.py`: llama.cpp HTTP client (OpenAI-compatible), system prompt
      with schema + vocabulary glossary + few-shot examples; JSON-schema/GBNF
      constrained output; validator; retry; fallback.
- [ ] Preset starts instantly; LLM refines the style card in a worker thread
      and applies it at the next section boundary; TUI status shows progress.
- [ ] Live directives → partial-card patch (deep-merge, validate, apply at
      boundary); `say` string shown in the status line.
- [ ] Swedish → English normalization and alias precedence for known terms;
      "inspired by artist" mapped to vocabulary, with a note that it is
      instrumental and style-inspired only.
- [ ] Model selection config (default Gemma 4 E2B; LFM3-1.7B fast/JSON;
      Qwen3.5-4B quality; Qwen3.5-0.8B directives) and auto-fallback.
- [ ] Run the eval protocol in `docs/model-selection.md` on the L460; commit
      `docs/benchmarks/l460.md`.
- [ ] ProTracker `.mod` writer (4 channels, 31 sample slots subset, 64-row
      patterns, order table, speed/BPM, title). Validate with libxmp; render
      and compare against the live engine.
- [ ] TUI: save `.mod`; optional tiny channel/row debug view; config file for
      model endpoint/model name/threads.

Exit (acceptance): typing "christmas music" or "michael jackson" in Swedish or
English produces a matching endless track; asking for changes mid-play
modifies the music at the next section without a gap; saved `.mod` plays
correctly in OpenMPT/MilkyTracker/libxmp; system remains fully usable offline
with the LLM stopped (presets only).

## Phase 3 — Extra quality & optional tiny tracker-LM

- [ ] More effects in mixer (vibrato, portamento, volume slides) and richer
      drum/bass/melody idioms; more presets (jazz, synthwave, DnB, …).
- [ ] Optional export to `.xm`/`.it` (more channels, 16-bit) if wanted.
- [ ] Optional tiny tracker-LM (5–20M params) trained offline on ModArchive
      modules converted to text events; conditioned on the style card;
      ONNX/int8 inference on CPU to add melodic variation on top of the
      procedural engine. Not required for the product to work.
- [ ] Optional local fine-tune (LoRA) of the director if eval shows systematic
      schema/Swedish failures.

## Open decisions

- **Name**: `chipflow` is a working title.
- **License**: not chosen yet (MIT or Apache 2.0 for code; presets/docs same).
- **TUI implementation**: decided — stdlib `curses` keyboard-first TUI
  (ADR 0004); Textual/mouse/themes deferred.
- **Audio backend**: slices 1–3 render offline WAV and stream endless raw PCM
  through `pw-cat`/`aplay`; `sounddevice`/PortAudio callback preferred for the
  planned real-time slices (owner dependency approval pending).
- **Where the director runs**: local on the L460 (default), or optional LAN
  endpoint (the N100's llama.cpp) / free cloud via gateway. Configurable URL.

## Verification commands (Phase 1 slices 1–3)

```sh
# asset validation + stdlib unittest suite
./tools/verify.sh

# live controls + load meter TUI (needs an interactive TTY; q/Ctrl+C quits)
./chipflow tui --preset lofi-coding
./chipflow tui --preset christmas --seed 2 --lang sv

# render 8 bars of a preset (repo-root launcher, no PYTHONPATH needed)
./chipflow render --preset lofi-coding --seed 1 --bars 8 --out out/lofi-coding.wav --play

# endless lo-fi coding radio (Ctrl+C stops cleanly; --patterns N for automation)
./chipflow play --preset lofi-coding --seed 1
./chipflow play --preset lofi-coding --patterns 4

# equivalent without the launcher
PYTHONPATH=src python3 -m chipflow render --preset techno --seed 1 --bars 8 --out out/techno.wav

# planned later: validate/compose commands and .mod export (Phase 2)
```
