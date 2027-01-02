# Data: spreadsheets, JSON and databases

ipsis reads everything that comes in tables in the same way: XLSX, XLS, CSV, TSV, JSON, JSON Lines, SQLite files and a
PostgreSQL, MySQL or MariaDB database. You do not describe the columns: it recognizes them, and shows you what it understood.
No training, LLM or external service is used. The reasons are in
[ADR 0018](../decisions/0018-one-way-to-read-any-table.md).

```bash
ipsis load ./inventory.xlsx
ipsis index
ipsis serve
```

The Documents tab of the admin panel accepts the same files.

## What it recognizes by itself

- **Where the tables are.** The header does not have to be the first row: titles above it, several tables in a sheet (one below
  the other or side by side), two-level headers, section titles between rows and "field | value" sheets are told apart by shape.
- **The key of each table and how a row is named**, such as the product name, or the first and last name of a person.
- **The relations between tables**, also between different files. What a database declares comes first. The rest is inferred
  from the names of the columns and from their values: at least 95 % of them must exist in the other table.

With that, each row becomes a record that can be read on its own. Where the table says `ArtistId: 133`, the record says
`Artist: Los Prisioneros`. An order lists its products, and a table that only joins others brings the data of both sides.
Every value is literal and keeps where it came from (sheet and cell, or table and column), visible on hover.

`ipsis load` prints what was recognized:

```text
    Lo que se reconoció en tienda:
      productos: 4 filas · clave: id · nombre: nombre
        categoria_id -> categorias
      clientes: 2 filas · clave: id · nombre: nombre + apellido
      Todo lo demás lo podrá ver cualquier visitante. Para quitar algo, repite el comando con --exclude tabla.columna
```

A relation marked `(deducida)`, inferred, was not declared by the source: check it.

## Connect a database

The address goes in an environment variable, never in the command or in the project:

```bash
export SHOP_URL='postgresql://reader:password@server/shop'
```

```bash
ipsis load --database SHOP_URL
```

```bash
ipsis index
```

It needs the `databases` extra. If you installed ipsis with `uv tool`:

```bash
uv tool install --force --python 3.12 "ipsis[databases] @ git+https://github.com/ClaudioH19/ipsis.git"
```

The address starts with `postgresql://`, `mysql://`
or `mariadb://`. `mssql://` (SQL Server) is wired but has not been tested. Special characters of the password go
percent-encoded (`@` is `%40`).

ipsis copies the tables to a SQLite file in `documents/` and answers from that copy, not from the live database.
`ipsis sync` reads the database again and rebuilds the index if something changed; it also says which tables and columns appeared or
disappeared. If the database does not answer, the previous copy stays. Schedule `ipsis sync` as often as you need the data
to be fresh.

- Only read queries are run, in a read-only transaction. Even so, use a database user that can only read.
- The default schema is read. If there are tables in other schemas, ipsis says so.
- A database can take up to 200,000 cells among all its tables. The smallest go first, and those left out are named.

## What is published

**Anyone who can use the widget can see the data you load.** The widget key is public and does not tell people or roles apart.
Before indexing, read what `ipsis load` printed.

- Columns that look like passwords, tokens or access keys are never published, in any format.
- In a database, personal data (e-mail, telephone, address, identity number, birth date, salary…) in tables of people is also left out.
  In a spreadsheet it is not, because a list of extensions or contacts is often exactly what you want to publish.
- Names of people are not hidden: an order can say who bought.
- What is left out does not reach the index or the logs, nor the copy of a connected database. A file you load is kept whole in
  `documents/`, which the service does not publish.

This looks at the names of the columns, so it can miss one with an unusual name. Two options correct it, and they
are kept in `documents/catalog.yaml`:

```bash
ipsis load --database SHOP_URL --exclude logs --exclude customers.notes --include branches.telephone
```

## What it does not do

**It finds records; it does not calculate.** "What does the circular saw cost?" or "what did Luis Soto buy?" have a record that
answers them. "How many orders are there?", "the most expensive product" or "total stock" do not: they need counting, sorting
or adding over the whole table, and ipsis shows the closest records without giving a figure.

It cannot guess a relation whose column has an unrelated name and whose values could match by chance either. Declare it in the
database as a foreign key, or rename the column.

## Format details

| Format | Structure and origin |
|---|---|
| XLSX | All sheets, hidden ones with a warning. Hidden columns are also read, with a warning: exclude them if they should not be seen. Named Excel tables use their declared ranges and headers. Source references keep the sheet and cell, such as `'Bodega'!C2`. A cell merged downwards counts for all its rows. |
| XLS | All sheets and their saved values, with sheet and cell coordinates. |
| CSV, TSV | Comma, semicolon, tab or pipe separator, detected. Quoted cells can contain separators and line breaks. |
| JSON, JSONL | Each list of objects is a table. Nested objects become `object.field` columns, and nested lists, tables related to their parent. |
| SQLite (`.db`, `.sqlite`, `.sqlite3`) | All tables, with their declared keys and relations. The file is opened read-only. If another program is using it and has unsaved changes (`-wal`), ipsis asks you to close it. Virtual tables are skipped with a warning. |

CSV/TSV use UTF-8 (including BOM) or UTF-16 with BOM, with a Windows-1252 fallback that emits a warning. Their row references count logical
records: a multiline quoted cell does not start a new one. Empty columns stay in position, zeros remain zeros, and
text identifiers such as `0007` retain their leading zeros. Excel's simple integer format `0000` is supported for numeric identifiers.
Dates use ISO text. Currency, percentages and other custom Excel visual formats are not reproduced; the stored numeric value is shown.

Formula expressions in XLSX are never executed. If a saved result exists, that value is recovered and the parser warns that
it has not been recalculated. Otherwise the literal formula is retained with a warning. XLS exposes saved values, without
formula expressions.

Macros, embedded objects and binary columns are not read, and password protected files are unsupported. A sheet with no
recognizable header is read with column letters as labels. Tables without data are rejected. A sheet, delimited file or JSON takes up to
500,000 cells; split larger ones.

`ipsis prepare` also supports the files in its separate structural copy. Review its extraction warnings and preview before indexing.
The parser version participates in the index fingerprint, so an update that changes how tables are read asks for `ipsis sync`.
