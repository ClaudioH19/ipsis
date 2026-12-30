# Umbral del carril multimedia

Desde qué parecido se muestra una ficha de audio o video junto a las fuentes ([ADR 0011](../decisions/0011-media-records-in-a-separate-lane.md)).
Lo generó `herramientas/evaluacion/carril_multimedia.py` sobre `tests/datos/banco_multimedia`, que es sintético: las cifras son optimistas.

Objetivo: fichas mostradas sin corresponder ≤ 5% (54 preguntas en `dev`, 36 en `test`; coseno denso `intfloat/multilingual-e5-small`).

## Recomendado: `min_score` 0.874 (cero fichas sin corresponder en `dev`)

| Conjunto | Fichas sin corresponder | Wilson 95 % sup. | Cobertura | Ficha equivocada | Capítulo correcto |
|---|---|---|---|---|---|
| dev | 0/36 (0.0%; 0 mismo tema, 0 fuera) | 9.6% | 14/18 (77.8%) | 0 | 4/4 |
| test | 1/24 (4.2%; 1 mismo tema, 0 fuera) | 20.2% | 11/12 (91.7%) | 0 | 4/5 |
| informales | 0/6 (0.0%; 0 mismo tema, 0 fuera) | 39.0% | 2/4 (50.0%) | 0 | 1/2 |
| sin informales | 1/54 (1.8%; 1 mismo tema, 0 fuera) | 9.8% | 23/26 (88.5%) | 0 | 7/7 |

## Menor umbral que cumple el objetivo en `dev`: 0.8572

| Conjunto | Fichas sin corresponder | Wilson 95 % sup. | Cobertura | Ficha equivocada | Capítulo correcto |
|---|---|---|---|---|---|
| dev | 1/36 (2.8%; 1 mismo tema, 0 fuera) | 14.2% | 17/18 (94.4%) | 0 | 4/6 |
| test | 3/24 (12.5%; 2 mismo tema, 1 fuera) | 31.0% | 12/12 (100.0%) | 0 | 4/5 |
| informales | 1/6 (16.7%; 1 mismo tema, 0 fuera) | 56.4% | 4/4 (100.0%) | 0 | 1/3 |
| sin informales | 3/54 (5.6%; 2 mismo tema, 1 fuera) | 15.1% | 25/26 (96.2%) | 0 | 7/8 |

## Curva en `dev`

| τ | Sin corresponder | Cobertura | Equivocada |
|---|---|---|---|
| 0.7346 | 36/36 (100.0%) | 18/18 (100.0%) | 0 |
| 0.7597 | 34/36 (94.4%) | 18/18 (100.0%) | 0 |
| 0.764 | 32/36 (88.9%) | 18/18 (100.0%) | 0 |
| 0.7715 | 31/36 (86.1%) | 18/18 (100.0%) | 0 |
| 0.7816 | 29/36 (80.6%) | 18/18 (100.0%) | 0 |
| 0.7859 | 27/36 (75.0%) | 18/18 (100.0%) | 0 |
| 0.7953 | 25/36 (69.4%) | 18/18 (100.0%) | 0 |
| 0.7977 | 23/36 (63.9%) | 18/18 (100.0%) | 0 |
| 0.8011 | 21/36 (58.3%) | 18/18 (100.0%) | 0 |
| 0.8051 | 20/36 (55.6%) | 18/18 (100.0%) | 0 |
| 0.8106 | 18/36 (50.0%) | 18/18 (100.0%) | 0 |
| 0.8113 | 16/36 (44.4%) | 18/18 (100.0%) | 0 |
| 0.8146 | 14/36 (38.9%) | 18/18 (100.0%) | 0 |
| 0.8209 | 12/36 (33.3%) | 18/18 (100.0%) | 0 |
| 0.8267 | 10/36 (27.8%) | 18/18 (100.0%) | 0 |
| 0.832 | 9/36 (25.0%) | 18/18 (100.0%) | 0 |
| 0.8344 | 7/36 (19.4%) | 18/18 (100.0%) | 0 |
| 0.8378 | 5/36 (13.9%) | 18/18 (100.0%) | 0 |
| 0.8417 | 4/36 (11.1%) | 17/18 (94.4%) | 0 |
| 0.8564 | 2/36 (5.6%) | 17/18 (94.4%) | 0 |
| 0.8575 | 1/36 (2.8%) | 16/18 (88.9%) | 0 |
| 0.8705 | 1/36 (2.8%) | 15/18 (83.3%) | 0 |
| 0.8771 | 0/36 (0.0%) | 14/18 (77.8%) | 0 |
| 0.8865 | 0/36 (0.0%) | 12/18 (66.7%) | 0 |
| 0.8948 | 0/36 (0.0%) | 10/18 (55.6%) | 0 |
| 0.8963 | 0/36 (0.0%) | 8/18 (44.4%) | 0 |
| 0.8972 | 0/36 (0.0%) | 6/18 (33.3%) | 0 |
| 0.8979 | 0/36 (0.0%) | 5/18 (27.8%) | 0 |
| 0.9057 | 0/36 (0.0%) | 3/18 (16.7%) | 0 |
| 0.9182 | 0/36 (0.0%) | 1/18 (5.6%) | 0 |

Latencia de la búsqueda del carril: p50 10.7 ms, p95 14.3 ms (90 consultas, modelo ya cargado).
