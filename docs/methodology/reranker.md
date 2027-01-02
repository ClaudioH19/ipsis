# Reranker (cross-encoder)

Reads the question and each retrieved piece together and puts the closest sources first. It
changes the order: it never changes a text, discards a source or decides whether there is an answer.

## How it works

1. The search finds small pieces, and the source that is published is their whole section. The reranker reads the pieces, each
   with its headings, in the order of the search, even if several belong to the same source.
2. `RerankerOnnx` gives one logit per (question, piece) pair, in batches of `reranker_batch_size`.
3. A batch only starts if its estimated cost fits in what is left of `v2.query_budget_ms` (2,500 ms, 150 of them reserved for
   publishing). The candidates not scored yet keep their hybrid order behind the scored ones and are scored if the person
   asks for more results.
4. A source is worth its best piece read, highest logit first. A logit orders the candidates of one question; it is not a
   probability and is never shown.
5. The excerpt of the source starts at that piece, so the person sees what put it there.

## Parameters

| Model | Pieces read per page |
|---|---|
| `onnx-community/bge-reranker-v2-m3-ONNX` (int8, 571 MB) | 10 |
| Another one, set by the project | up to `v2.rerank_candidates` (60) |

`v2.reranker_max_tokens` (256) cuts long pieces. Raising it to 384 or 512 did not improve the order. The standard model
is in `ipsis/recursos/perfiles/medium.yaml`; `profile_overrides.models.reranker` replaces it, and with
`null` the project works without a reranker.

bge takes about 85 ms per passage and mMiniLM 21 ms on 4 CPUs. In 56 difficult questions on real documents, bge put the right
source first in 86 % and mMiniLM in 79 % ([measurements and discarded models](precision-ingesta.md)). The decision is in
[ADR 0003](../decisions/0003-onnx-and-profiles.md).

## One piece per source, or the first ten pieces

Until 2027-01-02 the reranker read only the first piece of each of the ten first sources. A section was then judged by a piece that
did not have the answer: 10 of the 37 questions in which the right source did not come first. The same work is now spent on the ten
first pieces. 824 questions in Spanish, with the standard models:

| | One piece per source | Ten first pieces |
|---|---|---|
| The right source comes first | 787 | **792** (6 better, 1 worse) |
| The right source is among the three | 809 | 808 |
| The answer is in the first 500 characters of the first source (588 questions with a literal answer) | 475 | **510** (44 better, 9 worse) |

Of them, 252 were set aside and never read one by one: 245 → 247 first, and 103 → 117 of 152 in sight. They are 36 questions about two
real regulations, 276 of the test banks of the repository, 200 about the Spanish constitution and 312 of SQAC (Wikipedia and news), many
of them taken from the text itself, so they are easier than those of a person.

They were measured without the time limit. With it, the ten pieces fitted in the 24 questions tried on 4 free CPUs, in about 1.4 s
each, as before. When only some fit, the simulation with 401 questions puts the right source first as often or slightly more: 381 with
four pieces (before, 380) and 383 with six (379); with two, 375 (377).

## Limits

- At least one of the three sources changed in 345 of those 824 questions, almost always the second or the third.
- On a slow CPU fewer candidates fit in the budget, so the order can change with the load of the machine.

## Tests

`tests/consulta/test_reranking_progresivo.py`, `tests/consulta/test_paginacion_v2.py` and the slow tests with the real model.

## References

- [cross-encoder/mmarco-mMiniLMv2-L12-H384-v1](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1) (Apache-2.0).
- [BAAI/bge-reranker-v2-m3](https://huggingface.co/BAAI/bge-reranker-v2-m3) (Apache-2.0).
