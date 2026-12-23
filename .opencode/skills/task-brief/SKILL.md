---
name: Task Brief
description: Turn a goal into an approved, testable task brief before any code is written.
---

# Task Brief

Use this before every non-trivial task.

1. Read `AGENTS.md`, `docs/AGENT_WORKFLOW.md`, `docs/INDEX.md`, `docs/STATUS.md`,
   `docs/roadmap.md`, and the relevant feature/product doc and ADRs.
2. Rewrite the request as a small, testable brief. If it is too large for one
   session, split it into slices and propose only the first slice.
3. Show the brief to the owner and wait for approval before delegating
   implementation.

Use this format:

```markdown
## Goal
One or two sentences. What outcome is the owner asking for?

## Why now
Why this matters for the current milestone.

## In scope
- Concrete changes, UI, rules or data.

## Out of scope
- Locked ADRs, features not requested, future roadmap items.

## Files likely touched
- Paths or areas to inspect first.

## Acceptance criteria
- Testable statements. Include language/error handling where relevant.

## Verification
- `./tools/verify.sh` (or documented fallback commands)
- Targeted tests to add/update

## Docs / definition of done
- `docs/STATUS.md`
- `docs/log/YYYY-MM-DD.md`
- `docs/INDEX.md` / `docs/BACKLOG.md` / ADR if needed

## Risks and open questions
- Anything that needs a human decision or device/emulator verification.

## Stop rule
- What must be true before this task is considered done?
```

Do not start implementation until the owner approves the brief.
