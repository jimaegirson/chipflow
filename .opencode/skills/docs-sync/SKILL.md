---
name: Docs Sync
description: Update STATUS, session log, INDEX, BACKLOG and related docs after a verified change.
---

# Docs Sync

Follow the definition of done in `AGENTS.md`.

After a verified change:

1. Update `docs/STATUS.md` with the current factual state. Do not write claims
   that were not verified.
2. Append a short session entry to `docs/log/YYYY-MM-DD.md` (use the current
   date) with:
   - what changed,
   - commands/tests that ran and their results,
   - what was not verified (for example physical device).
3. Update `docs/INDEX.md` if new docs/files were added.
4. Update `docs/TODO.md` / `docs/BACKLOG.md` / `docs/roadmap.md` if the change
   affects them.
5. If a reversible design decision was made, add a new ADR under
   `docs/decisions/` using the project's numbering and format. Never rewrite
   old ADRs.
6. Update `README.md` only if its current-state instructions are now stale.

Keep the log honest and concise. If verification failed, record the failure
and blocker instead of marking the task done.
