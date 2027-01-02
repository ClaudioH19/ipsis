# The Spanish pack

ipsis works in Spanish only ([ADR 0022](../decisions/0022-spanish-only.md)). Everything that belongs to the language lives in
resource files, not in the Python code.

## What it has

- `ipsis/recursos/idiomas/es.yaml`: stemmer, function and generic words, synonym groups, entities written with words
  (numbers, months, periods, references to parts of a document), exception and condition markers, interrogative words,
  greetings, messages and widget texts.
- `ipsis/recursos/tonos/es/<tone>.yaml` and `_reglas.yaml`: the 7 tones and the rules of their linter.
- `ipsis/recursos/voz/es.yaml` and `faq-es.yaml`: the guidance of the assistant and its help questions.
- `ipsis/recursos/mensajes/es.yaml`: the messages of the terminal, the service and the panel.
- `config/language.yaml` (optional): the project's changes to the first one.

## How it works

- **Universal entities:** figures, percentages, numeric dates and amounts with a currency. Their normalized value does not
  depend on words (`2024-03-15`, `6_mes`). **Pack entities** are those written with words («seis meses»).
- **Sentences:** a single `dividir_oraciones()`.
- **Tones:** the variant is chosen by session, turn and situation and does not repeat in consecutive turns.

The index stores the stemmer: changing it in `config/language.yaml` requires `ipsis index`.

## Invariants

- No texts in Python. The widget receives its texts through `/config` and carries a copy of the essential ones in case
  `/config` does not answer; a test checks that both are equal.
- The included tones are neutral: no regionalisms, no gendered forms for the person and no greetings that depend on the
  time of day. In a project's own texts it is a warning.
- A tone text is one line of up to 200 characters, without digits, URLs, HTML or Markdown, and with ¡ ¿ closed.

## Limits

- Documents and questions in another language are treated as Spanish. The models are multilingual, so some will work, but it is
  not measured. What reads the **structure** of a document still recognizes other languages: titles such as "Chapter 2",
  captions, column names of personal data.

## Tests

`tests/lenguaje/`: the pack, entities, the tone linter and neutrality.

## References

[snowballstemmer](https://pypi.org/project/snowballstemmer/) and Unicode UAX #29 for word boundaries (`\w+`).
