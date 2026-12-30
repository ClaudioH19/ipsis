"""Las tablas dentro de una hoja se encuentran por su forma, no porque la primera fila sea el encabezado."""
import pytest
from openpyxl import Workbook
from openpyxl.styles import Font

from ipsis.ingesta.tabulares import esquema_de, leer_tablas


def escribir(tmp_path, filas, combinar=(), negrita=(), nombre="hoja.xlsx"):
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Precios"
    for fila in filas:
        hoja.append(fila)
    for rango in combinar:
        hoja.merge_cells(rango)
    for celda in negrita:
        hoja[celda].font = Font(bold=True)
    ruta = tmp_path / nombre
    libro.save(ruta)
    return ruta


def titulos(tabla):
    return [c["text"] for c in tabla.encabezados]


def valores(tabla):
    return [[c["text"] for c in f] for _, f in tabla.filas]


def datos(ruta):
    tablas, _ = leer_tablas(ruta)
    return [t for t in tablas if t.nombre != "fuera de tablas"], [t for t in tablas if t.nombre == "fuera de tablas"]


def test_titulo_y_notas_sobre_la_tabla(tmp_path):
    ruta = escribir(tmp_path, [["Lista de precios 2024"], ["Vigente desde marzo"], [], ["SKU", "Producto", "Precio"],
                               ["A1", "Taladro", 18990], ["A2", "Sierra", 29990]])
    (tabla,), sueltas = datos(ruta)
    assert titulos(tabla) == ["SKU", "Producto", "Precio"]
    assert valores(tabla) == [["A1", "Taladro", "18990"], ["A2", "Sierra", "29990"]]
    assert tabla.filas[0][1][1]["locator"] == "'Precios'!B5"
    todo = " ".join(v for t in [*sueltas, tabla] for f in valores(t) for v in f) + tabla.nombre
    assert "Vigente desde marzo" in todo and "Lista de precios 2024" in todo  # nada se descarta


def test_dos_tablas_en_la_misma_hoja(tmp_path):
    ruta = escribir(tmp_path, [["Producto", "Precio"], ["Taladro", 100], ["Sierra", 200], [], ["Sucursal", "Anexo"],
                               ["Norte", 4501], ["Sur", 4502]])
    (a, b), _ = datos(ruta)
    assert titulos(a) == ["Producto", "Precio"] and len(a.filas) == 2
    assert titulos(b) == ["Sucursal", "Anexo"] and valores(b) == [["Norte", "4501"], ["Sur", "4502"]]


def test_dos_tablas_lado_a_lado(tmp_path):
    ruta = escribir(tmp_path, [["Producto", "Precio", None, "Sucursal", "Anexo"], ["Taladro", 100, None, "Norte", 4501],
                               ["Sierra", 200, None, "Sur", 4502], ["Lija", 300, None, None, None]])
    (a, b), _ = datos(ruta)
    assert titulos(a) == ["Producto", "Precio"] and len(a.filas) == 3
    assert titulos(b) == ["Sucursal", "Anexo"] and len(b.filas) == 2
    assert b.filas[0][1][0]["locator"] == "'Precios'!D2"


def test_una_fila_vacia_en_medio_no_corta_la_tabla(tmp_path):
    ruta = escribir(tmp_path, [["Producto", "Precio"], ["Taladro", 100], [], ["Sierra", 200], ["Lija", 300]])
    (tabla,), _ = datos(ruta)
    assert [f[0] for f in valores(tabla)] == ["Taladro", "Sierra", "Lija"]


def test_encabezado_en_dos_niveles(tmp_path):
    ruta = escribir(tmp_path, [["Sucursal", 2023, None, 2024, None], [None, "Ventas", "Costos", "Ventas", "Costos"],
                               ["Norte", 10, 5, 12, 6], ["Sur", 20, 8, 22, 9]], combinar=["B1:C1", "D1:E1"])
    (tabla,), _ = datos(ruta)
    assert titulos(tabla) == ["Sucursal", "2023 / Ventas", "2023 / Costos", "2024 / Ventas", "2024 / Costos"]
    assert valores(tabla)[0] == ["Norte", "10", "5", "12", "6"]


def test_celda_combinada_hacia_abajo_vale_para_todas_sus_filas(tmp_path):
    ruta = escribir(tmp_path, [["Categoría", "Producto", "Precio"], ["Herramientas", "Taladro", 100], [None, "Sierra", 200],
                               ["Adhesivos", "Cola", 50]], combinar=["A2:A3"])
    (tabla,), _ = datos(ruta)
    assert valores(tabla)[1] == ["Herramientas", "Sierra", "200"]
    assert tabla.filas[1][1][0]["locator"] == "'Precios'!A2"  # la coordenada es la de la celda original


def test_titulo_intermedio_en_negrita_encabeza_lo_que_sigue(tmp_path):
    ruta = escribir(tmp_path, [["Producto", "Precio", "Stock"], ["HERRAMIENTAS"], ["Taladro", 100, 1], ["Sierra", 200, 2],
                               ["ADHESIVOS"], ["Cola", 50, 3]], negrita=["A2", "A5"])
    (tabla,), _ = datos(ruta)
    assert [f[0] for f in valores(tabla)] == ["Taladro", "Sierra", "Cola"]
    assert [tabla.secciones[n] for n, _ in tabla.filas] == ["HERRAMIENTAS", "HERRAMIENTAS", "ADHESIVOS"]


def test_un_producto_sin_datos_no_se_toma_por_titulo(tmp_path):
    ruta = escribir(tmp_path, [["Producto", "Precio", "Stock"], ["Taladro", 100, 1], ["Descontinuado"], ["Cola", 50, 3]])
    (tabla,), _ = datos(ruta)
    assert [f[0] for f in valores(tabla)] == ["Taladro", "Descontinuado", "Cola"] and not tabla.secciones


def test_ficha_campo_valor_es_un_solo_registro(tmp_path):
    ruta = escribir(tmp_path, [["Razón social:", "Ferretería Sur"], ["Fundación:", 1987], ["Horario:", "9 a 18"]])
    (tabla,), _ = datos(ruta)
    assert titulos(tabla) == ["Razón social", "Fundación", "Horario"]
    assert valores(tabla) == [["Ferretería Sur", "1987", "9 a 18"]]


def test_sin_encabezados_se_rotula_por_columna(tmp_path):
    ruta = tmp_path / "datos.csv"
    ruta.write_text("Taladro,18990,2024-01-05\nSierra,29990,2024-02-01\nLija,990,2024-03-09\n", encoding="utf-8")
    (tabla,), _ = datos(ruta)
    assert titulos(tabla) == ["A", "B", "C"] and len(tabla.filas) == 3


@pytest.mark.parametrize("filas", [
    [["Producto", "Color"], ["Taladro", "rojo"], ["Sierra", "azul"]],                       # todo texto
    [["Región", "2022", "2023"], ["Norte", 10, 12], ["Sur", 11, 14]],                       # años como rótulos
    [["Producto", "Total", "Total"], ["Taladro", 1, 2], ["Sierra", 3, 4]],                  # rótulos repetidos
])
def test_la_primera_fila_sigue_siendo_encabezado_si_lo_parece(tmp_path, filas):
    (tabla,), _ = datos(escribir(tmp_path, filas))
    assert titulos(tabla) == [str(x) for x in filas[0]] and len(tabla.filas) == len(filas) - 1


def test_encabezado_repetido_en_cada_pagina_no_es_un_dato(tmp_path):
    ruta = escribir(tmp_path, [["Producto", "Precio"], ["Taladro", 100], [], ["Producto", "Precio"], ["Sierra", 200]])
    (tabla,), _ = datos(ruta)
    assert [f[0] for f in valores(tabla)] == ["Taladro", "Sierra"]


def test_hojas_del_mismo_libro_se_relacionan(tmp_path):
    libro = Workbook()
    a = libro.active
    a.title = "Productos"
    for f in (["Codigo", "Nombre", "Proveedor"], [1, "Taladro", 501], [2, "Sierra", 733], [3, "Lija", 501]):
        a.append(f)
    b = libro.create_sheet("Proveedores")
    for f in (["Codigo", "Razon social"], [501, "Aceros del Sur"], [733, "Maderas Norte"], [812, "Pinturas Este"]):
        b.append(f)
    ruta = tmp_path / "libro.xlsx"
    libro.save(ruta)
    tablas, _, registros = esquema_de([(ruta, (), ())])[str(ruta)]
    encabezados, filas = registros[id(tablas[0])]
    fila = dict(zip([h["text"] for h in encabezados], [c["text"] for c in filas[0][1]]))
    assert "Aceros del Sur" in fila.values() and fila["Nombre"] == "Taladro"


def test_fechas_como_encabezado_y_fecha_sin_hora(tmp_path):
    from datetime import datetime

    ruta = escribir(tmp_path, [["Sucursal", datetime(2024, 1, 1), datetime(2024, 2, 1)], ["Norte", 10, 12], ["Sur", 11, 14]])
    (tabla,), _ = datos(ruta)
    assert titulos(tabla) == ["Sucursal", "2024-01-01", "2024-02-01"] and valores(tabla)[0] == ["Norte", "10", "12"]


def test_nota_al_pie_no_es_un_registro(tmp_path):
    ruta = escribir(tmp_path, [["Producto", "Precio", "Stock"], ["Taladro", 100, 1], ["Sierra", 200, 2], [], ["Precios con IVA"]])
    (tabla,), (nota,) = datos(ruta)
    assert len(tabla.filas) == 2 and valores(nota)[0][0] == "Precios con IVA"
