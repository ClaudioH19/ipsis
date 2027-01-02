# ADR 0022: Spanish only

Status: implemented (2027-01-02).

## Context

ipsis had three complete languages: each one with its words and patterns, 7 tones, guidance, help questions, dictionaries of synonyms and
test banks. The terminal had its own language, in an environment variable, and a fourth group of languages worked with a reduced
fallback. It is used in Spanish.

Every rule had to be written, measured and documented three times. English and Portuguese were the weaker ones: there were no real
documents to measure them with, and in Portuguese the synonyms did not help ([ADR 0017](0017-synonyms-in-the-search.md)). They were also
three quarters of the package.

## Decision

- **One language, Spanish, and nothing to choose.** `language` in `assistant.yaml`, `ipsis configure language=` and the fallback for
  other codes are gone. `ipsis init --language` and `IPSIS_LANG` are ignored, so that scripts and existing `Dockerfile` keep working.
- **The terminal, the service and the panel speak Spanish.** The names a user types (commands, files, keys, API) stay in English: changing
  them would break every project.
- **The texts stay out of the code**, in `es.yaml` and `tonos/es/`, and a project can still change its own in `config/language.yaml`.
- **One reranker.** bge-reranker-v2-m3 was already the one for Spanish. `language_rerankers` and `language_rerank_candidates` in an
  existing `engine.yaml` are ignored.
- **What reads the structure of a document still knows other languages:** "Chapter 2" as a title, "Table 2" as a caption, columns
  such as `email` or `password`. They are not a configuration, and documents and databases in Spanish have them too.
- **The README and the guides are in Spanish only.** The ones in English said the same twice, and the two versions had already drifted
  apart. The ADR, the architecture, the changelog and part of the methodology notes stay in English: they are for whoever works on the code.

The banks in English and Portuguese, and the measurements with them in earlier ADR, are in the git history up to commit `cb1f34f`; the guides
in English, up to `bd5201d`.

## What changes for a project

| The project said | What happens |
|---|---|
| `language: es`, or nothing and it was created in Spanish | The same answers. The line does nothing; `ipsis configure` removes it when it saves |
| Another language | It is read with the rules of Spanish. Every command says so and `/ready` is not ready until `ipsis sync` rebuilds the index, because the words are stored with another stem |

## Measured

- **Same answers in Spanish.** 573 questions of the banks without the reranker, and 60 of them with it: the same sources, order, text and state as
  the previous version.
- **The package goes from 214 to 57 MB**, and from 254 to 62 MB installed.

## Consequences

- An assistant in English or Portuguese has to stay on commit `cb1f34f`, or bring its packs back from it.
- Documents in another language can still be loaded, but the questions are prepared as Spanish. It is not measured.
