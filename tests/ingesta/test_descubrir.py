"""El esquema se descubre igual para cualquier fuente: planillas, JSON y bases de datos (ADR 0018)."""
import json
import sqlite3

import pytest

from ipsis.ingesta.descubrir import motivo_omision, palabras
from ipsis.ingesta.tabulares import esquema_de, leer_tablas, parsear_tabular

CLIENTES = [(1934, "Ana", "Rojas"), (2077, "Luis", "Soto"), (2310, "Eva", "Mora")]
PEDIDOS = [(1, 2077, "2024-01-05", 18990), (2, 1934, "2024-01-06", 5500), (3, 2077, "2024-02-01", 700)]


def como_csv(carpeta):
    (carpeta / "clientes.csv").write_text("id,nombre,apellido\n" + "".join(f"{a},{b},{c}\n" for a, b, c in CLIENTES), encoding="utf-8")
    (carpeta / "pedidos.csv").write_text("pedido,cliente_id,fecha,total\n" + "".join(
        ",".join(map(str, f)) + "\n" for f in PEDIDOS), encoding="utf-8")
    return [carpeta / "clientes.csv", carpeta / "pedidos.csv"]


def como_json(carpeta):
    (carpeta / "tienda.json").write_text(json.dumps({
        "clientes": [dict(zip(("id", "nombre", "apellido"), f)) for f in CLIENTES],
        "pedidos": [dict(zip(("pedido", "cliente_id", "fecha", "total"), f)) for f in PEDIDOS]}), encoding="utf-8")
    return [carpeta / "tienda.json"]


def como_sqlite(carpeta, declarar=False):
    base = sqlite3.connect(carpeta / "tienda.db")
    base.execute("create table clientes (id integer, nombre text, apellido text)")
    base.execute("create table pedidos (pedido integer, cliente_id integer" + (" references clientes(id)" if declarar else "")
                 + ", fecha text, total integer)")
    base.executemany("insert into clientes values (?,?,?)", CLIENTES)
    base.executemany("insert into pedidos values (?,?,?,?)", PEDIDOS)
    base.commit()
    base.close()
    return [carpeta / "tienda.db"]


def como_excel(carpeta):
    from openpyxl import Workbook

    libro = Workbook()
    libro.remove(libro.active)
    for nombre, cabeza, filas in (("clientes", ("id", "nombre", "apellido"), CLIENTES),
                                  ("pedidos", ("pedido", "cliente_id", "fecha", "total"), PEDIDOS)):
        hoja = libro.create_sheet(nombre)
        for fila in (cabeza, *filas):
            hoja.append(fila)
    libro.save(carpeta / "tienda.xlsx")
    return [carpeta / "tienda.xlsx"]


def registros(rutas):
    """``{tabla: [{columna: valor}]}`` de todo lo leído, ya con las relaciones resueltas."""
    salida = {}
    for tablas, _, compuestos in esquema_de([(r, (), ()) for r in rutas]).values():
        for t in tablas:
            cabeza, filas = compuestos[id(t)]
            salida[t.nombre] = [dict(zip([h["text"] for h in cabeza], [c["text"] for c in f])) for _, f in filas]
    return salida


@pytest.mark.parametrize("escribir", [como_csv, como_json, como_sqlite, como_excel])
def test_el_mismo_contenido_se_reconoce_igual_en_cualquier_formato(tmp_path, escribir):
    leido = registros(escribir(tmp_path))
    pedido = leido["pedidos"][0]
    assert pedido["cliente"] == "Luis Soto" and pedido["total"] == "18990"
    assert leido["clientes"][1]["nombre"] == "Luis"


def test_lo_declarado_por_la_base_manda(tmp_path):
    (ruta,) = como_sqlite(tmp_path, declarar=True)
    tablas, _ = leer_tablas(ruta)
    pedidos = next(t for t in tablas if t.nombre == "pedidos")
    (r,) = pedidos.relaciones
    assert r.declarada and r.destino.nombre == "clientes"


def test_una_relacion_que_no_calza_no_se_inventa(tmp_path):
    a, b = como_csv(tmp_path)
    b.write_text("pedido,cliente_id,total\n1,9001,10\n2,9002,20\n3,9003,30\n", encoding="utf-8")
    assert registros([a, b])["pedidos"][0]["cliente_id"] == "9001"


def test_una_cantidad_no_apunta_a_una_tabla(tmp_path):
    (tmp_path / "productos.csv").write_text("id,nombre\n1,Taladro\n2,Sierra\n3,Lija\n", encoding="utf-8")
    (tmp_path / "ventas.csv").write_text("venta,cantidad_productos,vendedor\n1,2,Ana\n2,3,Eva\n3,1,Ana\n", encoding="utf-8")
    fila = registros([tmp_path / "productos.csv", tmp_path / "ventas.csv"])["ventas"][0]
    assert fila == {"venta": "1", "cantidad_productos": "2", "vendedor": "Ana"}


def test_codigo_sin_nombre_parecido_se_reconoce_por_sus_valores(tmp_path):
    (tmp_path / "alumno.csv").write_text(
        "id,nombre\n1510,Jordan\n1689,Gabriel\n1381,Tiffany\n1709,Cassandra\n1101,Haley\n", encoding="utf-8")
    (tmp_path / "amistad.csv").write_text(
        "alumno_id,amigo_id\n1510,1381\n1510,1689\n1689,1709\n1381,1101\n1709,1510\n", encoding="utf-8")
    leido = registros([tmp_path / "alumno.csv", tmp_path / "amistad.csv"])
    assert leido["amistad"][0]["amigo"] == "Tiffany"
    assert leido["alumno"][0]["amistad / amigo"] == "Tiffany; Gabriel"


def test_una_tabla_que_solo_une_otras_trae_los_datos_de_ambas(tmp_path):
    base = sqlite3.connect(tmp_path / "gobierno.db")
    base.executescript("""create table departamento (id integer primary key, nombre text, creacion integer);
        create table jefatura (id integer primary key, nombre text, region text);
        create table dirige (departamento_id integer references departamento(id), jefatura_id integer references jefatura(id));
        insert into departamento values (1,'Tesoro',1789),(2,'Energía',1977);
        insert into jefatura values (1,'Ana Rojas','Maule'),(2,'Luis Soto','Biobío');
        insert into dirige values (1,2),(2,1);""")
    base.commit()
    base.close()
    leido = registros([tmp_path / "gobierno.db"])
    union = leido["dirige"][0]
    assert union["departamento"] == "Tesoro" and union["departamento / creacion"] == "1789" and union["jefatura / region"] == "Biobío"
    assert leido["departamento"][0]["dirige / jefatura"] == "Luis Soto"


def test_una_fila_sin_nombre_se_titula_con_lo_que_relaciona(tmp_path):
    rutas = como_csv(tmp_path)
    doc = parsear_tabular(rutas[1], "p", "Pedidos", "1", esquema_de([(r, (), ()) for r in rutas])[str(rutas[1])])
    assert {b.seccion_path[-1] for b in doc.bloques if b.metadata.get("record_id")} == {"1 · Luis Soto", "2 · Ana Rojas", "3 · Luis Soto"}


def test_el_estado_de_un_pedido_no_lo_nombra(tmp_path):
    (tmp_path / "pedidos.csv").write_text("id,estado\n1,pendiente\n2,despachado\n3,pendiente\n", encoding="utf-8")
    ((tabla,), _) = leer_tablas(tmp_path / "pedidos.csv")
    from ipsis.ingesta.descubrir import descubrir
    descubrir([tabla])
    assert tabla.etiqueta == ()


def test_una_lista_demasiado_larga_se_omite_entera(tmp_path, monkeypatch):
    monkeypatch.setattr("ipsis.ingesta.descubrir.MAX_HIJOS", 1)
    assert "pedidos" not in registros(como_csv(tmp_path))["clientes"][0]


def test_cada_valor_resuelto_conserva_de_donde_salio(tmp_path):
    rutas = como_csv(tmp_path)
    leido = esquema_de([(r, (), ()) for r in rutas])[str(rutas[1])]
    doc = parsear_tabular(rutas[1], "p", "Pedidos", "1", leido)
    celda = next(c for b in doc.bloques for c in b.metadata.get("cells", []) if c["text"] == "Luis Soto")
    assert celda["locator"] == "clientes.csv: fila 3, columna B"
    assert doc.texto_completo[celda["offset_start"]:celda["offset_end"]] == "Luis Soto"


# --- JSON ---
def test_json_anidado_con_listas_y_objetos(tmp_path):
    (tmp_path / "carta.json").write_text(json.dumps({"local": "Sur", "categorias": [
        {"nombre": "Pizzas", "platos": [{"plato": "Napolitana", "precio": 7990, "detalle": {"tamano": "familiar"}, "sin": ["gluten", "lactosa"]}]},
        {"nombre": "Postres", "platos": [{"plato": "Tiramisú", "precio": 3500}]}]}), encoding="utf-8")
    leido = registros([tmp_path / "carta.json"])
    assert leido["platos"][0] == {"plato": "Napolitana", "precio": "7990", "detalle.tamano": "familiar", "sin": "gluten, lactosa",
                                  "categorias": "Pizzas"}
    assert leido["platos"][1]["detalle.tamano"] == "" and leido["platos"][1]["categorias"] == "Postres"
    assert leido["categorias"][0]["platos"] == "Napolitana" and leido["carta"][0]["local"] == "Sur"


def test_json_como_mapa_de_identificadores_y_por_lineas(tmp_path):
    (tmp_path / "stock.json").write_text(
        '{"0007": {"nombre": "Taladro", "stock": 0}, "0008": {"nombre": "Sierra", "stock": 5}}', encoding="utf-8")
    fila = registros([tmp_path / "stock.json"])["stock"][0]
    assert fila["nombre"] == "Taladro" and fila["stock"] == "0" and fila["id"] == "0007"
    (tmp_path / "eventos.jsonl").write_text('{"lugar": "Aula 1", "hora": "10:00"}\n{"lugar": "Aula 2", "hora": "11:30"}\n', encoding="utf-8")
    assert [r["lugar"] for r in registros([tmp_path / "eventos.jsonl"])["eventos"]] == ["Aula 1", "Aula 2"]


def test_json_invalido_y_demasiado_grande_se_rechazan_con_motivo(tmp_path, monkeypatch):
    (tmp_path / "malo.json").write_text('{"a": [1, 2', encoding="utf-8")
    with pytest.raises(ValueError, match="malo.json"):
        leer_tablas(tmp_path / "malo.json")
    monkeypatch.setattr("ipsis.ingesta.tabulares.MAX_CELDAS", 3)
    with pytest.raises(ValueError, match="3"):
        leer_tablas(como_json(tmp_path)[0])


def test_json_conserva_los_numeros_como_estan_escritos(tmp_path):
    (tmp_path / "precios.json").write_text('[{"p": "a", "precio": 1.10}, {"p": "b", "precio": 12345678901234567890}]', encoding="utf-8")
    assert [r["precio"] for r in registros([tmp_path / "precios.json"])["precios"]] == ["1.10", "12345678901234567890"]


@pytest.mark.parametrize("nombre, contenido, motivo", [
    ("hondo.json", "[" * 3000 + "]" * 3000, "hondo.json"), ("e.jsonl", '{"a": 1}\n{mal\n', "line 2"), ("f.json", '{"a": 1,\n "b": }', "line 2")])
def test_json_con_errores_dice_donde(tmp_path, nombre, contenido, motivo):
    (tmp_path / nombre).write_text(contenido, encoding="utf-8")
    with pytest.raises(ValueError, match=motivo):
        leer_tablas(tmp_path / nombre)


# --- Qué no se publica ---
def base_con_personas(carpeta):
    base = sqlite3.connect(carpeta / "app.db")
    base.executescript("""create table usuario (id integer primary key, nombre text, email text, password_hash text, foto blob);
        create table sucursal (id integer primary key, nombre text, telefono text);
        insert into usuario values (1,'Ana','ana@ejemplo.cl','$2b$12$abc',x'00ff'),(2,'Luis','luis@ejemplo.cl','$2b$12$def',x'00fe');
        insert into sucursal values (1,'Norte','+56 2 2345 6789');""")
    base.commit()
    base.close()
    return carpeta / "app.db"


def test_secretos_y_datos_personales_no_llegan_al_texto(tmp_path):
    doc = parsear_tabular(base_con_personas(tmp_path), "app", "App", "1")
    for privado in ("$2b$12$abc", "password_hash", "ana@ejemplo.cl", "email"):
        assert privado not in doc.texto_completo and privado not in json.dumps([b.metadata for b in doc.bloques])
    assert "Ana" in doc.texto_completo and "+56 2 2345 6789" in doc.texto_completo  # el teléfono de una sucursal sí


def test_incluir_y_excluir_mandan_sobre_lo_reconocido(tmp_path):
    ruta = base_con_personas(tmp_path)
    tablas, _ = leer_tablas(ruta, incluir=["usuario.email"], excluir=["sucursal"])
    (usuario,) = tablas
    assert sorted(usuario.omitidas.values()) == ["binaria", "secreto"]
    tablas, _ = leer_tablas(ruta, excluir=["sucursal.telefono"])
    assert tablas[1].omitidas == {2: "excluida"}


def test_en_una_planilla_solo_se_apartan_los_secretos(tmp_path):
    (tmp_path / "anexos.csv").write_text("cliente,telefono,contraseña\nAna,4501,abc123\nLuis,4502,def456\n", encoding="utf-8")
    ((tabla,), _) = leer_tablas(tmp_path / "anexos.csv")
    assert tabla.omitidas == {2: "secreto"}


@pytest.mark.parametrize("columna, motivo", [("passwordHash", "secreto"), ("API_KEY", "secreto"), ("senha", "secreto"),
                                            ("correo_personal", "personal"), ("fechaNacimiento", "personal"), ("nombre", None),
                                            ("pasaje", None), ("tokenizer", None)])
def test_motivo_por_nombre_de_columna(columna, motivo):
    assert motivo_omision(columna, "clientes", ["nombre", columna], de_base=True) == motivo


def test_palabras_separa_y_lleva_a_singular():
    assert palabras("ArtistId") == ("artist", "id") and palabras("order_items") == ("order", "item")
    assert palabras("códigoCategorías") == ("codigo", "categoria")


def test_base_danada_se_rechaza_con_motivo(tmp_path):
    (tmp_path / "rota.db").write_bytes(b"no es una base de datos" * 40)
    with pytest.raises(ValueError, match="rota.db"):
        leer_tablas(tmp_path / "rota.db")
