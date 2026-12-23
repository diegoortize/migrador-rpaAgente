from pathlib import Path

import pytest

from migrador.cli import main
from migrador.lector.proyecto import ProyectoInvalido, leer_proyecto

FIXTURE = Path(__file__).parent / "fixtures" / "proyecto_basico"


def test_lee_project_json():
    p = leer_proyecto(FIXTURE)
    assert p.nombre == "ProyectoBasico"
    assert p.principal == "Main.xaml"
    assert p.lenguaje_expresiones == "VisualBasic"
    assert p.framework == "Windows"
    assert "UiPath.Excel.Activities" in p.dependencias
    assert not p.usa_reframework


def test_encuentra_xaml_e_ignora_carpetas_internas():
    p = leer_proyecto(FIXTURE)
    assert p.flujos == ["Main.xaml", "Subflujos/Procesar.xaml"]


def test_carpeta_sin_project_json(tmp_path):
    with pytest.raises(ProyectoInvalido):
        leer_proyecto(tmp_path)


def test_cli_inventario(capsys):
    assert main(["inventario", str(FIXTURE)]) == 0
    salida = capsys.readouterr().out
    assert "ProyectoBasico" in salida
    assert "Main.xaml (principal)" in salida
