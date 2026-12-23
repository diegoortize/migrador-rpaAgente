from pathlib import Path

import pytest
import yaml

from migrador import buscador, catalogo
from migrador.cli import main

CARPETA = Path(buscador.__file__).parent
CASOS = yaml.safe_load((Path(__file__).parent / "casos_buscador.yaml").read_text(encoding="utf-8"))
AYUDAS = yaml.safe_load((CARPETA / "sinonimos.yaml").read_text(encoding="utf-8"))
ACCIONES = {".".join(f.id.split(".")[:2]) for f in catalogo.cargar().fichas.values()}


def _acierto(casos: dict, limite: int) -> float:
    buenos = sum(any(e.accion in ok for e in buscador.buscar(q, limite=limite)) for q, ok in casos.items())
    return buenos / len(casos)


# Mínimos algo por debajo de lo medido el 2026-12-23, para notar si un cambio empeora la búsqueda.
@pytest.mark.parametrize("grupo, limite, minimo", [
    ("ajuste", 1, 0.80), ("ajuste", 5, 0.95),
    ("control", 1, 0.60), ("control", 5, 0.80), ("control", 10, 0.85),
])
def test_calidad_de_la_busqueda(grupo, limite, minimo):
    assert _acierto(CASOS[grupo], limite) >= minimo


def test_los_datos_apuntan_a_acciones_que_existen():
    nombres = yaml.safe_load((CARPETA / "nombres.yaml").read_text(encoding="utf-8"))
    assert set(nombres) == ACCIONES
    assert set(AYUDAS["alias"]) <= ACCIONES
    assert {a for x in AYUDAS["uipath"].values() for a in x} <= ACCIONES
    assert {a for g in CASOS.values() for ok in g.values() for a in ok} <= ACCIONES
    assert not CASOS["ajuste"].keys() & CASOS["control"].keys()


@pytest.mark.parametrize("nombre, acciones", AYUDAS["uipath"].items())
def test_actividad_de_uipath_por_su_nombre(nombre, acciones):
    for consulta in (nombre, "ui:" + nombre.replace(" ", "")):
        assert [e.accion for e in buscador.buscar(consulta, limite=len(acciones))] == acciones


def test_filtra_por_modulo_y_trae_las_variantes():
    r = buscador.buscar("cerrar el libro", modulo="excel")
    assert r[0].accion == "Excel.CloseExcel" and all(e.accion.startswith("Excel.") for e in r)
    assert "Excel.CloseExcel.Close" in {f.id for f in r[0].variantes}


def test_no_distingue_acentos_ni_mayusculas():
    assert buscador.buscar("EXPRESIÓN REGULAR") == buscador.buscar("expresion regular")


@pytest.mark.parametrize("consulta", ["", "de la", "xyzzy"])
def test_sin_coincidencias(consulta):
    assert buscador.buscar(consulta) == []


def test_cli_buscar(capsys):
    assert main(["buscar", "Filter Data Table", "--limite", "1"]) == 0
    assert "Variables.FilterDataTable  (captura propia)" in capsys.readouterr().out
    assert main(["buscar", "xyzzy"]) == 1
