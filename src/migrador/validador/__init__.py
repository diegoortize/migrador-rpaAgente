"""Validador de texto Robin: detecta antes de pegar lo que PAD no aceptaría.

PAD descarta todo el pegado sin avisar si una sola línea es inválida. Aquí se comprueban las
acciones, sus parámetros y sus valores contra el catálogo, y la sintaxis contra las reglas
publicadas en PAD Robin Action KB (ver `migrador/catalogo/ORIGEN.md`).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from migrador.catalogo import Catalogo, Ficha, cargar
from migrador.validador.texto import Sentencia, separar

RECHAZO = "rechazo"
"""PAD descarta todo el pegado."""
ERROR = "error"
"""Se pega, pero la acción queda marcada con error."""
AVISO = "aviso"
"""Puede ser correcto; conviene revisarlo."""

RESERVADAS = frozenset(
    "from to step end in then if else loop foreach while set wait next exit label goto call case "
    "default switch block error on not and or mod true false global disable function throw".split()
)

_NOMBRE = r"[^\W\d]\w*"
_ACCION = re.compile(rf"({_NOMBRE}(?:\.\w+)+)(?:\s+(.*))?$", re.S)
_ARGUMENTO = re.compile(r"(?:^|(?<=\s))(\w+)\s?(=>|:)\s?")
_COMPARADOR = re.compile(r"(=|<>|>=|<=|>|<)\s*\S")
_ENTRE_COMILLAS = re.compile(r"'(?:\\.|[^'\\])*'", re.S)
_EN_MANEJADOR = re.compile(r"(SET|CALL|GOTO|THROW\s+ERROR)\b", re.I)
_OTRA_SENTENCIA = re.compile(rf"\s(SET\s+{_NOMBRE}\s+TO|CALL\s+{_NOMBRE}|GOTO\s+{_NOMBRE})\b", re.I)
# Palabras que aparecen en expresiones y no son variables.
_NO_VARIABLES = RESERVADAS | {"appmask", "imgrepo", "retrytype", "isuserdefinederrorcode", "times", "repeat"}


@dataclass(frozen=True)
class Problema:
    linea: int
    gravedad: str
    mensaje: str

    def __str__(self) -> str:
        return f"línea {self.linea} [{self.gravedad}]: {self.mensaje}"


def validar(robin: str, variables: Iterable[str] = (), catalogo: Catalogo | None = None) -> list[Problema]:
    """Problemas del texto Robin, por línea. `variables`: las que ya existen en el flujo."""
    return _Validador(catalogo or cargar(), variables).revisar(robin)


def bloquean(problemas: Iterable[Problema]) -> list[Problema]:
    """Solo lo que impide usar el texto en PAD (sin los avisos)."""
    return [p for p in problemas if p.gravedad != AVISO]


@dataclass
class _Bloque:
    tipo: str  # IF, SWITCH, LOOP, BLOCK, ON ERROR u ON BLOCK ERROR
    linea: int
    ficha: Ficha | None = None  # acción a la que atiende un ON ERROR
    general: bool = False  # ya apareció el caso ON ERROR sin nombre


class _Validador:
    def __init__(self, catalogo: Catalogo, variables: Iterable[str]) -> None:
        self.catalogo = catalogo
        self.definidas = {v.lower() for v in variables}
        self.usadas: list[tuple[int, str]] = []
        self.problemas: list[Problema] = []
        self.pila: list[_Bloque] = []
        # Acción de la sentencia anterior: es a la que se aplica un ON ERROR.
        self.anterior: Ficha | None = None
        self.anterior_es_espera = False

    def revisar(self, robin: str) -> list[Problema]:
        sentencias, errores = separar(robin)
        for linea, grave, mensaje in errores:
            self._anotar(linea, RECHAZO if grave else AVISO, mensaje)
        self.lineas = re.split(r"\r\n|\r|\n", robin)
        for s in sentencias:
            self._sentencia(s)
        for b in self.pila:
            self._anotar(b.linea, RECHAZO, f"{b.tipo} sin su END")
        avisadas = set()
        for linea, nombre in self.usadas:
            if nombre.lower() not in self.definidas | avisadas:
                avisadas.add(nombre.lower())
                self._anotar(linea, AVISO, f"la variable {nombre} no se define en este texto")
        return sorted(self.problemas, key=lambda p: p.linea)

    def _anotar(self, linea: int, gravedad: str, mensaje: str) -> None:
        self.problemas.append(Problema(linea, gravedad, mensaje))

    # --- Sentencias ---------------------------------------------------------------

    def _sentencia(self, s: Sentencia) -> None:
        texto = re.sub(r"^DISABLE\s+", "", s.texto, flags=re.I)
        anterior, espera = self.anterior, self.anterior_es_espera
        self.anterior, self.anterior_es_espera = None, False

        for e in s.expresiones:
            self._expresion(s.linea, e)
        if re.match(r"\*\*(REGION\b|ENDREGION$)", texto, re.I):
            self.anterior, self.anterior_es_espera = anterior, espera
            return
        if texto.startswith("@@"):
            self._anotacion(s.linea, texto)
            return
        if "%" in texto:
            self._anotar(s.linea, RECHAZO, "% fuera de un texto: escribe la variable o la expresión sin %")
            return

        en_manejador = bool(self.pila) and self.pila[-1].tipo in ("ON ERROR", "ON BLOCK ERROR")
        if en_manejador and not re.match(r"(END$|ON\s)", texto, re.I) and not _EN_MANEJADOR.match(texto):
            self._anotar(s.linea, ERROR, "dentro de un manejador de errores solo caben SET, CALL, GOTO y THROW ERROR")

        if _OTRA_SENTENCIA.search(texto):
            self._anotar(s.linea, RECHAZO, "hay dos sentencias en la misma línea")
            return

        if m := re.match(r"ON\s+(BLOCK\s+)?ERROR\b\s*(.*)$", texto, re.I | re.S):
            self._on_error(s.linea, bool(m[1]), m[2], anterior, espera)
            return
        self._estructura(s.linea, texto)

    def _estructura(self, linea: int, t: str) -> None:
        if m := re.match(r"SET\s+(\S+)\s+TO\s+(.+)$", t, re.I | re.S):
            self._definir(linea, m[1])
            if self.catalogo.ficha(m[2]):
                self._anotar(linea, ERROR, f"SET no admite una acción ({m[2]}): usa su salida «=> variable»")
            else:
                self._expresion(linea, m[2])
        elif m := re.match(r"ELSE\s+IF\s+(.+)\s+THEN$", t, re.I | re.S):
            self._exigir(linea, "IF", "ELSE IF")
            if self._accion_entre_parentesis(m[1]):
                self._anotar(linea, RECHAZO, "ELSE IF no admite una acción: usa ELSE con un IF anidado")
            else:
                self._expresion(linea, m[1])
        elif re.match(r"ELSE$", t, re.I):
            self._exigir(linea, "IF", "ELSE")
        elif m := re.match(r"IF\s+(.+)\s+THEN$", t, re.I | re.S):
            self._condicion(linea, m[1], "Condition")
            self.pila.append(_Bloque("IF", linea))
        elif m := re.match(r"SWITCH\s+(.+)$", t, re.I | re.S):
            self._expresion(linea, m[1])
            self.pila.append(_Bloque("SWITCH", linea))
        elif m := re.match(r"CASE\s+(.+)$", t, re.I | re.S):
            self._exigir(linea, "SWITCH", "CASE")
            if _COMPARADOR.match(m[1]):
                self._expresion(linea, m[1])
            else:
                self._anotar(linea, RECHAZO, "CASE solo admite una comparación, como «CASE = 1»")
        elif re.match(r"DEFAULT$", t, re.I):
            self._exigir(linea, "SWITCH", "DEFAULT")
        elif m := re.match(r"LOOP\s+FOREACH\s+(\S+)\s+IN\s+(.+)$", t, re.I | re.S):
            self._definir(linea, m[1])
            self._expresion(linea, m[2])
            self.pila.append(_Bloque("LOOP", linea))
        elif m := re.match(r"LOOP\s+WHILE\s+(.+)$", t, re.I | re.S):
            self._condicion(linea, m[1], "While")
            self.pila.append(_Bloque("LOOP", linea))
        elif m := re.match(r"LOOP\s+(\S+)\s+FROM\s+(.+?)\s+TO\s+(.+?)(?:\s+STEP\s+(.+))?$", t, re.I | re.S):
            self._definir(linea, m[1])
            for e in m.groups()[1:]:
                self._expresion(linea, e or "")
            self.pila.append(_Bloque("LOOP", linea))
        elif re.match(r"END$", t, re.I):
            if not self.pila:
                self._anotar(linea, RECHAZO, "END sin nada que cerrar")
            else:
                self.pila.pop()
        elif re.match(r"BLOCK(\s+(\w+|'.+'))?$", t, re.I):
            self.pila.append(_Bloque("BLOCK", linea))
        elif re.match(r"(EXIT|NEXT)\s+LOOP$", t, re.I):
            if not any(b.tipo == "LOOP" for b in self.pila):
                self._anotar(linea, ERROR, f"{t} fuera de un bucle")
        elif re.match(r"EXIT\s+FUNCTION$", t, re.I):
            self._anotar(linea, AVISO, "EXIT FUNCTION solo vale dentro de un subflujo")
        elif re.match(r"NEXT\s+ACTION$", t, re.I):
            pass  # Solo tiene sentido en un manejador, donde ya se ha señalado.
        elif m := re.match(rf"CALL\s+(?:{_NOMBRE})(?:\s+(.*))?$", t, re.I | re.S):
            # Los argumentos dependen del subflujo, que no viaja en el texto.
            for _, separador, valor in _argumentos(m[1] or ""):
                self._definir(linea, valor) if separador == "=>" else self._expresion(linea, valor)
        elif re.match(rf"(LABEL|GOTO)\s+{_NOMBRE}$|EXIT(\s+Code:.*)?$|THROW\s+ERROR\b", t, re.I | re.S):
            pass
        elif m := re.match(r"ERROR\s*=>\s*(\S+)", t, re.I):
            self._definir(linea, m[1])
        elif m := re.match(r"WAIT\s+(.+)$", t, re.I | re.S):
            self.anterior_es_espera = True
            self._condicion(linea, re.sub(r"\)\s+FOR\s+.+$", ")", m[1], flags=re.I | re.S), "Wait")
        elif m := _ACCION.match(t):
            self._accion(linea, m[1], m[2] or "", "Action")
        else:
            self._anotar(linea, RECHAZO, f"sentencia no reconocida: {t[:60]}")

    def _exigir(self, linea: int, tipo: str, palabra: str) -> None:
        if not self.pila or self.pila[-1].tipo != tipo:
            self._anotar(linea, RECHAZO, f"{palabra} fuera de un {tipo}")

    def _anotacion(self, linea: int, texto: str) -> None:
        clave = texto[2:].split(":")[0].strip().lower()
        # @@source: el catálogo dice que PAD lo rechaza, pero en el nuestro funciona (source_y_aumentar.txt).
        if clave not in ("source", "copilotgeneratedaction"):
            self._anotar(linea, RECHAZO, f"PAD no admite la anotación @@{clave}")
        siguiente = self.lineas[linea].strip() if linea < len(self.lineas) else ""
        if not siguiente or siguiente.startswith(("#", "/#", "**")):
            self._anotar(linea, RECHAZO, f"@@{clave} debe ir justo antes de una acción")
        elif re.match(r"(IF|ELSE|LOOP|SWITCH|CASE|DEFAULT|BLOCK|ON|END)\b", siguiente, re.I):
            self._anotar(linea, AVISO, f"@@{clave} antes de {siguiente.split()[0]}: sin probar en PAD")

    def _on_error(self, linea: int, de_bloque: bool, resto: str, accion: Ficha | None, espera: bool) -> None:
        tipo = "ON BLOCK ERROR" if de_bloque else "ON ERROR"
        actual = self.pila[-1] if self.pila and self.pila[-1].tipo == tipo else None
        if actual is None:
            if de_bloque and not (self.pila and self.pila[-1].tipo == "BLOCK"):
                self._anotar(linea, RECHAZO, "ON BLOCK ERROR fuera de un BLOCK")
            if not de_bloque and accion is None and not espera:
                self._anotar(linea, RECHAZO, "ON ERROR debe ir justo después de la acción que atiende")
            elif accion and not espera and not accion.admite_on_error:
                self._anotar(linea, ERROR, f"{accion.id} no admite ON ERROR: usa BLOCK con ON BLOCK ERROR")
            actual = _Bloque(tipo, linea, accion)
            self.pila.append(actual)
        if re.match(r"REPEAT\b", resto, re.I):
            if de_bloque:
                self._anotar(linea, ERROR, "ON BLOCK ERROR no admite REPEAT")
            return
        if actual.general:
            self._anotar(linea, RECHAZO, f"el {tipo} sin nombre debe ser el último caso")
        if not resto or (de_bloque and resto.lower() == "all"):
            actual.general = True
            return
        nombre, _, extra = resto.partition(" ")
        if nombre.upper() == "GOTO":
            self._anotar(linea, RECHAZO, "GOTO va en una línea propia dentro del ON ERROR")
        elif de_bloque:
            if "isuserdefinederrorcode" not in extra.lower():
                self._anotar(linea, ERROR, f"ON BLOCK ERROR {nombre} necesita «IsUserDefinedErrorCode: True»")
        elif actual.ficha and nombre.lower() not in (e.lower() for e in actual.ficha.errores):
            self._anotar(linea, ERROR, f"{actual.ficha.id} no declara el error {nombre}")

    # --- Acciones -----------------------------------------------------------------

    def _accion_entre_parentesis(self, texto: str) -> re.Match[str] | None:
        """La acción de `(Modulo.Accion ...)`, o None si es una expresión normal."""
        if not (texto.startswith("(") and texto.endswith(")")):
            return None
        m = _ACCION.match(texto[1:-1].strip())
        if not m or m[1].split(".")[0].lower() not in self.catalogo.modulos:
            return None
        return m if self.catalogo.ficha(m[1]) or _ARGUMENTO.match(m[2] or "") else None

    def _condicion(self, linea: int, texto: str, clase: str) -> None:
        if m := self._accion_entre_parentesis(texto):
            self._accion(linea, m[1], m[2] or "", clase)
        else:
            self._expresion(linea, texto)

    def _accion(self, linea: int, nombre: str, resto: str, clase: str) -> None:
        ficha = self.catalogo.ficha(nombre)
        if ficha is None:
            cerca = self.catalogo.parecidas(nombre)
            pista = f"; ¿quizá {', '.join(cerca)}?" if cerca else ""
            self._anotar(linea, RECHAZO, f"la acción {nombre} no existe en el catálogo{pista}")
            return
        self.anterior = ficha
        if ficha.premium:
            self._anotar(linea, AVISO, f"{ficha.id} necesita licencia premium para ejecutarse")
        if ficha.clase != clase:
            forma = {"Action": "sola en su línea", "Condition": "como IF (...) THEN",
                     "Wait": "como WAIT (...)", "While": "como LOOP WHILE (...)"}[ficha.clase]
            self._anotar(linea, RECHAZO, f"{ficha.id} se escribe {forma}")

        vistos: set[str] = set()
        for arg, separador, valor in _argumentos(resto):
            if arg.lower() in vistos:
                self._anotar(linea, ERROR, f"{arg} está repetido")
            vistos.add(arg.lower())
            if separador == "=>":
                if arg.lower() not in (x.lower() for x in ficha.salidas):
                    self._anotar(linea, ERROR, f"{ficha.id} no tiene la salida {arg}")
                self._definir(linea, valor)
            else:
                self._entrada(linea, ficha, arg, valor)
        for falta in ficha.obligatorias:
            if falta.lower() not in vistos:
                self._anotar(linea, AVISO, f"{ficha.id} suele llevar {falta}")

    def _entrada(self, linea: int, ficha: Ficha, arg: str, valor: str) -> None:
        p = ficha.entrada(arg)
        if p is None:
            otras = [v for v in ficha.variantes if (f := self.catalogo.ficha(v)) and f.entrada(arg)]
            pista = f"; sí lo tiene {', '.join(otras[:3])}" if otras else ""
            self._anotar(linea, ERROR, f"{ficha.id} no tiene el parámetro {arg}{pista}")
        elif not valor or valor == "``":
            self._anotar(linea, ERROR, f"{arg} está vacío")
            return
        elif p.valores:
            prefijo, _, final = valor.rpartition(".")
            if final.lower() not in (v.lower() for v in p.valores):
                self._anotar(linea, RECHAZO, f"{valor} no es válido en {arg}. Valores: {', '.join(p.valores)}")
            elif p.prefijo and prefijo.lower() != p.prefijo.lower():
                self._anotar(linea, ERROR, f"{arg} se escribe {p.prefijo}.{final}")
            return
        # Las acciones de Variables que modifican en el sitio también crean la variable.
        if p and ficha.id.startswith("Variables.") and re.fullmatch(_NOMBRE, valor):
            if p.tipo.startswith(("List", "DataTable")) and not ficha.salidas:
                self.definidas.add(valor.lower())
            elif re.search(r"\.(In|De)creaseVariable$", ficha.id) and p.nombre == "Value":
                self.definidas.add(valor.lower())
        self._expresion(linea, valor)

    # --- Nombres y expresiones ----------------------------------------------------

    def _definir(self, linea: int, nombre: str) -> None:
        base = re.match(r"\w*", nombre)[0]
        if not re.match(_NOMBRE, nombre):
            self._anotar(linea, RECHAZO, f"{nombre} no es un nombre de variable válido")
        elif base.lower() in RESERVADAS:
            self._anotar(linea, RECHAZO, f"{base} es una palabra reservada de PAD: usa otro nombre de variable")
        self.definidas.add(base.lower())

    def _expresion(self, linea: int, texto: str) -> None:
        limpio = _ENTRE_COMILLAS.sub("''", texto)
        # Los valores fijos (Modulo.Tipo.Valor) no son variables ni propiedades.
        limpio = re.sub(
            r"\b(\w+)(?:\.\w+){2}",
            lambda m: "" if m[1].lower() in self.catalogo.modulos and m[1].lower() not in self.definidas else m[0],
            limpio,
        )
        for m in re.finditer(r"\.\s*([^\W\d]\w*)", limpio):
            if m[1].lower() in RESERVADAS:
                self._anotar(linea, RECHAZO, f".{m[1]} es una palabra reservada: escribe ['{m[1]}']")
        for m in re.finditer(rf"(?<![\w.]){_NOMBRE}(?!\w|\s*\(|\s*:)", limpio):
            if m[0].lower() not in _NO_VARIABLES:
                self.usadas.append((linea, m[0]))


def _argumentos(texto: str) -> list[tuple[str, str, str]]:
    """`A: 1 B=> x` → [("A", ":", "1"), ("B", "=>", "x")]."""
    # Se buscan sobre una copia sin el contenido entrecomillado, de la misma longitud.
    mascara = _ENTRE_COMILLAS.sub(lambda m: "'" * len(m[0]), texto)
    marcas = list(_ARGUMENTO.finditer(mascara))
    fines = [m.start() for m in marcas[1:]] + [len(texto)]
    return [(m[1], m[2], texto[m.end():fin].strip()) for m, fin in zip(marcas, fines)]
