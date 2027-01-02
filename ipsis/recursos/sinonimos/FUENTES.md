# Fuentes de los sinónimos

Archivos derivados; cada fuente conserva sus propios avisos y licencia.

Conversión: pertenencia a synsets, normalización NFC y filtros de palabras, sentidos y tamaño.
Cada *.lexicon.tsv conserva todos los lemas y sentidos originales, sin esos filtros.
Los TSV WordNet omiten definiciones; las vistas de diccionario conservan glosas para revisión offline.
No se convierten flexiones ni relaciones semánticas distintas de sinonimia en equivalencias.

## es: Multilingual Central Repository (Spanish), OMW distribution

- Fuente: https://github.com/omwn/omw-data/tree/406bf83b3c507a3d1f26e88252d5d66893fd36bf/wns/mcr
- Versión/instantánea: `MCR 3.0 / omw-data 406bf83b3c507a3d1f26e88252d5d66893fd36bf`; revisión: 2026-10-06
- Licencia declarada: CC-BY-3.0 (Spanish lexical data)
- Atribución: Aitor Gonzalez-Agirre, Egoitz Laparra and German Rigau (2012), Multilingual Central Repository version 3.0; distributed by OMW, Francis Bond and Ryan Foster (2013). See original citation.bib and LICENSE.
- Descarga: https://raw.githubusercontent.com/omwn/omw-data/406bf83b3c507a3d1f26e88252d5d66893fd36bf/wns/mcr/wn-data-spa.tab
- SHA-256 de entrada: `0ec37ce94ee2acc63ad6b120e1051f9841d172778cc24adc0023fb8dccf0a7cd`
- SHA-256 del TSV: `5a3a88f408f097e3f0dee754b8913b2f6cda8853888b3fd02d5c201c2c4e6258`
- Filtros y conteos: `es.manifest.json`
- Léxico maestro completo: `es.lexicon.tsv`, SHA-256 `feb88ed2f7fdb5e4aa2a4230130f8f5c40ad748244719b941866603cbd978457`
- Aviso original: [licencias/es.LICENSE](licencias/es.LICENSE)
- Aviso original: [licencias/es.citation.bib](licencias/es.citation.bib)

### Complemento: OpenThesaurus Espa?ol (LibreOffice)

- Fuente: https://github.com/LibreOffice/dictionaries/tree/32b006a2c22a4ac7e8ed3f03346f7b3d85a970a4/es
- Versión: `LibreOffice dictionaries 32b006a2c22a4ac7e8ed3f03346f7b3d85a970a4`; licencia declarada: LGPL-2.1
- Atribución: Marcelo Garrone, OpenThesaurus Espa?ol; snapshot 2012-01-11; distribuci?n LibreOffice.
- Descarga: https://raw.githubusercontent.com/LibreOffice/dictionaries/32b006a2c22a4ac7e8ed3f03346f7b3d85a970a4/es/th_es_v2.dat; SHA-256: `ee0b7ad7dfede636aa5d5509cbbcbab59bef4cb8cbdff01f9528b15bd139b889`
- Transformación: decodificación a UTF-8 y TSV; se conservan etiquetas y términos originales.
- Las filas son entradas dirigidas del tesauro, no synsets ni grupos de equivalencia.
- Modificación preparada el 2026-10-06; datos para revisión offline.
- Aviso: [licencias/es-thes.README_th_es.txt](licencias/es-thes.README_th_es.txt)
- Aviso: [licencias/es-thes.LGPLv2.1.txt](licencias/es-thes.LGPLv2.1.txt)
- Aviso: [licencias/es-thes.LICENSE.md](licencias/es-thes.LICENSE.md)

### Diccionario extenso: Wiktionary Spanish / Kaikki

- Fuente: https://kaikki.org/dictionary/Spanish/index.html
- Instantánea: enwiktionary 2026-09-02; Kaikki extraction 2026-10-03; licencia: CC-BY-SA-4.0 (Wiktionary data; dual GFDL availability declared by distributor)
- Atribución: English Wiktionary contributors; Kaikki/Wiktextract, Tatu Ylonen (2022), Wiktionary as Machine-Readable Structured Data, LREC 2022. Original pages and notices retained.
- Descarga: https://kaikki.org/dictionary/Spanish/kaikki.org-dictionary-Spanish.jsonl.gz?download=1
- SHA-256 del gzip original completo: `c805cfb9f13c1769400d08e4a01bc4aeefb67775cbb36e2e4deb199e0af57b38`
- Original completo archivado sin pérdida en partes bajo herramientas/sinonimos/datos/diccionarios/.
- Derivados: entradas léxicas, vocabulario tipado, flexiones y relaciones explícitas de sinonimia.
- Se omiten etimología, pronunciación, traducciones y ejemplos en la vista léxica; el original los conserva.
- Las flexiones, alternativas y palabras de diccionario no se convierten en equivalencias.
- Cambios preparados el 2026-10-06; manifiesto: `diccionarios/es.manifest.json`
- Aviso/procedencia: [licencias/CC-BY-SA-4.0.html](licencias/CC-BY-SA-4.0.html)
- Aviso/procedencia: [licencias/es.kaikki-source.html](licencias/es.kaikki-source.html)

