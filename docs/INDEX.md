# chipflow — knowledge index

This file is the map of the repository. **Every document is linked here.**
If a decision, idea or fact is not written down, it does not exist.

Last updated: 2026-12-23

---

## Start here

| If you want to… | Read |
|---|---|
| Know where the project stands right now | [STATUS.md](STATUS.md) |
| Know what gets built next and in what order | [roadmap.md](roadmap.md) |
| See what happened in a past session | [log/](log/) |
| Know why something is the way it is | [decisions/](decisions/) |
| Pick up an unscheduled idea | [BACKLOG.md](BACKLOG.md) |
| Work on this repo as an AI agent | [../AGENTS.md](../AGENTS.md) |
| Understand the agent workflow | [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md) |
| Run the pre-feature baseline | [A0_BASELINE_CHECKLIST.md](A0_BASELINE_CHECKLIST.md) |
| Understand the product idea | [../README.md](../README.md) |

---

## Documents

### Product / design / architecture

| Document | What it holds | Status |
|---|---|---|
| [../README.md](../README.md) | Product idea, status, repo layout, non-goals, inspirations | Living |
| [architecture.md](architecture.md) | Components, data flow, timing, threading, TUI, export, planned code layout, budgets | Living |
| [style-card.md](style-card.md) | Style-card format, musical vocabulary, prompt mapping, live patches | Living |
| [model-selection.md](model-selection.md) | Local LLM survey, recommendation, eval protocol, llama.cpp settings | Living |
| [roadmap.md](roadmap.md) | Phases, acceptance criteria, open decisions, verification commands | Living |
| [`../schema/stylecard.schema.json`](../schema/stylecard.schema.json) | Machine-readable schema for style cards | Living |
| [`../presets/`](../presets/) | Built-in style cards (instant start): christmas, funk-pop-80s, lofi-coding, techno, ambient | Living |
| [`../data/aliases.json`](../data/aliases.json) | Prompt → preset alias router (Swedish + English) | Living |

### Decisions

[decisions/README.md](decisions/README.md) is the register. ADRs are immutable;
supersede them with a new one instead of editing history.

| ADR | Title | Status |
|---|---|---|
| [0001](decisions/0001-ai-builder-workflow.md) | Adopt Ai-Builder agent workflow | Locked |
| [0002](decisions/0002-stdlib-offline-render-slice1.md) | Stdlib offline render for Phase 1 slice 1 | Agreed direction |
| [0003](decisions/0003-endless-pcm-pipe-playback.md) | Endless PCM pipe playback for Phase 1 slice 2 | Agreed direction |
| [0004](decisions/0004-tui-live-controls-load-meter.md) | TUI live controls + load meter for Phase 1 slice 3 | Agreed direction |

### Operations

| Document | What it holds |
|---|---|
| [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md) | Agent roles, brief → dev → verify → review loop, human gates |
| [A0_BASELINE_CHECKLIST.md](A0_BASELINE_CHECKLIST.md) | Baseline checks before feature work |
| [STATUS.md](STATUS.md) | Done / in progress / blocked / next, with dates |
| [roadmap.md](roadmap.md) | Phases and sequencing |
| [log/README.md](log/README.md) | How to write a session log |
| [BACKLOG.md](BACKLOG.md) | Ideas not scheduled |
| [templates/task-brief.md](templates/task-brief.md) | Task brief template |

---

## Repository layout

```text
AGENTS.md            agent contract: how to work without losing context
README.md            front door for humans
.opencode/           agent roles, skills, commands and project config
docs/                this knowledge base
  INDEX.md           you are here
  STATUS.md          live state
  roadmap.md         sequencing (product phases)
  AGENT_WORKFLOW.md  agent roles, loop, human gates
  A0_BASELINE_CHECKLIST.md
  architecture.md    system design
  style-card.md      style-card contract and vocabulary
  model-selection.md LLM survey and eval protocol
  log/               dated session logs
  decisions/         ADRs
  templates/         brief/log/ADR templates
schema/              style card JSON schema
presets/             built-in style cards
data/                alias router
src/chipflow/        Phase 1 slices 1–3 stdlib engine (composer, audio, streamer, tui, export, CLI)
tests/               stdlib unittest suite (run by tools/verify.sh)
chipflow             repo-root launcher (sets PYTHONPATH=src)
tools/               verify script and project tools
```

---

## The rule

At the end of every working session:

1. Update [STATUS.md](STATUS.md).
2. Append a dated entry in [log/](log/).
3. Record any new decision as an ADR in [decisions/](decisions/).
4. Add any new idea to [BACKLOG.md](BACKLOG.md).
5. Link any new document from this index.

No exceptions. Not written down = lost.
