"""Una base conectada se copia en solo lectura y sigue el camino de cualquier fuente (ADR 0018).

Aquí la base es SQLite a través de SQLAlchemy: el mismo código que PostgreSQL y MySQL, sin levantar un servidor."""
import sqlite3
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")

from ipsis.aplicacion import datos  # noqa: E402
from ipsis.cli import main  # noqa: E402
from ipsis.ingesta.catalogo import entradas_vigentes  # noqa: E402
from ipsis.ingesta.conexiones import ErrorConexion, copiar_base, url_de  # noqa: E402

ESQUEMA = """create table categorias (id integer primary key, nombre text);
create table productos (id integer primary key, nombre text, categoria_id integer references categorias(id), precio numeric, foto blob);
create table clientes (id integer primary key, nombre text, email text, password_hash text);
insert into categorias values (1,'Herramientas'),(2,'Adhesivos');
insert into productos values (1,'Taladro',1,45990,x'00ff'),(2,'Cola',2,3990,null);
insert into clientes values (1,'Ana','ana@ejemplo.cl','$2b$secreto'),(2,'Luis','luis@ejemplo.cl','$2b$otro');"""


@pytest.fixture
def base(tmp_path, monkeypatch):
    ruta = tmp_path / "origen" / "tienda.db"
    ruta.parent.mkdir()
    ejecutar(ruta, ESQUEMA)
    monkeypatch.setenv("TIENDA_URL", f"sqlite:///{ruta}")
    proyecto = tmp_path / "proyecto"
    proyecto.mkdir()
    monkeypatch.chdir(proyecto)
    assert main(["init", "--profile", "light"]) == 0
    return ruta


def ejecutar(ruta, sql):
    con = sqlite3.connect(ruta)
    con.executescript(sql)
    con.commit()
    con.close()


def leer(ruta, sql):
    con = sqlite3.connect(ruta)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_copia_claves_relaciones_y_nada_de_lo_privado(base, capsys):
    antes = base.read_bytes()
    assert main(["load", "--database", "TIENDA_URL"]) == 0
    copia = Path("documents/tienda.sqlite")
    assert leer(copia, "select nombre from productos order by id") == [("Taladro",), ("Cola",)]
    assert leer(copia, "select \"table\", \"from\" from pragma_foreign_key_list('productos')") == [("categorias", "categoria_id")]
    assert [c[1] for c in leer(copia, "pragma table_info('clientes')")] == ["id", "nombre"]
    assert b"ana@ejemplo.cl" not in copia.read_bytes() and b"$2b$secreto" not in copia.read_bytes()
    assert base.read_bytes() == antes
    (entrada,) = entradas_vigentes()
    assert entrada["conexion"] == "TIENDA_URL" and str(base) not in Path("documents/catalog.yaml").read_text(encoding="utf-8")
    salida = capsys.readouterr().out
    assert "categoria_id -> categorias" in salida and "password_hash" in salida


def test_sync_vuelve_a_leer_y_dice_que_cambio(base, capsys):
    assert main(["load", "--database", "TIENDA_URL"]) == 0
    (estado,) = datos.actualizar_conexiones()
    assert not estado.cambio and estado.error is None
    ejecutar(base, "alter table productos add column garantia text; create table sucursales (id integer primary key, nombre text);"
                   "insert into sucursales values (1,'Norte')")
    copia = Path("documents/tienda.sqlite")
    antes = copia.read_bytes()
    (estado,) = datos.actualizar_conexiones(solo_ver=True)
    assert estado.cambio and estado.nuevas == ["productos.garantia", "sucursales"] and copia.read_bytes() == antes
    capsys.readouterr()
    assert main(["sync", "--no-index"]) == 0
    assert "sucursales" in capsys.readouterr().out
    assert leer(copia, "select nombre from sucursales") == [("Norte",)]


def test_si_la_base_no_responde_queda_la_copia_anterior(base, monkeypatch, capsys):
    assert main(["load", "--database", "TIENDA_URL"]) == 0
    copia = Path("documents/tienda.sqlite")
    antes = copia.read_bytes()
    monkeypatch.setenv("TIENDA_URL", "postgresql://lector:MuySecreta@127.0.0.1:1/tienda")
    capsys.readouterr()
    assert main(["sync", "--no-index"]) == 1
    assert "MuySecreta" not in capsys.readouterr().out
    assert copia.read_bytes() == antes and [p.name for p in Path("documents").iterdir() if p.name.startswith(".ipsis")] == []


def test_incluir_y_excluir_se_recuerdan_al_sincronizar(base):
    assert main(["load", "--database", "TIENDA_URL", "--include", "clientes.email", "--exclude", "categorias"]) == 0
    copia = Path("documents/tienda.sqlite")
    assert leer(copia, "select email from clientes where id = 1") == [("ana@ejemplo.cl",)]
    ejecutar(base, "insert into categorias values (3,'Pinturas'); insert into clientes values (3,'Eva','eva@ejemplo.cl','x')")
    datos.actualizar_conexiones()
    assert leer(copia, "select count(*) from clientes") == [(3,)]
    assert leer(copia, "select name from sqlite_master where name = 'categorias'") == []


def test_la_direccion_no_se_escribe_en_el_comando(base):
    with pytest.raises(ErrorConexion):
        url_de("postgresql://u:clave@servidor/base")
    with pytest.raises(ErrorConexion):
        url_de("NO_EXISTE_ESTA_VARIABLE")


def test_las_tablas_que_no_caben_se_avisan_y_las_chicas_quedan(base, tmp_path):
    ejecutar(base, "create table historial (id integer primary key, hecho text);"
                   "with recursive n(i) as (select 1 union all select i + 1 from n where i < 100) insert into historial select i, 'x' from n;")
    copia = copiar_base(f"sqlite:///{base}", tmp_path / "copia.sqlite", max_celdas=60)
    assert copia.tablas == 3 and any("historial" in a and "100" in a for a in copia.avisos)


def test_la_misma_base_da_la_misma_copia(base, tmp_path):
    for nombre in ("a.sqlite", "b.sqlite"):
        copiar_base(f"sqlite:///{base}", tmp_path / nombre, 10_000)
    assert (tmp_path / "a.sqlite").read_bytes() == (tmp_path / "b.sqlite").read_bytes()


def test_sin_el_controlador_dice_como_instalarlo(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def sin_controlador(*_a, **_k):
        raise ImportError("psycopg")

    monkeypatch.setattr("sqlalchemy.create_engine", sin_controlador)
    with pytest.raises(ErrorConexion, match=r"uv tool install .*ipsis\[databases\]"):
        copiar_base("postgresql://u:p@localhost/x", tmp_path / "x.sqlite", 1000)
