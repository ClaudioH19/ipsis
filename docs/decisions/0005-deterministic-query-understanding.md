# ADR 0005: deterministic query understanding

- Status: accepted. What is in force is the first section; the rest was retired with the v1 engine
  ([ADR 0012](0012-retire-the-v1-engine.md)). Since [ADR 0022](0022-spanish-only.md) there is a single pack, `es.yaml`.
- Date: 2026-10-06, last amended 2026-10-10.

## Context

People paraphrase, abbreviate and misspell: "a q hora se riega", "pasword", "abreel". Without a generative model, the question
has to be prepared with rules, and those rules must not depend on the topic of the documents or on one language.

## Decision

1. **The rules live in the language packs** (`ipsis/recursos/idiomas/*.yaml`: es, en and pt, with the same sections), never in the
   Python code.
2. **Typos are corrected towards words of the documents**, never towards a general dictionary, and never when the word is
   real, a proper noun or an acronym. The method is in [lexical](../methodology/lexical.md#typos). A frequency dictionary and
   a language model (KenLM) were not needed.
3. **Informal spellings are function words** of each pack ("q", "pra", "ur", the pieces of "don't"), so they do not count as words
   missing from the documents.
4. **The question the user wrote is always searched.** What the rules add is searched besides it, and
   `ipsis ask --diagnostics` shows it.
5. **A rule only steers where to look.** It never accepts or rejects an answer.

Synonyms are described in [ADR 0017](0017-synonyms-in-the-search.md) and several questions in one message in
[ADR 0014](0014-several-questions-in-one-message.md).

## Retired

The v1 engine also recognized the **intention** of the question (deadline, actor, cost…) by patterns and by similarity with
examples, required its **focus** words in the answering sentence and inherited the topic of a follow-up. They served to decide
whether a sentence was *the* answer, which the current engine does not do. The packs keep the patterns (`intenciones`) because the
conversation memory reads them ([ADR 0006](0006-conversation-memory.md)).

What was learned, in case someone tries again: relaxing the focus with model scores was rejected, because the reader and the
reranker score a paraphrase and a trap on the same topic alike. "How many days does the supplier have to **deliver**?" got 0.99 from
the reader with the sentence about **accepting** the order. The measurements are in the git history, up to commit `4e02fb2`.
