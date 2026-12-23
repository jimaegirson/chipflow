# A0 Baseline Checklist

Run this before any feature work. Record exact evidence.

**Evidence 2026-12-23:** repo cloned at `c57c30f`; `./tools/verify.sh` exit 0
(schema OK, 4/4 presets valid, 4 alias groups valid); `git status` clean after
the local bootstrap commit; no runtime code or build artifact exists yet
(design phase v0.0.0).

## Repo truth

- [x] `git status` clean on `main` (bootstrap commit local; nothing pushed)
- [x] `./tools/verify.sh` exits 0
- [x] Validator clean; no runtime tests exist yet (gate covers schema,
      presets and aliases only during the design phase)
- [ ] All language/parity tests pass (if applicable) — N/A: no UI or code yet
- [ ] CI is actually green for the current `main` (if CI exists) — N/A: no CI
- [x] README/STATUS claims match current build reality (both say design phase
      v0.0.0, no implementation yet)

## Backend / accounts / data (if applicable)

- [x] N/A — no backend, accounts or remote database in this project
- [x] N/A — no remote migrations/schema
- [x] N/A — no admin/curator panels

## Device / manual QA

- [ ] Install the current build — not possible yet: no build exists
- [ ] Core flows work on target device/platform — Phase 0/1 not started
- [ ] Empty/loading/error/offline states behave honestly — not applicable yet
- [ ] Record result and any bug in `docs/log/YYYY-MM-DD.md` and
      `docs/STATUS.md` — no manual QA run yet

## Content / domain baseline

- [x] Priority content/data list agreed: design docs, style-card schema,
      four presets (christmas, funk-pop-80s, techno, ambient) and the
      Swedish/English alias table from the initial commit
- [x] Provenance and approval rules confirmed: samples must be synthesized
      by the project's own script and legally clean; no copied copyrighted
      audio; no vocals/lyrics
- [x] Queue reviewed without auto-publishing — N/A: no publishing pipeline

## Stop rule

A0 is done when verification evidence and manual QA results are logged, owner
account/role gates are done, and the content/domain baseline is done.

**Current status:** the repo-truth part is done and logged (2026-12-23).
There is no app build to smoke-test yet. The hardware/audio baseline is
Phase 0 in [roadmap.md](roadmap.md) on the target L460 (llama.cpp benchmarks,
`numpy`/`sounddevice` audio path, libxmp/openmpt check) and is the next task.
