# Multilingual: language packs

Everything that depends on the language lives in a pack, not in the Python code.

## What a pack has

- `ipsis/recursos/idiomas/<code>.yaml`: stemmer, function and generic words, synonym groups, entities written with words
  (numbers, months, periods, references to parts of a document), exception and condition markers, interrogative words,
  greetings, messages and widget texts.
- `ipsis/recursos/tonos/<code>/<tone>.yaml` and `_reglas.yaml`: the 7 tones and the rules of their linter.
- `config/language.yaml` (optional): the project's changes.

Included: `en`, `es` and `pt`.

## How it is chosen

- `assistant.yaml::language` picks the pack. A regional variant (`pt-br`) uses its base language's pack. A code without a
  pack works with universal rules, unstemmed terms and English texts, and `ipsis doctor` warns about it.
- `ipsis init` uses `--language` or, without it, the interface language (`en`, or `es` with `IPSIS_LANG=es`).
- **Universal entities:** figures, percentages, numeric dates and amounts with a currency. Their normalized value does not
  depend on the language (`2024-03-15`, `6_mes`). **Pack entities** are those written with words ("six months").
- **Sentences:** a single `dividir_oraciones()` with `. ? ! 。 ！ ？ ؟ ।`.
- **Tones:** the variant is chosen by session, turn and situation and does not repeat in consecutive turns.

The index stores the stemmer: changing the language requires `ipsis index`.

## Invariants

- No language text in Python. The widget receives its texts through `/config` and only carries English ones in case
  `/config` does not answer.
- The included tones are neutral: no regionalisms, no gendered forms for the person and no greetings that depend on the
  time of day. In a project's own texts it is a warning.
- A tone text is one line of up to 200 characters, without digits, URLs, HTML or Markdown, and with ¡ ¿ closed.

## Limits

- The language of each question is not detected, and a corpus should be in one language. The models are multilingual, so a
  question in another language may work, but it is not measured.
- Languages without a pack are experimental.

## Tests

`tests/lenguaje/`: packs, entities, the tone linter and neutrality.

## References

[snowballstemmer](https://pypi.org/project/snowballstemmer/) and Unicode UAX #29 for word boundaries (`\w+`).
