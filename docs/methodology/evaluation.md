# Evaluation banks and metrics

How to know whether a change improves or worsens the search. Two kinds of banks: the ones of this repository, which test the
software, and the [golden set](../es/guia/golden.md) of each project, which tests an installation with its own documents.

## The banks of the repository

They are in `tests/datos/`, are synthetic and hold no data from any institution. Each one is a manifest (id, version, `uso`,
the corpus with its hash) and a JSONL of cases: question, whether it can be answered, the literal answer and its place in the
document. Every literal and offset is checked by the fast tests. They are all in Spanish; the versions in English and
Portuguese were removed with those languages ([ADR 0022](../decisions/0022-spanish-only.md)).

| Bank | Cases | What it looks at |
|---|---|---|
| `banco_pasajes` | 131 | **The order of the passages**, among many similar sections. It is the one to use for ranking |
| `banco_consultas` | 60 | Short, natural questions on four institutional documents, with others as distractors |
| `banco_garantias`, `banco_validacion` | 134 and 99 | The same on other documents: one to design, the other to check |
| `banco_informal`, `banco_coloquial` | 32 and 30 | Hurried and everyday language |
| `banco_erratas` | 205 | Existing questions with typos |
| `banco_terminos` | 33 | A term named with other words than the document's |
| `banco_universal` | 30 | General capabilities, in small documents |
| `banco_general` | 84 | The same facts in Markdown, PDF, Word and text, well and badly formatted |
| `banco_multimedia` | 90 | When to show a video or audio record ([threshold](umbral-multimedia.md)) |
| `banco_conversaciones` | 20 conversations and 15 informal ones | Follow-up questions and changes of topic, for the [conversation memory](../decisions/0019-conversation-memory-in-v2.md). `medir.py` compares every turn with and without it |

## Measuring

**The order of the sources:** `herramientas/evaluacion/ranking_pasajes.py` says in which position the first right source comes,
after the hybrid search and as published (hit@1, 3 and 5, MRR and latency), and compares two runs. See
[its guide](../../herramientas/evaluacion/README.md).

**A project:** `ipsis evaluate` with its golden set, `ipsis benchmark` against searching by words alone and `ipsis compare` for two
reports of the same bank. The three count the same, over the questions with a marked answer:

- **right source first** and **among the first 3** (or fewer, if the project publishes fewer per page), on the sources **as
  published**, after the reranker. When a message is split into several questions, the place is counted within its own group;
- the same, for the questions in the words of the document (`exacta`) and in other words (`parafrasis`);
- mean and p95 time per question, as a new question: the vector of an earlier run is not reused.

A source is right if it shows the literal answer whole, inside the evidence marked in the bank. On the 155 questions tried when the
rule was chosen, it gave the same as "the source touches the evidence", which `ranking_pasajes.py` uses.

Questions without an answer have no right source and do not count: the engine always publishes the closest it finds. The report
carries its `criterio`, and `compare` and `general.py` reject reports measured with another one.

## Rules

- `dev` is for choosing; `test` is measured once, at the end. The split is 50/50 by type, deterministic.
- A question used to find or fix a defect does not count as proof that it is fixed.
- A bank written by whoever builds the system is optimistic. Nothing replaces questions from real people on real documents,
  which never enter the repository.
- With 100 questions, one case is one point: a difference of two or three is not a conclusion.

## Tests

`tests/evaluacion/`.
