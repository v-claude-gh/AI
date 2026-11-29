# Benchmark

Phase 1 of [plan.md](plan.md): measure the candidate models on the real computer and pick the main one.

## Run

```bash
ai on
python3 scripts/bench.py                  # every configured model
python3 scripts/bench.py qwen3.5-9b       # only some
```

Close games and other GPU programs first: free VRAM changes how much of a model goes on the GPU. One model takes from 5 to 20 minutes, most of it the 16k prompt on the mixture-of-experts models. Progress is printed as it goes; the report is written to `bench/results/<host>-<date>.md`, with every number in the `.json` next to it. `bench/results/` is not committed: the summary goes in the table below.

The script uses only the Python standard library and talks to llama-swap, so every model is measured exactly as the chat and the tools use it.

## What it measures

| Column | How |
| --- | --- |
| Load s | the model is unloaded, then a one-word request; the time not spent on the prompt and the answer is the load. A second run of the script measures loading from the page cache (much faster). |
| VRAM GB | increase of amdgpu's `mem_info_vram_used` over the idle desktop, at the peak (after the 16k prompt) |
| RAM GB | resident memory of `llama-server` at the peak: for mixture-of-experts models, the experts that did not fit in VRAM |
| PP 4k / 16k t/s | prompt processing speed with about 4k and 16k tokens of contract text (5 and 20 copies of the contract): how long reading a long document takes |
| Gen t/s | generation speed, thinking off (a 300-word story) |
| Gen t/s (thinking) | generation speed with thinking on (a date question, expected answer 45, limit 4096 tokens); the report shows how many tokens the reasoning took, or that it did not end |
| Clauses found | the model is asked for the unfavourable clauses of [`bench/contract-it.md`](../bench/contract-it.md), as a JSON list with word-for-word quotes. A planted clause ([`bench/expected.json`](../bench/expected.json), 13 in all) counts as found only through a quote that is really in the text. |
| Quotes verified | quotes present in the contract, over the items returned: the rest are paraphrased or invented. This is the check phase 2 relies on. |
| Quotes almost exact | quotes at least 90% similar to a line of the contract but not word for word (a model "correcting" the text): reported apart, not counted as found |

The report also has three short answers per model (Italian, English, an English paragraph summarised in Italian) and the raw clause extraction, to judge the quality by reading.

## How to choose

1. **Clauses found and quotes verified** first: reading contracts is the hard use. A model that misses many clauses or invents quotes is not usable for it, however fast.
2. **Italian quality** of the answers, by reading.
3. **Speed**: for chat, generation of 10 t/s or more is comfortable; for documents, prompt processing decides the wait (16k tokens at 100 t/s is under three minutes).
4. **Memory**: the model plus the desktop must fit in 32 GB of RAM with room left for a browser.

The main model becomes `ai_default_model` in `inventory/group_vars/all/main.yml`; a fast one can stay for quick questions.

## Results

### 2026-11-29, tower (llama.cpp b12634)

| Model | Load s | VRAM GB | RAM GB | PP 4.4k t/s | PP 11.5k t/s | Gen t/s | Gen t/s (thinking) | Clauses found | Quotes verified |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Gemma 4 26B-A4B (UD-Q4_K_M) | 50 | 6.3 | 16.9 | 256 | 245 | 21.4 | 21.3 | 12/13 | 11/12 (1 almost exact) |
| Qwen3.5 9B (Q4_K_M) | 15 | 5.6 | 1.2 | 484 | 441 | 53.7 | 52.9 | 13/13 | 14/14 |
| Qwen3.6 35B-A3B (UD-Q4_K_M) | 61 | 6.0 | 20.9 | 194 | 175 | 24.8 | 26.4 | 13/13 | 11/11 |

This first run had smaller long prompts than intended (4.4k and 11.5k tokens instead of 4k and 16k) and a 2048-token limit on the thinking test; both are fixed in the script for the next run.

**Clauses.** All three models found the planted clauses and none invented a quote. Gemma's one miss is a quote with "dell'indisponibilità" for the contract's "della indisponibilità": the clause was found, but the quote was not word for word, which is exactly what the check is for. Phase 2 has to report such near matches (with the original text) instead of dropping them. Qwen3.6 sometimes joins two consecutive clauses in one quote, which the check accepts.

The test turned out to be easy: the contract is short and its clauses are explicit, so even the 9B scores full marks. It does not separate the models; real, longer and subtler documents (phase 3) will.

**Thinking.** Both Qwen models used the whole 2048 tokens on the date question without reaching an answer; Gemma answered 45 in 517 tokens. Qwen's reasoning is long: in the chat, keep thinking off for everyday questions.

**Quality of the answers**, by reading:

- *Gemma 4 26B-A4B*: fluent Italian with no mistakes, correct facts (lease types 4+4, 3+2, transitorio; deposit of 2–3 months; EU legal guarantee of at least two years against the seller). The best of the three.
- *Qwen3.6 35B-A3B*: good structure, but grammar slips ("per gli contratti", "Chiari chi è") and a wrong fact (deposit "at most two months": the law allows three).
- *Qwen3.5 9B*: readable, but more factual errors (4 years "for tourist leases", deposit "usually one month", a typo "lord o netto"; in English, burden of proof "six months" and commercial warranties "not legally binding", both wrong).

**Memory.** With `--fit`, every model leaves about 1.5 GB of the 8 GB VRAM free. Qwen3.6 takes 21 GB of RAM: with the desktop and a browser it is close to the 32 GB. Gemma takes 17 GB.

**Speed.** The 9B is twice as fast at everything; the two mixture-of-experts models are comfortable for chat (21–25 t/s) and read an 11k-token document in about 45 s (Gemma) to 66 s (Qwen3.6). The first load from disk takes about a minute.

### Choice

- **Gemma 4 26B-A4B is the main model** (`ai_default_model`): the best Italian and the most accurate answers, a short and correct reasoning, and memory that leaves room for the desktop.
- **Qwen3.5 9B stays for quick questions** and as a fast first pass on long documents: twice as fast, 1 GB of RAM, but less reliable on facts.
- **Qwen3.6 35B-A3B brings nothing over Gemma** here: slower to read documents, more RAM, weaker Italian. Removed from the configuration.
