# AI Agent Workflow

This document describes how the owner and coding agents work in this repo. It
is intentionally small: one lead agent, four specialist subagents, a
verification loop, and human gates.

## Roles

| Agent | Mode | Responsibility |
|---|---|---|
| `lead` | primary | Reads repo docs, writes task brief, delegates, enforces gates |
| `design` | subagent | Read-only design/UX reviewer (hierarchy, clarity, spacing, typography, contrast, states, copy); screenshots allowed when a device/emulator is available |
| `dev` | subagent | Implements an approved brief; edits code/SQL/tests/docs |
| `verifier` | subagent | Runs checks read-only and reports exact evidence |
| `reviewer` | subagent | Reviews the diff read-only against ADRs, security, tests, docs and rules |

The `lead` must not approve its own implementation; `verifier` and `reviewer`
are independent gates.

## Loop

```text
Owner -> lead -> brief + plan (owner approves)
       -> dev -> change
       -> verifier -> ./tools/verify.sh
            fail -> dev fixes, max 3 attempts, then report blocker
            pass -> reviewer -> findings -> dev fixes
       -> docs-sync -> STATUS/log/INDEX updated
       -> owner: device smoke + commit/push gate

Visual/UX branch:
Owner/lead -> design (read-only, design-review)
       -> owner approves smallest slice
       -> dev -> verifier -> reviewer -> docs-sync
       -> owner gate (device smoke + commit/push)
```

**Stop rule:** `./tools/verify.sh` exits 0, the analyzer/linter is clean, all
tests are green, docs are updated, and any required manual QA/device smoke is
recorded. For content/data: provenance and owner approval. For release:
manual QA passed.

## Skills

- `task-brief` — turn a goal into a scoped brief with acceptance criteria.
- `verify` — run the project gate and report exact evidence.
- `docs-sync` — update STATUS, log, INDEX, BACKLOG and ADRs per `AGENTS.md`.
- `save-correction` — turn a repeated correction into a durable rule.
- `migration-review` — review schema/DB migrations and RLS before a human runs a remote push.
- `design-review` — read-only design/UX/accessibility review against design docs and locked ADRs.

## Human gates (never automated by agents)

- `git push`
- remote DB/schema changes or migration pushes
- release builds / store submissions / signing
- publishing content or data
- Play Console / store submission
- any destructive shell command
- any new dependency, market, feature, or locked-ADR change

## Safety and secrets

Never paste or commit keystores, `.env` files, service-role keys, service
accounts or personal access tokens. Agents must ask before reading files that
may contain secrets.

## Starting a task

In OpenCode, run from the repo root:

```text
/brief <describe the task>
```

Approve the brief. Then ask the lead to execute it. Use `/verify` to rerun the
gate. After a correction that should persist, run the `save-correction` skill.

For visual/UX changes, run `/design-review <screen/component>` for a read-only
review before implementation; the owner approves the smallest slice before
`dev` starts.

## Current priority

From [roadmap.md](roadmap.md) and [STATUS.md](STATUS.md):

1. Owner live smoke/feedback on the slice-3 TUI (`./chipflow tui ...`) and
   lo-fi 24/7 playback; approve the quality-contract brief
   (`docs/music-quality.md`) and tune composer/mix.
2. Phase 0 — validate the target laptop (L460): build llama.cpp, benchmark
   candidate GGUF models (decode tok/s and RSS) into `docs/benchmarks/l460.md`,
   verify the `numpy` + `sounddevice` audio path and libxmp/openmpt playback.
3. Phase 1 — remaining engine MVP without LLM: realtime `numpy`/`sounddevice`
   mixer + ring buffer (owner approval for dependencies), alias router, TUI
   extras (pause/next/save, prompt), remaining styles/effects/stereo.
4. Phase 2 — LLM director (free-text prompts, live patches) + ProTracker
   `.mod` export.
5. Phase 3 — extra quality and optional tiny tracker-LM.

Note: Phase 1 slices 1–3 (stdlib offline prototype, ADR 0002; endless raw-PCM
pipe playback, ADR 0003; stdlib curses live-controls + load-meter TUI,
ADR 0004) were explicitly approved before Phase 0 and are done; L460
benchmarks, interactive real-terminal audio/visual smoke and realtime
`numpy`/`sounddevice` audio remain unverified.
