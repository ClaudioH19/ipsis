# ADR 0003: ONNX models on CPU and installation profiles

Update 2027-01-02: **there are no profiles to choose any more**. `light` is removed and every project uses what was
`medium`. See [Removal of light](#update-removal-of-light-2027-01-02).

Update 2026-10-08: **the `heavy` profile is removed**; two installable
profiles remain, `light` and `medium`. The decision and table below are kept
as history. See [Removal of heavy](#update-removal-of-heavy-2026-10-08).

## Update 2026-10-15: reranker per language

`medium` keeps `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` as its reranker and, for **v2 projects in Spanish or
Portuguese**, uses `onnx-community/bge-reranker-v2-m3-ONNX` scoring 10 candidates (`language_rerankers` and
`language_rerank_candidates` in `ipsis/recursos/perfiles/medium.yaml`). Measurements (real institutional
documents, 89 questions, formal and informal): hit@1 0.73 -> 0.80 offline and 0.79 -> 0.86 in the engine, informal
questions 0.46 -> 0.68; ~85 ms per passage and ~560 MB against ~21 ms and ~130 MB; p95 of a full query 1.7 s in
the 2.5 s v2 budget (4 CPUs). Details: `docs/methodology/precision-ingesta.md`. The synthetic passage bank no longer
discriminates between rerankers once the structural preparation is on (all reach 0.98 to 1.00). English keeps
mMiniLM until real English documents can be measured. v1 is unchanged.

The `1 s` target and the measured p95 in the profile table of the Decision section below are figures of the v1
engine (2026-09). In v2, a query is bounded by `v2.query_budget_ms` (2500 ms), and v2 does not load the QA
reader that the profile still declares for v1.

## Context

The assistant is installed on its user's server (a server without a GPU).
The previous version depended on torch and sentence-transformers: installs
of several GB and a single quality level. It had to be possible to trade
latency for quality without changing product, and every model had to be
pretrained, multilingual, with a compatible license and no fine-tuning.

## Decision

- **Our own runtime on onnxruntime and tokenizers.** No torch,
  sentence-transformers or fastembed in production. A shared base,
  `ModeloOnnx` (Template Method), loads the session and the tokenizer; each
  model implements its own part: `CodificadorDenso`, `RerankerOnnx` and
  `LectorOnnx`. torch only appears in the `[export]` development extra.
- **A global model cache** (`IPSIS_MODELS_DIR`) and offline use
  (`HF_HUB_OFFLINE=1`).
- **Three profiles** in `ipsis/recursos/perfiles/`, plus `bm25` for
  diagnostics only:

  | Profile | Models | p95 target | Measured p95 (universal bank) |
  |---|---|---|---|
  | light | e5-small | 150 ms | 85 ms |
  | medium | e5-small + mmarco (int8) + mdeberta (fp32) | 1 s | 815 ms |
  | heavy | e5-base + bge-reranker-v2-m3 (int8) + mdeberta (fp32), more passages and agreement | 4 s (max. 5) | 2,130 ms |

- **A profile means more computation and more checks**, not necessarily a
  different model at every stage. Heavy uses the same reader as medium,
  reading more passages: `deepset/xlm-roberta-large-squad2` has no reliable
  ONNX with a declared license, and a doubtful export is not introduced just
  to tell profiles apart.
- **Quantization by evidence:** the reranker uses the published int8; the
  reader runs in fp32 (the published int8 gives flat logits and the int16
  does not load); e5 runs in fp32 (its int8 needs AVX-512 VNNI).
- **Layered configuration:** profile ← `engine.yaml::profile_overrides` ←
  `calibration.yaml`, the latter only when its provenance matches.

## Consequences

- The production install weighs hundreds of MB plus the profile's models,
  and runs the same on Linux, Windows and macOS.
- Changing the dense model needs reindexing: the collection carries the
  model in its name and the manifest checks it.
- A new model only gets in if it is pretrained, multilingual, with a
  compatible license and ONNX for CPU, without fine-tuning, improves the
  benchmark significantly and respects the profile budget.
- On the universal bank, heavy buys no material safety over medium (2.6
  times the p95). It stays for large corpora and as an option.

## Status

Accepted and implemented; amended on 2026-10-08 by the removal of heavy and on 2027-01-02 by the removal of light and of the
reranker per language: with Spanish as the only language ([ADR 0022](0022-spanish-only.md)) every project uses bge-reranker-v2-m3.

## Update: removal of light (2027-01-02)

`light` and `medium` only differed in the reranker. Choosing was a question that a new user could not answer, and every change had
to be measured, documented and tested twice. Right source first, with the current code:

| Questions | light | medium |
|---|---|---|
| Two internship regulations in Spanish (PDF) | 24 of 35 | 29 |
| Banks of the repository (es, en, pt), 369 questions | 83.5 % | 93.2 % |
| Wikipedia and news (es, pt), 180 questions | 91.7 % | 94.4 % |
| Public PDF in English | 127 of 184 | 122 |

What it costs, with a small project on 4 CPUs:

| | light | medium |
|---|---|---|
| Time per question, Spanish | ~36 ms | ~650 ms |
| Time per question, English | ~38 ms | ~410 ms |
| Memory, Spanish | 1.25 GB | 1.96 GB |
| Memory, English | 1.26 GB | 1.38 GB |

Decision: every project uses the standard models, and the reranker depends on the language. In English PDF the reranker did not help; it
stays there too, because it does in the other English questions and one behavior is easier to explain and to measure.

- A project that says `profile: light` loads as the standard one and says so once per process. The dense model is the same, so its
  index still works; it needs `ipsis models download` once (it does not answer until then), and the order of its sources changes.
- `ipsis profile` is gone. `--profile` is still accepted by `ipsis init` and `ipsis models download`, without effect, because scripts and
  the `Dockerfile` already generated by `ipsis deploy prepare` pass it.
- A small server can work without the reranker with `profile_overrides.models.reranker: null`, which now also applies in Spanish and
  Portuguese (the reranker of the language used to win). That is what `light` did.
- `medium` remains as the internal name of the standard configuration, and `bm25` as the other one that `ipsis benchmark` compares.

## Update: removal of heavy (2026-10-08)

Under the full-answer criterion (v2), the original heavy (e5-base + BGE,
cascade 30/8/4, agreement) got 21/34 correct answers on the Spanish query
bank with two accepted errors and a p95 of 17 s, against medium's 25/34,
zero errors and 3.1 s. Six newer candidates were then measured on top of
medium's cascade, changing one model at a time: Granite-311M R2,
Granite-97M R2, Harrier-270M and EmbeddingGemma 2 as retriever; Horizon
base/small as reranker. **All six got exactly the same 25 correct answers as
medium**; the Horizon rerankers added an accepted error and exceeded the 4 s
budget.

The reason is structural, not a weakness of the models. In all 240
comparisons the reranker score `s_rr` was identical to medium's: with
`retrieve_n=20` over a small corpus the hybrid search already brings the
right passage into the candidate set, so the dense model cannot change what
reaches the reranker and the reader. The nine questions medium misses are
lost downstream, the same nine for every variant: four have the correct
evidence but the focus/coverage gate rejects it (a paraphrase does not repeat
the question's words), and five are colloquial paraphrases where the
reranker ranks another passage of the same document higher. A larger
embedding also compresses the cosine scale (Granite: 0.73–0.94 for
out-of-corpus questions too), which breaks the domain threshold calibrated
for e5.

Decision: a profile has to buy measurable quality, and heavy bought none.
It is removed. A project whose `assistant.yaml` says `heavy` loads as
`medium` (and `ipsis profile show` asks to reindex if its index used another
dense model). The candidate models stay in the catalog and can be tried
through `profile_overrides`; the model variants of the general regression
(`herramientas/evaluacion/general.py --variants`) are built on medium. The
improvement effort moves to the focus gate and paraphrase handling, which
benefit both profiles. The reports are in the git history, up to commit `4e02fb2`.
