# ADR 0021: say why a source appeared, and let the sheet be its own reference

Status: implemented (2027-01-01).

## Context

"How much do they pay in the internship?" shows three sources about internships even if no document says anything about pay. The
search always returns the closest ones, and since it also adds synonyms (ADR 0017) and words of the conversation (ADR 0019) it was
harder to tell what had matched. The widget underlined pieces of words: "con" was marked inside "convenio", and a synonym never was.

Each sheet also ended with a blue line with the section and the document, which was the link to read more. It repeated what the sheet
already said, and it took the place of the text.

## Decision

- **One line in the open sheet**, from a fixed template (ADR 0001): "Matches: hours, internship · Does not mention: pay". It never
  takes a second line: if it does not fit, what matches is cut, not what is missing.
- **It compares words, nothing else** (`ipsis/consulta/v2/coincidencias.py`): same root, and the same synonyms the search used. It looks
  at the whole source that is published, not only at the excerpt, and at its names (document, section, scope). It does not change
  which sources come up, their order or their text, and it costs a few milliseconds per source, without a model.
- **It shows the word of the source**, not that of the question: "send" that matched by "submission" reads "submission", which is what
  the passage underlines.
- **A missing word does not say that the source does not answer.** That is why everyday words are not cited (`de_apoyo`, a list per
  language): a regulation that says "180 hours" does not say "lasts". Words inherited from the conversation are not reported as
  missing either.
- **The sheet is its own reference.** Touching it, anywhere, opens its document at that passage (ADR 0015) or, with that option off,
  the whole section that came with it. The line with the origin is gone; the document is named inside, and on the sheet only when
  the sources come from several. Selecting text does not open it. From the keyboard, it is the button with its name.

The API returns it in each of `fragments`: `matched_terms` (`term`, `forms`) and `missing_terms`. They are absent when the language has
no word lists. `ipsis chat` and `ipsis ask` show the same line.

## What was measured

Two real regulations of internships, in Spanish, 39 questions written for them, profile `light`. "Does not mention" in the first source:

| | Without the list of everyday words | With it |
|---|---|---|
| The document answers (36 questions) | 23 | 12 |
| It does not (3 questions) | 3 | 2 |

The remaining ones are true and often useful ("online", "certificate"), but some are only another way of saying it ("how much is it
worth", "if I miss"). The third question without an answer, "where is the library?", gets no notice because the regulation does mention
libraries: the line compares words, it does not know whether the source answers. These are few questions, from two documents.

## Alternatives considered

- **Mark the words in the question** instead of adding a line. It has less text, but it says nothing about each sheet.
- **Say "there is no answer" when words are missing.** It would need a confidence that the words do not give (ADR 0010, ADR 0012).
