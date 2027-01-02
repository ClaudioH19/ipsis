# Methodology notes

How each technique works, what it does not do and what was measured. A note goes with the code: when the algorithm changes,
the note changes in the same commit. When a technique is removed, so is its note; the git history keeps it.

A note says what the technique is for, how it works, its parameters, its limits, its tests and, if there is one, the
measurement that supports it, with its date and its bank.

| Note | What it covers |
|---|---|
| [Ranked sources](fuentes-v2.md) (es) | What the engine does from the question to the page of sources: budget, excerpt, more sources |
| [Hybrid retrieval](retrieval.md) | Dense vector and BM25 in Qdrant |
| [Lexical layer](lexical.md) | Terms, BM25, typos and synonyms |
| [Reranker](reranker.md) | The model that orders the candidates |
| [Structural preparation](preparacion-estructural.md) (es) | How a document is cut into sections, tables and small pieces |
| [Precision from the ingestion](precision-ingesta.md) (es) | Measurements behind the preparation and the rerankers |
| [The Spanish pack](spanish-pack.md) | The words, entities and texts of Spanish, outside the code |
| [Banks and metrics](evaluation.md) | How to measure a change |
| [Media threshold](umbral-multimedia.md) (es) | When a video or audio record is shown |

The images of the documents, the synonyms, the tables and the conversation memory have their method and measurements in their ADR
([0016](../decisions/0016-images-of-the-documents.md), [0017](../decisions/0017-synonyms-in-the-search.md),
[0018](../decisions/0018-one-way-to-read-any-table.md), [0019](../decisions/0019-conversation-memory-in-v2.md)).

## Measured and discarded

So that nobody repeats them without a new reason. The full reports are in the git history, up to commit `4e02fb2`.

| Idea | Result | Date |
|---|---|---|
| Writing questions for each passage when indexing (doc2query) | With a real local generator, hit@1 in `medium` went from 0.828 to 0.781. With ideal questions it rose to 0.891, but it needs a generative model | 2026-10-20 |
| The reranker reading two or three pieces of each of the ten first sources | About the same order as reading the ten first pieces (402 questions), with 76 % to 136 % more to read | 2027-01-02 |
| Several rerankers voting | No combination put more right sources first than the best single model, and they took 19 to 67 s | 2026-10-12 |
| A larger dense model (e5-base, granite, harrier, embeddinggemma) | The same or worse final order: the right source was already among the candidates | 2026-10-15 |
| The `heavy` profile | The same right answers as `medium`, 2.6 times slower ([ADR 0003](../decisions/0003-onnx-and-profiles.md)) | 2026-10-08 |
| Adding the scope of a section to its searched text | hit@1 from 0.857 to 0.786 | 2026-10-15 |
| Marking the line closest to the question | Right 70 % of the times: it is off by default ([ADR 0013](../decisions/0013-key-line-in-ranked-sources.md)) | 2026-10-25 |
| Deciding whether there is an answer with thresholds, a reader or a small judge model | The scores do not separate a paraphrase from a question on the same topic without an answer. It was the v1 engine ([ADR 0012](../decisions/0012-retire-the-v1-engine.md)) | 2026-10-23 |
