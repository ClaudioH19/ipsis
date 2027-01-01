# Configuration reference

## Project files

`ipsis init` creates the project folder. Everything is readable YAML you can
keep under version control, except `.ipsis/`, which is generated.

```text
my-assistant/
├── config/
│   ├── assistant.yaml      # identity, language, profile, CORS, widget keys and query log
│   ├── engine.yaml         # retrieval, components, Qdrant, limits and profile overrides
│   ├── styles.yaml         # widget theme and placement
│   ├── personality.yaml    # answer tone and avatar
│   ├── domain.yaml         # optional: your own domain rules and categories
│   ├── language.yaml       # optional: overridden texts of the language pack
│   └── avatars/            # imported avatars (.avatar.json)
├── documents/              # source files + catalog.yaml
├── golden/                 # golden.csv, the versioned bank/ and reports/
└── .ipsis/                 # generated: index/ (Qdrant, statistics, manifest) and logs/
```

| File | Edited with | Details |
|---|---|---|
| `assistant.yaml` | `ipsis configure key=value` | this guide |
| `engine.yaml` | by hand | this guide |
| `styles.yaml` | `ipsis widget theme`, `ipsis widget style`, `/admin` panel | [web.md](web.md) |
| `personality.yaml` | `ipsis personality`, `/admin` panel | [personality.md](personality.md) |

### `assistant.yaml`

```yaml
config_version: 8
assistant_name: "Support assistant"
domain_description: "the product manuals"
language: en              # ISO 639 code: es, en, pt, pt-br...
profile: medium           # light | medium
cors_origins: []          # origins allowed to embed the widget
widget_keys: []           # optional public keys for the widget
query_log:
  enabled: false          # .ipsis/logs/queries.jsonl, for `ipsis audit`
document_reading: true    # read around and search the document; publishes its full text (if missing: false)
document_images: true     # show the images of the documents next to their passage (if missing: false)
conversation_memory: false  # let "and abroad?" remember what you were talking about
```

## Versioning

`assistant.yaml` and `engine.yaml` declare `config_version`. The current
version is `8`.

- Any `ipsis` command migrates an older project when it starts: files without
  `config_version` count as version 0 and move up step by step.
- Validation rejects unknown keys and a version newer than the supported one.

| Version | What changed |
|---|---|
| 2 | The reranker is chosen only with `components.reranker` |
| 3 | `domain.yaml` replaces domain profiles; `profile` becomes the installation profile (v2 projects end up on `light`); no torch; `.cache/` moves to `.ipsis/` |
| 4 | The `cascade_v1` policy of the v1 engine (retired) replaces the previous one; thresholds move to the profile and to `calibration.yaml` |
| 5 | Folders, files, keys and values in English (`config/`, `documents/`, `assistant.yaml`, `assistant_name`…). Projects created with Spanish names are moved and rewritten automatically, keeping their comments |
| 6 | `engine.yaml` without `pipeline` selects `pipeline: v2` (an explicit `pipeline: v1` was kept until the v1 engine was retired: now it loads as v2) |
| 7 | The `v2.council` experiment is removed from `engine.yaml`; the other v2 budgets are kept |
| 8 | v2 projects that had not chosen a preparation move to the structural one (`retrieval.preparation.mode: structural_v1`); run `ipsis index` to build the new index ([ADR 0009](../decisions/0009-structural-preparation-by-default.md)) |

The retirement of the v1 engine added no version: a project that still says
`pipeline: v1`, names the v1 components (`intent_classifier`, `answer_extractor`,
`response_renderer`, `abstention_policy`), keeps `rendering`, `abstention` or
`acceptance_criteria` sections, sets `profile_overrides` for the cascade, the
thresholds or the alternatives, keeps in `config/language.yaml` the fields only v1
read (`respaldo_intencion`, `pronombres_anaforicos`, `abreviaturas_informales`,
`bordes_respuesta`, the cues and examples of `intenciones`, and others), or has
`posture` in `assistant.yaml` loads
without errors: v2 runs and those keys are ignored (the first one prints a
notice). Delete them from the files when you can. The index is not rebuilt.

The validated configuration can be loaded from Python:

```python
from ipsis.configuracion.carga import cargar_dominio, cargar_proyecto

engine = cargar_proyecto()
assistant = cargar_dominio()
```

These functions return the internal names the engine uses; the files on disk
use the English names shown in this guide.

## Components

### Engine selection

New projects and configurations without a selector use v2:

```yaml
config_version: 8
pipeline: v2
```

V2 publishes ranked literal sources with continuation. See
[ranked sources](../methodology/fuentes-v2.md) for its options. The v1 engine
(answer cascade, calibration and abstention alternatives) was retired; a
configuration that still says `pipeline: v1` loads as v2 and prints a notice.

A message with several questions ("how much is the P1? and how long is the warranty?") is split, searched question by
question and answered in one group per question ([ADR 0014](../decisions/0014-several-questions-in-one-message.md)). It is
on by default and a single question is unaffected:

```yaml
v2:
  multi_question:
    enabled: true             # false: search the whole message at once
    max_questions: 3          # 2 to 6; the rest is returned as `unsearched_questions`
    results_per_question: 2   # sources per question on the first page
    split_on_interrogatives: true  # false: split on question marks only
```

What counts as an interrogative word or a link word comes from the language pack (`varias_preguntas`), not from the code;
to add a language, add those two lists to its pack.

The `components` section selects implementations by name:

```yaml
components:
  parser: builtin
  chunker: builtin
  dense_encoder: onnx
  sparse_encoder: bm25
  retriever: qdrant
  fusion: rrf
  reranker: null
  evidence_verifier: literal_offsets
```

The profile defines the reranker and the reader (`ipsis profile show`). A
`null` value turns an optional component off. An implementation can take
options with the extended form:

```yaml
components:
  fusion:
    name: rrf
    k: 60
```

The registry can be used from an integration:

```python
from ipsis.nucleo.contratos import RegistroComponentes
from ipsis.aplicacion.registro_base import registrar_componentes_base

registry = registrar_componentes_base(RegistroComponentes())
fusion = registry.crear("fusion", "rrf", k=60)
```

The base adapters never download models while registering. `onnx` opens the
model session only on first use. The Qdrant connection and the rerankers are
set up by the service, because they depend on the index, the collection and
the available resources.

### Retrieval backend

`qdrant` is the only supported backend. `retrieval.mode` chooses `dense` or
`hybrid`; both keep the same contract and need reindexing when the stored
representation changes.

## Installation profile

The active profile is in `config/assistant.yaml::profile` (`light` or
`medium`). `bm25` is a diagnostic profile of `ipsis benchmark` only and
cannot be installed.

```
ipsis profile show         # profile, models, p95 budget and index
ipsis profile set medium   # changes only assistant.yaml::profile
```

`ipsis profile set` downloads no models, indexes nothing and deletes nothing.
`profile_overrides` and the index are kept. Before writing, it validates the project's `profile_overrides`
against the target profile. Setting the active profile again does nothing.

- **light ↔ medium:** they use the same dense model (e5-small, 384), so the
  index works for both.
- **Projects with `heavy`:** that profile was removed. An `assistant.yaml`
  that names it loads as `medium`; if its index was built with another dense
  model, `ipsis profile show` marks it incompatible and asks for `ipsis index`.
  Each dense model lives in its own collection: the previous index is kept.
- **Index compatibility:** it is decided by the manifest
  (`.ipsis/index/<collection>.manifest.json`), with the dense model, the
  dimension and the payload version. It is not decided by the profile name.

## Changing configuration for deployment

Run commands in the project directory containing `config/` and `documents/`.
With local Qdrant, stop `ipsis serve` before another process opens the index.

| Setting | Command or file | Follow-up |
|---|---|---|
| Profile | `ipsis profile set medium` | Download models, check `profile show` and evaluate |
| Identity and CORS | `ipsis configure assistant_name="Support" cors_origins=https://www.your-site.com` | Restart the service |
| Query log | `ipsis configure query_log.enabled=true` | Restart; `ipsis audit` checks logged citations |
| Reading and retrieval | `config/engine.yaml`, `v2`, `profile_overrides` | Restart and evaluate |
| Chunking, dense model or index representation | `config/engine.yaml`, `retrieval` | Reindex, validate the golden set and evaluate |
| Active documents | `documents/catalog.yaml`, `active` | Reindex and validate the golden set |
| Synonyms | `config/domain.yaml`, `synonyms` | Restart and evaluate |
| Tone and avatar | `ipsis personality` or `config/personality.yaml` | Service reload; see [personality](personality.md) |
| Widget theme and placement | `ipsis widget style` or `config/styles.yaml` | See [web](web.md) |

`ipsis configure` edits supported `assistant.yaml` keys. Engine adjustments
use YAML; leave the packaged profiles intact. Add or merge this block into
`config/engine.yaml`:

```yaml
profile_overrides:
  models:
    reranker: Horizon-Labs/multilingual-reranker-small
```

`profile_overrides` replaces fields of the packaged profile: `models`
(`dense`, `reranker`, `reader`), `retrieval_mode` and the per-language
rerankers (`language_rerankers`, `language_rerank_candidates`). The reading and
ranking budgets of v2 (candidates, reranker batch, context) live in the `v2`
block of the same file. More candidates or larger windows increase work
without guaranteeing better accuracy.

Precedence is **profile → `profile_overrides`**. A project that sets
`models.reranker` keeps its own and gets neither the per-language reranker nor
its candidate count.

Before preparing a deployment:

```bash
ipsis profile show
ipsis snapshot-config --output reports/config-review.yaml
ipsis golden validate
ipsis evaluate --output reports/evaluation.json
ipsis doctor
ipsis deploy prepare --domain assistant.your-site.com
```

The snapshot records validated settings and defaults. The evaluation report says
in which place the right source of each question comes, with the settings used
([golden set](golden.md)). `doctor` and `/ready` check operation, not whether the
sources are the right ones.
In Docker, edit the deployed `config/` directory and run
`docker compose restart asistente`. Changing models requires preparing the
image and index again. Generated `DEPLOY.md` includes these instructions.

## Models

### Alternative models

Until October 2026 there was a `heavy` profile with larger models. It was
removed because no variant beat medium: with Granite-311M R2, Granite-97M R2,
Harrier-270M or EmbeddingGemma 2 as the retriever, and Horizon base/small as
the reranker, the Spanish query bank gave exactly the same 25 correct answers
as medium, and both Horizon models added an accepted error. The former
e5-base/BGE 30/8/4 configuration had fewer correct answers and more errors.
See [ADR 0003](../decisions/0003-onnx-and-profiles.md).

The models stay in the catalog so they can be tried on top of medium with a
deployment's corpus. Merge this block into `config/engine.yaml`:

```yaml
retrieval:
  model: null
profile_overrides:
  models:
    dense: ibm-granite/granite-embedding-311m-multilingual-r2
```

| Role | Supported repository |
|---|---|
| Dense | `ibm-granite/granite-embedding-311m-multilingual-r2` |
| Dense | `ibm-granite/granite-embedding-97m-multilingual-r2` |
| Dense | `onnx-community/harrier-oss-v1-270m-ONNX` |
| Dense | `onnx-community/embeddinggemma-2-ONNX` (text only) |
| Dense | `intfloat/multilingual-e5-base` |
| Reranker | `Horizon-Labs/multilingual-reranker-base` |
| Reranker | `Horizon-Labs/multilingual-reranker-small` |
| Reranker | `onnx-community/bge-reranker-v2-m3-ONNX` |

The catalog pins their revisions and declares padding, prefixes, pooling,
outputs and required external weights. Their similarity scales differ:
Granite, for example, gives cosines of 0.73–0.94 to out-of-corpus questions
too. Evaluate with the deployment's golden set before using another retriever.

Stop the service, run `ipsis models download`, `ipsis models verify`,
`ipsis index`, `ipsis profile show`, `ipsis golden validate` and `ipsis evaluate`.
Reindex whenever the dense model changes, even at the same dimension.
Overrides persist across profile switches;
remove them to use packaged defaults.
The prepared Docker image reads project overrides during model download;
rebuild it after changing models (`docker compose build --no-cache asistente`).
See [repeatable regression and candidate commands](../../herramientas/evaluacion/README.md).

ONNX models live in a global per-user cache shared by every project. The
default is `~/.cache/ipsis/models`, and `IPSIS_MODELS_DIR` changes it. It
uses the `huggingface_hub` layout. Nothing is downloaded inside the project.
With `HF_HUB_OFFLINE=1` the network is never used.

```
ipsis models list                     # models of the active profile
ipsis models download                 # downloads what the active profile is missing
ipsis models download --profile medium # prepares another profile without activating it
ipsis models verify                   # complete files and a test inference
ipsis models export org/model --int8  # development: converts to ONNX
```

- **`list`** shows, for each model of the active profile:
  - role, repository, license (and attribution, when the catalog records one)
    and parameters;
  - the ONNX file for the current CPU (x86_64 or arm64);
  - whether it is cached, and its size.

  Everything comes from the catalog (`ipsis/modelos/catalogo.py`). light uses
  only the dense model; medium also the reranker. Its reader is listed too, but
  it is loaded only with `v2.qa_highlights`.
- **`download`** fetches only what is missing. A model shared between
  profiles, such as e5-small (light and medium), is downloaded once.
  - With `--profile` it does not change the active profile, and it works
    outside a project.
  - Without `--profile` it needs a project (`ipsis init`).
  - `bm25` cannot be installed.
- **`verify`** only checks the active profile and never downloads. Per model:
  - the required files (ONNX, `tokenizer.json`, `config.json`);
  - that the onnxruntime session loads;
  - a minimal inference: a normalized vector of the expected dimension, a
    finite logit or a valid reading.

  Each model ends as `OK`, `MISSING` (action: `ipsis models download`),
  `DOES NOT LOAD` (the file is there but invalid) or `FAILS` (invalid
  inference). It exits with 0 only when all are `OK`.
- **`export`** is for development only. It needs the `[export]` extra
  (`uv sync --locked --extra export`, with `optimum-onnx` and `torch`).
  Production runs without torch.
  - It writes `exported/<org>--<model>/model.onnx` in the current folder
    and, with `--int8`, also `model_int8.onnx`, using onnxruntime's dynamic
    post-training quantization (`quantize_dynamic`).
  - It never overwrites a previous export or touches the cache.
  - It does not register the model in the catalog or the profiles: adopting
    it is a separate step.

## Language

`assistant.yaml::language` is an ISO 639 code, for example `es`, `en` or
`pt-br`. `es`, `en` and `pt` have their own pack: stemmer, stopwords,
numbers, dates, connectors, messages and interface. A regional variant
(`pt-br`, `es-cl`) uses its base language pack.

Questions are rarely written like the documents. Each pack treats informal
abbreviations and contraction pieces as function words ("q", "pa", "pra",
"vc", "u", "ur", the "t" of "don't"), and the analysis corrects typos against
the corpus vocabulary ("pasword" → "password", "covran" → "cobra", "abreel" →
"abre el", "estacio namiento" → "estacionamiento"; never a real word the corpus
lacks, such as "feriados", nor a proper noun). `ipsis ask --diagnostics` shows each correction.
See [typos](../methodology/lexical.md#typos).

Any other code works with a fallback:

- only the universal rules (numeric dates, amounts, articles);
- unstemmed terms;
- the `en` interface and tones, which you can translate with
  `config/language.yaml` (interface) and `config/personality.yaml` (tone).

`ipsis init` and `ipsis configure language=` warn about it, and
`ipsis doctor` flags it as a warning.

The language of the documents is independent from the language of the
command line (`IPSIS_LANG`): a project in Portuguese can be managed with
English or Spanish messages.

## Local synonyms

### Synonym groups

If a word of the question is not in your documents, ipsis also searches for its
synonyms that are: "salary" finds "wage". They are only added to the word
search; the question, the search by meaning and the text shown do not change.
They can change which sources come up and their order
([ADR 0017](../decisions/0017-synonyms-in-the-search.md)).

| Where they come from | Weight, if the original word counts 1 |
|---|---|
| The ones you declare in `config/domain.yaml` | 1 |
| The lists of each language (es, en, pt) | 0.5 |
| The packaged dictionaries (WordNet, thesauri and Wiktionary; es, en, pt) | 0.3, and only if two sources agree or Wiktionary gives it as a direct synonym |

Declare your own equivalences in `config/domain.yaml`, above all acronyms and
internal names, which no dictionary has:

```yaml
synonyms:
  - [PO, purchase order]
```

Project groups replace the overlapping groups of the language. Phrases match in
full, and every word of a replacement must be in the documents. There is no need
to reindex: restart the service.

`ipsis ask --diagnostics "…"` shows what was added ("Also searched for: salary →
wage"). To turn it off, add `synonym_expansion: false` to the `v2` block of
`config/engine.yaml` and restart; that also turns off the ones you declared.

`ipsis index` goes through the dictionaries once and saves the ones that are
useful for your documents in `.ipsis/index/<collection>.synonyms.json`. In a
project that was already indexed it happens on the first start, which takes a
few seconds more.

## Answer tone

What the assistant says around the document text comes from a **tone**, in
`ipsis/recursos/tonos/<language>/<tone>.yaml`: `cordial` (default),
`formal`, `serious`, `upbeat`, `friendly`, `empathetic` and `direct`. See
[personality.md](personality.md).

Each tone has 19 situations, with 7 to 12 variants each:

- engine: `greeting`, `thanks`, `farewell`, `capability`, `opening`,
  `addition`, `condition`, `exception`, `related_intro`, `missing_focus`,
  `alternatives_intro`, `no_answer` and `premise_not_found`;
- widget: `welcome`, `waiting`, `citations_hint`, `network_error`,
  `rate_limit_error` and `service_error`.

The tone **only frames the answer**: the document text goes literally and
the citations go underneath. Changing the tone does not change the status of
an answer, and needs no reindexing.

**Variety without losing reproducibility.**

- Within a conversation, the variant is chosen by session, turn and
  situation. The same sentence is never repeated in consecutive turns of a
  session.
- The same session and turn always give the same text.
- Every variant used is recorded as a template id (`cordial.no_answer.3`) in
  `ipsis ask --diagnostics` and in the query log.

To change texts for your project without touching the pack, use
`config/personality.yaml`:

```yaml
tone:
  templates:
    no_answer:
    - That is not in the team handbook.
```

Each override goes through the same rules as the packs. If it breaks one,
the engine does not start and the error says which rule failed:

- one line, up to 200 characters;
- no digits, URLs, HTML, Markdown, emojis or whole words in capitals;
- only the variables of its situation (`{term}`, `{entity}`,
  `{assistant_name}`, `{domain_description}`);
- connectors end with ":";
- none of the language's forbidden expressions.

The texts of `config/language.yaml` older than tones
(`mensajes.sin_respuesta`, `mensajes.conectores.apertura`, `interfaz.saludo`…)
still work: they are taken as tone overrides. `personality.yaml` takes
precedence over them.

## Active documents

`documents/catalog.yaml` lists what has been loaded. An entry with
`active: false` is not indexed and is left out of the golden set (run
`ipsis index` after changing it).

When `ipsis load` gets a file with the same name as one already loaded but
different content:

- it adds it as a new document (`<name>-<hash>.<ext>`) and warns about it;
- both are indexed until the old one is set to `active: false`.

A source with tables can also have `include` and `exclude` (lists of `table` or `table.column`), which decide what is
published, and `connection_env`, the environment variable with the address of the database it is copied from. `ipsis load`
writes them: see [Data](inventories.md#what-is-published).

## Diagnosis (`ipsis doctor`)

`ipsis doctor` answers whether the project can run now and, if not, which
command to run. It only diagnoses:

- it uses no network and loads no ONNX models;
- it downloads and indexes nothing;
- it writes nothing.

It checks, in this order: configuration, profile, language, stemmer, models,
index, golden set, CORS, visitors, personality and mode. The service
publishes the same diagnosis in `/ready`. Each check shows a mark:

| Mark | Meaning |
|---|---|
| `[OK]` | Ready. |
| `[WARNING]` | It works, but something optional is missing or needs attention. It does not change the exit code. |
| `[ERROR]` | It prevents or invalidates operation. It always comes with an `Action:`. |
| `[--]` | Not evaluated because it depends on a check that failed. |

The final summary counts errors and warnings and lists the actions without
repeating them. The command exits with 0 when there are no errors and with 1
otherwise. Outside a project, it asks for `ipsis init`.

- **Models:** it only checks that they are complete in the cache (ONNX,
  `tokenizer.json`, `config.json`). To test inference, use
  `ipsis models verify`.
- **Index:** its manifest is compared with the profile (model, dimension,
  payload) and with the language's stemmer. To know whether the corpus
  changed, it first compares a fingerprint of the bytes of the active
  documents, stored in the manifest: when it matches, nothing is parsed. When
  it differs, or the manifest is older and lacks it, it recomputes the exact
  hash by parsing and chunking, without models. No index and no documents is
  a warning; documents not indexed, a changed corpus or an incompatible index
  are an error whose action is `ipsis index`.
- **The golden set is optional.**
  - When missing, it is a warning.
  - A golden set whose corpus changed is also a warning, and it should not be
    used to evaluate until updated (`ipsis golden validate`).
  - A regression bank is good for evaluating.
- **Visitors:** it says whether anyone who uses the widget can read the full document (`document_reading`) and see its images
  (`document_images`), and the command to change it. It is your choice: it never counts as a warning or an error.
- **Language:**
  - A language without its own pack is a warning: the fallback applies (see
    "Language").
  - A `stemmer` unknown to snowballstemmer is an error.
  - `stemmer: null` is valid: terms stay unstemmed.

## Diagnosing a question (`ipsis ask --diagnostics`)

```
ipsis ask --diagnostics "How often should the filter be changed?"
```

It runs the question with the project engine in the same process, without
the HTTP service: the service never publishes the diagnosis. Before
measuring, it warms up the models so the latencies are those of normal
operation. It shows:

- the status and the answer;
- the rule and the reason;
- each stage with its latency in ms, and the total;
- the typos corrected against the corpus;
- the synonyms that were also searched;
- the evidence (document and offsets);
- the candidates, with their place in the search and in the reranker, if it
  runs, and the reader's probability, if it is on;
- the warnings of the run (for example, a truncated context).

With local Qdrant, stop `ipsis serve` first, because Qdrant locks the index
folder.

## Conversation memory

Off by default: each question is searched on its own. When it is on, a follow-up question is also searched with the
words of the topic you were talking about:

```bash
ipsis configure conversation_memory=true
```

After "How much is the daily allowance?", "and abroad?" is searched on its own and also with "daily allowance". The person
always sees it ("I also searched: daily allowance") and can remove it, and then the question is searched with nothing added. The
text shown is still literal; what changes is which sources come up in a follow-up question.

- **When they are added:** if the question starts as a continuation ("and", "then"…) or is very short ("for how long?"), and it
  brings no topic of its own. If it names something your documents cover elsewhere ("and where is the library?"), it starts a new
  topic and nothing is added.
- **What is added:** up to three words of the question that opened the topic, those of the previous question and the unit that was
  asked for ("hours"), if the new one does not ask something else. A number replaces the one before: "and II?" leaves "I" behind.
  Only words the person wrote and that exist in your documents (directly or through a synonym).
- **What does not move it:** asking for more sources, a greeting, an error or a question your documents do not cover.

When in doubt the rules add nothing, so some follow-up questions are searched on their own. How it was measured, and the results,
are in [ADR 0019](../decisions/0019-conversation-memory-in-v2.md).

The limits go in `engine.yaml`:

```yaml
conversation:
  expiry_minutes: 30     # forgotten after 30 minutes without questions
  max_sessions: 1024     # at most this many conversations at a time
```

The memory lives in the service process: each worker has its own and it is lost on restart. It keeps words of the questions
and, if the person opens a source, the words of that source to recognize what they are still talking about; never answers.
`ipsis ask --diagnostics` remembers nothing, because it asks a single question; to try it in the terminal use `ipsis chat`.

Language packs have the markers (`seguimiento`) and distinguish `genericas` (support verbs, units and question quantifiers such
as `time/tiempo/tempo`, `often`, `quantos`) from `genericas_memoria` (ignored only by the memory). `de_apoyo` are the everyday words that are not cited when saying why a source
appeared ("lasts", "need"; [ADR 0021](../decisions/0021-say-why-a-source-appeared.md)). The four lists can be
overridden in `config/language.yaml`.

## Query log and audit (`ipsis audit`)

The service can store one JSON line per query in
`.ipsis/logs/queries.jsonl`. It is off by default, for privacy:

```
ipsis configure query_log.enabled=true   # and restart 'ipsis serve'
ipsis audit
ipsis audit --from 2026-10-01 --to 2026-10-31
ipsis audit --trace <consulta_id>
```

- **What it stores (version 2):** a random `consulta_id`, UTC date, duration,
  question, complete answer, output contract and diagnostic: status, rule,
  reason, evidence (document, offsets and text) and warnings. It does not store the session identifier
  or IP; questions and document text are retained.
- **Execution trace:** `traza` contains ordered events with timings and
  status. Each stage records its inputs and outputs: corrected or interpreted
  question, intent, signals, candidates, discarded candidates, evidence and
  decision. Skipped stages include reasons, as do early exits and admission
  or saturation. Every actual retrieval (main or spelling variant)
  preserves question, limit, filter, mode and candidates with text, offsets
  and scores. The reranker and reader record the exact questions and passages
  they received and their outputs, including sentence reranking before
  semantic reading.
- **Execution context:** the project motor trace preserves Ipsis version,
  components, effective profile, models, corpus and lexicon hashes
  and a configuration fingerprint. It does not dump service tokens or keys.
  Hashes identify the environment; they do not archive the entire corpus or
  guarantee exact replay.
- **Who writes it:** only the service's `POST /ask`. `ipsis ask
  --diagnostics`, `ipsis evaluate` and `ipsis benchmark` do not write. If
  writing fails, the answer is not affected; a warning goes to the service
  log. Execution failures also produce an entry with `estado: error`, exception
  type and partial trace; internal exception messages are omitted. Concurrent
  requests have separate traces.
- **Inspect a case:** take the `consulta_id` from a JSONL line and run
  `ipsis audit --trace <consulta_id>`. It returns the original record as JSON
  without models, searches or corpus access; date filters cannot be combined
  with this option. Older version 1 records remain supported by `ipsis audit`.
- **What `ipsis audit` checks:** it counts queries by status, rule and tone,
  and verifies that the text of each piece of evidence and each span is
  still at those offsets of the current corpus.
  - Possible problems: `altered`, `altered_span`, `missing_document` (the
    document was retired) or `out_of_range`.
  - `--from` and `--to` (a date or ISO 8601, UTC by default, inclusive) limit
    the range; lines without a date are excluded and reported.
  - It exits with 0 when everything matches and with 1 when there are
    problems, unreadable lines or no log.
  - It uses no models and no index.

The trace documents observable steps and explicit system decisions, not a
model's internal reasoning. It lets you audit what happened; the literalness
checked by `ipsis audit` does not establish answer correctness or completeness.
Review real cases and turn failures into regression bank cases. The local
JSONL is editable, without automatic rotation or tamper protection; manage
its access and retention alongside the corpus when enabling logging.

## Widget presentation

`config/styles.yaml` accepts a `preset` and options independent from the
documents:

```yaml
preset: editorial
presentation:
  density: comfortable
  result_layout: editorial # cards | lines | editorial
  text_align: justify      # justify | start (document passages)
```

`presentation.citations` and `show_status_label`, the colors `warning` and
`warning_border`, `shape.bubble_radius` and `animations.bubble_duration` and
`pulse_duration` belonged to the single answer of the retired v1 engine: a file
that still has them is valid, and they change nothing in the widget.

Presets are managed with `ipsis widget theme`, and each value with
`ipsis widget style show|set` (for example
`ipsis widget style set colors.accent=#0ea5e9`), or from the `/admin/panel`
(Widget tab, "Full style"). `/config` exposes these values for the widget to
apply them and accepts no writes; changes over HTTP go through `/admin`,
with a token (see [personality.md](personality.md)). The public widget key
authorizes questions and cannot be used to administer.

## Effective snapshot

To get a copy of the configuration with every default and value resolved:

```bash
ipsis snapshot-config
ipsis snapshot-config --output .ipsis/production-config.yaml
```

It is also available from Python:

```python
from ipsis.configuracion.carga import configuracion_efectiva

snapshot = configuracion_efectiva()
```

The snapshot contains `engine`, `assistant`, `personality`, `config_version`
and `snapshot_version`. It contains no derived secrets.
