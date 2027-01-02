# Your golden set

> ipsis needs no golden set to run. It is for measuring whether the search finds the right passage in your documents.

The golden set is the bank of real questions you use to measure the
assistant. It lives in the `golden/` folder of each project and
is never mixed with the synthetic bank of the tests (`tests/datos/banco/`).

The versioned bank lives in `golden/bank/` (`manifest.json` plus the cases in
JSONL). It is built from a simple CSV that a person fills in. With 30 to 60
questions reviewed by someone who knows the documents, it is good for tuning
and comparing configurations. It should have questions about every document, some in
its words and some the way someone who has not read it would ask.

## Step by step

```bash
ipsis golden template                # golden/golden.csv with questions suggested from your documents
# fill in the CSV with Excel, LibreOffice or a text editor
ipsis golden import golden/golden.csv
ipsis golden validate                # does it still match the corpus?
ipsis evaluate                       # in which place the right source comes, and how long it takes
```

1. **Template.** `ipsis golden template [--n N]` picks diverse sections of
   your documents (TF-IDF and MMR, no models) and writes one row per section,
   with `instructions`, `suggested_passage` and `key_terms` to help you. They
   are all for questions that the section answers, which are the ones that
   `ipsis evaluate` measures. It never overwrites an existing `golden.csv` without `--force`. A
   `README.txt` with the instructions sits next to the CSV.
2. **Fill in.** Columns:

   | Column | Content |
   |---|---|
   | `question` | The way a real user would write it |
   | `type` | `answerable`: the answer is in the documents |
   | `literal_answer` | The minimal answer, copied exactly from the document |
   | `document` | The document where it is (name or id) |
   | `id`, `notes` | Optional |

   `no_answer`, `false_premise`, `ambiguous` and `conversational` rows are
   imported too, with the `subtype` and `pair` columns of earlier templates,
   but they do not count in the evaluation.

   The helper columns are ignored on import. CSV files written before ipsis
   0.9 with Spanish column names (`pregunta`, `tipo`, `respuesta_literal`…)
   and types (`respondible`, `sin_respuesta`…) still import.
3. **Import.** `ipsis golden import` accepts the CSV (comma or semicolon,
   with or without BOM), a `.jsonl` or a SQuAD 2.0 file. It locates each
   literal answer in the document and stores its offsets, and classifies
   answerable rows as exact or paraphrase. If there are errors, it lists all
   of them with their row and writes nothing. If the answer appears several
   times, it marks the one in the line most like the question and tells you
   which one it was: if it is another, copy a longer piece. It warns when there
   are fewer than 20 questions with an answer.
4. **Export.** `ipsis golden export --format squad2|csv` to use it in other
   tools.

## Curation rules

- `dev` can be used to tune settings; `test` stays closed until the final
  comparison.
- The dev/test split happens on import. It is 50/50 within each stratum:
  - the internal category (exact, paraphrase, no answer…);
  - plus the subtype (same-topic trap).

  This way, with small banks, the exact questions do not all end up on one
  side. It is deterministic: importing the same file again gives the same
  split.
- Every answerable question includes a literal answer and evidence with
  offsets.
- The questions used to find or fix a defect should not be the only
  measurement of that behavior.
- Sensitive institutional documents are never copied into the repository;
  the manifest identifies and hashes the corpus evaluated locally.

## Reading evaluation results and comparing

`ipsis evaluate` asks each question the way a person would and looks at the place of the **right source**: the one that shows, whole,
the answer you marked, in the place of the document you marked.

```text
Preguntas medidas: 38.

  Fuente correcta primera   31 de 38 (82 %)
  Entre las 3 primeras      36 de 38 (95 %)
    Con las palabras del documento: primera 24 de 26 (92 %) · entre las 3 primeras 26 de 26 (100 %)
    Con otras palabras: primera 7 de 12 (58 %) · entre las 3 primeras 10 de 12 (83 %)

Preguntas donde la fuente correcta no salió primera (7):
  no salió  ¿Qué pasa si falto a la práctica?
  lugar 3   ¿Quién firma el convenio?
  …

Tiempo por pregunta: media 62 ms, p95 118 ms.
```

(Example figures.)

- **Right source first** («Fuente correcta primera»): the one the widget shows open.
- **Among the first 3** («Entre las 3 primeras»): it is in sight, even if it has to be opened. If the project publishes fewer than three sources per page,
  it counts those.
- **The list at the end** is the most useful part: it says which questions to review. It shows up to 10; `--output` saves them all.
- **Questions without an answer do not count.** ipsis always shows the closest it finds and does not decide whether it answers
  ([ADR 0012](../decisions/0012-retire-the-v1-engine.md)), so there is no right source to look for.
- **With few questions, a single one changes the figure a lot:** with 20, each one is 5 points.
- The percentage is of your questions, not the probability that a source is the right one.

A source may not count as right and still be useful, for example if the fact is also in another section. Review the list before you
change anything.

To compare the standard models with searching by words alone (`bm25`), or two saved reports, for example before and after a change:

```bash
ipsis benchmark --bank golden/bank/manifest.json --profiles bm25,medium --output reports/benchmark
```

```bash
ipsis compare before.json after.json
```

`benchmark` ends with an error only if a configuration exceeds its latency budget. `compare` rejects the reports of earlier versions of
ipsis, which measured something else: evaluate again.
