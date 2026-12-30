# Evaluation banks and metrics

How to know whether a change improves or worsens the search. Two kinds of banks: the ones of this repository, which test the
software, and the [golden set](../guide/golden.md) of each project, which tests an installation with its own documents.

## The banks of the repository

They are in `tests/datos/`, are synthetic and hold no data from any institution. Each one is a manifest (id, version, `uso`,
the corpus with its hash) and a JSONL of cases: question, whether it can be answered, the literal answer and its place in the
document. Every literal and offset is checked by the fast tests.

| Bank | Cases | What it looks at |
|---|---|---|
| `banco_pasajes` | 393 (es, en, pt) | **The order of the passages**, among many similar sections. It is the one to use for ranking |
| `banco_consultas` | 180 (es, en, pt) | Short, natural questions on four institutional documents, with others as distractors |
| `banco_garantias`, `banco_validacion` | 402 and 297 (es, en, pt) | The same on other documents: one to design, the other to check |
| `banco_informal`, `banco_coloquial` | 96 and 90 (es, en, pt) | Hurried and everyday language |
| `banco_erratas` | 615 (es, en, pt) | Existing questions with typos |
| `banco_terminos` | 99 (es, en, pt) | A term named with other words than the document's |
| `banco_universal` | 90 (es, en, pt) | General capabilities, in small documents |
| `banco_general` | 84 (es) | The same facts in Markdown, PDF, Word and text, well and badly formatted |
| `banco_multimedia` | 90 (es) | When to show a video or audio record ([threshold](umbral-multimedia.md)) |
| `banco_conversaciones` | 60 conversations (es, en, pt) | Follow-up questions. **Not in use:** it is the base of the [conversation plan](../plan/README.md#conversación-en-v2) |

## Measuring

**The order of the sources:** `herramientas/evaluacion/ranking_pasajes.py` says in which position the first right source comes,
after the hybrid search and as published (hit@1, 3 and 5, MRR and latency), and compares two runs. See
[its guide](../../herramientas/evaluacion/README.md).

**A project:** `ipsis evaluate` with its golden set, `ipsis benchmark` for several profiles and `ipsis compare` for two
reports of the same bank. What to read in them:

- `recall_at_k` and `mrr`: whether the evidence is among the first *k* pieces of the hybrid search, **before** the reranker;
- `exactitud_offsets`: whether the citations match the document;
- p50 and p95 latency, total and per stage.

The fields about direct answers (`falsos_ok`, `cobertura_directa`, `riesgo_aceptadas`, the QA span…) are kept to read older
reports. The engine publishes sources and never a direct answer, so they are zero or empty.

## Rules

- `dev` is for choosing; `test` is measured once, at the end. The split is 50/50 by type, deterministic.
- A question used to find or fix a defect does not count as proof that it is fixed.
- A bank written by whoever builds the system is optimistic. Nothing replaces questions from real people on real documents,
  which never enter the repository.
- With 100 questions, one case is one point: a difference of two or three is not a conclusion.

## Tests

`tests/evaluacion/`.
