# Contributing

Thanks for wanting to improve ipsis! This guide sums up how to work in the
repository. Before proposing a large change, open an issue to discuss it.
Issues and pull requests are welcome in English or Spanish.

## Non-negotiable principles

- **Nothing generative.** Every statement is a literal span of the
  document; the only additions are fixed, reviewed templates
  ([ADR 0001](docs/decisions/0001-non-generative-answers.md)).
- **No training.** No fine-tuning and no learned weights.
- **Abstaining beats being wrong.** A change that raises coverage at the
  cost of false `ok` answers is not accepted.
- **No texts in Python.** ipsis works in Spanish only
  ([ADR 0022](docs/decisions/0022-spanish-only.md)), and its words, patterns
  and messages go in `ipsis/recursos/idiomas/es.yaml`, `ipsis/recursos/tonos/es/`
  and the catalog of the CLI and the panel, `ipsis/recursos/mensajes/es.yaml`.
- **Layers in one direction only.** `tests/test_arquitectura.py` checks it
  (see the [architecture](docs/architecture.md)).

## Set up the environment

```bash
git clone https://github.com/ClaudioH19/ipsis.git
cd ipsis
uv sync --locked --extra test --extra browser
uv run --locked --extra test --extra browser playwright install chromium
```

## Tests

```bash
uv run --locked --extra test --extra browser pytest -m "not slow and not browser"   # fast (seconds)
uv run --locked --extra test --extra browser pytest -m browser                      # widget and panel in Chromium
uv run --locked --extra test --extra browser pytest                                 # everything; the slow ones download or use real models
```

- A test lives in the folder of the module it tests (`tests/<layer>/`).
- The engine stages are tested with in-memory doubles, without models.
- If a change alters answers on purpose, regenerate the characterization
  and explain why in the commit.
- Run the tests on Python 3.11 or 3.12 before opening the pull request: the
  regression workflow in `.github/workflows/` uses the same uv lockfile.

## The avatar engine

`ipsis/servicio/estaticos/avatar.js` is generated; it is not edited by hand:

```bash
cd herramientas/avatar
npm ci && npm run construir    # or npm run verificar to check the sha256
```

See [herramientas/avatar/LEEME.md](herramientas/avatar/LEEME.md).

## Style

- Internal identifiers, code comments and every text a user reads are in
  Spanish; comments explain the why. The names a user types (commands, files,
  keys, API) are in English.
- A new message goes in the catalog; `tests/cli/test_mensajes.py` checks that
  the code only uses keys that exist.
- Actionable error messages: they say which command to run.
- A new technique needs its [methodology note](docs/methodology/README.md),
  and an architecture decision its ADR in `docs/decisions/`.
- Update the matching guide in `docs/guide/` (and its Spanish version in
  `docs/es/guia/`) and the `CHANGELOG.md`, in the same commit. See
  [Documentation follows the code](#documentation-follows-the-code).

## Documentation follows the code

Some values live in code and are copied by hand into the READMEs and guides.
When the two disagree, the documentation is corrected, not the code. The
sources of truth are:

- the standard models: `ipsis/recursos/perfiles/medium.yaml`;
- the configuration version: `CONFIG_VERSION` in `ipsis/configuracion/esquemas.py`;
- the supported formats: `EXTENSIONES_SOPORTADAS` in `ipsis/ingesta/parsear.py`;
- the package version: `pyproject.toml`.

`tests/test_documentacion.py` compares them with the documentation and fails on
the first drift:

- `test_cada_comando_aparece_en_la_guia_de_uso` and
  `test_la_tabla_de_comandos_no_repite_filas`: every command is in both usage
  guides, once;
- `test_los_enlaces_relativos_de_la_documentacion_existen`: no broken link;
- `test_la_documentacion_nombra_los_modelos_vigentes`: the READMEs and the
  installation guides name the standard models;
- `test_ejemplos_usan_la_config_version_vigente` and
  `test_la_guia_de_configuracion_describe_la_version_vigente`: examples, the
  stated version and the version table reach `CONFIG_VERSION`;
- `test_formatos_soportados_en_los_readme` and
  `test_la_fila_de_ipsis_load_lista_todos_los_formatos`: every supported format
  is named;
- `test_guias_en_y_es_tienen_las_mismas_secciones`: each guide in `docs/guide/`
  has its Spanish twin with the same `##` sections;
- `test_badge_de_version_coincide_con_pyproject`: the README badges show the
  released version.

A model or format that the tests cannot name yet is added to `ALIAS_DE_MODELOS`
or `NOMBRE_DE_FORMATO` in that file.

Documentation describes what exists. When a technique is removed, its note, its
measurements and its images go in the same commit: the git history keeps them.
A decision that still matters stays in its ADR, and an idea that was measured and
discarded, in one line of [the methodology index](docs/methodology/README.md#measured-and-discarded).
A plan is deleted when it is finished or dropped.

## Pull requests

1. One branch per change, with small commits and descriptive messages.
2. The fast and browser tests green.
3. Fill in the PR template: what changes, how it was tested and whether it
   affects answers, indexes or the configuration (`config_version`).

By contributing you agree to publish your contribution under the
[AGPL-3.0](LICENSE) license and the [code of conduct](CODE_OF_CONDUCT.md).
