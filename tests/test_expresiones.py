import pytest

from migrador.ir import AMARILLO, ROJO, VERDE
from migrador.traductor.expresiones import partir_comparacion, traducir


@pytest.mark.parametrize(
    "vb, contexto, pad, estado",
    [
        ('"El numero es mayor"', "texto", "$'''El numero es mayor'''", VERDE),
        ("int_Contador.ToString", "texto", "int_Contador", VERDE),
        ("int_Contador + 1", "valor", "int_Contador + 1", VERDE),
        ("int_Numero > 3", "condicion", "int_Numero > 3", VERDE),
        ("x <> 0", "condicion", "x <> 0", VERDE),
        ('"Total: " + x.ToString', "texto", "$'''Total: %x%'''", VERDE),
        ('"Hola " & nombre & "!"', "valor", "$'''Hola %nombre%!'''", VERDE),
        ('"Dice ""hola"""', "valor", "$'''Dice \"hola\"'''", VERDE),
        ("a > 1 AndAlso b < 2", "condicion", "a > 1 AND b < 2", VERDE),
        ("a > 1 OrElse b < 2", "condicion", "a > 1 OR b < 2", AMARILLO),
        ('"C:\\temp"', "valor", "$'''C:\\\\temp'''", VERDE),
    ],
)
def test_traduce(vb, contexto, pad, estado):
    e = traducir(vb, contexto)
    assert (e.pad, e.estado) == (pad, estado)


def test_fecha_actual_con_formato_genera_acciones_previas():
    # Igual que ejemplos/PAD/Poc_04_Excel/Main.txt
    e = traducir('"Facturas_Filtradas_"+now.ToString("dd_MM_yyyy")', "texto")
    assert (e.pad, e.estado) == ("$'''Facturas_Filtradas_%str_FechaActual%'''", VERDE)
    assert e.previos == [
        {"accion": "fecha.actual", "salida": "FechaActual"},
        {"accion": "fecha.a_texto", "fecha": "FechaActual", "formato": "$'''dd_MM_yyyy'''", "salida": "str_FechaActual"},
    ]


def test_dos_fechas_no_repiten_nombre():
    ctx = {}
    traducir('Now.ToString("yyyy")', "valor", ctx=ctx)
    assert traducir('Now.ToString("MM")', "valor", ctx=ctx).pad == "str_FechaActual2"


@pytest.mark.parametrize("vb", ["dt.Rows.Count", "Now.AddDays(1)", "lista.Where(Function(x) x > 1)", "a Mod 2"])
def test_lo_que_no_sabe_queda_en_rojo(vb):
    e = traducir(vb)
    assert e.estado == ROJO and e.pad is None and e.nota


def test_concatena_si_la_variable_es_texto():
    assert traducir("saludo + nombre", "valor", {"saludo": "texto"}).pad == "$'''%saludo%%nombre%'''"


def test_partir_comparacion():
    assert partir_comparacion("int_Contador < 3") == ("int_Contador", "<", "3")
    assert partir_comparacion("a < 3 AND b") is None
