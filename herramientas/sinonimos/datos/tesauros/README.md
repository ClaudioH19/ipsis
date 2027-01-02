# Original del tesauro complementario

Descarga fijada de LibreOffice, commit
`32b006a2c22a4ac7e8ed3f03346f7b3d85a970a4`, preparada el 2026-10-06.

El `.dat.gz` es una compresión sin pérdida del archivo original.
Los hashes de `fuentes.json` corresponden a los bytes descomprimidos;
`manifest.json` registra además tamaño y hash de cada archivo almacenado.
Los avisos de cada fuente se conservan sin modificaciones. No se cambia
su licencia por almacenarlos junto al código AGPL.

Su codificación es ISO8859-1. No editar el original. Revisar las filas y etiquetas en `*.thesaurus.tsv`; cambiar
el extractor para producir nuevas vistas reproducibles.

Desde la raíz, `python herramientas/sinonimos/construir.py --check`
verifica la reconstrucción offline. El procedimiento completo está en
[README.md](../../README.md).
