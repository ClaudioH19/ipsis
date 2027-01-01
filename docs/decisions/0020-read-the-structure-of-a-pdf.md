# ADR 0020: read the structure of a PDF, declared or visible

Status: implemented (2027-01-01). Tables were revised the same day, see [Tables, second version](#tables-second-version) and [Tables drawn with lines](#tables-drawn-with-lines).

## Context

The text of a PDF came from `pypdf`, page by page. Headings were only the bookmarks of the file or, without them, the lines in a
clearly larger font. Two real regulations of internships showed what that misses:

- Headings in bold of the same size as the text ("II.4. Requirements") and articles ("Art. 8.") were not recognized. A source was a
  stretch of 400 words with several sections in it, named after the wrong one or after nothing.
- The printed index came up as an answer, because it repeats all the headings.
- Page numbers and running headers were mixed with the text, and even with the title of the document.
- Words came out split ("gene rales") and tables lost their rows.

## Decision

- **First what the PDF declares; the rest is deduced from how it looks** (`ipsis/ingesta/texto_pdf.py`). Many PDF exported from
  Word or LibreOffice say inside what each piece is. In order: bookmarks, tags, printed index. Without them: font, bold, numbering
  ("II.4.1.") and series ("Art. 1", "Art. 2", "Art. 3"…). No word of any subject and no model; the only words of a
  language are those that start the title of a table ("Table 2", "Cuadro 3").
- **A style of letter is a heading only if it behaves like one in that document:** what follows it is usually text, and more than
  a few words. The labels of a drawing, the buttons of a device and the totals in bold of a balance sheet look like headings.
- **Tables** (`tablas_pdf.py`), declared or drawn: several lines in a row that leave the same vertical strips free, with
  short data between them. Each row is kept whole, with its cells. The names of the columns are only used if they are recognized, never
  guessed from the first row. When in doubt it is not a table, and the lines stay as text. How a row is read, grouped and shown is in
  [Tables, second version](#tables-second-version).
- **The text is still that of the document.** Only page numbers, repeated headers (the first one stays) and the lines of the printed index
  are left out. Words cut at the end of a line are joined.
- **Each paragraph knows its page**, so an image goes next to the text of its page without searching for it.
- **`pypdfium2` reads the text.** It was already a dependency, for the images and the OCR, and it gives the font, the position and the
  tags of each letter. `pypdf` is now only used by the tests.
- A PDF that is damaged or asks for a password is rejected with a message that says so, and the other files still load.

It is not optional: the sources of a PDF change, and their order with them. `ipsis sync` notices by itself that the PDF have to
be read again; until then a project answers as before.

## Measurements

The rules were adjusted with half of the documents and measured with the other half. Public documents, almost all in English.

**Headings.** 50 PDF with bookmarks, hiding the bookmarks from the code. Share of their headings that were recognized, average per
document:

| | Before | Now |
|---|---|---|
| Headings recognized | 38 % | **94 %** |
| Under the right parent | 67 % | **80 %** |

The bookmarks do not list all the headings of a document, so the share of recognized headings that were in them (58 %, 51 % before) is a floor.

**Questions.** [OHR-Bench](https://huggingface.co/datasets/opendatalab/OHR-Bench): PDF of five kinds, with questions and the
evidence of each one marked. Real engine, `light` profile. "Visible" means in the 500 characters that the card shows without unfolding.

| 686 questions, 59 documents never used before | Before | Now |
|---|---|---|
| The first source has the answer | **467** | 444 |
| One of the first three has it | **557** | 529 |
| **The answer is visible in the first card** | 284 | **323** |
| **The answer is visible in one of the three cards** | 337 | **395** |
| Average length of the first source (characters) | 4,338 | 2,432 |
| The answer is in the first 3,000 characters published | 138 | **311** |

In the three cards, 115 questions win and 57 lose. In an earlier measurement with other 60 documents, 76 won and 51 lost. It is not even: contracts,
manuals and papers gain the most; financial reports, with tables that fill pages, lose sources (from 27 to 19 of 31 in the first three).

**The two regulations that started this.** 40 questions in Spanish:

| | Before | Now |
|---|---|---|
| `light`: visible in the first card / in the three | 23 / 29 | **28 / 33** |
| `medium`: visible in the first card / in the three | 27 / 29 | **29 / 34** |
| `light`: the first source has it / one of three | **32 / 39** | 30 / 35 |
| `medium`: the first source has it / one of three | **37 / 40** | 31 / 36 |

These two were looked at while writing the rules, so their figures are optimistic.

**The rest.** In 115 PDF of the other half, words read that do not exist in the original went from 2.1 % to 1.7 %. The
674 images of 75 PDF are all next to text of their page. 653 files of other formats (Word, Markdown, text, CSV and Excel)
give exactly the same fragments.

## Tables, second version

The first version lost sources in reports full of tables. Looking for the reason showed a mistake in it: figures, column names and whole rows
close to the edge of the page were taken for page numbers or running headers and **left out of the text**. In a report with a table on every
page, the numbers of some of them match the page count by chance, and "2023 | 2022" repeats at the same height.

- **A page number has to advance with the pages in at least a tenth of them** (or a twenty-fifth, always in the same place), and what
  repeats is only a header or a footer if there is no content between it and the edge of the page. Dates that name columns are neither.
- **What counts is the page as it is seen.** One PDF in ten is cropped and keeps the positions of the whole sheet, so the edge was measured in
  the wrong place. Text outside the visible part (marks of the printer) is left out. A table printed sideways is read as if it were upright;
  before, each row was a run of figures without columns.
- **Each figure in its cell, with its sign.** A financial report writes "$" at the start of the column and the figure at the end, and some PDF
  join several figures in one stretch or draw the table column by column.
- **The names of the columns**, also when they take several lines of different height above the table ("Prior to / 2016"), and when they are
  years ("2022 | 2021"), unless the rows below bring years too.
- **A table that fits goes in the same source as the text of its section**, without crossing a heading. Alone, it does not say what it is about.
  Loose short lines (cells, labels of a drawing) no longer become sources of their own.
- **Each row is searched with what introduces the table,** above it or below it ("Table 2: …"), and with the names of its columns. Only the
  search uses it: the published text does not change.
- **The open source shows the row that matched.** A short table is shown whole. Of a long one, the names of its columns and the rows from the
  one that matched; before there was only a notice to open the context. A table split between two sources is still a table in both, though
  the second part does not repeat the names. This applies to the tables of any format, in the widget and in the terminal.

Measured once, with 524 questions over 60 public PDF (1,115 pages, almost all in English) that were not used to adjust the rules, `light`
profile. "Before" is the reading with `pypdf`:

| | Before | First version | Second version |
|---|---|---|---|
| The answer is seen in the first card | 254 | 264 | **296** |
| It is seen in one of the three | 288 | 301 | **333** |
| The first source contains it | **371** | 329 | 363 |
| One of the three contains it | **425** | 388 | 414 |

Of the 275 questions whose answer is in a table, it is seen in one of the three cards in 163 (133 with the first version, 128 before). In annual
and quarterly reports, in 57 of 99 (50 and 50). Against the first version, 43 questions win and 11 lose.

The cropped and sideways pages, and the dates that name columns, were fixed after that measurement, when reviewing the same documents, so
these figures do not include them. Asked again only to check that nothing got worse, the 425 questions that are not over financial
reports gave the same (277 seen in one of the three cards, before 276): pages like those are few.

## Tables drawn with lines

The second version looked only at the letters. A cell of three lines of text came out as three rows, and a merged cell lost its place, even
when the page draws the border of each cell. Now the lines are read too (`ipsis/ingesta/rejas_pdf.py`):

- **Lines that cross make cells.** What is inside a cell stays together, in as many lines as it takes, and a merged cell says how many rows
  and columns it covers. Filled rectangles count as lines: many tables are drawn with them.
- **Lines only between rows, or rows painted in turns,** separate the rows, and the space between the letters separates the columns.
- **The lines are only followed if they help.** Many tables draw them under the names of the columns or over the totals: if there are several
  rows between two lines, each one comes out on its own. If each row is a single line of text, the lines add nothing and it is read as before.
  Nor are they followed if the box only goes around the figures, with the name of each row outside, or around a whole section of a balance.
- **A frame is not a table.** A box around a paragraph, the axes of a chart or a form with icons stay as text.
- **The title written inside the table,** in a cell from side to side, goes before it, as what introduces it.
- **Figures next to the edge of the page that belong to a table** are not taken for page numbers, and text drawn twice to look bold is read once.

**Rows that come out whole.** The 67 PDF of the [ICDAR 2013 table competition](https://github.com/tabulapdf/tabula-java), with 2,459 rows of two
or more cells marked by people. The rules were written with other documents, and this was the first time these were read. A row counts if one of
ours has exactly its text, in order:

| | Second version | With the lines |
|---|---|---|
| Rows that come out whole | 1,973 (80 %) | **2,215 (90 %)** |
| And split in the same cells | 1,866 (76 %) | **2,117 (86 %)** |

248 rows win and 6 lose. Later rules (names of columns without a line under them or between them, boxes that only go around the figures) were
written after seeing these results; with them there are 2,219 and 2,134.

**Answers that are seen.** 703 questions over 60 public PDF, `light` profile. Whole rows barely change what is seen in the cards:

| | Second version | With the lines |
|---|---|---|
| The answer is seen in the first card | 381 | **388** |
| It is seen in one of the three | 453 | **457** |
| The first source contains it | 469 | **472** |
| One of the three contains it | **562** | 559 |

In the first card 15 questions win and 8 lose. Of the 308 whose answer is in a table, it is seen in the first card in 151 (147 before) and in
one of the three in 187 (186). Administrative documents gain the most (85 of 144, before 77) and academic papers lose (91 of 169, before 95). The
last rules were written after a first measurement with these documents, which gave almost the same (387 and 456).

Reading takes about a tenth longer (43 ms per page, before 39). In 560 PDF not one letter of a table is lost when it is put in its cells.

## Limits

- **The first source has the answer less often** and is half as long. Who reads only the first one, whole, loses; who reads the
  passage of the three cards, or the same amount of text, wins.
- Deduced headings can be missing or left over, above all in slides, brochures and forms. Exporting with heading styles avoids it.
- One row in ten still does not come out whole: above all, tables without lines whose cells take several lines of text, or whose columns are
  not regular. An earlier version of this page said four in ten; most of those were mistakes in the transcriptions used to check them.
- A scan whose text was put by another program is read with the mistakes of that program.
- Questions over tables that compare or calculate are still not answered.

## Alternatives

- **Models that read the page as an image** (Docling, Marker and the like): hundreds of MB and seconds per page on a CPU, and some
  write the text again, which goes against [ADR 0001](0001-non-generative-answers.md).
- **PyMuPDF:** AGPL-3.0, it would reach whoever distributes ipsis inside a product.
- **Keeping `pypdf`:** it does not give the font and the position of each letter in a reliable way, nor the tags.
