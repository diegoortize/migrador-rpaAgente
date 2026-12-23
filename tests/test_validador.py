from pathlib import Path

import pytest

from migrador import catalogo
from migrador.cli import main
from migrador.validador import AVISO, ERROR, RECHAZO, bloquean, validar

RAIZ = Path(__file__).resolve().parents[1]
CAPTURAS = sorted((RAIZ / "ejemplos/PAD").rglob("*.txt"))
MENSAJE = (
    "Display.ShowMessageDialog.ShowMessage Title: $'''T''' Message: $'''M''' Icon: {icono} "
    "Buttons: Display.Buttons.OK DefaultButton: Display.DefaultButton.Button1 IsTopMost: False ButtonPressed=> B"
)
NUMERO = "Text.ToNumber Text: $'''abc''' Number=> Num\n"


def gravedades(robin, **opciones):
    return [p.gravedad for p in validar(robin, **opciones)]


@pytest.mark.parametrize("captura", CAPTURAS, ids=lambda f: f.stem)
def test_acepta_las_capturas_reales(captura):
    assert bloquean(validar(captura.read_text(encoding="utf-8-sig"))) == []


def test_acepta_todos_los_ejemplos_del_catalogo():
    malos = {}
    for f in catalogo.cargar().fichas.values():
        cierre = "\nEND" if f.clase in ("Condition", "While") else ""
        if problemas := bloquean(validar(f.ejemplo + cierre)):
            malos[f.id] = problemas
    assert malos == {}


def test_icono_de_error():
    (p,) = validar(MENSAJE.format(icono="Display.Icon.Error"))
    assert p.gravedad == RECHAZO and "ErrorIcon" in p.mensaje
    assert validar(MENSAJE.format(icono="Display.Icon.ErrorIcon")) == []


@pytest.mark.parametrize("robin", [
    "Excel.Inventada Instance: 1",
    "SET X TO %N + 1%",
    "SET Error TO 1",
    "SET 1abc TO 1",
    "SET X TO Correo.From",
    "SET X TO $'''%Correo.From%'''",
    "SET X TO $'''Joe's'''",
    "SET X TO $'''dice 'hola''''",
    "SET X TO $'''100% hecho'''",
    "SET X TO $'''C:\\Temp\\'''",
    "SET X TO $'''%A%\\%B%'''",
    "SET A TO 1 SET B TO 2",
    "IF 1 = 1 THEN",
    "END",
    "ELSE",
    "SWITCH 1\n    CASE Contains $'''b'''\nEND",
    "IF 1 = 2 THEN\nELSE IF (File.IfFile.Exists File: $'''a''') THEN\nEND",
    "File.IfFile.Exists File: $'''a'''",
    "REGION Datos",
    "@@otra: 1\nSET A TO 1",
    "@@copilotGeneratedAction: 'False'\n# comentario\nSET A TO 1",
    NUMERO + "ON ERROR\n    SET F TO 1\nON ERROR TextNotValidNumberError\n    SET F TO 2\nEND",
    NUMERO + "ON ERROR\n    SET F TO 1\nEND\nON ERROR\n    SET F TO 2\nEND",
])
def test_lo_que_pad_descarta(robin):
    assert RECHAZO in gravedades(robin)


@pytest.mark.parametrize("robin", [
    "Clipboard.SetText Text: 1 Text: 2",
    "Clipboard.SetText Texto: 1",
    "Text.ChangeCase Text: $'''a''' NewCase: UpperCase Result=> T",
    "SET X TO Clipboard.GetText",
    NUMERO + "ON ERROR NoExiste\n    SET F TO 1\nEND",
    NUMERO + "ON ERROR\n    Clipboard.SetText Text: 1\nEND",
    "Text.ChangeCase Text: $'''a''' NewCase: Text.CaseOption.UpperCase Result=> T\nON ERROR\n    SET F TO 1\nEND",
])
def test_lo_que_se_pega_con_error(robin):
    encontradas = gravedades(robin)
    assert ERROR in encontradas and RECHAZO not in encontradas


@pytest.mark.parametrize("robin", [
    "SET X TO $''''''",
    "SET X TO $'''Joe\\'s'''",
    "SET X TO $'''100%% hecho'''",
    "SET X TO $'''línea 1\nEND\n# no es comentario'''",
    "SET X TO 1 # nota",
    "/# varias\nlíneas #/\nSET X TO 1",
    "SET Fila TO {'From': 'a'}\nSET X TO $'''%Fila['From']%'''",
    "BLOCK 'Leer datos'\nON BLOCK ERROR all\n    SET F TO 1\nEND\nEND",
    "SET L TO [1, 2]\nLOOP FOREACH E IN L\n    NEXT LOOP\nEND",
    "SWITCH 1\n    CASE = 1\n        WAIT 1\n    DEFAULT\n        WAIT 2\nEND",
    "WAIT (File.WaitForFile.Created File: $'''a''')\nON ERROR\n    SET F TO 1\nEND",
    NUMERO + "ON ERROR REPEAT 2 TIMES WAIT 1\nON ERROR TextNotValidNumberError\n    SET F TO 1\nON ERROR\n    SET F TO 2\nEND",
])
def test_formas_validas(robin):
    assert validar(robin) == []


def test_variables_del_flujo():
    assert gravedades("SET X TO in_Ruta") == [AVISO]
    assert gravedades("SET X TO in_Ruta", variables=["in_Ruta"]) == []


def test_linea_del_problema_tras_un_texto_de_varias_lineas():
    (p,) = validar("SET A TO $'''uno\r\ndos'''\r\nEND")
    assert p.linea == 3


def test_comando_validar(tmp_path, capsys):
    archivo = tmp_path / "flujo.txt"
    archivo.write_text(MENSAJE.format(icono="Display.Icon.Error"), encoding="utf-8")
    assert main(["validar", str(archivo)]) == 1
    assert "línea 1 [rechazo]" in capsys.readouterr().out
    archivo.write_text("SET X TO 1", encoding="utf-8")
    assert main(["validar", str(archivo)]) == 0


@pytest.mark.parametrize("proyecto", ["Poc_01_If", "Poc_02_While", "Poc_03_Switch", "Poc_04_Excel"])
def test_lo_generado_supera_el_validador(proyecto, tmp_path):
    assert main(["convertir", str(RAIZ / "ejemplos/uipath" / proyecto), "-o", str(tmp_path)]) == 0
