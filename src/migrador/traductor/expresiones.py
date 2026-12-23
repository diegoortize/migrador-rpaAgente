"""Traductor de expresiones: VB.NET (UiPath) → expresiones de Power Automate Desktop.

Cubre el subconjunto del MVP:

- Literales: texto `"abc"` → `$'''abc'''`, números, `True`/`False`.
- Variables: `x` → `x`; `x.ToString` → `x` (PAD convierte a texto solo).
- Aritmética y comparaciones: `a + 1`, `x > 3`, `a = b`, `a <> b`.
- Concatenación de texto con `&` o `+`: `"Total: " + x.ToString` → `$'''Total: %x%'''`.
- Fecha actual con formato: `Now.ToString("dd_MM_yyyy")` → `%str_FechaActual%`, más dos
  acciones previas: fecha actual y fecha a texto (ver `ejemplos/PAD/Poc_04_Excel/Main.txt`).
- Celdas de una fila dentro de «para cada»: `row("Estado").ToString` → `row['Estado']`,
  verificado en `ejemplos/PAD/reglas_validado.txt`. Por posición (`row(0)`) sigue en amarillo.
- Lógica `AndAlso`/`Not` → `AND`/`NOT` (verificado en `ejemplos/PAD/demo_mixto_validado.txt`);
  `OrElse` → `OR` sigue en amarillo hasta capturarlo.

Todo lo demás (llamadas a métodos, propiedades, LINQ, `New`, `Nothing`...) queda en rojo:
se conserva el texto original para revisarlo a mano.

Cada traducción indica dónde se usa (`contexto`), porque PAD escribe distinto un valor
de una acción, un `SET` y una condición:

- `texto`: parámetro de texto de una acción (p. ej. el mensaje). Una variable sola va
  sin adornos (`Message: x`, verificado en `ejemplos/PAD/Poc_02_While.txt`).
- `valor`: lado derecho de un `SET`.
- `condicion`: condición de `IF` / `LOOP WHILE`.
"""

from __future__ import annotations

import re

from migrador.ir import AMARILLO, ROJO, VERDE, Expresion, peor

_TOKEN = re.compile(
    r"""
    \s*(?:
      (?P<texto>"(?:[^"]|"")*")
    | (?P<numero>\d+(?:\.\d+)?)
    | (?P<ident>[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*(?:\(\))?)
    | (?P<sufijo>\.ToString(?:\(\))?)
    | (?P<op><>|<=|>=|[-+*/&=<>(),])
    )""",
    re.VERBOSE,
)

_LOGICOS = {"andalso": "AND", "and": "AND", "orelse": "OR", "or": "OR", "not": "NOT"}
_LOGICOS_VERIFICADOS = {"AND", "NOT"}
_BOOLEANOS = {"true": "True", "false": "False"}
_SUFIJOS_TEXTO = (".ToString", ".ToString()")
_FECHA_ACTUAL = {"now.tostring", "datetime.now.tostring"}


def _agrupar_fechas(toks: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """`Now.ToString ( "fmt" )` → un único token `("fecha", fmt)`."""
    salida, i = [], 0
    while i < len(toks):
        t, v = toks[i]
        if (
            t == "ident" and v.lower() in _FECHA_ACTUAL and i + 3 < len(toks)
            and toks[i + 1][1] == "(" and toks[i + 2][0] == "texto" and toks[i + 3][1] == ")"
        ):
            salida.append(("fecha", toks[i + 2][1][1:-1].replace('""', '"')))
            i += 4
            continue
        salida.append((t, v))
        i += 1
    return salida


def _fecha(formato: str, expr: Expresion, ctx: dict) -> str:
    """Añade a `expr` las acciones previas de una fecha con formato; devuelve la variable de texto."""
    ctx["fechas"] = ctx.get("fechas", 0) + 1
    sufijo = "" if ctx["fechas"] == 1 else str(ctx["fechas"])
    fecha, texto = f"FechaActual{sufijo}", f"str_FechaActual{sufijo}"
    contenido, _, _ = _literal_texto(formato)
    expr.previos.append({"accion": "fecha.actual", "salida": fecha})
    expr.previos.append(
        {"accion": "fecha.a_texto", "fecha": fecha, "formato": f"$'''{contenido}'''", "salida": texto}
    )
    return texto


class _NoTraducible(Exception):
    pass


def _agrupar_celdas(toks: list[tuple[str, str]], tipos: dict[str, str]) -> list[tuple[str, str]]:
    """`row ( "Col" ) .ToString` → un único token `("celda", "row['Col']")` si `row` es una fila.

    Con `.ToString` el token es `celda_texto`, para saber que un `+` concatena.
    """
    salida, i = [], 0
    while i < len(toks):
        tipo, valor = toks[i]
        base = re.sub(r"\.item$", "", valor, flags=re.I)
        if (
            tipo == "ident" and tipos.get(base) == "fila" and i + 3 < len(toks)
            and toks[i + 1][1] == "(" and toks[i + 2][0] in ("texto", "numero") and toks[i + 3][1] == ")"
        ):
            clave = toks[i + 2][1]
            if toks[i + 2][0] == "texto":
                if re.search(r"['\\%]|\"\"", clave):
                    raise _NoTraducible(f"nombre de columna con caracteres especiales: {clave}")
                clave = f"'{clave[1:-1]}'"
            i += 4
            es_texto = i < len(toks) and toks[i][0] == "sufijo"
            salida.append(("celda_texto" if es_texto else "celda", f"{base}[{clave}]"))
            i += es_texto
            continue
        if tipo == "sufijo":
            raise _NoTraducible("usa propiedades o métodos de .NET")
        salida.append((tipo, valor))
        i += 1
    return salida


def _tokens(texto: str) -> list[tuple[str, str]]:
    pos, salida = 0, []
    texto = texto.strip()
    while pos < len(texto):
        m = _TOKEN.match(texto, pos)
        if not m or m.end() == pos:
            raise _NoTraducible(f"no se reconoce «{texto[pos:].strip()[:20]}»")
        tipo = m.lastgroup
        salida.append((tipo, m.group(tipo)))
        pos = m.end()
    return salida


def _literal_texto(contenido: str) -> tuple[str, str, str]:
    """Contenido de un literal VB (sin comillas) → (texto para `$'''...'''`, estado, nota)."""
    contenido = contenido.replace('""', '"')
    if "'''" in contenido:
        raise _NoTraducible("el texto contiene comillas triples")
    estado, notas = VERDE, []
    if "\\" in contenido:
        # PAD escribe la barra invertida duplicada (verificado en Poc_04_Excel/Main.txt).
        contenido = contenido.replace("\\", "\\\\")
    if "%" in contenido:
        contenido = contenido.replace("%", "%%")
        estado, notas = AMARILLO, notas + ["signo % escapado como %%: verificar en PAD"]
    return contenido, estado, "; ".join(notas)


def _operando(tipo: str, valor: str) -> tuple[str, str]:
    """Traduce un identificador. Devuelve (nombre PAD, estado)."""
    for sufijo in _SUFIJOS_TEXTO:
        if valor.endswith(sufijo):
            valor = valor[: -len(sufijo)]
            break
    if "." in valor or valor.endswith("()"):
        raise _NoTraducible("usa propiedades o métodos de .NET")
    if valor.lower() == "nothing" or valor.lower() == "new":
        raise _NoTraducible(f"«{valor}» no tiene equivalente directo")
    return valor, VERDE


def _es_texto(tipo: str, valor: str, tipos: dict[str, str]) -> bool:
    if tipo in ("texto", "celda_texto"):
        return True
    if tipo == "ident":
        base = valor.split(".")[0]
        return tipos.get(base) == "texto" or valor.endswith(_SUFIJOS_TEXTO)
    return False


def _concatenacion(toks, tipos, expr, ctx) -> tuple[str, str, str]:
    """`"a" + x + "b"` → `$'''a%x%b'''`. Solo admite operandos unidos por `+` o `&`."""
    if len(toks) % 2 == 0:
        raise _NoTraducible("concatenación incompleta")
    partes, estado, notas = [], VERDE, []
    for i, (tipo, valor) in enumerate(toks):
        if i % 2 == 1:
            if valor not in ("+", "&"):
                raise _NoTraducible("concatenación mezclada con otras operaciones")
            continue
        if tipo == "texto":
            contenido, est, nota = _literal_texto(valor[1:-1])
            partes.append(contenido)
            estado = peor(estado, est)
            if nota:
                notas.append(nota)
        elif tipo == "ident":
            nombre, est = _operando(tipo, valor)
            partes.append(f"%{nombre}%")
        elif tipo == "numero":
            partes.append(valor)
        elif tipo.startswith("celda"):
            partes.append(f"%{valor}%")
        elif tipo == "fecha":
            partes.append(f"%{_fecha(valor, expr, ctx)}%")
        else:
            raise _NoTraducible("concatenación con paréntesis u operadores")
    return "$'''" + "".join(partes) + "'''", estado, "; ".join(notas)


def traducir(
    original: str, contexto: str = "valor", tipos: dict[str, str] | None = None, ctx: dict | None = None
) -> Expresion:
    """Traduce una expresión VB. Nunca lanza: lo que no sabe traducir lo marca en rojo.

    `ctx` es estado compartido dentro de un mismo flujo (p. ej. cuántas variables de
    fecha se han creado, para no repetir nombres).
    """
    tipos = tipos or {}
    ctx = ctx if ctx is not None else {}
    expr = Expresion(original=original)
    try:
        toks = _agrupar_celdas(_agrupar_fechas(_tokens(original)), tipos)
        celdas = any(t.startswith("celda") and v.endswith("]") and not v.endswith("']") for t, v in toks)
        if not toks:
            raise _NoTraducible("expresión vacía")

        for (t1, v1), (_, v2) in zip(toks, toks[1:]):
            if t1 == "ident" and v2 == "(" and v1.lower() not in _LOGICOS:
                raise _NoTraducible(f"llama al método o función .NET «{v1}»")

        # Caso 1: un único operando.
        if len(toks) == 1:
            tipo, valor = toks[0]
            if tipo == "texto":
                contenido, expr.estado, expr.nota = _literal_texto(valor[1:-1])
                expr.pad = f"$'''{contenido}'''"
            elif tipo == "numero" or tipo.startswith("celda"):
                expr.pad = valor
            elif tipo == "fecha":
                nombre = _fecha(valor, expr, ctx)
                expr.pad = f"$'''%{nombre}%'''" if contexto == "texto" else nombre
            elif tipo == "ident" and valor.lower() in _BOOLEANOS:
                expr.pad = _BOOLEANOS[valor.lower()]
            elif tipo == "ident":
                expr.pad, expr.estado = _operando(tipo, valor)
            else:
                raise _NoTraducible(f"operador suelto «{valor}»")
            return _avisar_celda(expr) if celdas else expr

        # Caso 2: concatenación de texto.
        hay_ampersand = any(v == "&" for _, v in toks)
        hay_texto = any(_es_texto(t, v, tipos) or t == "fecha" for t, v in toks)
        hay_comparacion = any(v in ("=", "<>", "<", ">", "<=", ">=") for t, v in toks if t == "op")
        if (hay_ampersand or hay_texto) and not hay_comparacion and contexto != "condicion":
            expr.pad, expr.estado, expr.nota = _concatenacion(toks, tipos, expr, ctx)
            return _avisar_celda(expr) if celdas else expr

        # Caso 3: aritmética, comparaciones y lógica.
        partes, estado, notas = [], VERDE, []
        for tipo, valor in toks:
            if tipo == "texto":
                contenido, est, nota = _literal_texto(valor[1:-1])
                partes.append(f"$'''{contenido}'''")
                # Comparar con un texto está verificado (reglas_validado.txt); otras operaciones, no.
                estado = peor(estado, est if hay_comparacion else AMARILLO)
                notas.append(nota or ("" if hay_comparacion else "texto dentro de una operación: verificar en PAD"))
            elif tipo == "numero" or tipo.startswith("celda"):
                partes.append(valor)
            elif tipo == "ident" and valor.lower() in _LOGICOS:
                operador = _LOGICOS[valor.lower()]
                partes.append(operador)
                if operador not in _LOGICOS_VERIFICADOS:
                    estado = peor(estado, AMARILLO)
                    notas.append(f"operador {operador} sin verificar en PAD")
            elif tipo == "ident" and valor.lower() in _BOOLEANOS:
                partes.append(_BOOLEANOS[valor.lower()])
            elif tipo == "ident":
                if valor.lower() == "mod":
                    raise _NoTraducible("operador Mod")
                nombre, _ = _operando(tipo, valor)
                partes.append(nombre)
            elif valor in ("(", ")"):
                partes.append(valor)
                estado = peor(estado, AMARILLO)
                notas.append("paréntesis sin verificar en PAD")
            elif valor == ",":
                raise _NoTraducible("lista de argumentos")
            elif tipo == "fecha":
                raise _NoTraducible("fecha con formato dentro de una operación")
            else:
                partes.append(valor)
        texto = " ".join(partes).replace("( ", "(").replace(" )", ")")
        if contexto == "texto":
            # Un parámetro de texto con una operación: se interpola el resultado.
            texto = f"$'''%{texto}%'''"
            estado = peor(estado, AMARILLO)
            notas.append("operación dentro de un texto: verificar en PAD")
        expr.pad, expr.estado = texto, estado
        expr.nota = "; ".join(dict.fromkeys(n for n in notas if n))
        return _avisar_celda(expr) if celdas else expr
    except _NoTraducible as e:
        expr.pad, expr.estado, expr.nota, expr.previos = None, ROJO, str(e), []
        return expr


def _avisar_celda(expr: Expresion) -> Expresion:
    expr.estado = peor(expr.estado, AMARILLO)
    expr.nota = "; ".join(filter(None, [expr.nota, "celda por posición: sintaxis del catálogo"]))
    return expr


def partir_comparacion(pad: str) -> tuple[str, str, str] | None:
    """`a < 3` → (`a`, `<`, `3`) si es una comparación simple; si no, None.

    PAD escribe la condición de `LOOP WHILE` con cada lado entre paréntesis:
    `LOOP WHILE (int_Contador) < (3)` (ver `ejemplos/PAD/Poc_02_While.txt`).
    """
    m = re.fullmatch(r"\s*(\S+)\s*(<>|<=|>=|=|<|>)\s*(\S+)\s*", pad)
    return (m.group(1), m.group(2), m.group(3)) if m else None
