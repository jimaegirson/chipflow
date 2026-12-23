# Status

Live state of the project. Update this at the end of every session.
Last updated: 2026-12-23

Current phase: **Phase 0 — Validate on the target laptop** (design phase, v0.0.0)

---

## Done

- 2026-12-23 — Ai-Builder workflow scaffold installed: `AGENTS.md`,
  `.opencode/` (agents, skills, commands, default agent `lead`), workflow docs,
  ADR 0001, session log and a real `./tools/verify.sh` gate that validates the
  style-card schema, all presets and `data/aliases.json` with stdlib Python.
- 2026-12-23 — Baseline verified: `./tools/verify.sh` exits 0 (4 presets valid,
  4 alias groups valid); `git status` clean; no runtime code exists yet.
- Initial commit `c57c30f` — design docs, style-card schema, four presets and
  the Swedish/English alias table are in place.

---

## In progress

- Nothing code-related yet. Next work is Phase 0 on the target laptop.

---

## Blocked

| Blocker | Needs | Impact |
|---|---|---|
| Target-laptop measurements not run | L460 (or equivalent 2-core/4-thread, 12 GB, no GPU) with llama.cpp and candidate GGUFs | Model choice and audio backend remain unverified until Phase 0 |

---

## Next

Ordered from [roadmap.md](roadmap.md):

1. Phase 0: build llama.cpp (CPU) on the L460 and download candidate GGUF
   models (Gemma 4 E2B, LFM3-1.7B, Qwen3.5-2B, Qwen3.5-0.8B, optional
   Qwen3.5-4B).
2. Phase 0: measure decode tok/s and RSS per model; write
   `docs/benchmarks/l460.md`.
3. Phase 0: verify the Python 3.12 + `numpy` + `sounddevice` audio path and
   libxmp/openmpt `.mod` playback on the target distro; choose the default
   model and audio backend.
4. Phase 1: engine MVP (stylecard loader, sample bank, composer, Paula mixer,
   alias router, TUI, determinism/timing tests, WAV export).

---

## Known debt

- No runtime code, tests or CI exist yet (v0.0.0 design phase).
- `./tools/verify.sh` validates only the JSON assets right now; it must grow
  into lint/analyzer/tests once Phase 1 code exists.
- Open decisions in [roadmap.md](roadmap.md): TUI implementation
  (Textual vs ANSI/curses), audio backend, license, and default LLM model
  (recommendation Gemma 4 E2B is not yet validated on the L460).
- Target runtime is Python 3.12; this dev machine runs Python 3.14.10.
