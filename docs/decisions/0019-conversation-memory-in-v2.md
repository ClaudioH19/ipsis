# ADR 0019: a follow-up question is also searched with the words of the topic, and the person sees them

Status: implemented (2026-12-31). Off by default; `conversation_memory: true` in `config/assistant.yaml` turns it on.

## Context

The v2 engine searched each question on its own. After "How many hours is Internship I?", "and II?" was searched as those two
words. The module that recognized follow-ups ([ADR 0006](0006-conversation-memory.md)) existed, but nothing used it since the
v1 engine was retired ([ADR 0012](0012-retire-the-v1-engine.md)), and nobody had measured whether it improved the sources.

## Decision

**What is searched.** The question as it was written, always, and also the *interpreted* one: the same question plus the
inherited words. Both lists are interleaved, the interpreted one first, without adding votes. BM25, the dense vector and the
reranker read the interpreted question; the key line and the extractive reader read the person's own. The text shown is still
literal: only which sources come up changes.

**When something is inherited.** When in doubt, nothing is.

- The question starts with a marker of the language ("and", "then") and brings at most one word from outside the topic, and
  that word is in a document that also covers the topic. "And abroad?" continues the allowance; "and where is the library?"
  does not.
- Without a marker, only if it has four words or fewer ("for how long?"). A longer question stands on its own.
- A question that already names the topic continues it and nothing is added.
- A question that brings its own topic opens a new one. Up to four earlier topics can be taken up again.

**What is inherited.** Only words the person wrote and that are in the documents, directly or through a synonym:

- up to three words of the question that opened the topic (its core), and those of the previous question;
- the unit that was asked for ("hours"), if the follow-up does not ask something else;
- a number replaces the one before: "and II?" leaves "I" behind.

**It is always visible and can be removed.** "I also searched: hours Internship" goes under the question, in the widget and
in `ipsis chat`. Removing it searches the question alone and puts the topic back as it was. "New conversation" starts again.

**The server issues the conversation.** `POST /ask` answers with an opaque `conversation`, which the client sends back. An
unknown or expired one recovers nothing and gets a new one. The `session_id`, which the client chooses, still only pages
through sources: whoever guesses one must not read the words of somebody else. The query log keeps what was inherited, not
the identifier.

**The words of a source only help to recognize.** If the person opens a source, the client sends it as `context_source`, and
only one that was shown in that conversation counts. Its words tell that "and if they accept it?" is still about it; they are
never added to the search. The first source does not count unless the person opens it: it may not be the right one ([ADR
0010](0010-presentation-by-result-shape.md)).

**What does not move it.** More sources, a greeting, an error and a question the documents do not cover leave the topic as it
was. In a message with several questions ([ADR 0014](0014-several-questions-in-one-message.md)), each one shows what it
inherited.

With the option off, the engine, the contract and the interface are the same as before.

## Measurements

Rank of the first source that holds the answer, with the engine and the real models, without memory → with memory.
`tests/datos/banco_conversaciones/medir.py` repeats it.

**The banks of the repository.** The informal follow-ups are ten per language, written like a person in a hurry:

| | Language | First, `light` | First three, `light` | First, `medium` | First three, `medium` |
|---|---|---|---|---|---|
| Follow-ups (25) | Spanish | 20 → 19 | 21 → 23 | 23 → 22 | 24 → 24 |
| | English | 19 → 19 | 21 → 23 | 17 → 20 | 22 → 24 |
| | Portuguese | 19 → 19 | 22 → 23 | 21 → 22 | 23 → 23 |
| Informal follow-ups (10) | Spanish | 3 → 5 | 8 → 8 | 6 → 6 | 7 → 8 |
| | English | 1 → 5 | 6 → 8 | 3 → 8 | 6 → 9 |
| | Portuguese | 5 → 6 | 8 → 9 | 7 → 7 | 9 → 10 |
| **Total** | | **67 → 73 of 105** | **86 → 94** | **77 → 85** | **91 → 98** |

- The other questions of those conversations did not change, and none inherited what it should not.
- About half of the follow-ups that should inherit something are searched alone: 15 of 28 per language in the bank and 4 to 6
  of 10 in the informal ones. Many find their source anyway.

**Questions that are not follow-ups**, asked one after another as if they were a conversation (975, in three languages): 17
inherit something. Only two of those have a marked answer, and both kept their place, so this says how often it happens and not
what it costs.

**Real conversations** (CoQA, in English: 180 stories and 1,260 follow-ups, not looked at until the rules were final; `light`).
People ask about a text they have in front of them, so most of their follow-ups cannot be understood alone:

| | Right document first | Among the first three |
|---|---|---|
| Without memory | 357 (28 %) | 473 (38 %) |
| **With memory** | **396 (31 %)** | **521 (41 %)** |
| With memory, if the person opens the right source each time | 481 (38 %) | 596 (47 %) |

- 164 follow-ups inherited something: in 50 the right document went up and in 4 it went down. The others did not change.
- When the story changed, none of the 90 first questions inherited anything; 1 did if the person had opened the right source.

**Variants that were discarded**

| Variant | Result |
|---|---|
| Adding the inherited words only to BM25 | In another 180 stories of CoQA: 369 first without memory, 372 with this variant and 410 with the dense vector as well |
| The reranker reads the person's own question (`medium`) | The memory hardly changes anything: the reranker does not know what "and II?" is about |
| Without the limit of four words | Independent questions inherited, and in `medium` some lost their place |

## Limits

- The gain is modest and depends on how people ask. None of this was measured with real documents or with questions of real
  people in Spanish or Portuguese.
- The rules were adjusted with the bank of conversations and with the informal ones, so those tables are optimistic. The
  informal follow-ups were written by the same assistant that built the system: a person should correct them.
- The case that the person puts in front is not inherited. After opening "Internship II", "and the final report?" does not
  search "II".
- After a case with a number, one with a name keeps it: "and the initial one?" after "and II?" also searches "II". The right
  source came first in the example, but its excerpt did not start at the answer.
- The memory lives in the process. With several workers each one has its own, and a restart forgets them.
