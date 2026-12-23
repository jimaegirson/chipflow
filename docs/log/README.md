# Session logs

One file per working day: `YYYY-MM-DD.md`. Append if the file exists.

The log is not a changelog of commits — git has that. It records **what a
future session cannot reconstruct**: what was tried, what failed, what was
decided in conversation, and what the next person should know.

## Template

```markdown
# YYYY-MM-DD — short title

## Goal
What this session set out to do.

## Done
- Concrete outcomes, with file paths.

## Tried and failed
- What did not work, and why. This is the most valuable section.

## Decisions
- Links to new ADRs, or “none”.

## Next
- The literal next actions, in order.

## Open questions for the user
- Anything that needs a human answer.
```

## Rules

- Write it in the same session as the work, before context is lost.
- Name files, commands and error messages exactly.
- Never delete an old log entry. Correct it with a dated note instead.
- If a session produced only a decision, still write the log.

## Index

| Date | Title |
|---|---|
| 2026-12-23 | [Bootstrap Ai-Builder workflow in chipflow](2026-12-23.md) |
