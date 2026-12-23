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

- [ ] `stylecard.py`: load/save/validate style cards, deep-merge patches,
      load presets.
- [ ] `scripts/make_samples.py`: synthesize the 8-bit sample bank
      (single-cycle waveforms, kick/snare/rim/hat, noise/sleigh).
- [ ] `composer/`: harmony, bass, melody, drums, arp/chords, variations,
      arranger with section plan and endless variation cycle.
- [ ] `audio/`: Paula-style 4-channel mixer; gapless ring buffer; sounddevice
      output; CPU budget < 30 %.
- [ ] Alias router: `data/aliases.json` → preset, zero latency.
- [ ] TUI: now playing, section/energy, prompt input (preset lookup only),
      pause, next section, save WAV; `?` help.
- [ ] Determinism tests: same `(card, seed, section)` → identical events.
- [ ] Export WAV; tests for pattern length/timing math (7.68 s at speed 6 /
      125 BPM).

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
      drum/bass/melody idioms; more presets (lo-fi, jazz, synthwave, DnB, …).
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
- **TUI implementation**: Textual (rich widgets) vs plain ANSI/curses (tiny
  dependency). Decide after Phase 0 on the target Python environment.
- **Audio backend**: `sounddevice`/PortAudio preferred; fallback to piping PCM
  to `pw-play`/`aplay`.
- **Where the director runs**: local on the L460 (default), or optional LAN
  endpoint (the N100's llama.cpp) / free cloud via gateway. Configurable URL.

## Verification commands (Phase 1+)

```sh
# presets validate against the schema (when tooling exists)
python -m chipflow validate presets/*.json

# determinism: same seed → same events
python -m chipflow compose --preset christmas --seed 42 --pattern 0 | sha256sum

# export and play
python -m chipflow export --preset christmas --bars 16 --out out/christmas.mod
openmpt123 out/christmas.mod   # or: xmp out/christmas.mod
```
