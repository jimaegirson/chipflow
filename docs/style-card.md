# Style card

The style card is the contract between the LLM director and the procedural
music engine. It is a small JSON object constrained by
[`schema/stylecard.schema.json`](../schema/stylecard.schema.json). The LLM
never writes notes, code or audio — only a card (or a patch to one) from a
fixed vocabulary.

> **Slice 1–3 scope note:** The schema and vocabulary below are the full
> target. The current engine implements a strict subset: 4/4 meter,
> `major`/`minor`/`dorian` scales, the preset chord symbols, channel roles,
> palettes, and section bars divisible by 4. Supported idioms now include the
> slice-2 lo-fi vocabulary (`pentatonic-riff`, `walking`, `boom-bap`,
> `block-chords`, plus `triangle`/`shaker` palette assets). Slice 3 adds live
> TUI control edits (Tempo/Key/Scale/Complexity) validated as full style cards
> through the same `card_with` rules; schema enums and the engine subset are
> unchanged. Everything else fails fast with `StyleCardError`. See
> [ADR 0002](decisions/0002-stdlib-offline-render-slice1.md),
> [ADR 0003](decisions/0003-endless-pcm-pipe-playback.md) and
> [ADR 0004](decisions/0004-tui-live-controls-load-meter.md).

## Why a fixed vocabulary

- A 1.7–2B model can reliably pick from enumerated values; it cannot be
  trusted to invent a JSON structure or a note stream.
- The engine knows how to interpret every listed value musically.
- Validation is trivial and deterministic; unknown/misspelled values fail
  fast and fall back to presets.
- The schema doubles as GBNF/JSON-schema output constraints in llama.cpp, so
  invalid JSON is structurally impossible.

## Fields

| Field | Type | Notes |
|---|---|---|
| `version` | `1` | schema version |
| `title` | string 1–60 | display name; the engine may also generate track names |
| `genre` | enum | broad stylistic family; see schema |
| `influences` | string[0..4] | free-form descriptors, for UI/log only |
| `tempo_bpm` | int 50–200 | |
| `meter` | `4/4`, `3/4`, `6/8` | |
| `key` | `C`..`B` | chromatic names |
| `scale` | enum | major, minor, dorian, mixolydian, pentatonic-*, blues |
| `progression` | 1–4 × 2–8 roman numerals | alternatives the arranger cycles between |
| `channels` | `ch1`–`ch4` → role | lead, arp, chords, bass, drums, pad, counter, rest |
| `styles` | `melody`, `bass`, `drums` required; `arp`, `chords` optional | generator idioms |
| `palette` | sample names | `lead`, `bass`, `drums_kick/snare/hat` required; `arp`, `chords`, `noise` optional |
| `feel` | 0–1 numbers | swing (0–0.5), density, energy, brightness |
| `sections` | 1–8 × `{name, bars, energy}` | endless form seed; arranger cycles/variates |

### Style vocabulary (engine idioms)

- **melody:** `carol-stepwise`, `bell-hook`, `pentatonic-riff`, `arp-lead`,
  `syncopated-hook`, `bluesy-phrase`, `classical-motif`, `ambient-drift`, `none`
- **bass:** `root-fifth`, `root-octave`, `octave-funk`, `walking`,
  `syncopated-funk`, `driving-8ths`, `sub-drone`, `none`
- **drums:** `soft-4otf`, `4otf`, `boom-bap`, `half-time`, `chip-break`,
  `rock-backbeat`, `brush-swing`, `none`
- **arp:** `bell-arpeggio`, `chord-arpeggio`, `staccato-stabs`, `pluck-arp`,
  `none`
- **chords:** `block-chords`, `offbeat-stabs`, `pad-swell`, `none`

### Sample palettes

- **lead:** `bell`, `pulse12`, `pulse25`, `pulse50`, `saw`, `triangle`, `sine`, `organ`
- **bass:** `tri_bass`, `saw_bass`, `pulse_bass`, `sub_sine`
- **arp:** `bell_hi`, `pluck`, `pulse12_hi`, `saw_hi`
- **chords:** `organ`, `warm_pad`, `pulse25`, `strings`
- **drums_kick:** `kick1`, `kick2`, `soft_kick`
- **drums_snare:** `snare1`, `snare2`, `rim`
- **drums_hat:** `hat1`, `hat2`, `open_hat`
- **noise:** `sleigh`, `noise_hit`, `shaker`

## Examples

### `christmas`

Typing "christmas music" resolves to
[`presets/christmas.json`](../presets/christmas.json):

```json
{
  "version": 1,
  "title": "Christmas Chip",
  "genre": "christmas",
  "influences": ["carol", "sleigh bells"],
  "tempo_bpm": 110,
  "meter": "4/4",
  "key": "C",
  "scale": "major",
  "progression": [["I", "vi", "IV", "V"], ["I", "IV", "ii", "V"]],
  "channels": { "ch1": "lead", "ch2": "arp", "ch3": "bass", "ch4": "drums" },
  "styles": { "melody": "carol-stepwise", "bass": "root-fifth", "drums": "soft-4otf", "arp": "bell-arpeggio" },
  "palette": { "lead": "bell", "arp": "bell_hi", "bass": "tri_bass", "drums_kick": "soft_kick", "drums_snare": "rim", "drums_hat": "hat1", "noise": "sleigh" },
  "feel": { "swing": 0.1, "density": 0.6, "energy": 0.55, "brightness": 0.75 },
  "sections": [
    { "name": "intro", "bars": 4, "energy": 0.35 },
    { "name": "A", "bars": 8, "energy": 0.55 },
    { "name": "A'", "bars": 8, "energy": 0.65 },
    { "name": "B", "bars": 8, "energy": 0.75 },
    { "name": "A''", "bars": 8, "energy": 0.6 },
    { "name": "outro", "bars": 4, "energy": 0.3 }
  ]
}
```

### `funk-pop-80s` ("Michael Jackson")

[`presets/funk-pop-80s.json`](../presets/funk-pop-80s.json) encodes the
instrumental 80s funk-pop idiom associated with Michael Jackson / Quincy Jones
productions — synced octave bass, off-beat comping stabs, tight four-on-the-
floor hats, syncopated lead hook — without copying any song or voice. Style is
not copyrightable; his recordings, voice and specific compositions are, so
chipflow does not reproduce them. Expect "inspired by", not "sounds like the
record".

The LLM maps artist names to the closest vocabulary combination; for example
"Michael Jackson" → `genre: funk-pop`, `bass: octave-funk`, `chords:
offbeat-stabs`, `melody: syncopated-hook`, `drums: 4otf`, ~115–125 BPM,
funk-pop progressions.

### `lofi-coding` (coding radio)

[`presets/lofi-coding.json`](../presets/lofi-coding.json) is the slice-2
"Lo-fi coding-radio 24/7" preset: 84 BPM, D dorian, `i–IV–VII–III` /
`i–VII–IV–i` progressions, channels `lead/chords/bass/drums`, styles
`pentatonic-riff` + `block-chords` + `walking` + `boom-bap`, palette `triangle`
/ `warm_pad` / `tri_bass` / `soft_kick` / `snare1` / `hat1` / `shaker`, swing
0.22 and mellow energy/density. Start it endlessly with
`./chipflow play --preset lofi-coding`; its Swedish/English alias terms
("lofi", "lo-fi", "chillhop", "kodmusik", "study beats", …) are in
`data/aliases.json` for the future alias router.

## Prompt → card flow

```
prompt ──► alias router (data/aliases.json) ──► preset (instant playback)
   │
   └────► director LLM (background) ──► full style card (validated)
                                        applied at next section boundary
```

1. **Normalize** the prompt (lowercase, fold accents for alias matching).
2. **Alias router:** if a term matches, the mapped preset starts immediately
   (zero tokens). The LLM is still called if the prompt contains more than the
   alias (e.g. "christmas but slower and darker").
3. **Director call:** system prompt contains the schema, vocabulary glossary,
   2–3 few-shot examples (Christmas, funk-pop/MJ, obscure prompt), and the
   user prompt. Output is constrained to the schema.
4. **Validate:** JSON Schema validation + semantic checks (e.g. channel roles
   used by styles actually exist: `arp` style only makes sense if a channel has
   role `arp`/`lead`).
5. **Fallback:** retry once at higher determinism; then ignore the LLM and keep
   the current card.

### Live directives (patches)

While playing, the user can type short directives ("more bells", "slower",
"drop the drums for 4 bars", "mer jul"). The LLM returns a **partial style
card**:

```json
{
  "changes": {
    "tempo_bpm": 100,
    "feel": { "energy": 0.45 },
    "palette": { "noise": "sleigh" }
  },
  "say": "Lugnare och mer bjällror"
}
```

Rules:

- `changes` is deep-merged into the current card and the result must validate
  against the full schema. (Optional nested fields may be partial: the schema
  for patches is generated from the full schema with `required` removed and
  `additionalProperties: false` kept.)
- The patch is queued and applied at the **next section boundary**; never
  mid-pattern.
- `say` is a short human-readable confirmation shown in the TUI status line
  (never spoken).
- If the patch would leave a role without its required style fields, the
  engine fills from defaults rather than rejecting.

## Adding styles

1. Add the enum value to `schema/stylecard.schema.json`.
2. Implement the corresponding generator branch in `composer/` and cover it
   with a determinism test.
3. Add a preset in `presets/` and, if common, alias terms in `data/aliases.json`.
4. Update the vocabulary glossary in the director system prompt
   (`director.py`, Phase 2) so the LLM knows the idiom.
