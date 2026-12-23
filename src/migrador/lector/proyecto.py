"""Descubre un proyecto UiPath: lee project.json y localiza sus XAML.

Es la primera pieza del lector: todavía no interpreta las actividades,
solo dice qué hay en el proyecto y con qué opciones fue creado.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

CARPETAS_IGNORADAS = {".local", ".settings", ".objects", ".project", ".screenshots", ".tmh", ".entities"}


class ProyectoInvalido(Exception):
    """La carpeta no contiene un proyecto UiPath que se pueda leer."""


@dataclass
class ProyectoUiPath:
    carpeta: Path
    nombre: str
    principal: str
    lenguaje_expresiones: str
    framework: str
    dependencias: dict[str, str] = field(default_factory=dict)
    flujos: list[str] = field(default_factory=list)

    @property
    def usa_reframework(self) -> bool:
        nombres = {Path(f).name.lower() for f in self.flujos}
        return {"getappcredential.xaml", "settransactionstatus.xaml"} <= nombres or any(
            Path(f).parts[0].lower() == "framework" for f in self.flujos if len(Path(f).parts) > 1
        )


def leer_proyecto(carpeta: str | Path) -> ProyectoUiPath:
    carpeta = Path(carpeta)
    ruta_json = carpeta / "project.json"
    if not ruta_json.is_file():
        raise ProyectoInvalido(f"No se encontró project.json en {carpeta}")
    try:
        datos = json.loads(ruta_json.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        raise ProyectoInvalido(f"project.json no es JSON válido: {e}") from e

    flujos = sorted(
        p.relative_to(carpeta).as_posix()
        for p in carpeta.rglob("*.xaml")
        if not CARPETAS_IGNORADAS.intersection(p.relative_to(carpeta).parts)
    )

    return ProyectoUiPath(
        carpeta=carpeta,
        nombre=datos.get("name", carpeta.name),
        principal=datos.get("main", "Main.xaml"),
        # Los proyectos antiguos no traen el campo: entonces son VB.
        lenguaje_expresiones=datos.get("expressionLanguage", "VisualBasic"),
        framework=datos.get("targetFramework", "Legacy"),
        dependencias=dict(datos.get("dependencies", {})),
        flujos=flujos,
    )
