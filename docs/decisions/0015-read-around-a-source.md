# ADR 0015: read around a source and search inside its document

Status: implemented (2026-12-24); opened by touching the sheet since 2027-01-01 ([ADR 0021](0021-say-why-a-source-appeared.md)). On in new projects (`ipsis init`), off in existing ones until they turn it on.

## Context

A source shows a passage and, at most, the section that holds it. To check what comes before or after, or whether the same
document says something else about it, people had to leave the widget and find the document by themselves.

## Decision

- Touching an open source **unfolds its sheet**: the whole section with the passage marked, the previous and next sections as
  the reader scrolls (or with a button), up to the whole document, and the search box turned into "Search this document". "Back to the answers" (or Escape) restores the
  results as they were.
- **Everything is literal** (ADR 0001). A document is cut into contiguous stretches, its sections, that together cover it
  whole (`ipsis/indice/lectura_documento.py`). The text comes from the index, so existing indexes work without rebuilding.
- **The search is of words, not of meaning.** It ignores case and accents and looks for the phrase first; if the phrase is
  not there, for each of its words of three letters or more. It says how many times they appear, goes through them in document
  order and never ranks them or says that one answers.
- **Two endpoints**, `POST /document/read` and `POST /document/find`, with the same widget key, origin and rate limit as
  `/ask`. They ask for the `doc_id` and `version` of a published source; another version answers 404 instead of showing text
  that may have moved.
- **A switch, `document_reading` in `assistant.yaml`.** With it on, anyone who can use the widget can read the full text of
  every indexed document, section by section. That is the owner's decision: an existing project keeps publishing only
  passages. With it off the endpoints answer 404 and the sheet shows the whole section that already came with the source; the same
  happens if the request fails.
- **A separate file, `reader.js`** (about 5 KB gzip), requested the first time someone opens a document. It does not count
  towards the 44 KB budget of `widget.js`, like the avatar engine: a visitor who only reads the answers never downloads it.

## Alternatives considered

- **Send the neighbours with every answer.** It makes every `/ask` heavier for something few people open.
- **Search the document with the models.** It would need a second ranking, with the doubts of the first one. Someone who is
  already reading wants to find a word.
- **Link to the original file.** Many projects do not publish their files, and the link would lose the place.

## Limits

- Sections come from the structure found when indexing: a document without headings is read in stretches of up to 6,000
  characters.
- At most 200 matches are listed; the total is always the real one.
