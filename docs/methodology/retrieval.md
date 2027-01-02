# Hybrid retrieval

Finds the pieces of the corpus that may answer the question, by meaning (dense vector) and by words (BM25), without
writing anything. What is done with them afterwards is in [ranked sources](fuentes-v2.md).

## How it works

1. The question is prepared: typos are corrected as **another** variant, and words missing from the documents add their
   synonyms ([lexical layer](lexical.md)). The question as written is always searched.
2. The dense encoder (e5) encodes `query: <question>`; the passages were indexed with `passage: `. Mean pooling, L2 norm.
3. The question goes through `terminos()` and forms the sparse BM25 vector: 1 per term, less per synonym.
4. Qdrant runs both searches and fuses them with native **RRF**. The `bm25` configuration of `ipsis benchmark` uses only the sparse one.
5. The rankings of the variants are interleaved, without adding votes to the same piece. The number of candidates
   (`v2.retrieve_n`, 60) is shared among them.
6. A small piece leads to the section that holds it, which is what is read and published
   ([structural preparation](preparacion-estructural.md)).

**Index:** the collection `<collection>_<model>_v<n>` and its manifest in `.ipsis/index/` (model, dimension, stemmer,
corpus hash, payload version). If the model changes, another collection is created: vectors of different models are never
mixed. An incompatible index does not open: `/ready` and `ipsis doctor` say `ipsis index`.

## Parameters

| Parameter | Value | Where |
|---|---|---|
| Dense model | `multilingual-e5-small` (384 dimensions, 470 MB) | `profile_overrides.models.dense` |
| Candidates | 60 | `v2.retrieve_n` |
| BM25 `k1`, `b` | 1.2 / 0.75 | `ipsis/lenguaje/lexico.py` |

Encoding and searching take 20 to 60 ms on a CPU. Everything runs on your machine: the question never leaves it.

## Limits

- The corpus is in Spanish; in another language it is not measured.
- With the older fixed-size strategies (`retrieval.preparation.mode: legacy`), `CH-F256` joins blocks up to about 256 words
  and can cross sections; `CH-F256S` does not.
- Qdrant's local mode allows one process at a time and does not use payload indexes. With a large corpus, use Qdrant as a server.
- Changing the dense model did not help: with the right source among the first 20 in 95 to 98 % of the questions, the
  order depends on the [reranker](reranker.md) ([measurements](precision-ingesta.md)).

## Tests

`tests/indice/`, `tests/consulta/test_recuperacion.py` and, with the real model, `tests/integracion/test_caracterizacion.py`.

## References

- Wang et al., *Multilingual E5 Text Embeddings* (2024);
  [intfloat/multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small).
- Cormack et al., *Reciprocal Rank Fusion* (SIGIR 2009).
- [Qdrant: hybrid queries](https://qdrant.tech/documentation/concepts/hybrid-queries/).
