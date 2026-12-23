# Local LLM selection

The director's job is narrow: **read a short prompt (Swedish or English) and
produce a valid style-card JSON from a fixed vocabulary, plus short patches
between sections.** It does not write notes in real time and it does not need
to be a general assistant.

## Requirements

| Requirement | Target |
|---|---|
| Runtime | CPU only, llama.cpp / GGUF on a 2-core/4-thread Skylake (L460), 12 GB RAM |
| Quantized size | ≤ ~3 GB (Q4_K_M preferred) |
| Speed on target | enough for a 150–250 token card in ≤ ~30 s and a 20–60 token patch in ≤ ~6 s |
| Output | strict JSON schema adherence (GBNF / JSON-schema constrained decoding) |
| Language | understands Swedish and English prompts |
| Knowledge | maps common genres/artists/moods to the style vocabulary ("Michael Jackson" → funk-pop idiom, "jul" → Christmas) |
| License | redistributable / usable locally without strings (Apache 2.0 preferred) |

Everything >4B is excluded for local use on the L460: it lands around 1–2
tok/s and takes 2–10 minutes per card. Those can still serve as an optional
"quality mode" on a LAN box (e.g. a 4B on the N100) or a free cloud model.

## Shortlist (0.5–4B models, December 2026)

Numbers below are from model cards, maker benchmark tables and independent
hands-on reports; treat them as directional and verify on the actual laptop
with the eval protocol at the bottom of this page.

| Model | Size / Q4 footprint | Swedish | Instruction / structured output | World & music knowledge | Est. speed on L460 | Verdict |
|---|---|---|---|---|---|---|
| **Gemma 4 E2B** | 2.3B effective (5.1B w/ embeddings), ~2–3 GB | Yes (140+ languages) | Strong: IFEval ~90 / Multi-IF 81 in the E4B class | Decent: MMLU-Pro ~60 %, GPQA 57.9 | ~6–10 tok/s | **Default — best balance** |
| **LFM3-1.7B** | 1.73B, ~1 GB | Not listed (16 languages) | **Best in class:** IFEval 96.7, IFStruct 93.7, IFBench 73.0, Multi-IF 89.1, BFCL 71.4 | Low: AA-Omniscience acc. 7.1 %; card says use retrieval for knowledge | ~12–20 tok/s | Fast/JSON mode; needs alias normalization for Swedish + knowledge |
| **Qwen3.5-2B** | 2B, ~1.3 GB | Yes (201 languages) | Weaker: IFEval 61.2 non-thinking (78.6 thinking) | Medium: MMLU-Pro 55.3, MMMLU 56.9 | ~8–12 tok/s | Fallback; pair with grammar + presets. Non-thinking is default; 2B thinking can loop |
| **Qwen3.5-4B** | 4B, ~2.7 GB | Yes (201 languages) | Good: IFEval 92.5, IFStruct 87.1 | **Best in class:** GPQA 75.8, AA-Omniscience acc. 15.7 % | ~4–6 tok/s (measured 5–6 on an N100) | Quality mode (30–60 s/card); thinking must be disabled |
| **Gemma 4 E4B** | 4.5B effective, ~4.5 GB | Yes (140+) | IFEval 90.0, IFBench 44.6, IFStruct 78.5, Multi-IF 81.0 | Good | ~4–6 tok/s | Quality mode, heavier |
| **Qwen3.5-0.8B** | 0.8B, ~0.5 GB | Yes | Weak: IFEval 52.1 | Low: MMLU-Pro 29.7, MMMLU 34.1 | ~18–30 tok/s | Only for ultra-fast directives with strict grammar + presets |
| Granite 4.1/4.2 3B | 3B | Yes | Strong tool use/IF (Granite 4.2 3B: MMLU-Pro 67.8, BFCL 52.4) | Medium | ~5–8 tok/s | Good but not better than leaders for this job |
| Ministral 3 3B | 3.4B (+0.4B vision) | Many | Trails leaders (Arena Hard 0.305 vs 0.438 for Qwen3-VL-4B) | Medium | ~5–8 tok/s | Not best at anything here |
| MiniCPM5-2B | 2B | Not Swedish-focused | OK: IFEval 87.8, IFBench 62.1, IFStruct 72.7 | Good: GPQA 65.2 | ~8–12 tok/s | Dark horse; language/ecosystem weaker |
| Llama 3.2 1B/3B, SmolLM3 3B, Phi-4-mini, Gemma 3n | 1–4B | Partial | Older / weaker / wrong profile | — | — | Skip (superseded) |
| Qwen3.5-9B, Gemma 4 12B/26B, Mistral Small 4, … | 9B+ | Yes | Best | Best | ~1–2 tok/s | Not local on L460; optional LAN/cloud |

Sources: HF model cards for [Qwen3.5-2B](https://huggingface.co/Qwen/Qwen3.5-2B),
[LFM3-1.7B](https://huggingface.co/LiquidAI/LFM3-1.7B),
[Gemma 4 overview](https://gemma.ai/models/gemma-4/); LFM3's comparison table
(which lists Gemma 4 E4B, Qwen3.5-4B/9B, MiniCPM5-2B, LFM2.5-2.6B);
independent Gemma 4 CPU reports (i5-1340P: ~20 tok/s decode) and the
Liquid/Pipette on-device leaderboard. The Qwen3.5-4B speed figure was measured
on this project's N100 homelab (4 cores, Q4_K_M): ~5–6 tok/s, temperature 0.

## Recommendation

**Default director: Gemma 4 E2B, Q4_K_M, llama.cpp.**
It is the only 2B-class model that combines solid instruction following, strong
multilingual coverage including Swedish, and enough world knowledge to map
artists/genres to the vocabulary — under Apache 2.0 and inside the RAM budget.

**Modes around it (same TUI, model is pluggable via config):**

- **Fast/JSON mode: LFM3-1.7B.** If the eval shows Gemma is too slow or sloppy
  with the schema, LFM3 is faster and tops the structured-output tables. Because
  Swedish is not in its 16 languages and its knowledge is weak, pair it with
  prompt normalization (alias router) and self-explanatory vocabulary names in
  the system prompt. License is the LFM Open License v1.0 (not Apache).
- **Quality mode: Qwen3.5-4B** (or a 4B on the LAN N100 / free cloud). Better
  artist associations and general knowledge, ~30–60 s per card; the preset
  starts audio instantly, so the wait is hidden. Disable thinking
  (`enable_thinking: false` / non-thinking template) to avoid the Qwen3.5
  hidden-reasoning pitfall.
- **Directive pass: Qwen3.5-0.8B.** For tiny "mer bjällror / snabbare / släpp
  trummorna" patches where sub-second latency matters more than nuance.

**No training is needed for the MVP.** The fixed JSON vocabulary, GBNF schema,
few-shot prompt, alias table, validator and fallbacks do the heavy lifting. A
LoRA fine-tune (optional, later) is only worth considering if the eval shows
systematic schema or Swedish-artist failures.

## Runtime setup (llama.cpp)

- Server: `llama-server` OpenAI-compatible endpoint, text-only (no vision /
  audio projector needed).
- Context: 4–8k is plenty (system prompt + glossary + few-shot + short prompt);
  keep the KV cache small.
- Sampling for style cards: temperature 0.2–0.4, top_p 0.9, low repetition
  penalty; deterministic-ish, not creative writing.
- Constrained output: JSON schema (`response_format` json_schema) or GBNF
  grammar generated from `schema/stylecard.schema.json`; patch schema for live
  directives.
- Threads: `-t 2` on the L460 (leave OS/audio headroom), no GPU offload.
- Do not run the LLM in the audio/generator threads; it lives in a worker
  thread and is optional at runtime.
- Longer-term option: fine-tune a 1.7–2B model with LoRA on synthetic
  prompt → style-card pairs on a rented GPU for ~1 h; export GGUF.

## Eval protocol (run on the L460 before locking the choice)

~30 prompts, Swedish + English, mix of clear, stylistic, and tricky cases:

```
julmusik
christmas music
michael jackson
i michael jackson-stil men långsammare
gör en ledsen techno i moll
daft punk
snabb techno med acid-bas
lugn ambient för sömnen
spela något i 80-tals funk-stil
gör den mer julig   (directive on a non-christmas track)
mer bjällror        (directive)
släpp trummorna i fyra takter
byt till dur
gör det snabbare
en blandning av jul och techno
samma låt men i moll
vad som helst som passar en regnig dag
(empty prompt)
(asdf qwerty)
```

For each candidate model (Gemma 4 E2B, LFM3-1.7B, Qwen3.5-2B, Qwen3.5-0.8B;
Qwen3.5-4B as reference) record:

1. **Schema validity** — % of responses that validate against the full schema
   (before any retry).
2. **Semantic fit** — human/rubric score 0–2: does the card produce the intended
   style? (e.g. "julmusik" must have `genre: christmas`, bell/sleigh palette,
   major/stepwise melody; "michael jackson" must choose funk-pop idioms and not
   Christmas.)
3. **Swedish handling** — no language mix-ups, correct alias override when
   applicable.
4. **Latency** — wall time for a card (150–250 tokens) and a patch (20–60
   tokens) with the exact llama.cpp launch flags.
5. **Memory / CPU** — RSS and CPU% while playing audio + generating.

Pick the model with the best semantic fit among those that hit the latency
budget; keep the others as auto-fallback (e.g. LFM3 for JSON retries, 0.8B for
patches). Record results in `docs/benchmarks/l460.md` once measured.
