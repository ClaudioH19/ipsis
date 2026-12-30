"""Archivos con tablas que salen mal de fábrica: el error se entiende y no se pierden ni se inventan datos."""
import sqlite3

import pytest
from openpyxl import Workbook
from openpyxl.styles import Font

from ipsis.ingesta.tabulares import leer_tablas, parsear_tabular


def texto(ruta):
    return parsear_tabular(ruta, "d", "D", "1").texto_completo


def base(ruta, sql):
    con = sqlite3.connect(ruta)
    con.executescript(sql)
    con.commit()
    return con


def test_csv_con_una_comilla_sin_cerrar_dice_en_que_fila(tmp_path):
    (tmp_path / "a.csv").write_text('a,b\n1,2\n"mal\n', encoding="utf-8")
    with pytest.raises(ValueError, match=r"a\.csv.*3"):
        leer_tablas(tmp_path / "a.csv")


@pytest.mark.parametrize("codificacion", ["utf-16", "utf-8-sig", "cp1252"])
def test_csv_conserva_las_tildes_en_cada_codificacion(tmp_path, codificacion):
    (tmp_path / "a.csv").write_bytes("nombre\tciudad\nJosé\tÑuñoa\n".encode(codificacion))
    assert "José | Ñuñoa" in texto(tmp_path / "a.csv")


def test_formato_hasta_la_ultima_fila_no_crea_millones_de_celdas(tmp_path, monkeypatch):
    libro = Workbook()
    for fila in (["SKU", "Precio"], ["a", 1], ["b", 2]):
        libro.active.append(fila)
    libro.active.cell(1048576, 18).font = Font(bold=True)
    libro.save(tmp_path / "f.xlsx")
    pedidas = []
    from openpyxl.worksheet.worksheet import Worksheet
    original = Worksheet.cell
    monkeypatch.setattr(Worksheet, "cell", lambda self, *a, **k: pedidas.append(1) or original(self, *a, **k))
    assert "a | 1" in texto(tmp_path / "f.xlsx") and len(pedidas) < 1000


def test_avisa_de_hojas_y_columnas_ocultas(tmp_path):
    libro = Workbook()
    for fila in (["Producto", "Costo"], ["Taladro", 20000], ["Sierra", 30000]):
        libro.active.append(fila)
    libro.active.column_dimensions["B"].hidden = True
    libro.save(tmp_path / "f.xlsx")
    assert "Columnas ocultas incluidas en Sheet: B" in leer_tablas(tmp_path / "f.xlsx")[1]


def test_formulas_sin_codigo_ni_objetos_internos(tmp_path):
    """Una matricial se lee por su resultado o su fórmula, igual en cada lectura, y un resultado vacío queda vacío."""
    import re
    import zipfile

    from openpyxl.worksheet.formula import ArrayFormula

    libro = Workbook()
    for fila in (["Producto", "Total", "Nota"], ["a", ArrayFormula("B2", "=SUM(A1:A2*2)"), '=IF(1=1,"","x")'], ["b", 7, "ok"]):
        libro.active.append(fila)
    libro.save(tmp_path / "sin.xlsx")
    with zipfile.ZipFile(tmp_path / "sin.xlsx") as z:
        partes = {n: z.read(n) for n in z.namelist()}
    hoja = "xl/worksheets/sheet1.xml"  # Excel guarda el resultado vacío de una fórmula como texto sin contenido
    partes[hoja], n = re.subn(rb'<c r="C2"[^>]*>(<f>.*?</f>)<v\s*/?>(</v>)?</c>', rb'<c r="C2" t="str">\1<v></v></c>', partes[hoja])
    assert n == 1
    with zipfile.ZipFile(tmp_path / "f.xlsx", "w") as z:
        for nombre, datos in partes.items():
            z.writestr(nombre, datos)
    leido = texto(tmp_path / "f.xlsx")
    assert "a | =SUM(A1:A2*2) | \n" in leido and "object at" not in leido and "IF(" not in leido
    assert leido == texto(tmp_path / "f.xlsx")


def test_una_base_en_uso_no_se_lee_a_medias(tmp_path):
    ruta = tmp_path / "t.db"
    con = base(ruta, "pragma journal_mode=wal; create table t(id integer primary key, n text); insert into t values(1,'a');")
    with pytest.raises(ValueError, match="t.db-wal"):
        leer_tablas(ruta)
    con.close()  # al cerrar, SQLite guarda lo pendiente en el archivo
    assert "1 | a" in texto(ruta)


def test_una_base_danada_se_rechaza_con_un_mensaje(tmp_path):
    ruta = tmp_path / "t.db"
    base(ruta, "create table t(a text);" + "insert into t values('" + "x" * 900 + "');" * 1
         + "".join(f"insert into t values('{'y' * 900}');" for _ in range(200))).close()
    contenido = bytearray(ruta.read_bytes())
    contenido[8192:60000] = b"\xff" * (60000 - 8192)
    ruta.write_bytes(contenido)
    with pytest.raises(ValueError, match="SQLite"):
        leer_tablas(ruta)


def test_un_indice_de_texto_de_sqlite_no_se_publica(tmp_path):
    ruta = tmp_path / "t.db"
    base(ruta, "create table t(id integer primary key, n text); insert into t values(1,'hola'),(2,'chao');"
               "create virtual table busca using fts5(n); insert into busca values('hola');").close()
    tablas, avisos = leer_tablas(ruta)
    assert [t.nombre for t in tablas] == ["t"] and any("busca" in a for a in avisos)


@pytest.mark.parametrize("sql, columnas", [
    ("""create table equipo(id integer primary key, nombre text);
        create table partido(id integer primary key, nombre text, local_id int references equipo(id), visita_id int references equipo(id));
        insert into equipo values(1,'Rojo'),(2,'Azul'),(3,'Verde'); insert into partido values(1,'Final',1,2),(2,'Semi',2,3),(3,'Copa',2,1);""",
     {"partido / local", "partido / visita"}),
    ("""create table equipo(id integer primary key, nombre text, sede_id int references sede(id));
        create table sede(id integer primary key, nombre text, equipo_id int references equipo(id));
        insert into equipo values(1,'Rojo',1),(2,'Azul',2); insert into sede values(1,'Norte',2),(2,'Sur',1);""",
     {"sede", "sede / equipo"})])
def test_dos_relaciones_entre_las_mismas_tablas_no_repiten_columna(tmp_path, sql, columnas):
    base(tmp_path / "t.db", sql).close()
    encabezado = texto(tmp_path / "t.db").splitlines()[1].split(" | ")
    assert len(set(encabezado)) == len(encabezado) and columnas <= set(encabezado)
