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

> **Slice 1–3 status:** implemented: arranger/pattern generator (preset
> vocabulary incl. lo-fi idioms), stdlib sample bank, offline mixer, WAV export,
> `render` CLI, endless raw-PCM `play` streaming via a bounded producer thread
> to `pw-cat`/`aplay`, and the keyboard-first stdlib `curses` TUI (`tui`) with
> live Tempo/Key/Scale/Complexity controls applied at the next 4-bar pattern
> boundary plus a 1 Hz CPU/RAM/audio load meter in sv/en. Planned and marked
> below: Director/prompt, `numpy`/`sounddevice` realtime player, alias router,
> `.mod` export and TUI extras (pause/next/save, prompt input).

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

### Director (LLM) — planned (Phase 2)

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

Implemented in slices 1–2: maps pattern index to the style card's repeated
section cycle, effective energy/density and progression choice, and generates
endless variation cycles (new pattern seeds, progression choices and
variations). For endless `play`, `compose_endless_pattern` cycles sections
endlessly and derives a fresh cycle seed per cycle (cycle 0 uses the supplied
seed directly), so no exact loop repeats. Slice 3 adds live control cards:
`CardPatternSource` snapshots the current style card per pattern, and the TUI
streamer commits a pending validated card at the next 64-row pattern boundary,
flushing queued old-card patterns and resuming from the earliest flushed
pattern index. Planned: sections with bars not divisible by 4, key/tempo shifts
at cycle boundaries, and applying director patches only at section boundaries.

### Pattern generator (procedural, seeded)

Slices 1–2 implement the composer for the five built-in presets' vocabulary
(melody/bass/drum/arp/chord idioms incl. slice-2 `pentatonic-riff`, `walking`,
`boom-bap`, `block-chords`; major/minor/dorian; the preset progression symbols
and palette names; see ADR 0002 for the strict subset). One 64-row
pattern = 4 channels × 64 rows (4 bars in 4/4 at the default speed; section
bars must be a multiple of 4). Pipeline per pattern:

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

Notes use ProTracker names (`C-0`..`B-5`), `---` is empty; effects are
three-character strings. The current mixer implements `0xy` arpeggio; volume
comes from the event volume column (0–100), with volume-change events updating
a ringing note and `---` volume 0 / `C00` cutting it. `Axy` volume slide,
`Fxx` set speed, `Dxx` pattern break, in-effect `Cxx` set-volume commands and
vibrato/portamento are planned, not implemented yet.

### Sample bank

Implemented in slices 1–2: `src/chipflow/audio/samples.py` synthesizes a small,
deterministic, legally clean 8-bit sample bank in pure standard-library Python
(30 samples, 86,438 values, ~86 KB as 8-bit, well under 500 KB):

- 32-byte single-cycle looped waveforms: pulse 12.5 / 25 / 50 %, triangle,
  saw, sine, organ-ish additive, bell/pluck/pad/strings variants;
- bass variants: triangle/saw/pulse/sub;
- one-shot drums: kick, snare, rim, closed/open hat;
- noise hits: shaker, sleigh bells, generic noise burst.

The style card's `palette` names map to bank entries. `scripts/make_samples.py`
and numpy-based sample generation are deferred/planned; there is no numpy
dependency in slices 1–2.

### Mixer

Implemented offline in slices 1–2 (`src/chipflow/audio/mixer.py`,
`src/chipflow/audio/pcm.py`, `src/chipflow/export/wav.py`,
`src/chipflow/audio/streamer.py`):

- 4 monophonic channels, 8-bit-style samples, ProTracker-style small-integer
  period table for C-0..B-5 and PAL clock 3 546 895 Hz; Paula sample rate =
  `PAL_CLOCK / (2 * period)`; 32-byte single-cycle pitched loops (A-4 period
  126 ≈ 439.84 Hz, C-4 period 212 ≈ 261.42 Hz).
- Note render: start sample, advance by `playback_rate / output_sample_rate`
  per output sample, apply event volume and `0xy` arpeggio; volume changes by
  event volume column / `---` events; simple odd-16th swing offset.
- Output: mono float samples at 44.1 kHz, normalized to peak 0.9 (no clipping),
  written as 16-bit PCM WAV or raw S16LE PCM for `play`. Stereo panning is not
  implemented.
- Planned for later slices: `sounddevice` output, lock-free ring buffer filled
  ahead by the generator thread, callback-based realtime playback, stereo
  panning, and the remaining tracker effects. `audio/player.py` is not
  implemented yet. `render --play` only plays the rendered WAV via
  `pw-play`/`aplay -q`.

### Endless playback (slices 2–3, implemented)

`./chipflow play --preset <name> [--seed 1] [--patterns N]` streams gapless
raw S16LE mono 44.1 kHz PCM using standard-library threads/subprocess only:

- **Producer thread:** continuously composes/mixes 64-row patterns via
  `compose_endless_pattern` + `render_events` + `pcm16_bytes` into a bounded
  queue (default max 3 pattern buffers). When the queue is full the producer
  blocks, so memory stays bounded and no history is kept. Slice 3 adds an
  optional card source: pending cards are committed at the next pattern
  boundary, queued-but-unsent old-card patterns are flushed and the producer
  resumes from the earliest flushed index. Pattern chunks may carry
  section/energy metadata and mix timing.
- **Consumer:** writes queued pattern bytes to the child player's stdin. In
  `play` it stays on the main thread; in `tui` a background playback thread
  runs it so the curses loop stays responsive. Preferred command:
  `pw-cat -p --raw --format s16 --rate 44100 --channels 1 -`; fallback:
  `aplay -q -t raw -f S16_LE -r 44100 -c 1 -`. Commands are list args with no
  `shell=True`. If the preferred player fails to start or fails before the
  first pattern write completes, playback retries with `aplay` from pattern 0;
  once a pattern write has completed, mid-stream failure is a clear error
  ("cannot resume gaplessly"), not a silent restart. Cleanup runs in `finally`.
- **Dynamic controls + stats (slice 3):** `PcmStreamer.request_card` /
  `cancel_pending_card` are thread-safe, and `stats_snapshot()` exposes queue
  length/capacity, last mix ms, producer-late count, produced/written counts
  and bytes, card version/applied card/applied-at-pattern and now-playing
  section/energy. Pending cards build the first new-card pattern before
  flushing the old queue; a failed build restores the source card and keeps
  the old queue/card version/applied metadata while the error propagates to
  the consumer. `card_version_start` lets the TUI keep card versions
  monotonic across early-failure player fallback attempts. Producer-late
  requires a wait on an empty queue after playback started lasting a 0.2 s
  grace window; startup waits and card-commit/flush rebuild waits are not
  counted. `play` keeps using the original generic factory path.
- **Endless variation:** `compose_endless_pattern` cycles sections and derives
  a fresh cycle seed per cycle; `endless_context`/`SectionContext` expose the
  global pattern index and real cycle index. Deterministic for a given
  `(card, seed)` and applied card sequence. `--patterns N` limits playback for
  tests/automation; Ctrl+C stops the producer, terminates the child player and
  exits 130 cleanly without a traceback; missing/failing players report a clear
  stderr error.
- **Verification status:** a short 4 s live smoke via real `pw-cat` passed on
  the dev machine for `play` (clean exit 130, no leftover player); the TUI
  playback controller/fallback/cleanup/shutdown-race, monotonic versions,
  rollback and non-TTY paths are unit-tested with fake players/screens, and a
  PTY smoke with a fake `pw-cat` passed for en/sv frames, q/Ctrl+C exit and the
  80x23 notice; interactive curses audio/visual smoke on a real terminal and
  long-run audible listening/L460 testing remain pending.
- **Not implemented:** sounddevice callback/PortAudio ring buffer, stereo
  output, TUI extras (pause/next/save, prompt). Non-4/4 meters and the full
  schema vocabulary still fail fast (see ADR 0002/0003). L460 startup/CPU/RAM
  budgets are unverified.

### Timing

ProTracker timing:

```
tick rate  = BPM * 2 / 5 Hz        (50 Hz at 125 BPM)
row length = speed * 2.5 / BPM s   (120 ms at speed 6, BPM 125)
pattern    = 64 rows               (7.68 s at speed 6, BPM 125)
```

Target budget (not yet measured on the target L460): a pattern generated and
mixed in ~10–30 ms on the target CPU; the buffer is hundreds of times larger
than the budget. On the dev machine generation is ~0.3–3.4 ms/pattern while the
pure-stdlib offline mix is ~0.24–0.48 s/pattern for the slice-1 presets (slower
than the <100 ms/pattern L460 target; see ADR 0002). Slice-2 endless play renders
a 64-row lo-fi pattern (~11.4 s audio at 84 BPM) in ~0.47–0.54 s on the dev
machine, so the producer keeps ahead in realtime there; L460 headroom is
unverified.

### Terminal TUI — live controls + load meter (slice 3, implemented)

`./chipflow tui --preset <name> [--seed N] [--lang sv|en]` is a keyboard-first
stdlib `curses` TUI (ADR 0004); `render`/`play` are unchanged. It uses terminal
defaults (no colour pairs), an 80x24 minimum layout with ASCII bars and marks
the selected control row with `>` plus reverse/bold, not colour alone. Size is
re-read each frame, `KEY_RESIZE` redraws, and smaller terminals show a
localized size notice instead of clipping; drawing clips to width-1/rstrips so
the bottom-right cell of an exact 80x24 terminal is not written. If stdin or
stdout is not a TTY it prints a clear localized stderr error and exits
non-zero without a traceback.

- **Header/Now (committed values only):** title, key, localized scale
  (Major/Minor/Dorian — Dur/Moll/Dorisk), BPM, section, energy with ASCII bar,
  active channel roles.
- **Controls (4 rows):** Tempo (`tempo_bpm` 50–200, step 1, coarse 5, clamp);
  Key (12 pitch classes C..B, wrap); Scale (cycles `major`/`minor`/`dorian`);
  Complexity (`feel.density` 0–1, step 0.05, coarse 0.10, clamp, `50%` display
  with "base density, varies by section"). Up/Down select, Left/Right adjust
  (repeat works), PgUp/PgDn coarse, Esc cancel pending edit(s), `?` help
  screen, `q`/Ctrl+C quit and stop playback cleanly. English copy is
  ASCII-only; Swedish uses åäö/arrows and falls back to English when the
  terminal encoding or locale cannot safely render it.
- **Pending/Applied:** edits build a pending style-card copy validated with the
  existing `stylecard` rules (`card_with`); rows show
  `old -> new - pending, next pattern` (Swedish: `→`/`·`), multiple edits
  accumulate and the header never shows pending values. The streamer producer
  commits the pending card at the next 64-row pattern boundary, flushes
  queued-but-unsent old-card patterns and resumes at the earliest flushed
  index (no mid-pattern changes); a failed new-card build rolls back to the
  old queue/card/version and propagates the error. `Esc` cancels the queued
  request. When the applied card is reported the header updates and a brief
  `Applied: ...` status line appears; the controller clears its pending card
  after reporting and keeps card versions monotonic across pw-cat -> aplay
  fallback attempts.
- **Meter/warnings (1 Hz):** always-visible localized row
  `Meter Engine X% (1 core) - System Y% - RAM Z MB - Audio q/3 - Mix M ms`
  (Mix shown when available) plus one warning slot (priority: player stopped >
  producer late > engine over budget > RAM over budget > system CPU). Engine
  CPU is process CPU-time delta over wall delta (all threads, % of one core);
  system CPU is `/proc/stat` deltas; RSS is `/proc/self/status` `VmRSS` or
  `/proc/self/statm`; audio comes from the streamer stats snapshot (queue
  length/capacity, last mix ms, producer-late). CPU is smoothed ~3 s; percent
  display truncates to match thresholds; hysteresis warnings (engine enter
  >30% for 5 s, clear <25% for 10 s; analogous RAM/system thresholds) are
  labelled sustained; the producer-late warning holds 10 s after an increment
  then clears and re-arms on a new increment. Missing measurements show
  `n/a`/`Meter n/a`, never 0%; warnings never degrade audio quality silently.
  Providers are injectable for tests.
- **Localization/architecture:** all user-facing TUI screen copy and TUI
  runtime/dispatch errors live in `i18n.py` with sv/en parity and locale
  detection (`LC_ALL` > `LC_MESSAGES` > `LANG`; `sv*` -> sv else en) plus
  `--lang sv|en`; English strings are ASCII-only and Swedish falls back to
  English if the terminal encoding cannot encode it. Argparse-generated CLI
  help/usage stays English. The non-curses state/render/meter layers
  (`tui/state.py`, `tui/render.py`, `tui/meter.py`) are unit-tested;
  `tui/playback.py` runs playback off the UI thread preserving the early
  pw-cat -> aplay fallback, mid-stream error semantics and stop-before-publish
  race handling; `tui/app.py` is the thin curses loop that redraws only on
  state change/meter tick/key/resize.
- **Verification:** sv/en 80x24 frame and help tests, small-terminal notice and
  resize tests, control/pending/commit/flush/rollback tests, meter parsing/
  priority/hysteresis/producer-late-latch/formatting tests, controller
  fallback/cleanup/shutdown-race tests, localized error tests and non-TTY CLI
  tests pass. A PTY smoke with a fake `pw-cat` passed on the dev machine for an
  ASCII English frame under `LC_ALL=C LANG=C TERM=xterm`, the Swedish frame
  under UTF-8, clean `q`/Ctrl+C exit and the 80x23 notice; interactive
  audio/visual smoke on a real terminal is pending owner verification.

Planned TUI extras: prompt input/alias lookup (Phase 1), pause/resume, skip
section, save `.wav`/`.mod` (Phase 2), director status line and optional
channel/row debug view. Textual/mouse/themes remain deferred in favour of
stdlib `curses`.

### Threading model

Slice 2 implements a two-thread pipeline for `play`; slice 3 adds a third
thread for the TUI (producer + playback consumer off the UI thread):

| Thread | Work (implemented) | Must never |
|---|---|---|
| Producer thread | arranger + pattern generator + offline mix + PCM encode into bounded queue; commit pending cards at pattern boundaries and flush old queued patterns | hold unbounded history |
| Consumer / playback thread | read bounded queue, write raw PCM to `pw-cat`/`aplay` stdin, handle player failure/fallback and child cleanup (`play` runs this on main; `tui` in a background thread) | block on LLM |
| UI thread (`tui` main) | curses render/input, pending/committed state, 1 Hz meter sampling, request/cancel cards | block on LLM or audio writes |

Planned for later slices (director/sounddevice):

| Thread | Work | Must never |
|---|---|---|
| UI thread (extras) | prompt input/directives, pause/next/save | block on LLM or audio |
| Director worker | alias router, LLM HTTP call, validation, post patch | touch shared state without a lock/queue |
| Audio callback (PortAudio) | copy from ring buffer | allocate, lock, call Python code that may block |

Communication via queues/locks: TUI state ↔ playback controller ↔ streamer
pending card/stat snapshots; planned UI → director (prompts/directives),
director → arranger (validated style card/patch), generator → audio (PCM
buffers).

### Export

- **WAV (implemented, slice 1):** offline render to mono 44.1 kHz 16-bit PCM
  with deterministic bytes (`export/wav.py`); `--play` plays the file via
  `pw-play`/`aplay -q`.
- **RAW PCM (implemented, slice 2):** contiguous S16LE mono 44.1 kHz pattern
  buffers streamed to `pw-cat`/`aplay` stdin for endless gapless playback
  (`audio/streamer.py`, `audio/pcm.py`).
- **MOD (planned, Phase 2):** ProTracker writer: 4 channels, 31 sample slots
  (bank subset), 64-row patterns, order table, 8-bit samples, title string,
  speed/BPM; verify by rendering the file with libxmp and comparing
  loudness/structure. `.xm`/`.it` writers are optional later.

## Code layout (implemented vs planned)

Implemented in Phase 1 slices 1–3:

```
chipflow                         # repo-root launcher: ./chipflow render|play|tui ...
src/chipflow/
  __init__.py
  __main__.py                    # CLI render/play/tui (via ./chipflow or PYTHONPATH=src)
  stylecard.py                   # loader + strict subset validation + card_with edits
  i18n.py                        # sv/en TUI string catalogue + locale detection
  composer/
    __init__.py
    events.py                    # Event tuple + note/cut materialization
    rng.py                       # deterministic derived seeds
    variations.py                # repetition/velocity transforms
    harmony.py                   # keys/scales/chords/progressions
    bass.py                      # bass idioms incl. walking
    melody.py                    # scale/chord-aware melody + motif memory + pentatonic-riff
    drums.py                     # 16th-grid drums incl. boom-bap + fills
    arp.py                       # arps, chords, block-chords/comping/pad
    arranger.py                  # sections, endless form, cycle-seeded patterns
  audio/
    samples.py                   # stdlib-synthesized 8-bit sample bank
    mixer.py                     # offline Paula-style 4ch mixer + timing math
    pcm.py                       # S16LE raw PCM conversion
    streamer.py                  # bounded producer-thread streamer + cards/stats
  tui/
    __init__.py
    state.py                     # non-curses controls/pending/committed/key state
    render.py                    # 80x24 sv/en frame + help rendering (ASCII bars)
    meter.py                     # CPU/RSS/audio metrics, smoothing, hysteresis, warnings
    playback.py                  # background player/streamer controller (fallback/cleanup)
    app.py                       # thin curses loop + TTY check + CLI entry
  export/
    wav.py                       # deterministic 16-bit PCM WAV writer
tests/
  test_timing.py
  test_stylecard.py
  test_composer.py
  test_audio.py
  test_render.py
  test_lofi.py
  test_streamer.py
  test_streamer_controls.py
  test_tui_state.py
  test_tui_meter.py
  test_tui_cli.py
```

Planned / not yet implemented:

```
src/chipflow/
  director.py                    # alias router, llama.cpp client, fallback
  audio/player.py                # sounddevice output + ring buffer
  export/mod.py                  # ProTracker .mod writer
scripts/
  make_samples.py                # deferred; stdlib synthesis lives in audio/samples.py
```

## Runtime budget on the L460

Targets for the planned real-time path; not yet benchmarked on the L460
(slices 1–3 are stdlib offline/pipe playback measured on the dev machine, see
ADR 0002/0003/0004; the TUI load meter measures engine/system/RAM/audio live
and degrades to `n/a` when sources are unavailable).

| Item | Target |
|---|---|
| Pattern generation | < 30 ms per 64-row pattern |
| Offline mix (per pattern) | < 100 ms |
| Engine CPU (playback + generation) | < 30 % of one core |
| Engine RAM | < 1 GB (excluding LLM process) |
| Startup → first sound | < 1 s (preset; LLM not awaited) |
| Prompt → refined style card | 10–40 s (model-dependent, background) |

## Risks / open technical questions

- `sounddevice` (PortAudio) on the target Linux install; slice 2 already
  provides a raw-PCM pipe fallback via `pw-cat`/`aplay`; L460 audio-device
  availability and underruns still need Phase 0 verification.
- Python real-time audio under the GIL: keep callback in C via PortAudio and
  copy pre-mixed numpy buffers; test underruns on the L460 early (Phase 0).
- LLM JSON validity across candidate models: schema/GBNF makes it structural,
  but semantic quality (artist → style) must be evaluated — see
  [model-selection.md](model-selection.md).
- Export correctness: validate `.mod` files with libxmp/openmpt.
