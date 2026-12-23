# chipflow

**Prompt-driven, live chipmod radio for CPU-only laptops.**

Type `christmas music` or `michael jackson` into a terminal TUI and chipflow
plays endless 4-channel tracker music (MOD-style, Amiga Paula semantics) —
generated live on the spot. No GPU, no audio diffusion, no vocals: just
symbolic notes, tiny samples and a fast procedural engine steered by a small
local LLM.

> **Status:** Phase 1 slices 1–3 prototype (v0.0.0). The repo contains the
> design docs, schema, five built-in presets and alias table, plus a
> stdlib-only engine under `src/chipflow/` that composes presets to 44.1 kHz
> 16-bit mono WAV (`render`), plays endlessly by streaming raw PCM to
> `pw-cat`/`aplay` (`play`), and provides a keyboard-first `curses` TUI (`tui`)
> with live Tempo/Key/Scale/Complexity controls applied at the next 4-bar
> pattern boundary and a 1 Hz load meter (engine/system CPU, RAM, audio queue)
> in Swedish and English. The `lofi-coding` preset powers the 24/7 lo-fi
> coding-radio mode. Real-time `numpy`/`sounddevice` audio, alias router,
> director/LLM and `.mod` export are planned in
> [docs/roadmap.md](docs/roadmap.md).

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

- **The music engine is cheap (real-time target).** The planned real-time
  engine targets ~10–30 ms to build and mix a 64-row pattern on a 2-core
  Skylake, against ~7.7 s of playback time. The current pure-stdlib offline
  prototype composes in sub-ms to a few ms per pattern but mixes at
  ~237–475 ms/pattern for the slice-1 presets and ~470–540 ms per 11.4 s
  lo-fi pattern on the dev machine; the L460 budget is still unmeasured.
  See [docs/architecture.md](docs/architecture.md) and
  [ADR 0002](docs/decisions/0002-stdlib-offline-render-slice1.md) /
  [ADR 0003](docs/decisions/0003-endless-pcm-pipe-playback.md).
- **The LLM is only the director.** It writes a small JSON *style card*
  (150–250 tokens) when you type a prompt, and short *patches* (20–60 tokens)
  between sections when you ask for changes. It never writes the note stream
  in real time.
- **Presets start instantly.** Built-in styles (Christmas, lo-fi coding,
  funk-pop, techno, ambient) begin playing immediately; the LLM refines the
  style card in the background and applies it at the next section boundary.

Target machine: a ThinkPad L460-class laptop — 2 cores / 4 threads, 12 GB RAM,
no GPU — running CPU-only at <30 % CPU and <1 GB RAM for the engine (LLM
memory comes on top).

## Quick start (Phase 1 slices 1–3)

Requires Python 3.12+ (standard library only; no `numpy`, no install step).

```sh
# Live controls + load meter TUI (needs an interactive TTY; q/Ctrl+C quits):
./chipflow tui --preset lofi-coding
./chipflow tui --preset christmas --seed 2 --lang sv

# Endless lo-fi coding radio (Ctrl+C stops cleanly):
./chipflow play --preset lofi-coding --seed 1

# Finite smoke for automation/tests: stop after 4 mixed patterns:
./chipflow play --preset lofi-coding --patterns 4

# Render a preset to WAV (and optionally play the file):
./chipflow render --preset lofi-coding --seed 1 --bars 8 --out out/lofi-coding.wav --play

# Equivalent without the repo-root launcher:
PYTHONPATH=src python3 -m chipflow render --preset christmas --seed 1 --bars 8 --out out/christmas.wav
```

The `tui` screen has four live controls: Tempo (50–200 BPM, step 1, coarse 5),
Key (12 pitch classes, wraps), Scale (Major/Minor/Dorian — Dur/Moll/Dorisk in
Swedish) and Complexity (base density 0–100%, step 5%, coarse 10%, varies by
section). Keys: Up/Down select | Left/Right adjust (repeat works) | PgUp/PgDn
coarse | Esc cancel pending edits | `?` help | `q`/Ctrl+C quit. Edits are
validated as a pending style card, shown as `old -> new - pending, next
pattern`, and applied by the producer at the next 4-bar (64-row) pattern
boundary; queued-but-unsent old-card patterns are flushed, and a failed
new-card build rolls back without losing the old queue. The header/Now block
shows committed values only and an `Applied: ...` status line confirms
changes. The always-visible 1 Hz meter shows `Meter Engine X% (1 core) -
System Y% - RAM Z MB - Audio q/3 - Mix M ms` (localized; Mix appears when a
last-mix measurement exists) with one warning slot (player stopped > producer
late > engine over budget > RAM over budget > system CPU; hysteresis, ~3 s CPU
smoothing and a 10 s producer-late hold); missing `/proc` measurements render
as `n/a`/`Meter n/a`, never 0%. Terminals smaller than 80x24 get a localized
notice instead of clipped output and resize events redraw. English copy is
ASCII-only; language defaults from `LC_ALL`/`LC_MESSAGES`/`LANG` (Swedish if
`sv*` and the terminal encoding can render it, else English); `--lang sv|en`
overrides. Stdout/stdin must be a TTY: a non-TTY invocation prints a clear
localized error and exits non-zero. A PTY smoke with a fake `pw-cat` verified
the English frame under `LC_ALL=C`, the Swedish frame under UTF-8, clean
`q`/Ctrl+C exit and the 80x23 size notice; interactive curses audio/visual
smoke on a real terminal is still pending owner verification. Headless/non-TTY
paths, sv/en frames and help, controls, pending/commit/flush/rollback,
fallback version handling, meter and playback cleanup are covered by the
stdlib tests. See [ADR 0004](docs/decisions/0004-tui-live-controls-load-meter.md).

`play` streams raw S16LE mono 44.1 kHz PCM to
`pw-cat -p --raw --format s16 --rate 44100 --channels 1 -` when available,
falling back to `aplay -q -t raw -f S16_LE -r 44100 -c 1 -` (only if the
first player fails before the first pattern write completes; mid-stream
failures error clearly instead of resuming). A bounded producer queue keeps memory bounded
for 24/7 streaming with no exact loops. A short 4 s live smoke via real
`pw-cat` passed on the dev machine (exit 130, clean SIGINT, no leftover
player); long-run audible listening/L460 remain pending. `render --play` uses
`pw-play`, falling back to `aplay -q`.
Built-in presets: `christmas`, `funk-pop-80s`, `lofi-coding`, `techno`, `ambient`.
`out/` is gitignored. Run `./tools/verify.sh` for asset validation plus the
stdlib unittest suite.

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
├── chipflow                       repo-root launcher (./chipflow render ...)
├── schema/stylecard.schema.json   JSON Schema for style cards
├── presets/                       Built-in style cards (instant start)
│   ├── christmas.json
│   ├── funk-pop-80s.json
│   ├── lofi-coding.json
│   ├── techno.json
│   └── ambient.json
├── data/aliases.json              Prompt → preset alias table (sv + en)
├── src/chipflow/                  Stdlib engine (Phase 1 slices 1–3)
│   ├── stylecard.py               preset loading + strict validation + card edits
│   ├── i18n.py                    sv/en TUI string catalogue + locale detection
│   ├── composer/                  harmony, bass, melody, drums, arp/chords, arranger
│   ├── audio/                     samples.py, mixer.py, pcm.py, streamer.py (+ dynamic cards/stats)
│   ├── tui/                       state.py, render.py, meter.py, playback.py, app.py
│   ├── export/wav.py              16-bit PCM WAV writer
│   └── __main__.py                CLI (render / play / tui; via ./chipflow or PYTHONPATH=src)
├── tests/                         stdlib unittest suite (timing, determinism, lofi, streaming, TUI)
└── docs/                          Design documentation
```

Planned vs implemented layout is tracked in
[docs/architecture.md](docs/architecture.md#code-layout-implemented-vs-planned).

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
