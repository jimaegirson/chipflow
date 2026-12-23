# 0001 — Adopt Ai-Builder agent workflow

**Status:** Locked · **Date:** 2026-12-23

## Context

chipflow is in the design phase (v0.0.0) with detailed design docs, a style
card schema, presets and an alias table, but no code yet. We need a repeatable
way for AI agents and the owner to work together without losing context,
bypassing rules, or shipping unverified changes as implementation starts.

## Decision

Adopt the Ai-Builder workflow template (`jimaegirson/Ai-Builder`) in this
repo: `AGENTS.md` project contract, `.opencode/` agents/skills/commands,
`docs/` knowledge base (STATUS, roadmap, log, ADRs, backlog, A0 checklist)
and `tools/verify.sh` as the project gate. The project default agent is
`lead` (`.opencode/opencode.json`).

## Consequences

- Every non-trivial change goes through brief -> owner approval -> dev ->
  verifier -> reviewer -> docs sync -> owner gate.
- `git push`, destructive commands, new dependencies, locked-ADR changes,
  content publication and release builds require explicit owner approval.
- Context and decisions live in `docs/`, not in chat.
- `./tools/verify.sh` validates the style-card schema, presets and alias
  table with stdlib Python; it grows into lint/tests once Phase 1 code
  exists.
- chipflow keeps its existing `docs/roadmap.md` as the single roadmap.

## Alternatives considered

- No formal agent workflow — rejected: context loss and unverified changes
  are too costly once the engine and director land.
- Project-specific custom workflow from scratch — rejected: reuse the generic
  template and adapt via `AGENTS.md` and docs.
