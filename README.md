<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
  <img alt="ipsis: find and review sources from your documents" src="docs/assets/banner-light.svg" width="100%">
</picture>

[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-2563eb)](LICENSE)
[![Python 3.11 | 3.12](https://img.shields.io/badge/python-3.11%20%7C%203.12-3776ab?logo=python&logoColor=white)](docs/guide/installation.md)
[![Version 1.1.0](https://img.shields.io/badge/version-1.1.0-0f172a)](https://github.com/ClaudioH19/ipsis/releases/tag/v1.1.0)
[![No LLM](https://img.shields.io/badge/LLM-none-16a34a)](docs/decisions/0001-non-generative-answers.md)
[![CPU only](https://img.shields.io/badge/GPU-not%20required-64748b)](docs/decisions/0003-onnx-and-profiles.md)

**[Quick start](#-quick-start)** · **[How it works](#-how-it-works)** ·
**[Widget](#-widget-and-customization)** · **[Evaluation](#-checking-quality)** ·
**[Documentation](#-documentation)** · **[Español](README.es.md)**
</div>

**ipsis 1.1** is a self-hosted assistant that **finds and ranks sources from
your own documents**. It shows literal excerpts, filenames and versions,
section paths and expandable context for checking the information. It runs
on CPU without a generative LLM; after downloading models, a local deployment
can work without internet access.

The default engine, `v2`, is a source router. It offers up to three results per
page and lets users continue searching. Ranking guides reading;
**a literal source may be irrelevant, incomplete or contain an error in the
original document**. Ipsis does not certify an answer or turn ranking scores
into confidence percentages.

<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/widget-sources-dark-en.png">
  <img alt="The widget with one source open, its literal passage and the other sources behind it" src="docs/assets/widget-sources-en.png" width="75%">
</picture>
<p><sub>Real widget with sample sources from the standalone preview, ocean theme.</sub></p>
</div>

## ✨ Features

- **Document search:** hybrid retrieval, lexical variants and ranking;
  `medium` adds a semantic reranker. Scores are not probabilities.
- **Several questions in one message:** each question is searched on its own and shown
  in its own section, with its own sources.
- **Verifiable reading:** literal text and offsets, expandable context,
  document paragraphs and headings, tables with columns and horizontal scrolling.
- **Around the source:** the photos and diagrams of the section next to their passage, and
  reading or searching the rest of the document. Both can be turned off.
- **Documents and inventories:** text PDFs, DOCX, Markdown, LaTeX, TXT, XLSX, XLS,
  CSV, TSV, JSON and SQLite, or a connected PostgreSQL or MySQL database. It finds the tables, their columns and
  their relations by itself; it does not count, sum or recalculate formulas.
- **Spanish, English and Portuguese help:** at least 100 recognized questions
  per language across ten topics, alongside 142 interface message variants.
  Mixed document queries still go through search.
- **Ten visual themes:** classic, minimal, editorial, contrast, search,
  search_compact, ocean, forest, midnight and glass (frosted glass in the iOS and macOS style).
  Editable colors, fonts, headings and sections.
- **Web integration:** a single `widget.js`, Shadow DOM, keyboard access,
  mobile layout, dark mode, visible loading, transitions and the optional Folio avatar.
  Help uses a compact menu and scrollbars adapt to the theme.
- **Administration and deployment:** CLI, document and appearance panel,
  HTTP API, Docker and HTTPS with Caddy.

The name refers to *ipsissima verba*: the very words of the document.
The package is used through CLI and HTTP; it does not provide a stable public Python SDK.

## 🚀 Quick start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git.
On Windows, use `winget install --id astral-sh.uv -e`.
`uv` installs Python when needed and keeps the tool in an isolated environment.

```bash
uv tool install --python 3.12 "ipsis @ git+https://github.com/ClaudioH19/ipsis.git"
uv tool update-shell
```

Open a new terminal and create your project:

```bash
mkdir my-assistant
cd my-assistant
ipsis init --profile medium --language en
ipsis models download
ipsis load /path/to/documents
ipsis index
ipsis widget theme apply ocean
ipsis serve --demo --open
```

The test page is at `http://127.0.0.1:8000/widget/demo.html`.
Enter a question, review the sources and open their context. **None of
these is mine** adds other options from the same query. A new query replaces them;
it does not automatically inherit the previous question's topic.

When files in `documents/` are added, renamed or deleted, run `ipsis sync`: it updates the
catalog and rebuilds the index (see [keeping the index up to date](docs/guide/usage.md#keeping-the-index-up-to-date)).

Running `ipsis` without arguments opens the interactive terminal. Console
language uses `IPSIS_LANG`; document language is configured with `--language`.

| Profile | Models used by v2 | Purpose |
|---|---|---|
| `light` | e5-small + hybrid BM25 search | Prioritizes latency |
| `medium` | e5-small + reranker (bge-reranker-v2-m3 for Spanish and Portuguese, mMiniLM otherwise) + hybrid search | Adds semantic candidate comparison |

V2 does not load the QA reader by default. `ipsis models list` shows the
models used by the active engine. See [installation](docs/guide/installation.md)
for OCR, offline model caches and Qdrant configuration.

### Updating an existing project

Stop the service, update the package and start the service again from the
same project directory:

```bash
uv tool upgrade ipsis
ipsis serve --demo --open
```

Documents, configuration and indexes are preserved. Presentation changes do
not require reindexing; an existing `config/styles.yaml` is not automatically
replaced. Select a preset to adopt its complete design, or edit individual
values to keep your customization.

One change does need action. A v2 project created with `config_version` 7 or older is migrated on its
next `ipsis` command to `config_version` 8 and, if it had not chosen a preparation, to the structural
preparation ([ADR 0009](docs/decisions/0009-structural-preparation-by-default.md)). Run `ipsis index`
to build the new index: until then the service reports it is not ready. The old index is kept, and
`retrieval.preparation.mode: legacy` goes back to fixed-size chunks.

The installation above follows the default branch. To pin this release,
install `ipsis @ git+https://github.com/ClaudioH19/ipsis.git@v1.1.0`;
tag-pinned installations need a changed tag to move to another release.
If your website keeps an exported widget, export and replace `widget.js` again.

## 🧭 How it works

```mermaid
flowchart LR
    Q[Query] --> H{Complete fixed help or courtesy}
    H -- Yes --> M[Interface message]
    H -- No --> R[Hybrid search]
    D[Documents and inventories] --> I[Index]
    I --> R
    R --> O[Rank candidates]
    O --> C[Expand context and verify literal text]
    C --> V[Up to three sources per page]
    V --> S[Read context or continue]
```

Fixed responses match complete questions. Greetings, help and interface
messages appear separately from document evidence. Queries such as
“hello, how much stock does CI-001 have?” still search the corpus.

Each result retains its filename, document, version, section and offsets.
Headings and tables are rendered only when their structure is verified.
Empty cells do not become zero. Large tables are read in expanded context;
their original text remains available.

## 🎬 Demo

The widget with the real engine and models over an invented internship regulation, in Spanish. Select an image to play its video.

<div align="center">
<a href="docs/assets/demo/desktop.mp4"><img alt="Desktop demo: one question, three cases, reading around the source and searching inside the document" src="docs/assets/demo/desktop.png" width="70%"></a>
<a href="docs/assets/demo/mobile.mp4"><img alt="Mobile demo: the same question, with one sheet open and the others behind it" src="docs/assets/demo/mobile.png" width="21%"></a>
</div>

Recorded with a desktop browser, not on a physical phone: timings are not representative.

## 🌐 Widget and customization

Paste this tag into your website and authorize its origin in CORS:

```html
<script src="https://assistant.your-domain.com/widget.js"
        data-api="https://assistant.your-domain.com" defer></script>
```

```bash
ipsis configure cors_origins=https://www.your-site.com
ipsis widget snippet --api https://assistant.your-domain.com
```

You can also embed it in a container with `<ipsis-chat mode="embedded"
api="..."></ipsis-chat>`. There are examples for
[HTML, Astro, Svelte, React, Angular, Python and WordPress](examples/README.md).

Choose sheets of paper, dividers or editorial margins; adjust light and dark colors,
body and heading fonts, corners, spacing and welcome text. The panel exposes
these settings under **Widget → Full style**.

```bash
ipsis widget theme list
ipsis widget theme apply forest
ipsis widget style set presentation.result_layout=cards colors.heading="#14532d"
ipsis widget style set typography.heading_family="Georgia, serif" typography.heading_size=20px
ipsis widget style set content.title="Help center"
ipsis widget theme preview --output preview.html
```

The preview uses the real widget with local sample data; it needs no service
or index. Applying a preset replaces visual settings while preserving custom
content text and extra CSS.

<table>
<tr>
<td width="50%"><img alt="Mobile widget with one source open and its passage" src="docs/assets/widget-mobile-en.png"></td>
<td width="50%"><img alt="Assistant FAQ catalog with topic selection" src="docs/assets/widget-faq-en.png"></td>
</tr>
<tr><td align="center">Reading on mobile</td><td align="center">Questions by topic</td></tr>
</table>

Six suggested questions fill the input without submitting it. **Frequently
asked questions** lets users explore topics covering search, sources,
inventories, scope, privacy, appearance, documents, service and maintenance.
The **Help** menu, opened with the "?" icon in the header, groups the guidance messages.

The ten themes, with the same sample sources:

<div align="center"><img alt="The ten built-in themes: classic, minimal, editorial, contrast, search, search_compact, ocean, forest, midnight and glass" src="docs/assets/themes.png" width="90%"></div>

| Route | Purpose |
|---|---|
| `/widget/demo.html` | Test page; enabled with `--demo` |
| `/admin/panel` | Documents, personality, themes and configuration; requires a token |
| `/config` | Language, presentation and the widget's question catalog |
| `POST /ask` | Query with `question` and `session_id`; sources or a conversational message |
| `/health`, `/ready` | Liveness and service readiness |

`ipsis serve --mode development --open` enables the test flow and prints a
temporary panel token if one is not configured. `--demo` and `--open` preserve
production mode and its access controls.

## 📏 Checking quality

**ipsis needs no golden dataset to run.**
Test representative queries against your documents: check the right source,
its ranking position, context and provenance. Corpus updates require
reindexing. `ipsis audit` verifies literal text and references; it does not
prove relevance or document truthfulness.

Test banks remain useful for catching retrieval regressions: see the
[golden set](docs/guide/golden.md). The v1 engine and its calibration were
retired; a project that still says `pipeline: v1` loads as v2.

## 📚 Documentation

| Guide | Contents |
|---|---|
| [Installation](docs/guide/installation.md) | Profiles, models, cache, OCR and Qdrant |
| [Usage](docs/guide/usage.md) | CLI, terminal and command reference |
| [V2 sources](docs/methodology/fuentes-v2.md) | Ranking, context, pagination and limits; Spanish |
| [Configuration](docs/guide/configuration.md) | Project files and precedence |
| [Widget](docs/guide/web.md) | Themes, API, accessibility and FAQ |
| [Integrations](docs/guide/integrations.md) | Web frameworks, CORS and examples |
| [Data](docs/guide/inventories.md) | Spreadsheets, JSON and databases: what is recognized, privacy and limits |
| [Audio and video](docs/guide/media.md) | Records, threshold and widget card |
| [Personality](docs/guide/personality.md) | Tones, Folio and panel |
| [Deployment](docs/guide/deployment.md) | Docker, HTTPS and operations |
| [Golden set](docs/guide/golden.md) | Question banks to evaluate retrieval |

## 🛠️ Development

```bash
git clone https://github.com/ClaudioH19/ipsis.git
cd ipsis
uv sync --locked --extra test --extra browser
uv run --locked --extra test --extra browser playwright install chromium
uv run --locked --extra test --extra browser pytest -m "not slow and not modelos"
```

Regenerate screenshots with `uv run --extra browser python
herramientas/capturas_widget.py`. CI checks contracts, the widget in Chromium
and a real wheel deployment in Docker. See [CONTRIBUTING.md](CONTRIBUTING.md)
and [CHANGELOG.md](CHANGELOG.md).

## ⚖️ License

[AGPL-3.0-only](LICENSE). Included lexical datasets and resources retain their
licenses and attribution. If you modify and serve ipsis over a network,
preserve access to your version's source code. The widget and panel include
that link.
