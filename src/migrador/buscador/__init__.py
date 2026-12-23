"""Buscador de acciones de PAD a partir de una descripción en español.

Busca por palabras (BM25) sobre el nombre en español, los alias, el identificador, el módulo y
los parámetros de cada acción. Agrupa las variantes: primero se elige la acción y después,
con su ficha, la variante que tiene los parámetros necesarios.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from migrador import catalogo
from migrador.catalogo import Catalogo, Ficha

_CARPETA = Path(__file__).parent

# Cuánto cuenta una palabra según dónde aparece.
_PESOS = {"nombre": 3.0, "alias": 3.0, "id": 1.5, "modulo": 1.0, "parametros": 0.3}
_PESO_SINONIMO = 0.6
_PESO_COBERTURA = 0.7
_K1, _B = 1.2, 0.5

_VACIAS = frozenset(
    "a al ante con de del desde donde el ella en entre es esa ese esta este la las le lo los mi o otra otro para "
    "por que se si sin sobre su sus un una uno unos unas y ya the of to in on from with and or is hacer".split()
)
# Terminaciones que se recortan para igualar plurales y conjugaciones. De más larga a más corta.
_TERMINACIONES = (
    "aciones", "acion", "iendo", "ando", "arlo", "erlo", "irlo", "ados", "adas", "idos", "idas",
    "ado", "ada", "ido", "ida", "ces", "ar", "er", "ir", "es", "as", "os", "a", "e", "o", "s", "z",
)


@dataclass(frozen=True)
class Encontrada:
    accion: str
    """Módulo y acción, sin la variante: `Excel.CloseExcel`."""
    nombre: str
    puntos: float
    variantes: tuple[Ficha, ...]


def _raiz(palabra: str) -> str:
    for t in _TERMINACIONES:
        if palabra.endswith(t) and len(palabra) - len(t) >= 3:
            return palabra[: -len(t)]
    return palabra


def _palabras(texto: str) -> list[str]:
    """Raíces de las palabras con significado. Separa también `DeleteRow` en `delete` y `row`."""
    texto = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", texto)
    plano = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return [_raiz(p) for p in re.findall(r"[a-z0-9]+", plano) if p not in _VACIAS]


def _junto(texto: str) -> str:
    return re.sub(r"[^a-z]", "", re.sub(r"^\w+:", "", texto.lower()))


class Buscador:
    def __init__(self, cat: Catalogo | None = None) -> None:
        cat = cat or catalogo.cargar()
        nombres = yaml.safe_load((_CARPETA / "nombres.yaml").read_text(encoding="utf-8"))
        ayudas = yaml.safe_load((_CARPETA / "sinonimos.yaml").read_text(encoding="utf-8"))
        self._sinonimos: dict[str, set[str]] = {}
        for grupo in ayudas["grupos"]:
            raices = {r for termino in grupo for r in _palabras(termino)}
            for r in raices:
                self._sinonimos.setdefault(r, set()).update(raices - {r})

        # Las actividades de UiPath se reconocen por su nombre exacto (`Read Range`, `ReadRange`).
        self._actividades = {_junto(n): acciones for n, acciones in ayudas["uipath"].items()}

        self._variantes: dict[str, list[Ficha]] = {}
        for f in cat.fichas.values():
            self._variantes.setdefault(".".join(f.id.split(".")[:2]), []).append(f)
        self.nombres = {a: nombres.get(a, a) for a in self._variantes}

        self._documentos: dict[str, Counter[str]] = {}
        for accion, fichas in self._variantes.items():
            modulo, corto = accion.split(".")
            campos = {
                "nombre": self.nombres[accion],
                "alias": ayudas["alias"].get(accion, ""),
                "id": corto,
                "modulo": modulo,
                "parametros": " ".join({p.nombre for f in fichas for p in f.entradas} | {f.id.split(".")[-1] for f in fichas}),
            }
            pesos: Counter[str] = Counter()
            for campo, texto in campos.items():
                for p in set(_palabras(texto)):
                    pesos[p] = max(pesos[p], _PESOS[campo])
            self._documentos[accion] = pesos
        self._largo = {a: sum(d.values()) for a, d in self._documentos.items()}
        self._medio = sum(self._largo.values()) / len(self._largo)
        apariciones = Counter(p for d in self._documentos.values() for p in d)
        total = len(self._documentos)
        self._rareza = {p: math.log(1 + (total - n + 0.5) / (n + 0.5)) for p, n in apariciones.items()}

    def buscar(self, consulta: str, modulo: str | None = None, limite: int = 5) -> list[Encontrada]:
        """Acciones más parecidas a la consulta, de mejor a peor."""
        palabras = dict.fromkeys(_palabras(consulta))
        importancia = {p: self._importancia(p) for p in palabras}
        directas = self._actividades.get(_junto(consulta), [])
        puntuadas = []
        for accion, documento in self._documentos.items():
            if modulo and accion.split(".")[0].lower() != modulo.lower():
                continue
            aportes = {p: self._aporta(p, documento, self._largo[accion]) for p in palabras}
            puntos = sum(aportes.values())
            if puntos > 0:
                # Mejor la acción que cubre toda la consulta que la que repite una sola palabra.
                cubierto = sum(importancia[p] for p, v in aportes.items() if v > 0) / sum(importancia.values())
                puntos *= (1 - _PESO_COBERTURA) + _PESO_COBERTURA * cubierto
            if accion in directas:
                puntos += 1000 - 100 * directas.index(accion)
            if puntos > 0:
                puntuadas.append((puntos, accion))
        puntuadas.sort(key=lambda x: (-x[0], x[1]))
        return [
            Encontrada(a, self.nombres[a], round(p, 2), tuple(self._variantes[a])) for p, a in puntuadas[:limite]
        ]

    def _importancia(self, palabra: str) -> float:
        """Rareza de la palabra (o de su sinónimo más común). Las desconocidas apenas cuentan."""
        conocidas = [self._rareza[p] for p in {palabra, *self._sinonimos.get(palabra, ())} if p in self._rareza]
        return min(conocidas, default=0.5)

    def _aporta(self, palabra: str, documento: Counter[str], largo: float) -> float:
        """Lo que suma una palabra de la consulta: ella misma o su mejor sinónimo, no ambos."""
        def valor(p: str) -> float:
            peso = documento.get(p, 0)
            if not peso:
                return 0.0
            return self._rareza[p] * peso * (_K1 + 1) / (peso + _K1 * (1 - _B + _B * largo / self._medio))

        sinonimos = max((valor(s) for s in self._sinonimos.get(palabra, ())), default=0.0)
        return max(valor(palabra), _PESO_SINONIMO * sinonimos)


@lru_cache(maxsize=1)
def cargar() -> Buscador:
    return Buscador()


def buscar(consulta: str, modulo: str | None = None, limite: int = 5) -> list[Encontrada]:
    return cargar().buscar(consulta, modulo, limite)
