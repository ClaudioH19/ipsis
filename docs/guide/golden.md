# Your golden set

> ipsis needs no golden set to run. It is for measuring whether the search finds the right passage in your documents.

The golden set is the bank of real questions you use to measure the
assistant. It lives in the `golden/` folder of each project and
is never mixed with the synthetic bank of the tests (`tests/datos/banco/`).

The versioned bank lives in `golden/bank/` (`manifest.json` plus the cases in
JSONL). It is built from a simple CSV that a person fills in. With 30 to 60
questions reviewed by someone who knows the documents, it is good for tuning
and comparing profiles. It should cover the six internal categories (exact,
paraphrase, no answer, false premise, ambiguous, conversational) and split
`dev` and `test` cases.

## Step by step

```bash
ipsis golden template                # golden/golden.csv with questions suggested from your documents
# fill in the CSV with Excel, LibreOffice or a text editor
ipsis golden import golden/golden.csv
ipsis golden validate                # does it still match the corpus?
ipsis evaluate                       # whether it finds the passage, and the latency
```

1. **Template.** `ipsis golden template [--n N]` picks diverse sections of
   your documents (TF-IDF and MMR, no models) and writes rows with
   `instructions`, `suggested_passage` and `key_terms` to help you. About
   35% are traps: questions on the **same topic** whose answer is not there.
   It never overwrites an existing `golden.csv` without `--force`. A
   `README.txt` in the project language sits next to the CSV.
2. **Fill in.** Columns:

   | Column | Content |
   |---|---|
   | `question` | The way a real user would write it |
   | `type` | `answerable`, `no_answer`, `false_premise`, `ambiguous` or `conversational` |
   | `literal_answer` | Only for answerable rows: the minimal answer, copied exactly from the document |
   | `document` | The document where it is (name or id) |
   | `subtype`, `pair` | `same_topic_trap` and the `id` of the answerable row on the same topic |
   | `id`, `notes` | Optional |

   The helper columns are ignored on import. CSV files written before ipsis
   0.9 with Spanish column names (`pregunta`, `tipo`, `respuesta_literal`…)
   and types (`respondible`, `sin_respuesta`…) still import.
3. **Import.** `ipsis golden import` accepts the CSV (comma or semicolon,
   with or without BOM), a `.jsonl` or a SQuAD 2.0 file. It locates each
   literal answer in the document and stores its offsets, and classifies
   answerable rows as exact or paraphrase. If there are errors, it lists all
   of them with their row and writes nothing. It warns when there are fewer
   than 30 rows or fewer than 30% without an answer.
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

## Reading evaluation results and comparing profiles

```bash
ipsis evaluate --output reports/evaluation.json
ipsis benchmark --bank golden/bank/manifest.json --profiles light,medium --output reports/profiles
```

- **`recall@k` and `mrr`:** whether the passage of the golden set is among the first *k* that the hybrid search finds, and how
  high. They are measured **before** the reranker, so `medium` and `light` give the same.
- **`exactitud_offsets`:** whether the citations match the source text.
- **Latency:** mean and p95, total and per stage. `benchmark` compares it with the budget of the profile.

The engine publishes sources and never decides on an answer, so the figures about direct answers (`directas`, false `ok`,
literal coverage, QA span) are always zero or empty. They are kept so that older reports can be read. A 0 % there is not a
fault, and a "pass" is not a proof of quality.

To see the order the person sees, ask some questions of the golden set with `ipsis ask --diagnostics`. In a clone of the
repository, `herramientas/evaluacion/ranking_pasajes.py` measures it over a whole bank
([guide](../../herramientas/evaluacion/README.md)).

`compare` rejects reports measured with different criteria: evaluate both again.
