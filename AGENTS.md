# AGENTS.md — working on chipflow

This file is the contract for any AI agent (or human) working in this repo.
Context loss is the main technical risk. Everything that matters must live in
`docs/`, not in a chat window.

---

## Project configuration

| Thing | Value |
|---|---|
| Project | chipflow |
| Stack | Design phase (v0.0.0). Planned: Python 3.12 + `numpy` + `sounddevice`; llama.cpp / GGUF local director (default Gemma 4 E2B); terminal TUI (Textual or plain ANSI — TBD); ProTracker `.mod` / WAV export. No runtime code yet. |
| Verify gate | `./tools/verify.sh` — stdlib Python validation of schema, presets and aliases |
| Test command | `./tools/verify.sh` (pytest added with Phase 1 code) |
| Build/run command | `python -m chipflow` (planned, not implemented yet) |
| Secrets / never read or commit | `.env`, `.env.*`, API tokens/keys, `*.gguf`, `models/`, generated audio (`out/`, `*.wav`, `*.mod`, `*.xm`, `*.it`, `*.s3m`) |
| Human gates | `git push`, destructive commands, new dependencies, locked-ADR changes, content publication, release builds |
| Reply language | Swedish unless the owner writes English |

---

## Read before you touch code

In this order:

1. [`docs/INDEX.md`](docs/INDEX.md) — the map of all knowledge.
2. [`docs/STATUS.md`](docs/STATUS.md) — what is done, blocked and next.
3. [`docs/roadmap.md`](docs/roadmap.md) — what phase we are in.
4. [`README.md`](README.md) and the relevant design docs
   ([architecture](docs/architecture.md), [style card](docs/style-card.md),
   [model selection](docs/model-selection.md)).
5. [`docs/decisions/`](docs/decisions/) — do not re-litigate locked decisions.
6. Architecture/design docs relevant to the change.

If a document contradicts reality, fix the document in the same session.

---

## Write after you finish

Mandatory. A session that changes code but not docs is an incomplete session.

1. **STATUS.md** — move items between Done / In progress / Blocked / Next.
2. **Session log** — create `docs/log/YYYY-MM-DD.md` (append if it exists).
   Say what was attempted, what worked, what failed, what is now true.
3. **ADR** — any decision that a future person could reasonably reverse needs
   a file in `docs/decisions/`. Never edit an old ADR; supersede it.
4. **BACKLOG.md** — ideas you did not build, in one line, with context.
5. **INDEX.md** — link any new document.

---

## House rules

### Communication
- Replies to the owner: short, precise and scannable (headings, bullets,
  tables, file paths). No filler.
- Never drop context: facts, decisions, file paths and open questions go in
  `docs/`; replies link to them or state them in one line.
- Keep technical identifiers and file paths in English.
- Reply in Swedish unless the owner writes in English.

### Product / domain
- **The LLM is a slow director, the engine is a fast musician.** Music never
  waits for the LLM: a preset or alias hit starts immediately (<1 s); LLM
  refinement runs in a worker thread and is applied only at the next section
  boundary. Timeout, invalid JSON or no model is non-fatal — keep playing and
  fall back.
- **CPU-only target:** ThinkPad L460-class laptop (2 cores / 4 threads,
  12 GB RAM, no GPU). Engine budget: <30 % CPU and <1 GB RAM excluding the
  optional LLM; pattern generation <30 ms and offline mix <100 ms per 64-row
  pattern. No GPU requirement and no audio-diffusion models.
- **4-channel ProTracker/Paula semantics** (PAL clock 3 546 895 Hz). Timing is
  a rule: tick rate = `BPM * 2 / 5` Hz, row = `speed * 2.5 / BPM` s, a 64-row
  pattern lasts 7.68 s at speed 6 / 125 BPM.
- **Deterministic engine:** the same `(style card, seed, section index)`
  produces identical events. Determinism tests protect this and tracks never
  repeat an exact loop.
- **The style card is the only contract** between director and engine
  ([`schema/stylecard.schema.json`](schema/stylecard.schema.json)). The LLM
  never writes notes, code or audio — only a card or partial-card patch from
  the fixed vocabulary. Validate, fail fast, fall back to presets.
- **Instrumental and legally clean:** no vocals or lyrics; "inspired by
  <artist>" maps to the style vocabulary and must be presented as
  instrumental/style-inspired only. Samples come from the project's own
  synthesis script, never copied copyrighted audio.
- **Swedish and English prompts** are first-class. The alias router
  ([`data/aliases.json`](data/aliases.json)) resolves common prompts
  case-insensitively with zero latency before any LLM call.
- The system must stay fully usable offline with the LLM stopped (presets
  only).
- Do not silently add features, presets, dependencies or product scope.
- Phase 0 (target-laptop benchmarks) comes before Phase 1 code unless the
  owner explicitly approves starting implementation earlier.

### Code
- Follow the planned folder structure and architecture in
  [`docs/architecture.md`](docs/architecture.md).
- Keep functions/modules small; composition over duplication.
- The project gate (`./tools/verify.sh`) must be green before a commit.
- Add a test when behaviour has a rule in it (timing math, determinism,
  schema validation/merge, fallback, prompt normalization).
- No secrets, model weights or generated media in the repo.
- Never call third-party APIs directly from the engine; the director talks
  only to the configured local/optional LLM endpoint.
- No new dependencies without explicit owner approval.

### Language
- Code, comments, commit messages and docs: English.
- UI strings: Swedish and English in parity in the same change once the TUI
  exists. Never hardcode user-facing strings.
- Write translated copy natively, not word for word.

### Git
- Commit in small, described units. Subject line imperative; body explains why.
- Never commit build output, caches, secrets, model weights or generated media.
- `main` should always stay valid (gate green).

---

## Current environment

| Thing | Where |
|---|---|
| Project | `/home/aegirson/Projects/chipflow` |
| Toolchain | Python 3.14.10 (`python3`), git; target runtime is Python 3.12 + `numpy` + `sounddevice` (Phase 0/1) |
| LLM runtime | llama.cpp / GGUF planned for Phase 0 (not set up in this repo yet) |
| Verify gate | `./tools/verify.sh` (stdlib Python asset validation) |
| Build/test | `./tools/verify.sh`; `python -m chipflow` is planned and not implemented yet |

---

## Traps that have already bitten us

- This machine has Python 3.14.10 and no `jsonschema` package; the target
  L460 runtime is Python 3.12. `tools/verify.sh` therefore uses a stdlib-only
  validator covering the JSON Schema subset used by
  `schema/stylecard.schema.json`. Do not add a dependency just for the gate
  without owner approval.
- The design roadmap is `docs/roadmap.md` (lowercase). Do not create a second
  `docs/ROADMAP.md`; keep this filename to match README and design-doc links.
- The repo is still v0.0.0 (design phase). Do not assume `src/`, tests or
  `python -m chipflow` exist until Phase 1 adds them.
- `presets/`, `schema/` and `data/aliases.json` are the current source of
  truth for the style vocabulary; `docs/style-card.md` explains it.

---

## Definition of done

A change is done when:

- [ ] It matches its design/feature doc, or the doc was updated with the change.
- [ ] All supported UI languages are updated together (when UI exists).
- [ ] The project gate (`./tools/verify.sh`) is green.
- [ ] Tests pass, and new rules have tests.
- [ ] STATUS.md and the session log are updated.
- [ ] Any new decision has an ADR.
- [ ] It is committed locally; pushed only after explicit owner approval (human gate).

---

## AI agent workflow (OpenCode)

- Read `docs/AGENT_WORKFLOW.md` before planning or editing.
- Use `/brief` for non-trivial work and wait for owner approval of the brief before implementation.
- For visual/UX changes, run `design` read-only review first (`/design-review`), have the owner approve the smallest slice, then delegate to `dev`, then run `verifier` + `reviewer`.
- Definition of done includes `./tools/verify.sh` green, docs sync, and human approval for `git push`, content publication and release.
- Never run `git push`, release scripts or destructive commands without explicit owner approval in the current conversation.
- Never put secrets or model weights in prompts or commits.
- During hardening, do not add features, dependencies or product scope without explicit owner approval; reversible decisions need an ADR.
- Agents write in Swedish unless the owner writes in English.
