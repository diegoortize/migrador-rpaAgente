"""Diccionario de acciones: tabla de equivalencias UiPath → acción canónica → Robin."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

_RUTA = Path(__file__).with_name("acciones.yaml")


@dataclass(frozen=True)
class Diccionario:
    acciones: dict[str, dict[str, Any]]
    pendientes: dict[str, str]

    def accion_de(self, actividad: str) -> str | None:
        """Nombre canónico de la acción para una actividad de UiPath, o None."""
        for nombre, datos in self.acciones.items():
            if actividad in datos.get("uipath", []):
                return nombre
        return None

    def por_verificar(self, accion: str) -> bool:
        """La plantilla sale del catálogo y aún no se ha pegado en nuestro PAD."""
        return self.acciones.get(accion, {}).get("estado") == "amarillo"

    def motivo_pendiente(self, actividad: str) -> str | None:
        return self.pendientes.get(actividad)

    def robin(self, accion: str, parte: str | None = None) -> str:
        plantilla = self.acciones[accion]["robin"]
        return plantilla[parte] if parte else plantilla


@lru_cache(maxsize=1)
def cargar(ruta: str | Path = _RUTA) -> Diccionario:
    datos = yaml.safe_load(Path(ruta).read_text(encoding="utf-8"))
    return Diccionario(acciones=datos["acciones"], pendientes=datos.get("pendientes", {}))
