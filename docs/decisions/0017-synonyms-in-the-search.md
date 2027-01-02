# ADR 0017: synonyms are searched again, with less weight than the word that was written

Status: implemented (2026-12-29). On by default; `v2.synonym_expansion: false` turns it off.
Since 2027-01-02 only the Spanish data is packaged ([ADR 0022](0022-spanish-only.md)); the figures below are from when there were three
languages.

## Context

The v1 engine added synonyms to the BM25 query. When it was retired ([ADR 0012](0012-retire-the-v1-engine.md)) nothing called that
code any more, so for a while neither the packaged dictionaries nor the synonyms a project declared in
`config/domain.yaml` had any effect, although the guide said they did. Only typo correction was left.

The old rule used the filtered WordNet table alone and demanded a word with a single sense. In the 480 questions of the
banks of the repository it did not fire once.

## Decision

- **Only a word that is not in the documents is expanded, and only with words that are.** A word of the question that is in
  the corpus is searched as it is.
- **Only the BM25 query changes.** The dense vector, the reranker and the reader get the question as it was written, and the text
  shown is still literal. The sources and their order can change: that is the purpose.
- **Each origin has its weight**, against 1 for a word of the question: 1 for the groups of `domain.yaml` (the project said they
  are the same), 0.5 for the lists of the language pack and 0.3 for the dictionaries. A word that is already in the question
  never loses weight.
- **A dictionary synonym needs two sources.** WordNet, the LibreOffice thesaurus and Wiktionary count as one each (the English
  thesaurus is WordNet again, so it does not count twice). A direct synonym of a sense in Wiktionary is enough on its own.
  Senses marked as vulgar, archaic, figurative and the like are discarded, and so are antonyms, broader terms, phrases and proper names.
  Four per word at most, the best supported first.
- **The written form goes before the stem.** In Spanish "casa" and "caso" share a stem. The dictionary is asked for the exact
  word, and by stem only if it does not know that form (a plural, a conjugated verb).
- **Project groups go before the language lists, and these before the dictionaries.** Relation words ("when does it start?") and generic
  words are not expanded.
- **What is useful for an index is kept next to it**, in `.ipsis/index/<collection>.synonyms.json` (0.3 to 0.4 MB). Reading the
  dictionaries takes 4 to 6 seconds, so `ipsis index` does it once. It is a cache: it is redone if the vocabulary of the
  documents, the language pack or the dictionaries change, and if it cannot be written the service works the same.
- The dictionaries are not merged into a new table, so each one keeps its licence ([ADR 0007](0007-versioned-lexical-sources.md)).
- `ipsis ask --diagnostics` shows what was added.

## Measurements

Rank of the first source that holds the answer, with the engine and the `light` models. Only the questions with some expansion can change.

**Choosing the rule** (6,565 questions, 2,005 expanded: SQuAD in English, SQuAD in Portuguese, SQAC in Spanish and the banks of the repository):

| Dictionaries | Better | Worse | Answer comes into the first three / leaves them |
|---|---|---|---|
| None (only the language lists) | 6 | 2 | 0 / 0 |
| Any source, 0.5 or 0.3 | 52 | 25 | 9 / 7 |
| Two sources, 0.5 | 37 | 15 | 5 / 5 |
| **Two sources, 0.3** | **26** | **7** | **3 / 2** |

With full weight, in an earlier test, it did more harm than good. The first choice was "any source", which gains more in total. It was discarded
because in Portuguese it did as much harm as good (15 better, 16 worse) and because one of each three changes was for the worse.

**Checking it once** with 66 other sets of articles, not looked at before (3,731 questions, 912 expanded):

| | Expanded | Better | Worse | First source right | Among the first three |
|---|---|---|---|---|---|
| Spanish | 401 | 13 | 2 | 365 → 372 | 391 → 395 |
| English | 242 | 1 | 0 | 220 → 221 | 241 → 241 |
| Portuguese | 269 | 4 | 7 | 243 → 240 | 265 → 266 |
| **Total** | **912** | **18** | **9** | **828 → 833** | **897 → 902** |

Five answers came into view and none left it. Among the ones that improved: "siniestro" finds "accidente", "seísmo" finds
"terremoto" and "galardón" finds "premio".

Cost: 1 to 2 ms per question and no noticeable memory. The first start of a project that was already indexed takes 4 to 6 seconds more.

## Limits

- The gain is small in these banks, because their questions are written looking at the text and the first source is already
  right nine times out of ten. In the banks of the repository, which include informal and colloquial
  questions, the rule improved 9 of 181 and worsened none, but those banks took part in the choice.
- In Portuguese there is no gain. The questions are a translation of SQuAD.
- With the `medium` profile the reranker decides the order and synonyms hardly change anything: of 106 expanded
  questions, one got worse (first to second) and none better.
- None of this was measured with the documents of a real project. A group in `domain.yaml` is worth more than any dictionary.
- A dictionary does not know which sense was meant. "Barco" also searches "navio", which is right, but "aldeia" and "baixo" are both
  added for "vilas". That is why the weight is low.
