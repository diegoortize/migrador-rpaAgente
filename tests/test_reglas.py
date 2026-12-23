"""Reglas validadas en `ejemplos/PAD/reglas_validado.txt`: bucles, esperas, registro, Default y archivos de texto."""

import re
from pathlib import Path

import pytest

from migrador import catalogo
from migrador.catalogo import PROPIA
from migrador.diccionario import cargar
from migrador.generador.robin import OpcionesRobin, generar_robin
from migrador.ir import AMARILLO, ROJO, VERDE
from migrador.lector.xaml import _segundos, leer_xaml
from migrador.traductor.expresiones import traducir
from migrador.validador import AVISO, validar

MAIN = Path(__file__).parent / "fixtures/proyecto_reglas/Main.xaml"

ESPERADO = """\
SET int_Indice TO 0
SET RutaRegistro TO $'''C:\\\\Users\\\\Public\\\\Documents\\\\migrador.log'''
File.WriteText File: RutaRegistro TextToWrite: $'''[Info] Inicio''' AppendNewLine: True IfFileExists: File.IfFileExists.Append Encoding: File.FileEncoding.UTF8
File.WriteText File: RutaRegistro TextToWrite: $'''[Warn] Ruta: %in_Ruta%''' AppendNewLine: True IfFileExists: File.IfFileExists.Append Encoding: File.FileEncoding.UTF8
SET int_Indice TO -1
LOOP FOREACH item IN in_Nombres
    SET int_Indice TO int_Indice + 1
    IF int_Indice = 0 THEN
        NEXT LOOP
    ELSE
        EXIT LOOP
    END
END
LOOP FOREACH row IN in_Tabla
    IF row['Estado'] = $'''Pendiente''' THEN
        File.WriteText File: in_Ruta TextToWrite: $'''Cliente %row['Nombre']%''' AppendNewLine: True IfFileExists: File.IfFileExists.Append Encoding: File.FileEncoding.UTF8
    END
END
WAIT 90
File.WriteText File: $'''C:\\\\Datos\\\\salida.txt''' TextToWrite: $'''Hola''' AppendNewLine: False IfFileExists: File.IfFileExists.Overwrite Encoding: File.FileEncoding.UTF8
File.ReadTextFromFile.ReadText File: $'''C:\\\\Datos\\\\salida.txt''' Encoding: File.TextFileEncoding.UTF8 Content=> str_Texto
SWITCH str_Texto
    CASE = $'''Hola'''
        # Coincide
    DEFAULT
        WAIT 2
END
"""


def test_robin_de_las_reglas():
    robin = generar_robin(leer_xaml(MAIN), OpcionesRobin(encabezado=False))
    assert robin.splitlines() == ESPERADO.splitlines()
    assert validar(robin, ["in_Nombres", "in_Tabla", "in_Ruta"]) == []


def test_todo_verde():
    assert {p.estado_total() for p in leer_xaml(MAIN).todos_los_pasos()} == {VERDE}


def test_registro_de_pad_avisa_de_la_licencia():
    robin = generar_robin(leer_xaml(MAIN), OpcionesRobin(registro_pad=True))
    assert "Logging.LogMessage Message: $'''Ruta: %in_Ruta%''' LogLevel: Logging.LogLevel.WarningLevel" in robin
    assert "RutaRegistro" not in robin
    avisos = [p for p in validar(robin) if "premium" in p.mensaje]
    assert len(avisos) == 2 and all(p.gravedad == AVISO for p in avisos)


def test_verde_solo_con_captura_propia():
    c = catalogo.cargar()
    for nombre, datos in cargar().acciones.items():
        robin = datos.get("robin")
        if isinstance(robin, str) and (m := re.match(r"[A-Z]\w+(?:\.\w+)+", robin)):
            propia = c.ficha(m[0]).fuente == PROPIA
            assert datos["estado"] == (VERDE if propia else AMARILLO), nombre


@pytest.mark.parametrize("duracion, es_expresion, segundos", [
    ("00:00:05", False, "5"),
    ("00:00:00.5", False, "0.5"),
    ("1.02:00:00", False, "93600"),
    ("TimeSpan.FromMilliseconds(1500)", True, "1.5"),
    ("TimeSpan.FromMinutes(int_Min)", True, "int_Min * 60"),
    ("TimeSpan.FromSeconds(int_Seg)", True, "int_Seg"),
    ("New TimeSpan(0, 1, 5)", True, "65"),
    ("ts_Espera", True, None),
    ("TimeSpan.FromSeconds(a + b)", True, None),
])
def test_segundos(duracion, es_expresion, segundos):
    assert _segundos(duracion, es_expresion) == segundos


@pytest.mark.parametrize("vb, contexto, pad, estado", [
    ('row("Total")', "valor", "row['Total']", VERDE),
    ('row(0).ToString()', "texto", "row[0]", AMARILLO),
    ('"A" & row("B").ToString & "C"', "valor", "$'''A%row['B']%C'''", VERDE),
    ('row("Total") + 1', "valor", "row['Total'] + 1", VERDE),
])
def test_celdas_de_una_fila(vb, contexto, pad, estado):
    e = traducir(vb, contexto, {"row": "fila"})
    assert (e.pad, e.estado) == (pad, estado)


@pytest.mark.parametrize("vb", ['row("O\'Neil")', 'row("A").ToString.Trim', 'otra("A").ToString', 'row(columna)'])
def test_celdas_que_no_se_traducen(vb):
    assert traducir(vb, "valor", {"row": "fila"}).estado == ROJO
