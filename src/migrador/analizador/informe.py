"""Analizador: mide cuánto de un proyecto se migra solo (verde), con revisión (amarillo) o a mano (rojo)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from migrador.ir import AMARILLO, ROJO, VERDE, Flujo, Paso

_ICONO = {VERDE: "🟢", AMARILLO: "🟡", ROJO: "🔴"}


def _contables(flujo: Flujo) -> list[Paso]:
    return list(flujo.todos_los_pasos())


@dataclass
class Resumen:
    total: int = 0
    por_estado: Counter = field(default_factory=Counter)
    por_actividad: dict[str, Counter] = field(default_factory=dict)
    hallazgos: list[tuple[str, str, Paso]] = field(default_factory=list)  # (archivo, estado, paso)

    def agregar(self, flujo: Flujo) -> None:
        for paso in _contables(flujo):
            estado = paso.estado_total()
            self.total += 1
            self.por_estado[estado] += 1
            self.por_actividad.setdefault(paso.origen.actividad, Counter())[estado] += 1
            if estado != VERDE:
                self.hallazgos.append((flujo.archivo, estado, paso))

    def porcentaje(self, estado: str) -> float:
        return 100.0 * self.por_estado[estado] / self.total if self.total else 0.0


def resumir(flujos: list[Flujo]) -> Resumen:
    r = Resumen()
    for f in flujos:
        r.agregar(f)
    return r


def _motivo(paso: Paso) -> str:
    notas = list(paso.notas)
    for v in paso.params.values():
        nota = getattr(v, "nota", "")
        if nota:
            notas.append(f"`{v.original}`: {nota}")
    return "; ".join(notas) or "—"


def informe_markdown(nombre_proyecto: str, flujos: list[Flujo], errores: dict[str, str] | None = None) -> str:
    r = resumir(flujos)
    L = [f"# Informe de migración: {nombre_proyecto}", ""]
    L.append(f"Flujos analizados: **{len(flujos)}** · Pasos: **{r.total}**")
    L.append("")
    L.append("| Estado | Pasos | % | Significa |")
    L.append("|---|---:|---:|---|")
    L.append(f"| 🟢 Verde | {r.por_estado[VERDE]} | {r.porcentaje(VERDE):.0f}% | Se migra sola con una plantilla verificada |")
    L.append(f"| 🟡 Amarillo | {r.por_estado[AMARILLO]} | {r.porcentaje(AMARILLO):.0f}% | Se migra, pero hay que revisarla en PAD |")
    L.append(f"| 🔴 Rojo | {r.por_estado[ROJO]} | {r.porcentaje(ROJO):.0f}% | Queda un TODO para hacerla a mano |")
    L.append("")
    L.append("## Actividades")
    L.append("")
    L.append("| Actividad UiPath | 🟢 | 🟡 | 🔴 |")
    L.append("|---|---:|---:|---:|")
    for act, c in sorted(r.por_actividad.items(), key=lambda kv: -sum(kv[1].values())):
        L.append(f"| `{act}` | {c[VERDE] or ''} | {c[AMARILLO] or ''} | {c[ROJO] or ''} |")
    argumentos = [(f.archivo, a) for f in flujos for a in f.argumentos]
    if argumentos:
        L.append("")
        L.append("## Argumentos")
        L.append("")
        L.append("En PAD se crean a mano como variables de entrada o salida del flujo (no viajan en el texto Robin).")
        L.append("")
        L.append("| Archivo | Argumento | Dirección | Tipo |")
        L.append("|---|---|---|---|")
        for archivo, a in argumentos:
            L.append(f"| {archivo} | `{a.nombre}` | {a.direccion} | {a.tipo} |")
    if r.hallazgos:
        L.append("")
        L.append("## Pendientes de revisión")
        L.append("")
        L.append("| | Archivo | Actividad | Nombre | Motivo |")
        L.append("|---|---|---|---|---|")
        for archivo, estado, p in sorted(r.hallazgos, key=lambda h: (h[1] != ROJO, h[0])):
            ref = f" ({p.origen.id_ref})" if p.origen.id_ref else ""
            L.append(f"| {_ICONO[estado]} | {archivo} | `{p.origen.actividad}`{ref} | {p.origen.nombre} | {_motivo(p)} |")
    if errores:
        L.append("")
        L.append("## Archivos que no se pudieron leer")
        L.append("")
        for archivo, err in errores.items():
            L.append(f"- `{archivo}`: {err}")
    return "\n".join(L) + "\n"
