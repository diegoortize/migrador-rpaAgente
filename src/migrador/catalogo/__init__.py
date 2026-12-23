"""Catálogo de acciones de PAD: ficha exacta de cada acción y de dónde sale.

Combina dos fuentes: nuestras capturas (`propias.yaml`), con prioridad, y el catálogo
externo PAD Robin Action KB (ver `ORIGEN.md`).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from difflib import get_close_matches
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Any

import yaml

_CARPETA = Path(__file__).parent

PROPIA = "captura propia"
TERCEROS = "verificado por terceros"


@dataclass(frozen=True)
class Parametro:
    nombre: str
    tipo: str
    valores: tuple[str, ...] = ()
    prefijo: str = ""
    """Prefijo completo de los valores fijos, como `Display.Icon`. Vacío si no se conoce."""


@dataclass(frozen=True)
class Ficha:
    id: str
    clase: str
    """`Action`, `Condition` (IF ... THEN), `Wait` (WAIT ...) o `While` (LOOP WHILE ...)."""
    plantilla: str
    ejemplo: str
    entradas: tuple[Parametro, ...]
    salidas: tuple[str, ...]
    obligatorias: tuple[str, ...]
    """Entradas que la plantilla deja en blanco: suelen necesitar valor."""
    variantes: tuple[str, ...]
    admite_on_error: bool
    errores: tuple[str, ...]
    fuente: str
    captura: str = ""
    premium: bool = False
    """Necesita licencia premium de Power Automate para ejecutarse."""

    def entrada(self, nombre: str) -> Parametro | None:
        return next((p for p in self.entradas if p.nombre.lower() == nombre.lower()), None)


@dataclass(frozen=True)
class Catalogo:
    version: str
    pad: str
    fichas: dict[str, Ficha] = field(repr=False)
    """Por identificador en minúsculas: PAD no distingue mayúsculas al pegar."""

    @cached_property
    def modulos(self) -> frozenset[str]:
        return frozenset(i.split(".")[0] for i in self.fichas)

    def ficha(self, accion: str) -> Ficha | None:
        return self.fichas.get(accion.lower())

    def parecidas(self, accion: str, cuantas: int = 3) -> list[str]:
        cerca = get_close_matches(accion.lower(), self.fichas, n=cuantas, cutoff=0.6)
        return [self.fichas[i].id for i in cerca]

    def que_contienen(self, texto: str) -> list[str]:
        return [f.id for i, f in self.fichas.items() if texto.lower() in i]


def _parametro(datos: dict[str, Any], ejemplo: str) -> Parametro:
    valores = tuple(datos.get("enumValues") or ())
    prefijo = ""
    if valores:
        m = re.search(rf"\b{re.escape(datos['name'])}: (\w+(?:\.\w+)+)\.\w+", ejemplo)
        prefijo = m[1] if m else ""
    return Parametro(datos["name"], datos["type"], valores, prefijo)


def _ficha(datos: dict[str, Any], propia: dict[str, Any] | None, premium: bool) -> Ficha:
    propia = propia or {}
    errores = datos["error_handling"]
    en_blanco = re.findall(r"(\w+): ``", datos["template"])
    return Ficha(
        id=datos["actionId"],
        clase=datos["kind"],
        plantilla=datos["template"],
        ejemplo=datos["golden_example"],
        entradas=tuple(_parametro(p, datos["golden_example"]) for p in datos["input_params"]),
        salidas=tuple(p["name"] for p in datos["output_params"])
        + tuple(propia.get("salidas_extra", ())),
        obligatorias=tuple(p for p in en_blanco if p not in propia.get("opcionales", ())),
        variantes=tuple(datos["sibling_selectors"]),
        admite_on_error=errores["on_error"],
        errores=tuple(errores["errors"]),
        fuente=PROPIA if propia else TERCEROS,
        captura=propia.get("fuente", ""),
        premium=premium,
    )


@lru_cache(maxsize=1)
def cargar() -> Catalogo:
    datos = json.loads((_CARPETA / "datos" / "PAD_Robin_ActionKB.json").read_text(encoding="utf-8-sig"))
    nuestro = yaml.safe_load((_CARPETA / "propias.yaml").read_text(encoding="utf-8"))
    premium, propias = nuestro["premium"], nuestro["acciones"]
    fichas = {
        a["actionId"].lower(): _ficha(a, propias.get(a["actionId"]), a["module"] in premium)
        for a in datos["actions"]
    }
    ausentes = [i for i in propias if i.lower() not in fichas]
    if ausentes:
        raise ValueError(f"propias.yaml cita acciones que no están en el catálogo: {ausentes}")
    return Catalogo(version=datos["version"], pad=datos["pad_build"], fichas=fichas)
