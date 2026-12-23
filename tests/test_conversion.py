"""Pruebas de punta a punta: XAML de UiPath → IR → Robin, comparado con capturas reales de PAD."""

import json
import re
from pathlib import Path

import pytest

from migrador.analizador.informe import resumir
from migrador.cli import main
from migrador.diccionario import cargar
from migrador.generador.robin import OpcionesRobin, generar_robin
from migrador.ir import AMARILLO, ROJO, VERDE
from migrador.lector.xaml import leer_xaml

RAIZ = Path(__file__).resolve().parents[1]
UIPATH = RAIZ / "ejemplos" / "uipath"
PAD = RAIZ / "ejemplos" / "PAD"
MIXTO = Path(__file__).parent / "fixtures" / "proyecto_mixto"
REGLAS = Path(__file__).parent / "fixtures" / "proyecto_reglas"

# Las capturas usan este título y esta variable de botón.
OPCIONES_POC = OpcionesRobin(titulo_mensaje="PoC", variable_boton="BotonPoC", encabezado=False)


def _lineas(texto: str) -> list[str]:
    return [l for l in texto.replace("\r\n", "\n").split("\n") if l.strip()]


def _convertir(ejemplo: str) -> list[str]:
    return _lineas(generar_robin(leer_xaml(UIPATH / ejemplo / "Main.xaml"), OPCIONES_POC))


@pytest.mark.parametrize("ejemplo", ["Poc_01_If", "Poc_03_Switch"])
def test_generado_igual_a_captura_de_pad(ejemplo):
    esperado = _lineas((PAD / f"{ejemplo}.txt").read_text(encoding="utf-8"))
    assert _convertir(ejemplo) == esperado


def test_while_igual_salvo_el_incremento():
    # La captura usa «Aumentar variable»; el migrador traduce cada Assign como SET,
    # forma ya validada en PAD (ejemplos/PAD/control_flujo.txt).
    esperado = _lineas((PAD / "Poc_02_While.txt").read_text(encoding="utf-8"))
    esperado[2] = "    SET int_Contador TO int_Contador + 1"
    assert _convertir("Poc_02_While") == esperado


def test_ir_del_if():
    flujo = leer_xaml(UIPATH / "Poc_01_If" / "Main.xaml").a_dict()
    assert flujo["variables"] == [{"nombre": "int_Numero", "tipo": "entero"}]
    asignar, si = flujo["pasos"]
    assert asignar["accion"] == "asignar" and asignar["origen"]["id_ref"] == "Assign_1"
    assert si["accion"] == "si"
    assert si["params"]["condicion"]["pad"] == "int_Numero > 3"
    assert set(si["bloques"]) == {"entonces", "sino"}
    json.dumps(flujo)  # La IR se puede guardar como JSON.


def test_ejemplos_reales_todo_verde():
    for ejemplo in ["Poc_01_If", "Poc_02_While", "Poc_03_Switch"]:
        r = resumir([leer_xaml(UIPATH / ejemplo / "Main.xaml")])
        assert r.por_estado[VERDE] == r.total > 0, ejemplo


def test_proyecto_mixto_semaforo():
    flujo = leer_xaml(MIXTO / "Main.xaml")
    r = resumir([flujo])
    assert (r.por_estado[VERDE], r.por_estado[AMARILLO], r.por_estado[ROJO]) == (13, 0, 1)
    assert [a.nombre for a in flujo.argumentos] == ["in_Cliente", "out_Total"]


def _comienzos_verificados() -> tuple[str, ...]:
    """Inicio de cada plantilla del diccionario (de capturas reales o del catálogo)."""
    plantillas = []
    for datos in cargar().acciones.values():
        robin = datos.get("robin")
        plantillas += list(robin.values()) if isinstance(robin, dict) else [robin] if robin else []
    return ("#",) + tuple(p.split("{")[0].split(" ")[0] for p in plantillas)


_XAML = [UIPATH / "Poc_01_If" / "Main.xaml", UIPATH / "Poc_02_While" / "Main.xaml",
         UIPATH / "Poc_03_Switch" / "Main.xaml", MIXTO / "Main.xaml", REGLAS / "Main.xaml"] + sorted((UIPATH / "Poc_04_Excel").glob("*.xaml"))


@pytest.mark.parametrize("xaml", _XAML, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_solo_sintaxis_verificada(xaml):
    # Si el generador escribe algo que no viene del diccionario, PAD podría descartar todo el pegado.
    comienzos = _comienzos_verificados()
    for linea in _lineas(generar_robin(leer_xaml(xaml))):
        assert linea.strip().startswith(comienzos), linea


# --- Poc_04_Excel: Excel, subflujos con argumentos, renombrar con fecha -----------------

POC4 = UIPATH / "Poc_04_Excel"


def _esperado_poc4(nombre: str, cambios: dict[str, str]) -> list[str]:
    lineas = _lineas((PAD / "Poc_04_Excel" / f"{nombre}.txt").read_text(encoding="utf-8"))
    return [cambios.get(l, l) for l in lineas]


def _generado_poc4(nombre: str) -> list[str]:
    texto = generar_robin(leer_xaml(POC4 / f"{nombre}.xaml"), OpcionesRobin(encabezado=False))
    return [l for l in _lineas(texto) if not l.lstrip().startswith("#")]


CERRAR = "Excel.CloseExcel.Close Instance: ExcelInstance"
CERRAR_GUARDAR = "Excel.CloseExcel.CloseAndSave Instance: ExcelInstance"


def test_poc4_main():
    esperado = _esperado_poc4("Main", {
        # En PAD la entrada del subflujo se llamó «Archivo»; el migrador conserva el nombre de UiPath.
        "CALL Obtener_Datos_Excel Archivo: str_RutaExcel out_dt_Datos=> dt_Facturas":
            "CALL Obtener_Datos_Excel in_str_RutaExcel: str_RutaExcel out_dt_Datos=> dt_Facturas",
    })
    # Tras añadir la hoja, el migrador guarda (las actividades Workbook de UiPath guardan el libro).
    esperado[esperado.index(CERRAR)] = CERRAR_GUARDAR
    assert _generado_poc4("Main") == esperado


def test_poc4_obtener_datos():
    assert _generado_poc4("Obtener_Datos_Excel") == _esperado_poc4("Obtener_Datos_Excel", {
        l: l.replace("Path: Archivo", "Path: in_str_RutaExcel")
        for l in _lineas((PAD / "Poc_04_Excel" / "Obtener_Datos_Excel.txt").read_text(encoding="utf-8"))
    })


def test_poc4_escribir_guarda_al_cerrar():
    # La captura no incluía el Log Message final del proyecto de UiPath.
    ruta = r"SET RutaRegistro TO $'''C:\\Users\\Public\\Documents\\migrador.log'''"
    registro = (
        "File.WriteText File: RutaRegistro TextToWrite: $'''[Info] Se ingresaron los datos filtrados''' "
        "AppendNewLine: True IfFileExists: File.IfFileExists.Append Encoding: File.FileEncoding.UTF8"
    )
    esperado = _esperado_poc4("Escribir_Excel", {CERRAR: CERRAR_GUARDAR})
    assert _generado_poc4("Escribir_Excel") == [ruta] + esperado + [registro]


def test_poc4_linq_queda_en_rojo():
    flujo = leer_xaml(POC4 / "Filtrar_Pendientes.xaml")
    assert {p.estado_total() for p in flujo.pasos} == {ROJO}
    assert _generado_poc4("Filtrar_Pendientes") == []


def test_poc4_recurso_de_archivo_no_genera_paso():
    # `Archivo = LocalResource.FromPath(in_str_RutaExcel)` se resuelve a la ruta.
    flujo = leer_xaml(POC4 / "Obtener_Datos_Excel.xaml")
    assert [p.accion for p in flujo.pasos] == ["excel.leer_hoja"]
    assert flujo.pasos[0].params["ruta"].pad == "in_str_RutaExcel"


def test_lo_rojo_queda_como_todo():
    texto = generar_robin(leer_xaml(MIXTO / "Main.xaml"))
    assert "# TODO [rojo] Assign «Contar filas» (Assign_4)" in texto
    assert "dt_Datos.Rows.Count" in texto
    assert "SET out_Total" not in texto


def test_cli_convertir(tmp_path, capsys):
    assert main(["convertir", str(UIPATH / "Poc_01_If"), "-o", str(tmp_path)]) == 0
    robin = (tmp_path / "Main.robin.txt").read_bytes()
    assert b"\r\n" in robin and b"IF int_Numero > 3 THEN" in robin
    assert json.loads((tmp_path / "Main.ir.json").read_text(encoding="utf-8"))["flujo"] == "Main"
    assert "100%" in (tmp_path / "informe.md").read_text(encoding="utf-8")
