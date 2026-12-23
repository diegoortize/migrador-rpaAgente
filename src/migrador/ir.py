"""Representación intermedia (IR): el formato neutro entre lectores y generadores.

Un lector (UiPath hoy; Blue Prism o Automation Anywhere mañana) produce un `Flujo`.
Los generadores (PAD hoy; Power Automate en la nube mañana) y el analizador solo
conocen la IR, nunca el formato de origen.

La IR se guarda como JSON con `Flujo.a_dict()`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Semáforo de migrabilidad.
VERDE = "verde"        # Se traduce sola con una plantilla verificada.
AMARILLO = "amarillo"  # Se traduce, pero hay que revisar (sintaxis aún no verificada en PAD).
ROJO = "rojo"          # No se traduce: queda un TODO para hacerlo a mano.

_ORDEN = {VERDE: 0, AMARILLO: 1, ROJO: 2}


def peor(*estados: str) -> str:
    """Devuelve el estado más grave de los dados."""
    return max(estados, key=_ORDEN.__getitem__, default=VERDE)


@dataclass
class Expresion:
    """Una expresión del origen y su traducción a PAD."""

    original: str            # Texto tal cual en el origen, p. ej. `"Total: " + x.ToString`.
    lenguaje: str = "vb"
    pad: str | None = None   # Traducción; None si no se pudo traducir.
    estado: str = VERDE
    nota: str = ""
    # Acciones que hay que ejecutar antes para poder calcular la expresión. Ejemplo:
    # `Now.ToString("dd_MM_yyyy")` necesita en PAD «fecha actual» y «fecha a texto».
    # Cada una es un dict neutro: {"accion": "fecha.actual", "salida": "FechaActual"}.
    previos: list[dict[str, Any]] = field(default_factory=list)

    def a_dict(self) -> dict[str, Any]:
        d = {"original": self.original, "lenguaje": self.lenguaje, "pad": self.pad, "estado": self.estado}
        if self.nota:
            d["nota"] = self.nota
        if self.previos:
            d["previos"] = self.previos
        return d


@dataclass
class Origen:
    """De dónde sale un paso: sirve para la trazabilidad (`@@source`) y el informe."""

    actividad: str           # p. ej. `If`, `ui:MessageBox`.
    id_ref: str = ""         # Identificador estable en el XAML, p. ej. `If_1`.
    nombre: str = ""         # Nombre visible (DisplayName).

    def a_dict(self) -> dict[str, Any]:
        return {"actividad": self.actividad, "id_ref": self.id_ref, "nombre": self.nombre}


@dataclass
class Paso:
    """Un paso del flujo.

    `accion` es el nombre canónico (ver el diccionario): `asignar`, `si`, `mientras`,
    `segun`, `mensaje.mostrar`... o `no_soportado`.
    `params` guarda los valores (texto fijo o `Expresion`).
    `bloques` guarda los pasos anidados: `entonces`, `sino`, `cuerpo`, `caso:<valor>`, `defecto`.
    """

    accion: str
    origen: Origen
    params: dict[str, Any] = field(default_factory=dict)
    bloques: dict[str, list["Paso"]] = field(default_factory=dict)
    estado: str = VERDE
    notas: list[str] = field(default_factory=list)

    def estado_total(self) -> str:
        """Estado del paso teniendo en cuenta sus expresiones (no sus hijos)."""
        exprs = [v.estado for v in self.params.values() if isinstance(v, Expresion)]
        return peor(self.estado, *exprs)

    def recorrer(self):
        yield self
        for hijos in self.bloques.values():
            for h in hijos:
                yield from h.recorrer()

    def a_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"accion": self.accion, "estado": self.estado_total(), "origen": self.origen.a_dict()}
        if self.params:
            d["params"] = {k: (v.a_dict() if isinstance(v, Expresion) else v) for k, v in self.params.items()}
        if self.bloques:
            d["bloques"] = {k: [p.a_dict() for p in v] for k, v in self.bloques.items()}
        if self.notas:
            d["notas"] = self.notas
        return d


@dataclass
class Variable:
    nombre: str
    tipo: str                         # Tipo neutro: texto, entero, decimal, booleano, fecha, otro:<tipo>.
    valor_inicial: Expresion | None = None
    direccion: str = ""               # Para argumentos: entrada, salida, entrada_salida.

    def a_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"nombre": self.nombre, "tipo": self.tipo}
        if self.valor_inicial is not None:
            d["valor_inicial"] = self.valor_inicial.a_dict()
        if self.direccion:
            d["direccion"] = self.direccion
        return d


@dataclass
class Flujo:
    nombre: str
    archivo: str
    origen: str = "uipath"
    variables: list[Variable] = field(default_factory=list)
    argumentos: list[Variable] = field(default_factory=list)
    pasos: list[Paso] = field(default_factory=list)

    def todos_los_pasos(self):
        for p in self.pasos:
            yield from p.recorrer()

    def a_dict(self) -> dict[str, Any]:
        return {
            "version_ir": "0.1",
            "flujo": self.nombre,
            "archivo": self.archivo,
            "origen": self.origen,
            "argumentos": [a.a_dict() for a in self.argumentos],
            "variables": [v.a_dict() for v in self.variables],
            "pasos": [p.a_dict() for p in self.pasos],
        }
