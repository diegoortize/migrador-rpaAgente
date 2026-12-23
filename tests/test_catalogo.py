import hashlib
import re
from pathlib import Path

import pytest

from migrador import catalogo
from migrador.catalogo import PROPIA, TERCEROS
from migrador.cli import main

RAIZ = Path(__file__).resolve().parents[1]
DATOS = RAIZ / "src/migrador/catalogo/datos"
CAPTURAS = sorted((RAIZ / "ejemplos/PAD").rglob("*.txt"))


@pytest.mark.parametrize("archivo, huella", [
    ("PAD_Robin_ActionKB.json", "3c00db63d71f36a4e63d618378ffbdb6ac432aecc4a6b4d1474f3706fe8fcced"),
    ("PAD_Robin_TypeReference.json", "85a46924e4d6341e1acb47942e700a2ec0d935f4ab6fd37edb44987033b834aa"),
])
def test_los_datos_de_terceros_no_se_modifican(archivo, huella):
    assert hashlib.sha256((DATOS / archivo).read_bytes()).hexdigest() == huella


def test_cada_ficha_dice_su_fuente():
    c = catalogo.cargar()
    assert len(c.fichas) == 1135
    propia = c.ficha("Variables.FilterDataTable")
    assert (propia.fuente, propia.captura) == (PROPIA, "ejemplos/PAD/Poc_04_Excel/Filtrar_Pendientes.txt")
    assert c.ficha("Logging.LogMessage").fuente == TERCEROS


def test_propias_coincide_con_las_capturas():
    en_capturas: dict[str, set[str]] = {}
    for f in CAPTURAS:
        texto = f.read_text(encoding="utf-8-sig").split("# [ControlRepository]")[0]
        for accion in re.findall(r"^\s*([A-Z]\w+(?:\.\w+)+) \w+(?::|=>)", texto, re.M):
            en_capturas.setdefault(accion, set()).add(f.relative_to(RAIZ).as_posix())
    propias = {f.id: f.captura for f in catalogo.cargar().fichas.values() if f.fuente == PROPIA}
    assert set(propias) == set(en_capturas)
    assert all(captura in en_capturas[i] for i, captura in propias.items())


def test_comando_catalogo(capsys):
    assert main(["catalogo", "excel.closeexcel.close"]) == 0
    assert "captura propia" in capsys.readouterr().out
    assert main(["catalogo", "LogMessage"]) == 1
    assert "Logging.LogMessage" in capsys.readouterr().out
