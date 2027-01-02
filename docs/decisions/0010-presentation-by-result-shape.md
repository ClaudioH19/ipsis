# ADR 0010: presentation follows the shape of the results

Status: accepted (2026-10-16).

## Context

The right source is often among the three shown but not the first one. Showing it as a second card
reads like an assistant mistake. Making the engine answer "this one" would need a confidence that the
retrieval scores do not provide (ADR 0001: nothing shown is generated, and nothing claims to be the
answer).

## Decision

- The engine **describes the page**, it does not change it. `MotorV2` computes the shape of the first
  page from what is already published (`ipsis/consulta/v2/forma.py`) and the API returns it as
  `result_shape`: `variants` (the first two sources are cases of the same thing, see
  [what counts as a case](#update-2027-01-01-what-counts-as-a-case), or the first one
  [tells several apart](#update-2027-01-01-cases-inside-one-source)), `documents` (they come from different documents) or `neutral`.
  Which sources are shown, their order, windows and scores do not change.
- The widget picks messages and layout from the shape: "It depends on your case" and a "Choose your case"
  row of shortcuts for `variants`; "Found in several documents" and a mark at each document change for
  `documents`; the usual message for `neutral`. Two correction paths exist only with the shape: opening
  a source that is not the first says where it is from (`opened_source`), and a "This isn't it" button
  asks for the next page (`results_retry`) and compacts the earlier cards. Everything is interface text
  or literal fields the API already publishes.
- **On by default.** The schema default is `v2.presentation.enabled: true` (and `ipsis init` writes it in the new
  `config/engine.yaml` so it is visible). There is **no migration** (`config_version` stays 8): an existing v2 project
  receives it when it loads, with nothing to add. Turning it off is `v2: presentation: enabled: false`.
- **`clear` is not used.** A "clear answer" page (first source far ahead of the second) would be the only
  shape that hints "this is it". It stays off: `clear_margin` is unset and the widget has no `clear`
  layout.

## Update (2026-12-24): one open source, the others behind it

The shape contract above stays; the layout changes:

- Every page shows **one open sheet and the rest behind it**, each with its full name. The first one comes open and marked
  "Closest", which is what the ranking says, not that it answers.
- The sheets themselves are the way to choose, so the "Choose your case" row, the numbers, the document marks and the
  `opened_source` message are gone. The shape only changes what the assistant says.
- "None of these is mine" replaces both "This isn't it" and "Show more results": it asks for the next page and opens its first
  source. The earlier ones fold into one sheet that brings them back.

Sources, order and texts do not change.

## Update (2027-01-01): what counts as a case

`variants` used to be any two sibling sections of a document, so the assistant said "the answer changes with the case" over sections
such as "Required documents" and "Student". It now needs two names that are variants of one:

- The scopes of the two sources or, in sibling sections, their titles, without their numbering. They share a word of four letters or
  more and change in one or two: "Práctica Profesional I" and "Práctica Inicial".
- Parts that only count ("Article 8", "Article 9"; `partes_documento` in the language pack), a topic and its detail ("Insurance",
  "Insurance coverage") and the questions of an FAQ are not cases.
- If the question already says the case of the first source and no other ("practice 2" says "Práctica II"), the page is `neutral`: there is
  nothing to choose.

When in doubt the page is `neutral`, whose message is always true. So cases whose names share no word ("Interns", "Contract staff") are
not announced, although their sheets are shown as always.

Measured in `light`, with the sources and their order unchanged:

| The assistant says that there are several cases | Before | Now |
|---|---|---|
| 759 questions over 60 public PDF and two internship regulations | 129 | 2 |
| 1,146 questions of the banks of the repository | 668 | 13 |
| 28 questions that do not say the case, over two of those banks | not measured | 19 |

The 129 pairs were read one by one: almost all are unrelated sections, and in the few that do compare two things (the licences of two
companies, hogs and cattle) the question already says which. The 2 left are wrong. In the banks most questions say their case; the 13
ask for one that the document does not have. Of the last 28, written for this measurement, the other 9 stay `neutral` because the first two
names do not look alike enough or the question repeats a word of one of them.

## Update (2027-01-01): cases inside one source

In real documents the cases are seldom sections. In two internship regulations of universities they are consecutive paragraphs of an
article ("La práctica industrial deberá…", "La práctica profesional deberá…") or rows of a table ("Práctica Profesional I | …",
"Práctica Profesional II | …"), all in the same source, so the page never said that there were cases.

- `ipsis/consulta/v2/casos.py` compares how the sentences, paragraphs and rows of the first source start. Two are cases of the same
  thing if they share a noun and then change in one or two words. Verbs ("presenta el", "recibe el"), parts that only count, dates and
  a list of bare names are not cases. Without a model; the words of each language are in its pack (`enlaces_de_nombre`,
  `enlaces_que_precisan`, `sustantivo_al_final`).
- The page is `variants` if the question names that noun and leaves the case open. It is not if the question says a case ("la práctica
  II"), another one ("la práctica clínica", "el recurso de alzada") or all of them ("¿cuántas prácticas hay?"), nor if the cases are far
  from what the card shows.
- With the same condition, the other case may be the third source: "Práctica profesional I" first and "Práctica profesional II" third.
- If the first case is up to 250 characters before the excerpt, the excerpt starts there, so that both are seen together. Otherwise it
  stays where the search matched. Sources, order and text do not change.
- The phrase "Choose your case to see its passage" is gone: the cases may be on the same sheet. The others say that the answer "may" change
  with the case: the cases are recognized by their names, not by what is said of them, and in one of the regulations the three
  internships are worth the same credits.

Measured in `light`, with the engine and its index:

| The assistant says that there are several cases | Before | Now |
|---|---|---|
| 22 questions that do not say the case, over 19 public documents in Spanish | 0 | 15 |
| 38 questions over them that say the case or ask for something else | 0 | 0 |
| 1,941 questions over 60 public PDF, the two regulations and the banks of the repository | 40 | 43 |

Of the 1,941, 4 are new and right, and a wrong one is gone; the sources and their order are the same in all of them. Most of them say
their case or come from documents without cases, so they measure that the phrase does not come out by mistake, not how often it is missed.

The 60 questions were written before seeing any answer, but by who wrote the rule, for documents where it had found cases. After the
first pass (8 of 22) the rule was widened to announce the cases when one is in view, instead of two, so 15 is not an independent figure.
The other 7 stay `neutral`, whose message is always true: the question adds a word that looks like another case, or the cases are far from
what the card shows or not in the first source.

## Evidence

Measured on three real institutional documents (56 questions). The margin between the first two scores separates correct first sources only in `medium`
(reranker logit): a margin of about 3.6 gave 21 of 21 correct on the first source, but the Wilson 95 %
lower bound does not reach 0.98 with so few cases, and the questions were written by the same assistant
that builds the system. In `light` (retrieval score, relative to the query) no margin reached 0.98.
Among `variants` pages, with the definition of that date, the first source was right in 83 % (dev) and 62.5 % (test) of the cases.

## Limits

- `variants` and `documents` say how the page looks, not which source answers.
- To enable `clear` later: measure `clear_margin` by profile with questions from real people (plan P5)
  and add the layout; nothing else changes.
- The shape is computed on the first page only; "Keep searching" pages never carry it.

## Update (2027-01-02): the start of each case

The assistant said that there were several cases, but the sheet showed them as one block of text, and the last ones were cut or not seen.

- The API says where each case is (`cases` in the first fragment, in document offsets), only when the question does not say which one.
  The widget and the console put each one in its own paragraph, with its name in bold. No words or buttons are added.
- If they do not all fit in the excerpt, its 500 characters are shared among them: the same for each one, at least 110, and what a short
  case does not use is left for the others. A case that lacks 60 or less is shown whole. Each one ends in "…" if it goes on.
- It is not shared in a table, whose rows already tell the cases apart, nor with more than six cases, which would make the sheet too long, nor
  when that would hide what made the search match. The cases are then only marked, and not even that if they are far from what matched:
  the group may be incomplete, and it would mark only some.
- Touching a case opens the document at it.

With 90 questions over 22 documents, the sources, their order and their text are the same. 22 have cases to mark; in 16 they did not
all fit. All of them are now in sight in those 16, before in 6. The cost: each one may be cut earlier. In one with five cases none is
read whole, before only the last one was.

Only the cases of the first source are shared. If another part of the document has one more, it is not there.
