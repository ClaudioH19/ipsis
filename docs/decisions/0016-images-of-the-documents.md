# ADR 0016: show the images of the documents next to their passage

Status: implemented (2026-12-28). On in new projects (`ipsis init`), off in existing ones until they turn it on.

## Context

A photo, a diagram or a screenshot often belongs to what a section says. ipsis dropped them when indexing: Word files gave a
warning, PDF files said nothing and Markdown showed the raw mark instead of the picture. People read "see Figure 1" with
no figure.

## Decision

- **An image goes with the text around it.** If a published source holds that text, the image is shown with it. Images are not
  searched, described or interpreted: no vectors and no models (ADR 0001), and the sources, their order and their text are the
  same with images or without them.
- **The place comes from the document.** In Word it is the position in the file (inside its cell, if it is in a table). In
  Markdown it is the mark. A PDF does not say which text a figure belongs to, so it is deduced: its caption, just below or
  above; if there is none, the text of its column before or after it.
- **A drawing made of lines in a PDF is a figure too.** A flow chart or a plot is not stored as an image: it is hundreds of
  loose strokes, like the ones that make a table, a form or an underline. The strokes that are close together are grouped, and
  what each group is made of decides. A drawing has curves and slanted lines and little text inside; a table and a text box have
  only straight lines and a lot of text. Bars of different length from the same base are a bar chart. A caption lowers the bar
  and joins the panels above it. What repeats in the same place on three pages is the template (letterhead, watermark). The
  figure is a crop of the page, labels included. **When in doubt, it is not a figure**, and the source is shown without it. The
  rules are in `ipsis/ingesta/figuras_pdf.py`.
- **The labels of a drawing are read in the drawing.** "Yes", "No" or the numbers of an axis come loose in the text of a PDF. The
  widget puts the figure in their place and gives them to screen readers as its description; if the image cannot be loaded, they
  come back as text. The text of the source, the search and `/ask` do not change. This is done only if the labels are together in
  the text and there is no paragraph inside the figure.
- **Every word shown is in the document.** The caption is a literal span and the description is the alternative text its
  author wrote. The descriptions that Word generates by itself and the names of files are discarded.
- **What decorates is left out:** icons, page backgrounds, one-colour images and those repeated four times or more (logos).
- **What the author removed stays out.** The crop made in Word is applied, because the file keeps the hidden part. Images are
  stored again as WebP, up to 1,600 pixels, without metadata such as the place where a photo was taken.
- **A separate file**, `.ipsis/index/<collection>.images.zip`, tied to the indexed text by its hash. `ipsis index` writes it. If
  only the images are missing or changed, `ipsis sync` rebuilds it in seconds without indexing the text again.
- **One endpoint**, `GET /document/image/{image_id}`, with the same widget key and origin as `/ask` and a rate limit of its own,
  so that looking at images does not use up a visitor's questions. It only serves images of the current index.
- **A switch, `document_images` in `assistant.yaml`.** Whoever sees the passage sees the image, signatures and photos of people
  included. That is the owner's decision, so an existing project does not publish them until it turns this on.
- **Nothing is requested from the network.** Markdown images must be files inside the documents folder; `ipsis load` copies the
  ones next to the document.

## Alternatives considered

- **Search images by what they look like.** It needs one more model and answers another question. The text around an image
  already finds it.
- **Describe images with a model.** It is generated text (ADR 0001).
- **Find the figures of a PDF with a layout model.** It would likely find more, but it is one more model to download and run, and
  the rules take about 10 ms per page.

## Measurement

The rules were tuned on 800 pages of [DocLayNet](https://huggingface.co/datasets/docling-project/DocLayNet-v1.2), where people
marked the figures, and measured on other 800 pages. A figure counts as found if the crop overlaps at least half of the union
with the mark; a crop is right if it falls on a marked figure.

| Reserved pages | Figures | Found, only stored images | Found, with drawings | Right crops |
|---|---|---|---|---|
| Scientific articles | 104 | 14 | 94 | 100 of 100 |
| Laws and regulations | 114 | 41 | 79 | 109 of 116 |
| Financial reports | 64 | 26 | 37 | 64 of 67 |
| Public tenders | 26 | 17 | 20 | 20 of 21 |
| Manuals | 1 | 0 | 0 | none |
| **Total** | **309** | **98 (32 %)** | **230 (74 %)** | **293 of 304 (96 %)** |

Read it with care:

- The reserved pages were not completely unseen. One of them, with 82,000 strokes, took 32 seconds; reading why led to merging
  the tiny strokes of the same area, which also found its two figures. The first measurement gave 227 of 309.
- They are single pages, so the rule about what repeats could not act. On the tuning pages the right crops are 78 % (255 of 326),
  because one watermark appears on 22 pages and because of drawings inside table cells.
- There are 279 more figures in patents. Those pages are scans, where ipsis has no text to tie an image to: none is found.
- The pages are mostly in English, and the reserved half has only one figure from a manual. In the tuning half, 38 of 54 were
  found in manuals.

## Limits

- In a PDF without a caption, the place is an approximation. A figure in the wrong paragraph is possible, on its same page.
- About one in four figures of a PDF is missed or cut short: for example, a legend apart from its
  chart, bars without an axis or a drawing inside a table. A
  decorative drawing or a table with slanted lines can be taken as a figure.
- Not shown: EMF, WMF and SVG images (`ipsis index` says which), charts and shapes drawn by Word (they are shown if the document
  is exported to PDF), images in LaTeX and in spreadsheets, and pages read with OCR.
- It needs the structural preparation, the default. `Pillow` and `pypdfium2` become dependencies (about 29 MB installed).
