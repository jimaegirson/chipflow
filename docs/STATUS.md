# Status

Live state of the project. Update this at the end of every session.
Last updated: 2026-12-23

Current phase: **Phase 1 slices 1–3 prototype — stdlib engine + endless raw-PCM `play` (lo-fi coding radio) + stdlib `curses` TUI with live controls and load meter**; Phase 0 L460 validation still pending

---

## Done

- 2026-12-23 — Phase 1 slice 3 "Live controls + load meter TUI"
  (owner-approved before Phase 0): new `./chipflow tui --preset <name>
  [--seed N] [--lang sv|en]` stdlib `curses` TUI with four live controls
  (Tempo 50–200 BPM, Key 12 pitch classes, Scale major/minor/dorian,
  Complexity `feel.density` 0–1). Pending edits are validated with
  `card_with`, applied at the next 4-bar (64-row) pattern boundary with
  queued-unsent old patterns flushed and rollback on failed rebuild;
  header shows committed values only with Now/Pending/Applied feedback.
  1 Hz load meter shows engine CPU (% of one core), system CPU, RSS, audio
  queue, Mix ms, warning slot with priority and hysteresis, `producer late`
  honesty with 10 s clear/re-arm, `n/a` fallbacks. sv/en catalog
  (English ASCII-safe; Swedish falls back to English on non-UTF-8
  terminals), 80×24 minimum-size notice, resize redraw, clean q/Ctrl+C
  shutdown, localized TUI errors, ADR 0004.
- 2026-12-23 — Verified on dev: `./tools/verify.sh` exit 0 — asset validation
  OK (5 presets, 5 alias groups) and all 186 stdlib unittest tests OK; PTY smoke with fake `pw-cat`
  passed under `LC_ALL=C` (ASCII English frame), `--lang sv` under UTF-8,
  safe fallback under `LC_ALL=C`, resize/80×23 notice, pending/applied,
  help, q exit 0 and Ctrl+C exit 130 without leftover player. Reviewer,
  design and verifier rounds found no blockers; findings fixed. Interactive
  real-terminal audio/visual smoke and L460 budgets remain unverified.
- 2026-12-23 — Phase 1 slice 2 "Lo-fi coding-radio 24/7": new
  `presets/lofi-coding.json` (84 BPM, D dorian, boom-bap drums, walking bass,
  block-chords, pentatonic-riff, triangle/warm_pad/tri_bass/shaker palette),
  `lofi-coding` alias group, endless `./chipflow play --preset lofi-coding`
  streaming raw S16LE mono 44.1 kHz PCM to `pw-cat -p --raw ... -` with
  early-failure fallback to `aplay -q -t raw ... -`, bounded producer queue
  (max 3 patterns), cycle-seeded variation; 4 s real `pw-cat` live smoke
  passed (exit 130, no leftover player); ADR 0003.
- 2026-12-23 — Phase 1 slice 1 live-audible prototype: stdlib engine under
  `src/chipflow/` — style-card loader/strict validator, deterministic
  composer, synthesized 8-bit sample bank, ProTracker-style period table +
  Paula offline mixer, 44.1 kHz/16-bit mono WAV export, `render` CLI and
  `./chipflow` launcher; 4 presets deterministic WAV peak 0.9, live
  `out/christmas.wav` playback via `--play`/`pw-play` exit 0; ADR 0002.
- 2026-12-23 — ADRs 0002/0003/0004 recorded; README, architecture, style-card,
  roadmap, AGENTS and A0 updated to slices 1–3 reality.
- 2026-12-23 — Ai-Builder workflow scaffold installed: `AGENTS.md`,
  `.opencode/` (agents, skills, commands, default agent `lead`), workflow docs,
  ADR 0001, session log and a real `./tools/verify.sh` gate.
- 2026-12-23 — Baseline verified: `./tools/verify.sh` exits 0 (4 presets valid,
  4 alias groups valid; no runtime code existed yet).
- Initial commit `c57c30f` — design docs, style-card schema, four presets and
  the Swedish/English alias table.

---

## In progress

- Owner live smoke of the TUI (`./chipflow tui --preset lofi-coding` and
  `--lang sv`) and long-run lo-fi listening feedback → tune quality; write
  the quality contract (`docs/music-quality.md`; brief drafted, owner
  approval pending).
- Slices 1–3 committed and pushed to GitHub (owner requested GitHub updated
  before reinstalling the computer) — see session log for commit SHA.

---

## Blocked

| Blocker | Needs | Impact |
|---|---|---|
| Target-laptop measurements not run | L460 (or equivalent 2-core/4-thread, 12 GB, no GPU) with llama.cpp and candidate GGUFs | Model choice, realtime audio path and CPU/RAM budgets remain unverified until Phase 0 |

---

## Next

Ordered from [roadmap.md](roadmap.md):

1. Owner live smoke/feedback on the TUI + lo-fi 24/7; approve quality-contract
   brief and write `docs/music-quality.md`; tune presets/composer.
2. Phase 0: build llama.cpp (CPU) on the L460 and download candidate GGUF
   models (Gemma 4 E2B, LFM3-1.7B, Qwen3.5-2B, Qwen3.5-0.8B, optional
   Qwen3.5-4B); measure decode tok/s and RSS; write
   `docs/benchmarks/l460.md`; verify Python 3.12 + `numpy` + `sounddevice`
   audio path and libxmp/openmpt `.mod` playback.
3. Phase 1 remaining: realtime `numpy`/`sounddevice` mixer + ring buffer
   (needs owner dependency approval), alias router, TUI extras (prompt,
   pause/next/save), remaining styles/effects/stereo.
4. Phase 2: LLM director + ProTracker `.mod` export.
5. Phase 3: extra quality + optional tiny tracker-LM.

---

## Known debt

- No CI yet; `./tools/verify.sh` validates the JSON assets and runs the
  stdlib unittest suite (186 tests).
- Pure-stdlib offline mix is ~0.24–0.48 s per 64-row pattern for slice-1
  presets and ~0.47–0.54 s per 11.4 s lo-fi pattern on the dev machine (above
  the <100 ms/pattern L460 mix target). Pipe playback is an interim path;
  long-run 24/7 listening/underrun and L460 behavior are unverified.
- Engine supports a strict vocabulary subset: 4/4 only, major/minor/dorian,
  the styles/palettes/roles used by the five presets, section bars divisible
  by 4; other schema-valid values fail fast with `StyleCardError`. Mixer
  interprets only `0xy` arpeggio + event volume column; mono output; 4
  channels locked. Pattern buffers are independently normalized/faded
  (gapless in time, not sample-continuous across tails).
- Not implemented yet: realtime `sounddevice` callback/ring buffer, alias
  router, TUI extras (prompt, pause/next/save, expanded meter view), stereo,
  extra effects, `.mod` export, LLM director, `docs/music-quality.md`.
- Interactive real-terminal curses audio/visual smoke (real `pw-cat`/speakers,
  visual polish) is still pending owner verification; PTY fake-player smoke
  passed. L460 CPU/RAM/startup unverified.
- Open decisions in [roadmap.md](roadmap.md): audio backend (sounddevice vs
  pipe), license, default LLM model (Gemma 4 E2B recommended, not validated
  on L460). TUI stack decision is settled de facto: stdlib `curses` (ADR 0004).
- Target runtime is Python 3.12; this dev machine runs Python 3.14.10.
