# chipflow

**Prompt-driven, live chipmod radio for CPU-only laptops.**

Type `christmas music` or `michael jackson` into a terminal TUI and chipflow
plays endless 4-channel tracker music (MOD-style, Amiga Paula semantics) —
generated live on the spot. No GPU, no audio diffusion, no vocals: just
symbolic notes, tiny samples and a fast procedural engine steered by a small
local LLM.

> **Status:** design phase (v0.0.0). This repo currently contains the design
> docs, the style-card JSON schema, the first presets and the alias table.
> Implementation starts with Phase 1 in [docs/roadmap.md](docs/roadmap.md).

## The idea

```
 "christmas music" / "michael jackson" / "more bells"
                  │
                  ▼
     Director (local LLM, JSON schema / GBNF)
                  │ style card / live patch
                  ▼
 Arranger ──► Pattern generator (procedural, seeded)
                  │ events: row, channel, note, sample, vol, fx
        ┌─────────┴──────────┐
        ▼                    ▼
  Real-time mixer        .mod / WAV export
  (4ch Paula-style)
        │
        ▼
   speakers (gapless)
```

MOD music on the Commodore Amiga runs on Paula, an 8-bit 4-channel PCM audio
chip that plays back digital samples. The samples are fixed and tiny; the music
is the stream of notes and effects written against them. That means:

- **The music engine is cheap.** A 64-row pattern takes ~10–30 ms to build and
  mix on a 2-core Skylake, against ~7.7 s of playback time.
- **The LLM is only the director.** It writes a small JSON *style card*
  (150–250 tokens) when you type a prompt, and short *patches* (20–60 tokens)
  between sections when you ask for changes. It never writes the note stream
  in real time.
- **Presets start instantly.** Built-in styles (Christmas, funk-pop, techno,
  ambient…) begin playing immediately; the LLM refines the style card in the
  background and applies it at the next section boundary.

Target machine: a ThinkPad L460-class laptop — 2 cores / 4 threads, 12 GB RAM,
no GPU — running CPU-only at <30 % CPU and <1 GB RAM for the engine (LLM
memory comes on top).

## Docs

| Doc | What's in it |
|---|---|
| [docs/architecture.md](docs/architecture.md) | Components, data flow, timing, threading, TUI, export |
| [docs/style-card.md](docs/style-card.md) | Style-card format, musical vocabulary, prompt mapping, live patches |
| [docs/model-selection.md](docs/model-selection.md) | Local LLM survey, recommendation, eval protocol, llama.cpp settings |
| [docs/roadmap.md](docs/roadmap.md) | Phases, acceptance criteria, open decisions |

## Repository layout

```
chipflow/
├── README.md
├── schema/stylecard.schema.json   JSON Schema for style cards
├── presets/                       Built-in style cards (instant start)
│   ├── christmas.json
│   ├── funk-pop-80s.json
│   ├── techno.json
│   └── ambient.json
├── data/aliases.json              Prompt → preset alias router (sv + en)
└── docs/                          Design documentation
```

The code layout for Phase 1 is sketched in
[docs/architecture.md](docs/architecture.md#planned-code-layout).

## Non-goals (v1)

- Audio-diffusion models (that is Flowtunes/Fantasi territory and needs a GPU).
- Vocals and lyrics.
- Real-time note generation by a general-purpose LLM.
- Training a model before the MVP works.

## Inspirations & prior art

- [Flowtunes](https://github.com/omacom/flowtunes) — endless local-model radio,
  the UX reference.
- [algotracker](https://github.com/chr15m/algotracker) — algorithmic MOD
  generator and MOD-format reference.
- [keygen-bench](https://github.com/Microck/keygen-bench) — LLMs composing
  tracker music in FT2; proof that the format is learnable.
- [SoundBit](https://github.com/RenasDemirbas/SoundBit) — chiptune workstation
  with an MCP surface for AI agents.
- [msx-music-generator](https://github.com/jurjen74/msx-music-generator) — LLM
  → MML → VGM pipeline for a retro chip.

## License

Not chosen yet — see open decisions in
[docs/roadmap.md](docs/roadmap.md#open-decisions).
