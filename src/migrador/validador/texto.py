"""Separa un texto Robin en sentencias y comprueba los textos `$'''...'''`."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Sentencia:
    linea: int
    texto: str = ""
    """La sentencia con cada `$'''...'''` sustituido por `''`."""
    expresiones: list[str] = field(default_factory=list)
    """Contenido de cada `%...%` que aparece dentro de los textos."""


def separar(robin: str) -> tuple[list[Sentencia], list[tuple[int, bool, str]]]:
    """Sentencias (sin comentarios) y fallos de los textos, como (línea, grave, mensaje).

    Son graves los que hacen que PAD descarte todo el pegado.
    """
    t = robin.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    sentencias: list[Sentencia] = []
    errores: list[tuple[int, bool, str]] = []
    actual = Sentencia(1)
    linea, i = 1, 0

    def cerrar() -> None:
        actual.texto = actual.texto.strip()
        if actual.texto:
            sentencias.append(actual)

    while i < len(t):
        vacia = not actual.texto.strip()
        if t[i] == "\n":
            cerrar()
            linea, i = linea + 1, i + 1
            actual = Sentencia(linea)
        elif vacia and t.startswith("# [ControlRepository]", i):
            break  # Sigue la definición de los elementos de UI, en JSON.
        elif vacia and t.startswith("/#", i):
            fin = t.find("#/", i + 2)
            fin = len(t) if fin < 0 else fin + 2
            linea += t.count("\n", i, fin)
            actual.linea, i = linea, fin
        elif t[i] == "#" and (vacia or actual.texto[-1].isspace()):
            fin = t.find("\n", i)
            i = len(t) if fin < 0 else fin
        elif t.startswith("$'''", i):
            fin, expresiones, fallos = _texto(t, i + 4)
            errores += [(linea + t.count("\n", i, p), grave, m) for p, grave, m in fallos]
            actual.texto += "''"
            actual.expresiones += expresiones
            linea += t.count("\n", i, fin)
            i = fin
        else:
            actual.texto += t[i]
            i += 1
    cerrar()
    return sentencias, errores


def _texto(t: str, i: int) -> tuple[int, list[str], list[tuple[int, bool, str]]]:
    """Recorre un texto desde después de `$'''`. Devuelve (fin, expresiones, fallos)."""
    inicio, expresiones, fallos = i, [], []
    while i < len(t):
        if t[i] == "\\":
            if t.startswith("\\%", i):
                fin = _fin_expresion(t, i + 2)
                if fin is None:
                    fallos.append((i, False, "PAD pierde el porcentaje de \\%: escribe %%"))
                else:
                    fallos.append((i, True, "\\ justo antes de una variable: escribe \\\\%Variable%"))
                i = i + 2 if fin is None else fin + 1
            else:
                i += 2
        elif t.startswith("''''", i):
            fallos.append((i, True, "un texto no puede acabar en apóstrofo sin escapar: escribe \\'"))
            return i + 4, expresiones, fallos
        elif t.startswith("'''", i):
            return i + 3, expresiones, fallos
        elif t[i] == "'":
            fallos.append((i, True, "apóstrofo sin escapar dentro de un texto: escribe \\'"))
            i += 1
        elif t.startswith("%%", i):
            i += 2
        elif t[i] == "%":
            fin = _fin_expresion(t, i + 1)
            if fin is None:
                fallos.append((i, True, "% suelto dentro de un texto: escribe %%"))
                i += 1
            else:
                expresiones.append(t[i + 1:fin])
                i = fin + 1
        else:
            i += 1
    fallos.append((inicio, True, "texto sin cerrar (una \\ justo antes de ''' debe ir duplicada)"))
    return i, expresiones, fallos


def _fin_expresion(t: str, i: int) -> int | None:
    """Posición del % que cierra la expresión, sin contar los que van entre comillas."""
    comillas = False
    while i < len(t) and t[i] != "\n":
        if not comillas and t.startswith("'''", i):
            return None
        if t[i] == "'":
            comillas = not comillas
        elif t[i] == "%" and not comillas:
            return i
        i += 1
    return None
