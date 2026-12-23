"""Línea de comandos: `migrar <comando> ...`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from migrador import __version__
from migrador.analizador.informe import informe_markdown, resumir
from migrador.generador.robin import OpcionesRobin, generar_robin
from migrador.ir import AMARILLO, ROJO, VERDE, Flujo
from migrador.lector.proyecto import ProyectoInvalido, ProyectoUiPath, leer_proyecto
from migrador.lector.xaml import leer_xaml


def _inventario(args: argparse.Namespace) -> int:
    try:
        p = leer_proyecto(args.proyecto)
    except ProyectoInvalido as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    print(f"Proyecto:     {p.nombre}")
    print(f"Principal:    {p.principal}")
    print(f"Expresiones:  {p.lenguaje_expresiones}")
    print(f"Framework:    {p.framework}")
    print(f"REFramework:  {'sí' if p.usa_reframework else 'no'}")
    print(f"Dependencias: {len(p.dependencias)}")
    for nombre, version in sorted(p.dependencias.items()):
        print(f"  - {nombre} {version}")
    print(f"Flujos XAML:  {len(p.flujos)}")
    for f in p.flujos:
        marca = " (principal)" if f == p.principal else ""
        print(f"  - {f}{marca}")
    return 0


def _leer_flujos(p: ProyectoUiPath) -> tuple[list[Flujo], dict[str, str]]:
    flujos, errores = [], {}
    for rel in p.flujos:
        try:
            flujos.append(leer_xaml(p.carpeta / rel, rel))
        except Exception as e:  # Un XAML roto no debe tumbar el análisis del resto.
            errores[rel] = str(e)
    return flujos, errores


def _imprimir_resumen(p: ProyectoUiPath, flujos: list[Flujo]) -> None:
    r = resumir(flujos)
    print(f"Proyecto {p.nombre}: {len(flujos)} flujo(s), {r.total} paso(s)")
    print(f"  🟢 verde     {r.por_estado[VERDE]:>4}  ({r.porcentaje(VERDE):.0f}%)")
    print(f"  🟡 amarillo  {r.por_estado[AMARILLO]:>4}  ({r.porcentaje(AMARILLO):.0f}%)")
    print(f"  🔴 rojo      {r.por_estado[ROJO]:>4}  ({r.porcentaje(ROJO):.0f}%)")
    if p.lenguaje_expresiones != "VisualBasic":
        print(f"  Aviso: expresiones en {p.lenguaje_expresiones}; el MVP solo traduce VB.")


def _analizar(args: argparse.Namespace) -> int:
    try:
        p = leer_proyecto(args.proyecto)
    except ProyectoInvalido as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    flujos, errores = _leer_flujos(p)
    _imprimir_resumen(p, flujos)
    if args.informe:
        Path(args.informe).write_text(informe_markdown(p.nombre, flujos, errores), encoding="utf-8")
        print(f"Informe: {args.informe}")
    return 0


def _convertir(args: argparse.Namespace) -> int:
    try:
        p = leer_proyecto(args.proyecto)
    except ProyectoInvalido as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    salida = Path(args.salida or f"salida/{p.nombre}")
    salida.mkdir(parents=True, exist_ok=True)
    opciones = OpcionesRobin(
        titulo_mensaje=args.titulo or p.nombre, variable_boton=args.variable_boton, trazas=args.trazas
    )
    flujos, errores = _leer_flujos(p)
    for f in flujos:
        base = salida / Path(f.archivo).with_suffix("")
        base.parent.mkdir(parents=True, exist_ok=True)
        base.with_suffix(".ir.json").write_text(
            json.dumps(f.a_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        # CRLF: igual que lo que copia PAD en Windows.
        base.with_suffix(".robin.txt").write_text(
            generar_robin(f, opciones), encoding="utf-8", newline="\r\n"
        )
    (salida / "informe.md").write_text(informe_markdown(p.nombre, flujos, errores), encoding="utf-8")
    _imprimir_resumen(p, flujos)
    print(f"Resultado en {salida}/ (un .robin.txt para pegar en PAD y un .ir.json por flujo, más informe.md)")
    return 1 if errores else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="migrar", description="Migrador UiPath → Power Automate Desktop")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="comando", required=True)

    inv = sub.add_parser("inventario", help="Muestra qué contiene un proyecto UiPath")
    inv.add_argument("proyecto", help="Carpeta del proyecto (la que tiene project.json)")
    inv.set_defaults(func=_inventario)

    ana = sub.add_parser("analizar", help="Mide cuánto del proyecto se puede migrar (verde/amarillo/rojo)")
    ana.add_argument("proyecto")
    ana.add_argument("--informe", help="Guarda además el informe en Markdown en este archivo")
    ana.set_defaults(func=_analizar)

    con = sub.add_parser("convertir", help="Genera el texto Robin para pegar en PAD, la IR y el informe")
    con.add_argument("proyecto")
    con.add_argument("-o", "--salida", help="Carpeta de salida (por defecto salida/<proyecto>)")
    con.add_argument("--titulo", help="Título de los mensajes cuando UiPath no lo trae (por defecto, el nombre del proyecto)")
    con.add_argument("--variable-boton", default="BotonPresionado", help="Variable para el botón pulsado en los mensajes")
    con.add_argument("--trazas", action="store_true", help="Añade @@source con el IdRef de UiPath antes de cada acción")
    con.set_defaults(func=_convertir)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
