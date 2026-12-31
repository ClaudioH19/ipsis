# Medir la búsqueda

Herramientas para desarrollar ipsis. Usan los modelos de la caché (`IPSIS_MODELS_DIR`) y trabajan en proyectos temporales: no tocan
ningún índice. Los bancos y sus reglas están en [bancos y métricas](../../docs/methodology/evaluation.md).

| Script | Qué responde |
|---|---|
| `ranking_pasajes.py` | ¿En qué lugar sale la fuente correcta? **Es la medición principal** |
| `general.py` | ¿Se leen y consultan todos los formatos, bien y mal hechos? ¿Cuánto tarda cada perfil? |
| `tokens_fragmentos.py` | ¿Cuántos fragmentos no caben en los modelos? |
| `carril_multimedia.py` | ¿Desde qué parecido mostrar un audio o video? |
| `forma_resultados.py` | ¿Qué forma tiene cada página de resultados? |
| `puntuar_fuera.py` | ¿Vale la pena integrar otro reranker? |
| `auditar_v2.py` | ¿Qué cambia sin el reranker, con otro presupuesto u otro modelo? |
| `construir_general.py`, `copias.py` | Construir el corpus de `general.py` y copiar proyectos |

## Orden de las fuentes

`ranking_pasajes.py` mide, sobre un banco con evidencias (`tests/datos/banco_pasajes`), en qué posición aparece la primera
fuente correcta tras la búsqueda híbrida y en el orden que se publica, con hit@1/3/5, MRR y latencia por perfil. Admite cambiar
una opción por corrida (`--preparacion`, `--estrategia`, `--con-cabecera`, `--reranker-max-tokens`, `--modelo-denso`) y
comparar con otra corrida. `--estrategia` y `--con-cabecera` solo tienen efecto con `--preparacion legacy`.

```bash
python herramientas/evaluacion/ranking_pasajes.py tests/datos/banco_pasajes/es/manifiesto.json \
    --perfil light --perfil medium --salida /tmp/antes
```

```bash
python herramientas/evaluacion/ranking_pasajes.py tests/datos/banco_pasajes/es/manifiesto.json \
    --perfil light --perfil medium --salida /tmp/despues --comparar /tmp/antes/ranking.json
```

Lo medido hasta ahora está en [precisión desde la ingesta](../../docs/methodology/precision-ingesta.md).

## Formatos, perfiles y latencia

```bash
python herramientas/evaluacion/general.py --download
```

Ejecuta `light` y `medium` sobre 84 preguntas: cuatro temas, cuatro formatos (Markdown, PDF digital, DOCX y texto) y tres
calidades de documento con los mismos hechos. Comprueba que todo se indexa y se consulta sin fallos, y mide la latencia. Deja los
informes en `.cache/regresion-general/`. Sin `--download` exige los modelos en la caché.

También dice en qué lugar sale la fuente correcta, con las medidas de `ipsis evaluate`. Son solo 12 preguntas con respuesta por
calidad: sirve para notar que algo se rompió, no para comparar órdenes. Para eso está `ranking_pasajes.py`.

- `--baseline informe.json` compara con el `general.json` de otra corrida, y falla si una fuente deja de salir entre las primeras o si el p95 sube más de un 25 %
  en el mismo equipo. `--strict` exige el presupuesto de latencia de cada perfil.
- `--variants all` mide los modelos alternativos de `ipsis/configuracion/variantes_modelos.py`. Vienen del antiguo perfil `heavy`,
  retirado porque ninguno superó a `medium` ([ADR 0003](../../docs/decisions/0003-onnx-and-profiles.md)).
- `--extra-bank` añade otro banco y `--qualities none` deja solo los añadidos.

La suite de pytest ejecuta esta misma medición (`tests/evaluacion/test_general_regresion.py`, marca `slow`) si los modelos están
disponibles, y el workflow manual `regresion-general.yml`, en GitHub. `construir_general.py --output DIRECTORIO_NUEVO` construye
otro corpus sin tocar el congelado. Los PDF son digitales: no dice nada de escaneos, tablas complejas ni archivos dañados.

## Longitud en tokens

`tokens_fragmentos.py` mide, con los tokenizadores reales, cuántos fragmentos se truncan y en cuántos casos la evidencia queda
después del corte del reranker.

```bash
python herramientas/evaluacion/tokens_fragmentos.py --perfil medium --idioma es --salida tokens_es
```

## Probar sin una etapa

`auditar_v2.py` prueba presupuestos, ausencia de reranking y de corrección, y otro reranker, en copias de un índice estructural.
Memoiza inferencias: sus tiempos no son los del servicio.
