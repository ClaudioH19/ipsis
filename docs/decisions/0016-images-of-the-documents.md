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
  and joins the panels above it, but not the figure next to it: one that has its own caption, or that could only be joined by
  taking in a paragraph. What repeats in the same place on three pages is the template (letterhead, watermark). The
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

The rules were tuned on 1,600 pages of [DocLayNet](https://huggingface.co/datasets/docling-project/DocLayNet-v1.2), where people
marked the figures, and measured on 2,303 pages of 1,136 other documents. A figure counts as well cropped if the crop overlaps at
least half of the union with the mark; a crop is right if it falls on a marked figure.

| Other documents | Figures | Well cropped, only stored images | Well cropped, with drawings | Right crops |
|---|---|---|---|---|
| Scientific articles | 370 | 73 | 340 | 378 of 383 |
| Laws, regulations and their handbooks | 240 | 112 | 214 | 230 of 240 |
| Financial reports | 145 | 71 | 99 | 146 of 182 |
| Manuals | 133 | 108 | 122 | 150 of 160 |
| Public tenders | 72 | 24 | 28 | 40 of 48 |
| **Total** | **960** | **388 (40 %)** | **803 (84 %)** | **944 of 1,013 (93 %)** |

Of the other 157 figures, 57 are seen whole inside a larger crop, 23 are seen in part and 77 (8 %) are not shown.

**Figures side by side.** The first version joined two neighbouring figures and took the text in between. Of the 250 figures with
another one beside them, 134 were well cropped and 193 are now; in total, 742 and 803. Almost all the gain is in handbooks with two
columns and a figure in each. In the 940 pages chosen last, where that is rare, it was 288 and 292 of 359. Two columns are not a
problem by themselves.

**Captions**, in those 940 pages: of 181 well cropped figures with a marked caption, 168 are shown with it, 11 without a caption and
2 with another one. When it is not clear whose caption it is, the figure is shown without it.

Read it with care:

- They are single pages, so the rule about what repeats could not act: letterheads and watermarks count here and would be left
  out in the whole document.
- The people who marked the pages counted some panels of one figure as several figures. Joining them under their caption is what
  we want, and here it counts as a failure.
- Patents were left out. They are scans, where ipsis has no text to tie an image to.
- The pages are mostly in English, and many of the handbooks are from the same publisher.

## Limits

- In a PDF without a caption, the place is an approximation. A figure in the wrong paragraph is possible, on its same page.
- Some figures of a PDF are missed or cut short: for example, a legend apart from its chart, bars without an axis, a drawing made
  only of straight lines without a caption or one inside a table. A decorative drawing can be taken as a figure.
- Not shown: EMF, WMF and SVG images (`ipsis index` says which), charts and shapes drawn by Word (they are shown if the document
  is exported to PDF), images in LaTeX and in spreadsheets, and pages read with OCR.
- It needs the structural preparation, the default. `Pillow` and `pypdfium2` become dependencies (about 29 MB installed).
