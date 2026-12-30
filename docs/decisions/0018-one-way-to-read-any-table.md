# ADR 0018: one way to read any table, and the schema is discovered

Status: implemented (2026-12-30).

## Context

ipsis read XLSX, XLS, CSV and TSV: the first row that was not empty was the header, and each row was a record on its own. A code in
a column stayed a code, so "who is the artist of this record?" found `ArtistId: 133`. The plan for databases asked the administrator to
declare by hand the key, the fields, the types and the aliases of each table. That works for a database somebody has already
studied, and has to be done again for the next one.

The owner of the project asked for a single mechanism for databases, spreadsheets, JSON and the like, which finds
the columns and everything else by itself.

## Decision

- **Every source becomes the same thing: tables** (`ipsis/ingesta/descubrir.py`). One reader per format gives headers, rows and where
  each cell is. From there on, nothing knows the format.
- **The tables of a sheet are found by shape** (`hojas.py`): a header is a row of short distinct texts over rows with another kind of data. Titles, notes, side-by-side
  tables, two-level headers and "field | value" sheets are told apart. Nothing is discarded: what is not a table is kept as loose text.
- **What the source declares comes first; the rest is inferred from names and values.** Key: the column without repeats that is called like
  a code or like its table. Name: the first text column with almost no repeats, or first and last name. Relation: names that resemble each other and at
  least 95 % of the values present in the other key. Without a resemblance, only if the values could not match by chance: 1, 2, 3 fit in any table; 1934 does not.
- **All the tables of the project are looked at together**, so a CSV can point to a sheet of a workbook.
- **Relations are resolved when indexing, not when asking.** Each row becomes a record that reads on its own: the name in place of the
  internal code, one more hop ("Album / Artist"), the list of its children if every parent has 30 or fewer, and the data of
  both sides if the table only joins others. The search, the ranking and the API do not change.
- **Literal values only.** Each value keeps its own cell as origin, also when it comes from another table. Column titles are those of the source; a composed
  one joins two of them with " / ". `ArtistId` is also indexed as "Artist Id", but shown as it is.
- **A connected database is a file more** (`conexiones.py`). It is copied, in a read-only transaction, to a SQLite file in `documents/`, and follows the same path. The
  address lives in an environment variable. A copy is replaced whole or not at all, and `ipsis sync` names the tables and columns that appear or disappear.
- **Discovering is not publishing.** Columns that look like credentials are never read into the text, in any format. In a database, personal data in tables of people is left out too.
  `ipsis load` prints what was recognized, and `include` and `exclude` correct it.
- **A single record is shown as a "field | value" list** in the widget. Across, the value asked for was off the screen on a phone.

No model, no new dependency for files. SQLAlchemy and the drivers are in the optional `databases` extra.

## Measurements

**The schema.** The databases of [Spider](https://yale-lily.github.io/spider) (CC BY-SA 4.0), hiding from the code the keys and relations they
declare. 81 databases with data that were not used to tune the rules:

| | Right |
|---|---|
| Key of each table | 292 of 295 (99 %) |
| Declared relations that were found | 304 of 344 (88 %) |
| Inferred relations that were declared | 306 of 328 (93 %) |

**The answers.** Questions written by people for those databases that ask for a value, with the tables as separate CSV files
and nothing declared. The first source is right if it has the value *and* what was asked about, together. Engine and `light` models.
349 questions over 49 databases that were kept apart until the end, and asked once:

| | Before | Now |
|---|---|---|
| Value in one table, first source right | 142 of 148 (96 %) | 143 of 148 (97 %) |
| Value in one table, among the three sources | 148 of 148 | 146 of 148 (99 %) |
| **Value in another table, first source right** | 6 of 201 (3 %) | **139 of 201 (69 %)** |
| **Value in another table, among the three sources** | 8 of 201 (4 %) | **168 of 201 (84 %)** |

Questions that count, add, sort or have no value to look for were left out of the bank before measuring: they are not answered.

**Spreadsheets.** 400 workbooks from forums ([SpreadsheetBench](https://huggingface.co/datasets/KAKA22/SpreadsheetBench)). The rules were adjusted with half of them. The other half, 195, was read
without an error. In 36 of those picked at random and checked by eye, the header of the main table was right in 29; taking the first
row that is not empty, as before, in 24. These are difficult sheets, taken from requests for help.

## Limits

- **It finds records; it does not count, sort or add.** See the [plan](../plan/README.md#preguntas-que-se-calculan).
- A question that chains several conditions over several tables is often not answered by a single record.
- A relation whose column has an unrelated name (`ReportsTo`, which points to employees) is only found if it is declared or its values are distinctive.
- Privacy goes by column names in Spanish, English and Portuguese. Free text with personal data is not detected, and names of people are not hidden.
- Every row is a record of the index, about 50 KB of memory while indexing. That is why a database takes 200,000 cells, smallest tables first.
- PostgreSQL 16 and MariaDB 10.11 were tested against real servers. SQL Server is wired, but not tested.
- The questions and names of the databases measured are in English. The rules cover Spanish and Portuguese, but there is no measurement in them.
