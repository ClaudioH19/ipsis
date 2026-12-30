# Reranker (cross-encoder)

Reads the question and each candidate together and puts the closest ones first. Only the `medium` profile has one. It
changes the order: it never changes a text, discards a source or decides whether there is an answer.

## How it works

1. Each candidate is represented by the piece that was retrieved, with its headings, not by the whole section.
2. `RerankerOnnx` gives one logit per (question, piece) pair, in batches of `reranker_batch_size`.
3. A batch only starts if its estimated cost fits in what is left of `v2.query_budget_ms` (2,500 ms, 150 of them reserved for
   publishing). The candidates not scored yet keep their hybrid order behind the scored ones and are scored if the person
   asks for more results.
4. Highest logit first. A logit orders the candidates of one question; it is not a probability and is never shown.

## Parameters

| Project | Model | Candidates per page |
|---|---|---|
| `light` | none | — |
| `medium`, Spanish or Portuguese | `onnx-community/bge-reranker-v2-m3-ONNX` (int8, 571 MB) | 10 |
| `medium`, other languages | `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (int8, 119 MB) | up to `v2.rerank_candidates` (60) |

`v2.reranker_max_tokens` (256) cuts long pieces. Raising it to 384 or 512 did not improve the order. The per-language models
are in `ipsis/recursos/perfiles/medium.yaml`; `profile_overrides.models.reranker` replaces them.

bge takes about 85 ms per passage and mMiniLM 21 ms on 4 CPUs. In 56 difficult questions on real documents, bge put the right
source first in 86 % and mMiniLM in 79 % ([measurements and discarded models](precision-ingesta.md)). The decision is in
[ADR 0003](../decisions/0003-onnx-and-profiles.md).

## Limits

- On a slow CPU fewer candidates fit in the budget, so the order can change with the load of the machine.
- There are no real documents in English to choose between the two models in that language.

## Tests

`tests/consulta/test_reranking_progresivo.py`, `tests/consulta/test_paginacion_v2.py` and the slow tests with the real model.

## References

- [cross-encoder/mmarco-mMiniLMv2-L12-H384-v1](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1) (Apache-2.0).
- [BAAI/bge-reranker-v2-m3](https://huggingface.co/BAAI/bge-reranker-v2-m3) (Apache-2.0).
