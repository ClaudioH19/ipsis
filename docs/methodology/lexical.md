# Lexical layer: terms, BM25, typos and synonyms

The part of the search that looks at words. It uses no model, takes a few milliseconds and can be checked by hand.

## From text to terms

`terminos(text, pack)` is the **only** path from text to terms, the same when indexing and when asking: Unicode words (`\w+`)
→ lower case → no accents (Latin script only) → the language's Snowball stem, if its pack defines one. That is why
"contrasena" already matches "contraseña".

Each pack also lists its function words, with their informal spellings ("q", "pa", "pra", "u", the pieces of "don't"), and its
generic words ("hacer", "días", "often"). They are searched like any other; what they do not do is count as content when a
message with several questions is split, or when looking for synonyms.

## BM25

`.ipsis/index/<collection>.stats.json` has the number of pieces, their mean length, `df[term]` and the most frequent written form
of each term. It is readable, so any score can be reproduced.

- **IDF:** `ln(1 + (N − df + 0.5) / (df + 0.5))`, applied by Qdrant (`modifier: idf`).
- **Document:** `tf·(k1+1) / (tf + k1·(1 − b + b·length/mean_length))`, with `k1 = 1.2` and `b = 0.75`.
- **Question:** 1 per term, and less per synonym. The id of a term is its `zlib.crc32`, so there is no vocabulary to store.

TF-IDF also gives the keywords of each piece, the distinctive terms of similar sections
([structural preparation](preparacion-estructural.md)), and the questions that `ipsis golden template` suggests.

## Typos

A hurried user writes "pasword", "covran", "abreel" or "estacio namiento".
The question is compared with the words of the corpus
(`ipsis/lenguaje/ortografia.py`) and the corrected version is searched **as well as** the original. The
diagnostic shows each correction (`ortografia`). It follows SymSpell (a
symmetric-delete index over the corpus forms and stems, built once per
engine) and its compound mode (joining and splitting words), always towards
words of the documents. The rules are conservative:

- never a word that is recognized: stopwords, generic words, corpus words,
  words of the pack's synonym groups ("compu"), or words whose stem is a
  lemma of the language's master lexicon (`<lang>.lexicon.tsv`). "feriados",
  "orina" or "bus" are real words the corpus lacks, and correcting them
  would search something else. Fallback packs have
  no lexicon and correct nothing;
- never a proper noun or an acronym: a capital letter outside the first word
  ("Atacama", "Copa", "HDMI") is left as written;
- edit: Damerau-Levenshtein distance 1 (2 from 8 letters) to a corpus form,
  from 4 letters, and a single candidate stem at that distance; a tie is left
  alone. If no form is that close, stems are compared ("covran" → "covr", one
  edit from "cobr": the corpus says "cobra", not "cobran"), with the same
  first letter and the corpus form not far from what was typed;
- split: "abreel" → "abre el" when one part is a function word and the other
  is in the corpus (or both are exact corpus forms);
- join: "estacio namiento" → "estacionamiento" when the joined word is in
  the corpus and one of the parts is not a word.

**Context from word pairs.** For typos that form another real word ("paring
permit") or a tie between candidates, the index stores the pairs of
neighbouring content words of each chunk (`pares` in `.stats.json`, stems,
function words skipped). They count as presence, not frequency, and come from
the chunk text, not from the embedded text with the section title prepended:
a repeated title, header or footer never weighs more than one occurrence. A
word absent from the corpus is replaced by a corpus form at distance 1 if
that pair exists with its neighbour and the original pair does not. A real
word needs the pair on both sides ("issues paring permit" → "parking"); a
non-word, on one. With one side for real words it recovered 6 more design
questions but changed a clean one ("paper weight" → "weigh", because the
document says "weigh"); with both sides, 1 more and no clean change. Bigrams
on both sides were chosen over trigrams or 5-grams: client corpora are small
and questions reorder the documents' words, so longer n-grams would almost
never match.

At indexing, a self-test puts one typo in each of up to 300 corpus sentences
and corrects them with and without context; context is enabled
(`contexto_erratas`) only if it recovers at least one word and errs at most
once per four recoveries. It measures whether the corpus has enough pairs to
help; it cannot detect the "weight" risk (real words the corpus lacks never
appear in its sentences), which the two-sided rule guards. An index built
before this has no pairs and corrects without context until it is rebuilt.
In the typo bank (`tests/datos/banco_erratas`) it made no difference; it stays
on because it costs nothing and can help corpora with many real-word typos.

What is left alone on purpose: typos that form another real word ("férias" →
"feias") and short words whose stem collides with one ("veca").

## Synonyms

A word of the question that is not in the documents is also searched as its synonyms that are. The project's groups
(`config/domain.yaml`) weigh like the word itself, the lists of each pack half and the packaged dictionaries 0.3. Only the BM25
query changes: the dense vector and the reranker keep the original question. The rule, its measurements and its limits are in
[ADR 0017](../decisions/0017-synonyms-in-the-search.md).

The dictionaries are in `ipsis/recursos/sinonimos/` (WordNet, LibreOffice thesauri and Wiktionary for es, en and pt):

| Files | Used for |
|---|---|
| `*.lexicon.tsv` | Synonyms, and knowing that a word is real before correcting it |
| `*.thesaurus.tsv` and the Wiktionary synonym edges | Synonyms, when two sources agree or Wiktionary gives a direct one |
| `*.tsv`, `*.vocabulary.tsv`, lemmas, forms and morphology | Development data; the search does not read them |

Where they come from, their licenses and how to rebuild them without network are in
[ADR 0007](../decisions/0007-versioned-lexical-sources.md) and `herramientas/sinonimos/README.md`. Installing never downloads them.

## Limits

- A language without a stemmer uses whole words; without a lexicon, nothing is corrected.
- A paraphrase without words in common depends on the dense vector and the reranker.

## Tests

`tests/lenguaje/test_lexico.py`, `test_texto.py`, `test_ortografia.py`, `test_sinonimos_runtime.py` and
`tests/indice/test_sinonimos_indice.py`.

## References

- Robertson and Zaragoza, *The Probabilistic Relevance Framework: BM25 and Beyond* (2009).
- [SymSpell](https://github.com/wolfgarbe/SymSpell), whose ideas the corrector follows with its own code.
- [snowballstemmer](https://pypi.org/project/snowballstemmer/) (BSD-3-Clause).
- Carbonell and Goldstein, *MMR* (SIGIR 1998).
