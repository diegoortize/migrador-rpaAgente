"""Línea de comandos: `migrar <comando> ...`."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from migrador import __version__
from migrador import buscador, catalogo
from migrador.analizador.informe import informe_markdown, resumir
from migrador.generador.robin import OpcionesRobin, generar_robin
from migrador.ir import AMARILLO, ROJO, VERDE, Flujo
from migrador.lector.proyecto import ProyectoInvalido, ProyectoUiPath, leer_proyecto
from migrador.lector.xaml import leer_xaml
from migrador.validador import Problema, bloquean, validar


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
    registro = "C:\\Users\\Public\\Documents\\" + re.sub(r"\W", "_", p.nombre) + ".log"
    opciones = OpcionesRobin(
        titulo_mensaje=args.titulo or p.nombre, variable_boton=args.variable_boton, trazas=args.trazas,
        registro_pad=args.registro == "pad",
        archivo_registro=args.archivo_registro or registro,
    )
    flujos, errores = _leer_flujos(p)
    problemas: list[tuple[str, Problema]] = []
    for f in flujos:
        base = salida / Path(f.archivo).with_suffix("")
        base.parent.mkdir(parents=True, exist_ok=True)
        base.with_suffix(".ir.json").write_text(
            json.dumps(f.a_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        # CRLF: igual que lo que copia PAD en Windows.
        robin = generar_robin(f, opciones)
        base.with_suffix(".robin.txt").write_text(robin, encoding="utf-8", newline="\r\n")
        problemas += [(f.archivo, x) for x in bloquean(validar(robin))]
    (salida / "informe.md").write_text(informe_markdown(p.nombre, flujos, errores), encoding="utf-8")
    _imprimir_resumen(p, flujos)
    print(f"Resultado en {salida}/ (un .robin.txt para pegar en PAD y un .ir.json por flujo, más informe.md)")
    if problemas:
        print("El validador ha encontrado problemas; corrígelos antes de pegar en PAD:", file=sys.stderr)
        for archivo, x in problemas:
            print(f"  {archivo}, {x}", file=sys.stderr)
    return 1 if errores or problemas else 0


def _validar(args: argparse.Namespace) -> int:
    try:
        robin = Path(args.archivo).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        print(f"Error: no se puede leer {args.archivo}: {e}", file=sys.stderr)
        return 1
    problemas = validar(robin, args.variables.split(",") if args.variables else ())
    for x in problemas:
        print(x)
    graves = bloquean(problemas)
    print(f"{len(graves)} problema(s) y {len(problemas) - len(graves)} aviso(s)")
    return 1 if graves else 0


def _catalogo(args: argparse.Namespace) -> int:
    c = catalogo.cargar()
    f = c.ficha(args.accion)
    if f is None:
        encontradas = c.que_contienen(args.accion) or c.parecidas(args.accion)
        print(f"No existe la acción {args.accion}.", *(["Parecidas:"] if encontradas else []))
        for i in encontradas[:20]:
            print(f"  {i}")
        return 1
    print(f"{f.id}\nFuente:   {f.fuente}{f' ({f.captura})' if f.captura else ''}")
    print(f"Catálogo: {c.version} (PAD {c.pad})\nEjemplo:  {f.ejemplo}\nEntradas:")
    for x in f.entradas:
        print(f"  {x.nombre} ({x.tipo}){': ' + ', '.join(x.valores) if x.valores else ''}")
    print(f"Salidas:  {', '.join(f.salidas) or 'ninguna'}")
    if f.premium:
        print("Licencia: premium")
    if f.variantes:
        print(f"Variantes: {', '.join(f.variantes)}")
    return 0


def _buscar(args: argparse.Namespace) -> int:
    encontradas = buscador.buscar(args.consulta, args.modulo, args.limite)
    for e in encontradas:
        print(f"{e.nombre}  [{e.accion}]")
        for f in e.variantes:
            print(f"    {f.id}  ({f.fuente}{', premium' if f.premium else ''})")
    if not encontradas:
        print("Sin resultados.")
    return 0 if encontradas else 1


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
    con.add_argument("--registro", choices=["archivo", "pad"], default="archivo",
                     help="Log Message: a un archivo de texto (por defecto) o al registro de PAD, que exige licencia premium")
    con.add_argument("--archivo-registro", help="Ruta del archivo de registro (por defecto, Documentos públicos)")
    con.add_argument("--trazas", action="store_true", help="Añade @@source con el IdRef de UiPath antes de cada acción")
    con.set_defaults(func=_convertir)

    val = sub.add_parser("validar", help="Comprueba un texto Robin antes de pegarlo en PAD")
    val.add_argument("archivo")
    val.add_argument("--variables", help="Variables que ya existen en el flujo, separadas por comas")
    val.set_defaults(func=_validar)

    cat = sub.add_parser("catalogo", help="Muestra la ficha de una acción de PAD y de dónde sale")
    cat.add_argument("accion", help="Identificador, p. ej. Excel.CloseExcel.Close, o parte de él")
    cat.set_defaults(func=_catalogo)

    bus = sub.add_parser("buscar", help="Busca acciones de PAD a partir de una descripción en español")
    bus.add_argument("consulta", help="Qué se quiere hacer, o el nombre de una actividad de UiPath")
    bus.add_argument("--modulo", help="Busca solo en un módulo, p. ej. Excel")
    bus.add_argument("--limite", type=int, default=5, help="Número de acciones (por defecto, 5)")
    bus.set_defaults(func=_buscar)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
