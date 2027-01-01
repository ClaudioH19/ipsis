# Usage

The everyday workflow of an assistant and the reference of every command.
Installation and profiles are in [installation.md](installation.md); the
server, Docker and run modes in [deployment.md](deployment.md). Every
configuration file is described in [configuration.md](configuration.md).

> The CLI speaks English by default. Set `IPSIS_LANG=es` to get every message
> in Spanish; commands and file names stay the same.

## Workflow

```text
ipsis init → ipsis models download → ipsis load → ipsis index → ipsis doctor → ipsis chat / ipsis serve
                                         ↑                                │
       added, renamed, changed or deleted documents → ipsis sync       ↓
                                                 ipsis ask / the widget on your site
```

Optional, to measure and tune:

```text
ipsis golden template → (a person fills in golden.csv) → ipsis golden import
  → ipsis evaluate
```

## What the assistant answers

The structural preparation is the default
([ADR 0009](../decisions/0009-structural-preparation-by-default.md)): `ipsis init` writes it and an existing
v2 project is migrated by its next `ipsis` command; run `ipsis index` afterwards. To keep fixed-size chunks,
set `retrieval.preparation.mode: legacy` in `config/engine.yaml`. To inspect it first in a separate project:

```bash
ipsis prepare --project /path/project --output /path/new-copy
cd /path/new-copy
ipsis index
```

`ipsis prepare --index` also builds the index during preparation. The output
folder must be new and outside the source project. The copy uses v2 and a
separate structural index; the source keeps its configuration. This variant
supports DOCX body structures, PDF, Markdown, LaTeX, plain text and XLSX/XLS/CSV/TSV/JSON/SQLite records with explicit
extraction warnings (Markdown tables stay as paragraphs; the headings and tables of a PDF are deduced when the file does not declare them). Preparation does not guarantee better answers. See
[structural preparation](../methodology/preparacion-estructural.md).

Every answer has a status, and the widget renders each one differently:

| Status | Meaning |
|---|---|
| `ok` | A direct answer. v2 does not produce it (it belonged to the retired v1 engine); the API still declares it for older clients |
| `related` | The ranked sources found for review: v2 shows them with their citation and does not claim any is the answer |
| `no_answer` | It is not in the documents. With `plan: clarification`, the question does not say what it is about ("Who approves it?" with no previous conversation) and the assistant asks for the topic |
| `conversational` | A greeting, thanks, goodbye or "what can you do?" |

The assistant never writes content: the text comes literally from your
documents, and the citations (document, section and offsets) go underneath
so anyone can check it.

## The terminal: menu and interactive mode

`ipsis help` prints every command grouped by task (Start, Documents, Ask,
Customize, Measure, Deploy and operate) with examples;
`ipsis` with no arguments does the same when its output is not a terminal. `ipsis help <command>` prints the options of one command, the same
as `ipsis <command> --help`.

`ipsis` alone (or `ipsis chat`) opens the interactive mode, in the style of
Claude Code or Codex, with Folio and the project of the folder. Typing `/`
unfolds a menu of commands with their description; `Tab` shows subcommands
and options with their help and completes paths after `/load`; arrow up
recalls history (`~/.ipsis_history`). What you type is a question; what
starts with `/` is a command:

| In `ipsis chat` | What it does |
|---|---|
| any text | Asks the engine of the project in this folder. With `conversation_memory: true`, a follow-up question is also searched with the words of the topic, which are always shown |
| a number, or `/open 2` | Opens another source of the last answer, without searching again |
| `/context`, `/context next`, `/context previous` | Reads the section of the open source, with the passage marked at the margin, and goes on with its neighbors |
| `/more` | Finds other sources for the same question; the previous ones keep their number |
| `/alone` | Searches the last question without the words it inherited |
| `/new` | Starts another conversation: the next question inherits nothing |
| `/help` | Lists the commands of the interactive mode |
| `/diagnostics on\|off` | Shows, after every answer, the stages, the rule, the candidates and the evidence (what `ipsis ask --diagnostics` prints) |
| `/reload` | Reloads the engine after changing configuration or documents |
| `/<command> …` | Any ipsis command: `/doctor`, `/load ./docs`, `/index`, `/profile show`, `/evaluate --help` |
| `/exit`, `/quit`, Ctrl+D | Leaves |

The answer reads as in the widget: one open source, with a line that says why it appeared, its literal passage and its origin, and the others by
their name. The first one is the closest to the question, not necessarily the answer.

```text
› how long is the internship?

  It may depend on your case. Which one is yours?

  1  Professional Internship I · Closest match
     Matches: internship
     … Professional Internship I lasts at least 160 hours.
     Article 15, Internship Rules

  2  Initial Internship
  3  Professional Internship II

  A number from 1 to 3 opens that source · /context reads around it · /more finds others
```

What the assistant says is in the language of the project; the help of the console, in the one of `IPSIS_LANG`. `/context` works
even with `document_reading` off: that option decides what the visitors of the widget see, not whoever has the documents. The
terminal does not show images: it says that the source has them.

The models load once, with the first question. Before running a command the
engine is closed (the local index admits one client) and it reloads with the
next question; after a command, `/more` asks to repeat the question and the conversation starts again. Like `ipsis ask --diagnostics`, it needs `ipsis serve` stopped
when the index is local.

Commands show real stages and elapsed time: file reading, passage preparation,
vector computation, or search and citation verification. When you ask, that
line disappears once the answer arrives. `Ctrl+C` cancels and lets you keep chatting;
`/exit` or Ctrl+D leave. Unclosed quotes are explained without ending the
session. Progress goes to stderr and command output to stdout; redirected
output has no animation or color codes. `ipsis --help`, `ipsis help` and
`/help` include the uv installation command, with no manual environment
creation or activation.

On Enter, `/ser --demo --open` resolves to `/serve --demo --open` and
`/widg the app search` resolves nested command names. This also works in the
shell (`ipsis ser --demo`). The console shows corrections and leaves arguments,
paths and options intact. Ambiguous names list choices without executing.

`ipsis help serve` and `ipsis serve --help` list every service option with
examples. Nested help works as `ipsis help widget theme apply`. In the
interactive terminal use `/help serve` or `/help widget theme apply`; type
`/serve ` and press Tab to see option descriptions. Help preserves the loaded
engine and does not migrate project configuration.

For spreadsheets, JSON and databases, see [data](inventories.md).
`ipsis serve` opens the themed widget at `/widget/demo.html` and enables
`/admin/panel`. The terminal prints a temporary admin token if none is
configured; production mode and widget access controls are preserved.
`--no-open` prevents browser opening, `--no-demo` disables the test page and
also suppresses opening, and `--no-admin` disables the panel. Pure greetings
and search guidance appear in a separate section with gradual typing; sources
remain complete and expandable. See [the widget guide](web.md).

## Keeping the index up to date

The catalog (`documents/catalog.yaml`) is what the index is built from, so deleting or renaming a file by hand makes
`ipsis index` fail ("No such file") and `ipsis doctor` report an error. Instead of editing the catalog, run:

```bash
ipsis sync --dry-run   # what would change, touching nothing
ipsis sync             # update the catalog and rebuild the index
ipsis sync --prune     # ... and delete the older index versions
```

It compares the folder with the catalog: **new** files are added; a **renamed** file (same content) keeps its `doc_id`, title
and version; a file whose content **changed** is picked up; a file that is **gone** is retired (`active: false`; if it comes
back it is reactivated); exact duplicates are not added twice; files inside subfolders are reported and ignored (the catalog
keeps file names only). It also rebuilds the index when the catalog is up to date but the index is not, for example after
`ipsis load` or an upload from the admin panel.

With the structural preparation an existing index is never overwritten. `sync`, `index`, `ipsis serve <folder>` and the panel build
the new one as the next `collection_version`, and the project switches to it only when it is complete: if something fails, it keeps
using the previous one. Each rebuild leaves the previous version on disk, for rollback; `ipsis sync --prune` deletes them. If
`ipsis serve` is running on the same local index, stop it first, or reindex from the panel.

## Command reference

### Project

| Command | What it does |
|---|---|
| `ipsis init [--profile light\|medium] [--language en] [--assistant-name N] [--domain-description D] [--force]` | Creates `config/` and `documents/`. The language defaults to `en` (or `es` with `IPSIS_LANG=es`). Without `--force` it never overwrites an existing project |
| `ipsis configure key=value …` | Edits `assistant.yaml`: `assistant_name`, `domain_description`, `language`, `profile`, `cors_origins`, `widget_keys` (lists separated by commas) and `query_log.enabled` (true or false) |
| `ipsis profile show` | Active profile, models, p95 budget and whether the index fits it |
| `ipsis profile set <profile>` | Changes the profile. It tells you when to reindex |
| `ipsis snapshot-config [--output PATH]` | Writes the effective configuration with every default resolved |

### Models

| Command | What it does |
|---|---|
| `ipsis models list` | Models of the active profile: license, ONNX file for your CPU and whether they are cached |
| `ipsis models download [--profile P]` | Downloads whatever is missing to the global cache. With `--profile` it prepares another profile without activating it |
| `ipsis models verify` | Checks that the files are complete and runs a minimal inference per model. It never downloads |
| `ipsis models export <hf_id> [--int8]` | Development only, with the `[export]` extra: converts a model to ONNX in `exported/` |

### Corpus

| Command | What it does |
|---|---|
| `ipsis load <file\|folder> [--database VARIABLE] [--include COLUMN] [--exclude TABLE]` | Copies the documents (PDF with text, DOCX, MD, LaTeX, TXT, XLSX, XLS, CSV, TSV, JSON, SQLite) to `documents/` and catalogs them. With `--database`, copies the tables of the database whose address is in that environment variable: see [Data](inventories.md). A file with the same name as one already loaded but different content is added separately: to retire the old one, set `active: false` in `documents/catalog.yaml` |
| `ipsis index [--corpus FOLDER]` | Rebuilds the whole index. Run it after a profile change that asks for it (for document changes, `ipsis sync` is simpler). The previous index is kept until `ipsis sync --prune` |
| `ipsis sync [--dry-run] [--no-index] [--force] [--prune]` | Brings the catalog and the index up to date with the `documents/` folder (new, renamed, changed and deleted files) and rebuilds the index. See [Keeping the index up to date](#keeping-the-index-up-to-date) |

### Asking

| Command | What it does |
|---|---|
| `ipsis serve [folder] [--host H] [--port P] [--reindex] [--mode production\|development] [--demo\|--no-demo] [--open\|--no-open] [--admin\|--no-admin]` | Starts the API, opens the widget and enables the configuration panel by default. Given a document folder, prepares a private project in `.ipsis-project/`. Reuses `IPSIS_ADMIN_TOKEN` or prints a temporary token for this run; `--no-admin` disables the panel. See [deployment.md](deployment.md#run-modes-development-and-production) |
| `ipsis chat [--diagnostics]` | Interactive mode: questions and `/commands` (see above) |
| `ipsis ask "<question>" [--url URL] [--timeout S]` | Asks the running service and shows every source, each one with its passage |
| `ipsis ask "<question>" --diagnostics` | Runs the engine locally, without the service, and also shows each stage with its latency, the typos and synonyms applied, the evidence and the candidates with their place in each stage. With local Qdrant, stop `ipsis serve` first |

### Operations

| Command | What it does |
|---|---|
| `ipsis doctor` | Read-only diagnosis: configuration, profile, language, stemmer, models, index, golden set, CORS, personality and mode. Every error comes with its action. Exits with 0 when there are no errors |
| `ipsis audit [--from DATE] [--to DATE]` / `ipsis audit --trace ID` | Reviews the query log: statuses, rules, tones and whether every piece of evidence is still literal in the corpus. With `--from`/`--to` (`YYYY-MM-DD` or ISO 8601, UTC by default, inclusive) it only counts that range. `--trace` shows an original query and its steps by `consulta_id`, without running it or accessing the corpus. Turn the log on with `ipsis configure query_log.enabled=true` |

### Personality

Details in [personality.md](personality.md). Presentation only: it never
requires reindexing.

| Command | What it does |
|---|---|
| `ipsis personality show` | Active tone, variety and avatar (placement, size, gaze, colors, events with a fallback) |
| `ipsis personality validate` | Checks `personality.yaml`, your own templates and the avatar. Exits with 1 on errors |
| `ipsis personality tone list` | Tones for the project language, with an example of each |
| `ipsis personality tone apply <tone>` | Activates `cordial`, `formal`, `serious`, `upbeat`, `friendly`, `empathetic` or `direct` |
| `ipsis personality tone try [--tone T] [--situation S]` | Prints the variants with the project variables filled in |
| `ipsis personality avatar list` | Included and imported avatars |
| `ipsis personality avatar import <file.avatar.json> [--name N]` | Validates an avatar exported from the Studio and copies it to `config/avatars/` |
| `ipsis personality avatar apply <name>` | Uses that avatar in the widget |
| `ipsis personality avatar events` | Which animation or expression each event triggers, and which ones use a fallback |
| `ipsis personality avatar assign <event> <key>` | Assigns one of the avatar's keys to an event |
| `ipsis personality avatar colors [--body #rrggbb] [--eyes #rrggbb]` | Avatar colors, without modifying its file |

No terminal needed: the `/admin/panel` does the same with forms and a live
preview of the widget. It needs `IPSIS_ADMIN_TOKEN`; see
[personality.md](personality.md#admin-panel-adminpanel).

### Golden set and evaluation

Details in [golden.md](golden.md).

| Command | What it does |
|---|---|
| `ipsis golden template [--n 40] [--force]` | Generates `golden/golden.csv` and `golden/README.txt` from your documents |
| `ipsis golden import <file>` | Validates the CSV, JSONL or SQuAD 2.0 file, locates the answers, splits dev and test, and writes `golden/bank/` |
| `ipsis golden validate` | Checks the bank against the current corpus |
| `ipsis golden export --format squad2\|csv [--output PATH]` | Exports the bank |
| `ipsis evaluate [--bank MANIFEST] [--output PATH]` | In which place the right source of each question comes, and how long it takes |
| `ipsis compare <a.json> <b.json> [--output PATH]` | Compares two reports from `ipsis evaluate` |
| `ipsis benchmark --bank M [--bank M2…] [--profiles …] [--latency-only] [--repetitions N] [--output DIR]` | Compares profiles: place of the right source, latency, budget and cost |

### Widget

Details in [web.md](web.md).

| Command | What it does |
|---|---|
| `ipsis widget theme list` | Available visual presets |
| `ipsis widget theme apply <preset> [--path PATH]` | Applies a preset to `config/styles.yaml` |
| `ipsis widget theme preview [--path PATH] [--output PATH]` | Generates an HTML file to look at the theme |
| `ipsis widget style show [--section S]` | Every style value: `presentation`, `placement`, `colors`, `dark_colors`, `typography`, `shape`, `shadows` and `animations` |
| `ipsis widget style set section.key=value …` | Changes one or more values (e.g. `colors.accent=#0ea5e9 shape.panel_radius=10px`). It rejects unknown keys and dangerous CSS characters; if anything fails, nothing is written |
| `ipsis widget export <folder> [--api URL] [--position P]` | Exports `widget.js`, `snippet.html`, the avatar engine (`avatar.js` and its licenses) and the active avatar definition, to serve them elsewhere. `P`: `bottom-right`, `bottom-left`, `top-right`, `top-left` or `embedded` |
| `ipsis widget snippet [--api URL] [--component] [--key K]` | Prints the code to paste into your site, following `styles.yaml::placement` |

### Deployment

| Command | What it does |
|---|---|
| `ipsis deploy prepare [--target D] [--domain DOM] [--wheel W] [--force]` | Generates in `dist/` everything a server needs: project, index, `Dockerfile`, `docker-compose.yml` with optional Caddy and `DEPLOY.md`. See [deployment.md](deployment.md) |

## Environment variables

V2 is the only engine: it routes queries to ranked sources for review. (The
v1 engine was retired; `pipeline: v1` in `config/engine.yaml` loads as v2.)
It publishes up to three source dropdowns per page with literal neighboring
context and a button to continue searching, and
keeps QA disabled by default. Reranking is progressive, with a 2500 ms work
budget; pending candidates remain available for continuation. See [ranked sources](../methodology/fuentes-v2.md)
for budgets, API fields and the retired council migration.
Use `ipsis widget theme apply search` (or `search_compact`) for visible
source titles and excerpts, a top search field and expandable context.

| Variable | Effect |
|---|---|
| `IPSIS_LANG` | `es` for Spanish messages (CLI and admin panel); English otherwise |
| `IPSIS_MODELS_DIR` | Folder of the global model cache |
| `HF_HUB_OFFLINE=1` | Never use the network |
| `IPSIS_ONNX_THREADS` | onnxruntime threads |
| `QDRANT_MODE`, `QDRANT_URL` | Qdrant `local` or `server` |
| `IPSIS_MODE`, `IPSIS_ADMIN_TOKEN`, `IPSIS_TRUSTED_PROXY`, `IPSIS_ADMIN_IPS`, `IPSIS_DOCS`, `IPSIS_DEMO`, `IPSIS_SOURCE_URL` | Run mode and `/admin`; see [deployment.md](deployment.md) |

## Troubleshooting

| Symptom | What to do |
|---|---|
| "already accessed" while indexing or diagnosing | Local Qdrant is locked by `ipsis serve`: stop the service or run Qdrant in server mode |
| `ipsis doctor` says models are missing | `ipsis models download` |
| Incompatible index after changing profile | `ipsis index` |
| The documents changed | `ipsis sync` (`ipsis doctor` detects it) |
| The sections of a PDF are wrong or missing | They are deduced when the file does not declare them. Export it again from Word or LibreOffice with its heading styles ("create bookmarks" or "tagged PDF"), or load the DOCX |
| The browser blocks the widget | Add the exact origin of the site with `ipsis configure cors_origins=https://…` |
| The widget shows an icon instead of the avatar | Your site's CSP does not allow `'unsafe-eval'` (the avatar engine needs it), or the avatar is invalid: `ipsis personality validate`. The chat works anyway |
| `/ready` answers 503 | Read `project.blocking`: it brings the failing check and the command that fixes it (the same as `ipsis doctor`) |
