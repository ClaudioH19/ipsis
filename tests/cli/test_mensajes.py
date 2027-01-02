"""Catálogo de mensajes: completo, sin claves de más y siempre en español."""
from __future__ import annotations

import re
from pathlib import Path

from ipsis.cli import main
from ipsis.recursos.mensajes import catalogo, t

RAIZ = Path(__file__).resolve().parents[2]


def test_cada_clave_usada_en_el_codigo_existe_y_cada_clave_se_usa():
    codigo = "\n".join(p.read_text(encoding="utf-8") for p in (RAIZ / "ipsis").rglob("*.py"))
    usadas = set(re.findall(r'["\']([a-z_]+\.[a-z0-9_]+)["\']', codigo))
    claves = set(catalogo())
    secciones = {c.split(".")[0] for c in claves}
    extensiones = {"yaml", "js", "json", "jsonl", "csv", "md", "html", "txt", "css"}  # nombres de archivo, no claves
    usadas = {c for c in usadas if c.split(".")[0] in secciones and c.split(".")[1] not in extensiones}
    # panel.html: el servicio reemplaza cada {{clave}} por panel.clave.
    panel = (RAIZ / "ipsis/servicio/estaticos/admin/panel.html").read_text(encoding="utf-8")
    usadas |= {f"panel.{c}" for c in re.findall(r"\{\{(\w+)\}\}", panel)}
    # Las claves armadas con un prefijo ("profile." + rol, f"{'doctor.errors'}_one") también cuentan como usadas.
    prefijos = set(re.findall(r'["\']([a-z_]+\.)["\']\s*\+', codigo))
    prefijos |= set(re.findall(r'f["\']([a-z_]+\.[a-z_]*)\{', codigo))
    prefijos |= {c + "_" for c in usadas - claves if any(k.startswith(c + "_") for k in claves)}
    assert {c for c in usadas - claves if c + "_" not in prefijos} == set()
    sin_uso = {c for c in claves - usadas if not any(c.startswith(p) for p in prefijos)}
    assert sin_uso == set()


def test_la_terminal_habla_espanol_tambien_donde_antes_se_pedia_ingles(monkeypatch, tmp_path, capsys):
    """``IPSIS_LANG`` se retiró (ADR 0022): si sigue puesta, no cambia nada."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("IPSIS_LANG", "en")
    assert t("load.next") == "Siguiente paso: 'ipsis index'."
    assert main(["doctor"]) == 1
    assert "No se encontró un proyecto ipsis en esta carpeta." in capsys.readouterr().out


def test_un_proyecto_nuevo_nace_en_espanol_y_sin_pedir_el_idioma(monkeypatch, tmp_path, capsys):
    from apoyo import leer_proyecto

    monkeypatch.chdir(tmp_path)
    assert main(["init"]) == 0
    asistente = leer_proyecto(tmp_path / "config" / "assistant.yaml")
    assert asistente["nombre_asistente"] == "Asistente" and asistente["descripcion_dominio"] == "la información disponible"
    assert "idioma" not in asistente and "language" not in (tmp_path / "config/assistant.yaml").read_text(encoding="utf-8")
    assert "language" not in capsys.readouterr().out


def test_init_acepta_language_sin_efecto_y_avisa_si_pedia_otro_idioma(monkeypatch, tmp_path, capsys):
    """Los scripts que ya pasan ``--language`` siguen funcionando; la ayuda no lo ofrece."""
    for valor, avisa in (("es", False), ("es-CL", False), ("en", True), ("pt-br", True)):
        carpeta = tmp_path / valor
        carpeta.mkdir()
        monkeypatch.chdir(carpeta)
        assert main(["init", "--language", valor]) == 0
        assert ("ipsis trabaja solo en español" in capsys.readouterr().out) is avisa
        assert "language" not in (carpeta / "config/assistant.yaml").read_text(encoding="utf-8")
    assert main(["help", "init"]) == 0
    assert "--language" not in capsys.readouterr().out
