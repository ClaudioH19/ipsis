# Datos: planillas, JSON y bases de datos

ipsis lee de la misma forma todo lo que viene en tablas: XLSX, XLS, CSV, TSV, JSON, JSON Lines, archivos SQLite y una base
PostgreSQL, MySQL o MariaDB. No hay que describir las columnas: las reconoce solo y te muestra qué entendió. No usa
entrenamiento, LLM ni servicios externos. Las razones están en el
[ADR 0018](../../decisions/0018-one-way-to-read-any-table.md).

```bash
ipsis load ./inventario.xlsx
ipsis index
ipsis serve
```

La pestaña Documentos del panel acepta los mismos archivos.

## Qué reconoce solo

- **Dónde están las tablas.** El encabezado no tiene que ser la primera fila: distingue por su forma los títulos de arriba, varias tablas en
  una hoja (una bajo otra o lado a lado), los encabezados de dos niveles, los títulos entre filas y las hojas «campo | valor».
- **La clave de cada tabla y cómo se nombra una fila**, como el nombre del producto o el nombre y apellido de una persona.
- **Las relaciones entre tablas**, también entre archivos distintos. Lo que la base declara va primero. El resto lo deduce de los nombres
  de las columnas y de sus valores: al menos el 95 % debe existir en la otra tabla.

Con eso, cada fila queda como un registro que se entiende por sí solo. Donde la tabla dice `ArtistId: 133`, el registro dice
`Artist: Los Prisioneros`. Un pedido lista sus productos, y una tabla que solo une otras trae los datos de ambos lados.
Cada valor es literal y conserva de dónde salió (hoja y celda, o tabla y columna), visible al pasar el cursor.

`ipsis load` imprime lo que reconoció:

```text
    Lo que se reconoció en tienda:
      productos: 4 filas · clave: id · nombre: nombre
        categoria_id -> categorias
      clientes: 2 filas · clave: id · nombre: nombre + apellido
      Todo lo demás lo podrá ver cualquier visitante. Para quitar algo, repite el comando con --exclude tabla.columna
```

Una relación marcada `(deducida)` no la declaraba la fuente: revísala.

## Conectar una base de datos

La dirección va en una variable de entorno, nunca en el comando ni en el proyecto:

```bash
export TIENDA_URL='postgresql://lector:contraseña@servidor/tienda'
```

```bash
ipsis load --database TIENDA_URL
```

```bash
ipsis index
```

Necesita el extra `databases`. Si instalaste ipsis con `uv tool`:

```bash
uv tool install --force --python 3.12 "ipsis[databases] @ git+https://github.com/ClaudioH19/ipsis.git"
```

La dirección empieza con `postgresql://`, `mysql://` o
`mariadb://`. `mssql://` (SQL Server) está conectado, pero sin probar. Los caracteres especiales de la contraseña van codificados
(`@` es `%40`).

ipsis copia las tablas a un archivo SQLite en `documents/` y responde desde esa copia, no desde la base en vivo. `ipsis sync`
vuelve a leer la base y reconstruye el índice si algo cambió; también dice qué tablas y columnas aparecieron o desaparecieron. Si la
base no responde, queda la copia anterior. Programa `ipsis sync` con la frecuencia que necesiten tus datos.

- Solo se ejecutan consultas de lectura, en una transacción de solo lectura. Aun así, usa un usuario que solo pueda leer.
- Se lee el esquema por defecto. Si hay tablas en otros esquemas, ipsis lo avisa.
- Una base admite hasta 200.000 celdas entre todas sus tablas. Entran primero las más chicas, y se nombran las que quedan fuera.

## Qué se publica

**Quien pueda usar el widget puede ver los datos que cargues.** La clave del widget es pública y no distingue personas ni roles.
Antes de indexar, lee lo que imprimió `ipsis load`.

- Las columnas que parecen contraseñas, tokens o claves de acceso no se publican nunca, en ningún formato.
- En una base tampoco se publican los datos personales (correo, teléfono, dirección, RUT o documento, nacimiento, sueldo…) de las tablas
  de personas. En una planilla sí, porque una lista de anexos o contactos suele ser justo lo que se quiere publicar.
- Los nombres de personas no se ocultan: un pedido puede decir quién compró.
- Lo que queda fuera no llega al índice ni a los registros del servicio, ni a la copia de una base conectada. Un archivo que cargas
  queda entero en `documents/`, que el servicio no publica.

Esto se decide por el nombre de la columna, así que puede escaparse una con un nombre poco común. Dos opciones lo corrigen, y se
guardan en `documents/catalog.yaml`:

```bash
ipsis load --database TIENDA_URL --exclude bitacora --exclude clientes.notas --include sucursales.telefono
```

## Qué no hace

**Encuentra registros; no calcula.** «¿Cuánto cuesta la sierra circular?» o «¿qué compró Luis Soto?» tienen un registro que las responde.
«¿Cuántos pedidos hay?», «el producto más caro» o «total de stock» no: exigen contar, ordenar o sumar la tabla completa, y ipsis
muestra los registros más cercanos sin dar una cifra.

Tampoco adivina una relación si la columna tiene un nombre que no se parece y sus valores podrían coincidir por casualidad. Declárala
en la base como clave foránea o cambia el nombre de la columna.

## Detalles por formato

| Formato | Estructura y origen |
|---|---|
| XLSX | Todas las hojas, las ocultas con aviso. Las columnas ocultas también se leen, con aviso: exclúyelas si no deben verse. Las tablas declaradas conservan sus rangos y encabezados. Las referencias guardan hoja y celda, como `'Bodega'!C2`. Una celda combinada hacia abajo vale para todas sus filas. |
| XLS | Todas las hojas y sus valores guardados, con coordenadas de hoja y celda. |
| CSV, TSV | Separador coma, punto y coma, tabulación o barra, detectado. Admite celdas entrecomilladas con separadores y saltos de línea. |
| JSON, JSONL | Cada lista de objetos es una tabla. Los objetos anidados quedan como columnas `objeto.campo`, y las listas anidadas, como tablas relacionadas con su origen. |
| SQLite (`.db`, `.sqlite`, `.sqlite3`) | Todas las tablas, con las claves y relaciones que declaren. El archivo se abre solo para leer. Si otro programa lo está usando y tiene cambios sin guardar (`-wal`), ipsis pide cerrarlo. Las tablas virtuales se omiten con aviso. |

CSV/TSV admiten UTF-8 con BOM, UTF-16 con BOM y Windows-1252 con aviso, y cuentan registros lógicos: una celda multilínea no inicia otro. Las celdas
vacías mantienen su lugar, el stock `0` se conserva y los códigos textuales como `0007` mantienen sus ceros; también se admite el
formato entero simple `0000` de Excel. Las fechas se presentan como texto ISO. Otros formatos visuales de Excel, como moneda o
porcentaje, muestran el valor numérico almacenado.

Las fórmulas XLSX nunca se ejecutan. Se recupera el resultado guardado si existe, con el aviso de que no se recalculó; de lo contrario
se conserva la fórmula literal, con aviso. XLS aporta valores guardados sin las expresiones.

No se leen macros, objetos incrustados ni columnas binarias, y no se admiten archivos protegidos por contraseña. Una hoja sin encabezado
reconocible se lee con las letras de columna como etiquetas. Se rechazan las tablas sin datos. Una hoja, un archivo delimitado o un JSON admiten
hasta 500.000 celdas; divide los más grandes.

`ipsis prepare` también admite los archivos en su copia estructural y permite revisar avisos y tablas antes de indexar. La versión del
lector participa en la huella del índice: si una actualización cambia cómo se leen las tablas, hay que ejecutar `ipsis sync`.
