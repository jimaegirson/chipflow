# Architecture

chipflow makes live, endless, prompt-steered chip music on a CPU-only laptop.
The core design rule: **the LLM is a slow director, the engine is a fast
musician.** They never block each other.

## Goals

- Type a prompt in a terminal TUI → music starts within seconds and never stops.
- Runs on a ThinkPad L460-class machine (2 cores / 4 threads, 12 GB RAM, no
  GPU): <30 % CPU and <1 GB RAM for everything except the optional local LLM.
- Endless, evolving 4-channel MOD-style music; no exact loop repeats.
- Prompts in Swedish or English; genre, mood and "inspired by <artist>" work.
- Live steering between sections ("more bells", "slower", "drop the drums").
- Save the result as `.mod` (ProTracker, 4 channels) and `.wav`.

## Non-goals

- Generating raw audio with a diffusion model (Flowtunes/Fantasi use a GPU for
  that; we do not).
- Vocals or lyrics.
- A general LLM writing every note in real time.
- Training a model before the MVP works.

## Components

```
┌────────────────────────────── TUI (terminal) ──────────────────────────────┐
│ prompt input · now playing · section/channel view · key hints · status      │
└───────────────┬───────────────────────────────┬────────────────────────────┘
                │ prompt / directive            │ keys (pause, next, save)
                ▼                               ▼
┌──────────── Director ────────────┐   ┌──────────── Arranger ─────────────┐
│ alias router → preset (0 ms)     │   │ section plan from style card      │
│ llama.cpp client (JSON schema /  │   │ energy curve, section boundaries  │
│ GBNF) → style card / patch       │   │ requests patterns from composer   │
│ validator · retry · fallback     │──▶│ applies patches at boundaries     │
└──────────────────────────────────┘   └───────────────┬───────────────────┘
                                                        ▼
                                     ┌──────── Pattern generator ────────┐
                                     │ harmony → bass → melody → drums   │
                                     │ → arp/chords → variations         │
                                     │ seeded RNG + motif memory         │
                                     └───────────────┬───────────────────┘
                                                     │ events (row, channel,
                                                     │ note, sample, vol, fx)
                              ┌──────────────────────┴──────────────────────┐
                              ▼                                             ▼
                 ┌──────── Real-time mixer ────────┐            ┌──── Export ────┐
                 │ sample bank (fixed, tiny)       │            │ .mod writer    │
                 │ 4 channels, Paula-style periods │            │ WAV render     │
                 │ ring buffer → sounddevice       │            │ (libxmp check) │
                 └─────────────────────────────────┘            └────────────────┘
```

### Director (LLM)

- **Alias router first.** `data/aliases.json` maps common prompts ("julmusik",
  "michael jackson", "techno") to a preset with zero latency.
- **Preset starts immediately.** Music is audible before any LLM token exists.
- **LLM call in a worker thread.** Prompt → style card JSON, constrained by
  the JSON schema (`schema/stylecard.schema.json`) via llama.cpp JSON-schema /
  GBNF decoding. The validated card replaces the preset at the next section
  boundary.
- **Live patches.** Short user directives become a patch (a partial style card
  + optional `say` field) applied at the next section boundary.
- **Failure is non-fatal.** Timeout, invalid JSON or an unavailable model →
  keep playing the current card; try one retry; otherwise fall back to the
  alias router; last resort is the current preset untouched.
- Model choice, sampling settings and eval protocol: see
  [model-selection.md](model-selection.md).

### Arranger

Turns a style card into an endless form. Each style card has a list of sections
(`intro`, `A`, `A'`, `B`, `bridge`, `break`, `outro`…) with bar counts and
energy. When the list is exhausted it generates a new variation cycle from the
same card (so it never truly ends): e.g. new progression choice, new seed,
occasional key/tempo shifts, extended solo section. Patches from the director
are applied only at section boundaries to avoid seams.

### Pattern generator (procedural, seeded)

One 64-row pattern = 4 channels × 64 rows (about 4 bars in 4/4 at the default
speed). Pipeline per pattern:

1. **Harmony** – pick a progression from the card; option to shift/borrow chords
   at section changes.
2. **Bass** – rhythm template from `styles.bass`, chord/scale tones, octave
   jumps.
3. **Melody** – constrained random walk / Markov within scale and chord tones;
   motif memory carries a hook through `A → A' → B`; `styles.melody` selects the
   idiom (`carol-stepwise`, `syncopated-hook`, `ambient-drift`, …).
4. **Drums** – 16th-grid step patterns from `styles.drums`, Euclidean fills,
   ghost notes; a "fill" on the last bar of a section.
5. **Arp / chords** – from `styles.arp` / `styles.chords` on the assigned
   channels.
6. **Variations** – repetition is never exact: transpose, invert, thin out, add
   a passing note, swap a sample, drop/add a channel for a bar, change the
   ending fill.

Deterministic for a given `(style card, seed, section index)`, so a track can
be reproduced and tests are stable.

### Event format

Internal events are compact tracker cells, one per row and channel:

```
(row, channel, note, sample, volume, effect)
```

Rendered as text for debugging (and suitable for a future tiny tracker-LM):

```
row | ch1             | ch2             | ch3            | ch4
00  | C-4 01 v64 047  | G-3 02 v40 000  | C-2 03 v80 000 | k-1 05 v72 000
01  | ---             | ---             | ---            | h-1 06 v48 000
```

Notes use ProTracker names (`C-0`..`B-5`), `---` is empty; effects are one
byte. v1 mixer supports a subset: `0xy` arpeggio, `Cxx` set volume,
`Axy` volume slide, `Fxx` set speed, `Dxx` pattern break. More effects
(vibrato `4xy`, tone portamento `3xx`) are Phase 3.

### Sample bank

Small, generated, legally clean — total well under 500 KB:

- single-cycle looped waveforms: pulse 12.5 / 25 / 50 %, triangle, saw, sine,
  organ-ish additive;
- bass variants: triangle/saw/pulse/sub;
- one-shot drums: kick, snare, rim, closed/open hat;
- noise hits: shaker, sleigh bells, generic noise burst.

A script (`scripts/make_samples.py`, Phase 1) synthesizes them into 8-bit PCM
(Paula-compatible) from numpy. The style card's `palette` names map to bank
entries.

### Real-time mixer

- 4 channels, 8-bit PCM samples, Paula-style period/frequency table (PAL clock
  3 546 895 Hz) — the same semantics as ProTracker.
- Note render: start sample, scale step rate by note period, apply volume /
  effects per tick; simple stereo pan optional, default mono.
- Output: float32 stereo at 44.1 or 48 kHz to `sounddevice`; a callback pulls
  from a lock-free ring buffer filled by the generator thread.
- **Gapless by construction:** the generator keeps 2–3 patterns mixed ahead;
  the audio callback never waits for Python generation.

### Timing

ProTracker timing:

```
tick rate  = BPM * 2 / 5 Hz        (50 Hz at 125 BPM)
row length = speed * 2.5 / BPM s   (120 ms at speed 6, BPM 125)
pattern    = 64 rows               (7.68 s at speed 6, BPM 125)
```

A pattern is generated and mixed in ~10–30 ms on the target CPU; the buffer is
hundreds of times larger than the budget.

### Terminal TUI

Flowtunes-like keyboard-first layout (Python MVP, `textual` or plain ANSI —
decided in Phase 1):

```
┌ chipflow ────────────────────────────────────────────────────────────────┐
│ Now playing: "Dusty Sleigh" · christmas · 110 BPM · C major · seed 8132  │
│ Section: A'  [lead  arp  bass  drums]                                    │
│ ████████████████████████░░░░░░░░  (energy / progress)                    │
├───────────────────────────────────────────────────────────────────────────┤
│ > christmas music _                          director: refining (preset)  │
└───────────────────────────────────────────────────────────────────────────┘
 space pause · n next section · s save .mod · w save .wav · p prompt · ? help · q quit
```

Keys (v1): `Enter` submit prompt, `Space` pause/resume, `n` skip to next
section, `s` save `.mod`, `w` save `.wav`, `p` focus prompt, `?` help, `q`
quit. Status line shows whether the director is idle, thinking or unavailable.
The music never waits for the director.

### Threading model

| Thread | Work | Must never |
|---|---|---|
| UI thread | render TUI, read keys, submit prompts | block on LLM or audio |
| Generator thread | arranger + pattern generator + pre-mix buffers | allocate inside audio callback |
| Director worker | alias router, LLM HTTP call, validation, post patch | touch shared state without a lock/queue |
| Audio callback (PortAudio) | copy from ring buffer | allocate, lock, call Python code that may block |

Communication via queues: UI → director (prompts/directives), director →
arranger (validated style card/patch), generator → audio (PCM buffers).

### Export

- **WAV:** sum rendered buffers offline (or capture while playing).
- **MOD:** ProTracker writer: 4 channels, 31 sample slots (bank subset), 64-row
  patterns, order table, 8-bit samples, title string, speed/BPM; verify by
  rendering the file with libxmp and comparing loudness/structure. `.xm`/`.it`
  writers are optional later.

## Planned code layout

```
src/chipflow/
  __main__.py      # entry point: python -m chipflow
  tui.py           # terminal UI and key handling
  director.py      # alias router, llama.cpp client, schema validation, fallback
  stylecard.py     # dataclasses + loader + patch/deep-merge
  composer/
    arranger.py    # sections, endless form, patch boundaries
    harmony.py     # keys/scales/chords/progressions
    bass.py        # bass generators
    melody.py      # scale-aware melody + motif memory
    drums.py       # step-pattern drums and fills
    arp.py         # arps, chords, comping
    variations.py  # repetition transforms
  audio/
    samples.py     # bank definitions / loader
    mixer.py       # Paula-style 4ch renderer
    player.py      # sounddevice output + ring buffer
  export/
    mod.py         # ProTracker .mod writer
    wav.py         # WAV writer
scripts/
  make_samples.py  # synthesize 8-bit sample bank
tests/
  test_stylecard.py
  test_engine_determinism.py
  test_mod_export.py
```

## Runtime budget on the L460

| Item | Target |
|---|---|
| Pattern generation | < 30 ms per 64-row pattern |
| Offline mix (per pattern) | < 100 ms |
| Engine CPU (playback + generation) | < 30 % of one core |
| Engine RAM | < 1 GB (excluding LLM process) |
| Startup → first sound | < 1 s (preset; LLM not awaited) |
| Prompt → refined style card | 10–40 s (model-dependent, background) |

## Risks / open technical questions

- `sounddevice` (PortAudio) on the target Linux install; fallback: write a
  WAV/pipe to `aplay`/`pw-play` or use `pygame`/`soundfile`.
- Python real-time audio under the GIL: keep callback in C via PortAudio and
  copy pre-mixed numpy buffers; test underruns on the L460 early (Phase 0).
- LLM JSON validity across candidate models: schema/GBNF makes it structural,
  but semantic quality (artist → style) must be evaluated — see
  [model-selection.md](model-selection.md).
- Export correctness: validate `.mod` files with libxmp/openmpt.
