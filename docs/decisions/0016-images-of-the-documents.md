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
- **Crop drawings made of lines in a PDF.** They are not stored as images, so finding them means guessing which strokes form a
  figure. It waits until real documents need it.

## Limits

- In a PDF without a caption, the place is an approximation. A figure in the wrong paragraph is possible, on its same page.
- Not shown: EMF, WMF and SVG images (`ipsis index` says which), charts and shapes drawn by Word, drawings made of lines in a
  PDF, images in LaTeX and in spreadsheets, and pages read with OCR.
- It needs the structural preparation, the default. `Pillow` and `pypdfium2` become dependencies (about 29 MB installed).
