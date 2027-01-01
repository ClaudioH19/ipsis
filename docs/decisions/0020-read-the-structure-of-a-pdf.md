# ADR 0020: read the structure of a PDF, declared or visible

Status: implemented (2027-01-01).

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
  ("II.4.1.") and series ("Art. 1", "Art. 2", "Art. 3"…). No word of any subject or language, and no model.
- **A style of letter is a heading only if it behaves like one in that document:** what follows it is usually text, and more than
  a few words. The labels of a drawing, the buttons of a device and the totals in bold of a balance sheet look like headings.
- **Tables** (`tablas_pdf.py`), declared or drawn: several lines in a row that leave the same vertical strips free, with
  short data between them. Each row is kept whole, with its cells. The names of the columns are only used if they are recognized, never
  guessed from the first row. When in doubt it is not a table, and the lines stay as text.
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

## Limits

- **The first source has the answer less often** and is half as long. Who reads only the first one, whole, loses; who reads the
  passage of the three cards, or the same amount of text, wins.
- Deduced headings can be missing or left over, above all in slides, brochures and forms. Exporting with heading styles avoids it.
- Tables without regular columns, or with cells of several lines, can be read with rows joined or cut. Merged cells are not always recognized.
- A scan whose text was put by another program is read with the mistakes of that program.
- Questions over tables that compare or calculate are still not answered.

## Alternatives

- **Models that read the page as an image** (Docling, Marker and the like): hundreds of MB and seconds per page on a CPU, and some
  write the text again, which goes against [ADR 0001](0001-non-generative-answers.md).
- **PyMuPDF:** AGPL-3.0, it would reach whoever distributes ipsis inside a product.
- **Keeping `pypdf`:** it does not give the font and the position of each letter in a reliable way, nor the tags.
