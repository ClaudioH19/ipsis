"""Copia de solo lectura de una base conectada (PostgreSQL, MySQL, SQL Server…) para leerla como cualquier otra fuente.

La copia es un SQLite en ``documents/``: desde ahí sigue el mismo camino que una planilla. Solo se ejecutan consultas de
lectura. La dirección con la contraseña vive en una variable de entorno y no se escribe en el proyecto; las columnas que no
se publican tampoco se copian. Una copia se reemplaza entera o no se reemplaza."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ipsis.ingesta.descubrir import Tabla, aplicar_reglas
from ipsis.ingesta.fuentes_datos import _cita, las_que_caben, texto_celda
from ipsis.recursos.instalacion import comando_extra
from ipsis.recursos.mensajes import t

_CONTROLADORES = {"postgres": "postgresql+psycopg", "postgresql": "postgresql+psycopg", "mysql": "mysql+pymysql",
                  "mariadb": "mariadb+pymysql", "mssql": "mssql+pymssql", "sqlserver": "mssql+pymssql"}


class ErrorConexion(Exception):
    """No se pudo leer la base. El mensaje nunca lleva la contraseña."""


@dataclass
class Copia:
    nombre: str          # el nombre de la base, para el archivo y el título
    avisos: list[str]
    tablas: int


def url_de(variable: str) -> str:
    """La dirección guardada en la variable de entorno ``variable``."""
    if "://" in variable:
        raise ErrorConexion(t("data.url_in_command"))
    valor = os.environ.get(variable, "").strip()
    if not valor:
        raise ErrorConexion(t("data.env_missing", name=variable))
    return valor


def _sin_secreto(texto: str, url) -> str:
    for secreto in filter(None, (str(url.password or ""), url.render_as_string(hide_password=False))):
        texto = texto.replace(secreto, "***")
    return texto.strip().split("\n")[0][:300]


def _texto(valor) -> str | None:
    if isinstance(valor, bool):
        return "true" if valor else "false"
    if isinstance(valor, (list, tuple)) and not any(isinstance(v, (dict, list, tuple)) for v in valor):
        return ", ".join(_texto(v) or "" for v in valor)
    if isinstance(valor, (dict, list, tuple)):
        return json.dumps(valor, ensure_ascii=False, default=str)
    return texto_celda(valor)


def _abrir(direccion: str):
    try:
        import sqlalchemy
    except ImportError as e:
        raise ErrorConexion(t("data.driver_missing", name="sqlalchemy", command=comando_extra("databases"))) from e
    try:
        url = sqlalchemy.engine.make_url(direccion)
    except sqlalchemy.exc.ArgumentError as e:
        raise ErrorConexion(t("data.bad_url")) from e
    url = url.set(drivername=_CONTROLADORES.get(url.drivername, url.drivername))
    try:
        return sqlalchemy.create_engine(url, poolclass=sqlalchemy.pool.NullPool), url
    except (ImportError, sqlalchemy.exc.NoSuchModuleError) as e:
        raise ErrorConexion(t("data.driver_missing", name=url.drivername, command=comando_extra("databases"))) from e


def _solo_lectura(conexion):
    """Una foto coherente y sin permiso de escribir, según lo que ofrece cada motor."""
    from sqlalchemy import text

    motor = conexion.dialect.name
    if motor == "postgresql":
        return conexion.execution_options(isolation_level="REPEATABLE READ", postgresql_readonly=True)
    if motor in ("mysql", "mariadb"):
        conexion.execute(text("SET SESSION TRANSACTION READ ONLY"))
        conexion.commit()
        return conexion.execution_options(isolation_level="REPEATABLE READ")
    return conexion


def _leer(conexion, max_celdas: int, incluir, excluir, avisos: list[str]):
    """``(tabla sin filas, clave, foráneas, filas)`` de cada tabla que se puede publicar."""
    import sqlalchemy as sa

    inspector = sa.inspect(conexion)
    otros = [] if inspector.dialect.name in ("sqlite", "mysql", "mariadb") else [
        e for e in inspector.get_schema_names() if e != inspector.default_schema_name
        and e.lower() not in ("information_schema", "sys", "guest") and not e.startswith(("pg_", "db_"))
        and inspector.get_table_names(e)]
    if otros:
        avisos.append(t("data.other_schemas", names=", ".join(sorted(otros))))
    por_leer, medidas = [], {}
    nombres = [(n, True) for n in inspector.get_table_names()] or [(n, False) for n in inspector.get_view_names()]
    for nombre, es_tabla in sorted(nombres):
        info = inspector.get_columns(nombre)
        molde = Tabla(nombre, nombre, [{"text": c["name"], "locator": ""} for c in info], [], de_base=True)
        if not aplicar_reglas([molde], incluir, excluir):
            continue
        columnas = [c for i, c in enumerate(info) if i not in molde.omitidas]
        if molde.omitidas:
            avisos.append(t("data.columns_hidden", table=nombre,
                            columns=", ".join(info[i]["name"] for i in sorted(molde.omitidas))))
        if not columnas:
            continue
        clave = (inspector.get_pk_constraint(nombre).get("constrained_columns") or []) if es_tabla else []
        foraneas = inspector.get_foreign_keys(nombre) if es_tabla else []
        tabla = sa.table(nombre, *(sa.column(c["name"]) for c in columnas))
        try:
            with conexion.begin_nested():
                medidas[nombre] = conexion.execute(sa.select(sa.func.count()).select_from(tabla)).scalar_one(), len(columnas)
        except sa.exc.DBAPIError:
            avisos.append(t("data.table_unreadable", table=nombre))
            continue
        por_leer.append((nombre, tabla, columnas, clave, foraneas))
    caben = las_que_caben(medidas, max_celdas, avisos)
    for nombre, tabla, columnas, clave, foraneas in por_leer:
        if nombre not in caben:
            continue
        filas = [[_texto(v) for v in fila] for fila in conexion.execute(sa.select(tabla))]
        nombres_columna = [c["name"] for c in columnas]
        binarias = {i for i in range(len(columnas)) if any(f[i] is None for f in filas)}
        if binarias:
            avisos.append(t("data.columns_hidden", table=nombre, columns=", ".join(nombres_columna[i] for i in sorted(binarias))))
            nombres_columna = [c for i, c in enumerate(nombres_columna) if i not in binarias]
            filas = [[v for i, v in enumerate(f) if i not in binarias] for f in filas]
        yield (nombre, nombres_columna, [c for c in clave if c in nombres_columna] if set(clave) <= set(nombres_columna) else [],
               [f for f in foraneas if set(f["constrained_columns"]) <= set(nombres_columna)], sorted(filas, key=_orden))


def _orden(fila):
    """Los números en su orden y el resto como texto: la misma base da siempre la misma copia."""
    return [(0, int(v), "") if re.fullmatch(r"-?\d{1,18}", v) else (1, 0, v) for v in fila]


def copiar_base(direccion: str, destino: Path, max_celdas: int, incluir=(), excluir=()) -> Copia:
    """Copia en ``destino`` (SQLite) las tablas legibles de la base, con sus claves y relaciones declaradas."""
    motor, url = _abrir(direccion)
    from sqlalchemy.exc import SQLAlchemyError

    avisos: list[str] = []
    descriptor, provisional = tempfile.mkstemp(suffix=".sqlite", dir=destino.parent)
    os.close(descriptor)
    copia = sqlite3.connect(provisional)
    try:
        with motor.connect() as conexion:
            conexion = _solo_lectura(conexion)
            tablas = list(_leer(conexion, max_celdas, incluir, excluir, avisos))
            conexion.rollback()
        hay = {nombre: columnas for nombre, columnas, *_ in tablas}
        for nombre, columnas, clave, foraneas, filas in tablas:
            partes = [f"{_cita(c)} text" for c in columnas]
            if clave:
                partes.append(f"primary key ({', '.join(map(_cita, clave))})")
            for f in foraneas:
                if set(f["referred_columns"]) <= set(hay.get(f["referred_table"], ())):
                    partes.append(f"foreign key ({', '.join(map(_cita, f['constrained_columns']))}) references "
                                  f"{_cita(f['referred_table'])} ({', '.join(map(_cita, f['referred_columns']))})")
            copia.execute(f"create table {_cita(nombre)} ({', '.join(partes)})")
            copia.executemany(f"insert into {_cita(nombre)} values ({', '.join('?' * len(columnas))})", filas)
        copia.commit()
        copia.close()
        if not tablas:
            raise ErrorConexion(t("data.no_tables"))
        os.replace(provisional, destino)
    except (SQLAlchemyError, OSError, sqlite3.Error) as e:
        raise ErrorConexion(t("data.connection_failed", detail=_sin_secreto(str(getattr(e, "orig", None) or e), url))) from None
    finally:
        copia.close()
        Path(provisional).unlink(missing_ok=True)
        motor.dispose()
    return Copia(Path(url.database or "database").stem, avisos, len(tablas))


__all__ = ["Copia", "ErrorConexion", "copiar_base", "url_de"]
