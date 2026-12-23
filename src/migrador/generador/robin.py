"""Generador PAD: IR → texto Robin listo para pegar en Power Automate Desktop.

Reglas:
- Solo usa plantillas del diccionario (de capturas reales o del catálogo).
- Lo rojo no se inventa: se escribe un comentario `# TODO` con el origen, para que
  el bloque siga pegándose entero en PAD y el hueco quede a la vista.
- Lo amarillo se genera, precedido de un comentario `# REVISAR`.
"""

from __future__ import annotations

from dataclasses import dataclass

from migrador.diccionario import Diccionario, cargar
from migrador.ir import AMARILLO, ROJO, Expresion, Flujo, Paso, peor
from migrador.traductor.expresiones import partir_comparacion, traducir

SANGRIA = "    "

# Nivel de UiPath → nivel del registro de PAD, que solo tiene tres.
_NIVELES_PAD = {
    "Trace": "InfoLevel", "Verbose": "InfoLevel", "Info": "InfoLevel",
    "Warn": "WarningLevel", "Error": "ErrorLevel", "Fatal": "ErrorLevel",
}


@dataclass
class OpcionesRobin:
    titulo_mensaje: str = "Mensaje"          # PAD exige título; UiPath lo deja vacío.
    variable_boton: str = "BotonPresionado"  # PAD exige variable de salida del botón.
    encabezado: bool = True                  # Comentario inicial con el origen.
    registro_pad: bool = False               # Log Message con el registro de PAD (premium) en vez de un archivo.
    archivo_registro: str = r"C:\Users\Public\Documents\migrador.log"
    trazas: bool = False                     # `@@source: 'UiPath:<IdRef>'` antes de cada acción.


class GeneradorRobin:
    def __init__(self, opciones: OpcionesRobin | None = None, diccionario: Diccionario | None = None):
        self.op = opciones or OpcionesRobin()
        self.dic = diccionario or cargar()
        self.lineas: list[str] = []
        self._sesion: dict | None = None  # Sesión de Excel abierta: ruta, hoja activa y si hubo cambios.

    def generar(self, flujo: Flujo) -> str:
        self.lineas = []
        self._sesion = None
        if self.op.encabezado:
            self._linea(0, f"# Migrado desde UiPath: {flujo.archivo}")
        for var in flujo.variables:
            if var.valor_inicial is not None:
                self._valor_inicial(var.nombre, var.valor_inicial)
        if not self.op.registro_pad and any(
            p.accion == "registro.escribir" and self._se_genera(p) for p in flujo.todos_los_pasos()
        ):
            ruta = traducir('"' + self.op.archivo_registro + '"').pad
            self._linea(0, self.dic.robin("asignar").format(variable="RutaRegistro", valor=ruta))
        self._bloque(flujo.pasos, 0)
        return "\n".join(self.lineas) + "\n"

    # -- Utilidades -------------------------------------------------------------
    def _linea(self, nivel: int, texto: str) -> None:
        self.lineas.append(SANGRIA * nivel + texto)

    def _comentario(self, nivel: int, texto: str) -> None:
        for parte in str(texto).splitlines() or [""]:
            self._linea(nivel, f"# {parte}".rstrip())

    def _describir(self, paso: Paso) -> str:
        o = paso.origen
        nombre = f" «{o.nombre}»" if o.nombre else ""
        ref = f" ({o.id_ref})" if o.id_ref else ""
        return f"{o.actividad}{nombre}{ref}"

    def _notas(self, paso: Paso) -> str:
        notas = list(paso.notas)
        for v in paso.params.values():
            if isinstance(v, Expresion) and v.nota:
                notas.append(f"«{v.original}»: {v.nota}")
        return " | ".join(notas)

    def _todo(self, nivel: int, paso: Paso, motivo: str = "") -> None:
        self._comentario(nivel, f"TODO [rojo] {self._describir(paso)}: {motivo or self._notas(paso)}")

    def _valor_inicial(self, nombre: str, valor: Expresion) -> None:
        if valor.estado == ROJO:
            self._comentario(0, f"TODO [rojo] Valor inicial de {nombre} = «{valor.original}»: {valor.nota}")
            return
        if valor.estado == AMARILLO:
            self._comentario(0, f"REVISAR: valor inicial de {nombre}: {valor.nota}")
        self._linea(0, self.dic.robin("asignar").format(variable=nombre, valor=valor.pad))

    # -- Pasos ------------------------------------------------------------------
    def _paso(self, paso: Paso, nivel: int) -> None:
        if paso.accion == "no_soportado":
            self._todo(nivel, paso)
            return
        expresiones_rojas = [v for v in paso.params.values() if isinstance(v, Expresion) and v.estado == ROJO]
        if expresiones_rojas or paso.estado == ROJO:
            self._todo(nivel, paso)
            return
        if paso.estado_total() == AMARILLO:
            self._comentario(nivel, f"REVISAR: {self._notas(paso)}")
        self._previos(paso, nivel)
        if self.op.trazas and paso.origen.id_ref:
            self._linea(nivel, f"@@source: 'UiPath:{paso.origen.id_ref}'")
        getattr(self, "_g_" + paso.accion.replace(".", "_"))(paso, nivel)

    def _previos(self, paso: Paso, nivel: int) -> None:
        """Acciones que una expresión necesita antes (p. ej. fecha actual → fecha a texto)."""
        for v in paso.params.values():
            if isinstance(v, Expresion):
                for previo in v.previos:
                    datos = {k: val for k, val in previo.items() if k != "accion"}
                    self._linea(nivel, self.dic.robin(previo["accion"]).format(**datos))

    def _se_genera(self, paso: Paso) -> bool:
        rojas = any(isinstance(v, Expresion) and v.estado == ROJO for v in paso.params.values())
        return paso.accion != "no_soportado" and paso.estado != ROJO and not rojas

    def _bloque(self, pasos: list[Paso], nivel: int) -> None:
        for i, p in enumerate(pasos):
            self._paso(p, nivel)
            if self._sesion is None:
                continue
            # Excel sigue abierto si la siguiente acción es de Excel sobre el mismo libro.
            sig = pasos[i + 1] if i + 1 < len(pasos) else None
            sigue = (
                sig is not None and sig.accion.startswith("excel.") and self._se_genera(sig)
                and sig.params["ruta"].pad == self._sesion["ruta"]
            )
            if not sigue:
                self._cerrar_excel(nivel)

    # -- Excel ------------------------------------------------------------------
    def _excel(self, paso: Paso, nivel: int, hoja: bool = True, modifica: bool = False) -> None:
        """Abre el libro si hace falta y activa la hoja de la acción."""
        ruta = paso.params["ruta"].pad
        if self._sesion and self._sesion["ruta"] != ruta:
            self._cerrar_excel(nivel)
        if self._sesion is None:
            self._linea(nivel, self.dic.robin("excel.abrir").format(ruta=ruta))
            self._sesion = {"ruta": ruta, "hoja": None, "modifica": False}
        if hoja and self._sesion["hoja"] != paso.params["hoja"].pad:
            self._linea(nivel, self.dic.robin("excel.activar_hoja").format(hoja=paso.params["hoja"].pad))
            self._sesion["hoja"] = paso.params["hoja"].pad
        self._sesion["modifica"] |= modifica

    def _cerrar_excel(self, nivel: int) -> None:
        # Las actividades «Workbook» de UiPath guardan el libro: si hubo cambios, se guarda.
        accion = "excel.cerrar_guardar" if self._sesion["modifica"] else "excel.cerrar"
        self._linea(nivel, self.dic.robin(accion))
        self._sesion = None

    def _g_excel_leer_hoja(self, paso: Paso, nivel: int) -> None:
        self._excel(paso, nivel)
        self._linea(nivel, self.dic.robin("excel.leer_hoja").format(
            encabezados=paso.params["encabezados"], salida=paso.params["salida"]))

    def _g_excel_escribir_hoja(self, paso: Paso, nivel: int) -> None:
        self._excel(paso, nivel, modifica=True)
        self._linea(nivel, self.dic.robin("excel.escribir_hoja").format(datos=paso.params["datos"].pad))

    def _g_excel_agregar_hoja(self, paso: Paso, nivel: int) -> None:
        self._excel(paso, nivel, hoja=False, modifica=True)
        self._linea(nivel, self.dic.robin("excel.agregar_hoja").format(hoja=paso.params["hoja"].pad))

    def _g_excel_insertar_filas(self, paso: Paso, nivel: int) -> None:
        self._excel(paso, nivel, modifica=True)
        for _ in range(paso.params["cantidad"]):
            self._linea(nivel, self.dic.robin("excel.insertar_filas").format(indice=1))

    def _g_excel_escribir_celda(self, paso: Paso, nivel: int) -> None:
        self._excel(paso, nivel, modifica=True)
        columna = "$'''" + paso.params["columna"] + "'''"
        self._linea(nivel, self.dic.robin("excel.escribir_celda").format(
            valor=paso.params["valor"].pad, columna=columna, fila=paso.params["fila"]))

    # -- Subflujos y archivos -----------------------------------------------------
    def _g_subflujo_llamar(self, paso: Paso, nivel: int) -> None:
        """Entradas `nombre: valor` y luego salidas `nombre=> variable`, por orden alfabético (como PAD)."""
        orden = lambda par: par[0].lower()
        entradas = sorted(((k.split(":", 1)[1], v.pad) for k, v in paso.params.items() if k.startswith("entrada:")), key=orden)
        salidas = sorted(((k.split(":", 1)[1], v) for k, v in paso.params.items() if k.startswith("salida:")), key=orden)
        argumentos = "".join(f" {n}: {v}" for n, v in entradas) + "".join(f" {n}=> {v}" for n, v in salidas)
        self._linea(nivel, self.dic.robin("subflujo.llamar").format(nombre=paso.params["subflujo"], argumentos=argumentos))

    def _g_archivo_renombrar(self, paso: Paso, nivel: int) -> None:
        self._linea(nivel, self.dic.robin("archivo.renombrar").format(
            archivo=paso.params["archivo"].pad, nombre=paso.params["nombre"].pad))

    def _g_comentario(self, paso: Paso, nivel: int) -> None:
        self._comentario(nivel, paso.params.get("texto", ""))

    def _g_asignar(self, paso: Paso, nivel: int) -> None:
        self._linea(nivel, self.dic.robin("asignar").format(variable=paso.params["variable"], valor=paso.params["valor"].pad))

    def _g_si(self, paso: Paso, nivel: int) -> None:
        p = self.dic.robin("si")
        self._linea(nivel, p["abrir"].format(condicion=paso.params["condicion"].pad))
        self._bloque(paso.bloques.get("entonces", []), nivel + 1)
        if paso.bloques.get("sino"):
            self._linea(nivel, p["sino"])
            self._bloque(paso.bloques["sino"], nivel + 1)
        self._linea(nivel, p["cerrar"])

    def _g_mientras(self, paso: Paso, nivel: int) -> None:
        p = self.dic.robin("mientras")
        cond = paso.params["condicion"].pad
        partes = partir_comparacion(cond)
        if partes:
            izquierda, operador, derecha = partes
            self._linea(nivel, p["abrir"].format(izquierda=izquierda, operador=operador, derecha=derecha))
        else:
            # Condición compuesta: `LOOP WHILE (a < 3 AND NOT b)`, verificada en demo_mixto_validado.txt.
            self._linea(nivel, p["abrir_compuesta"].format(condicion=cond))
        self._bloque(paso.bloques.get("cuerpo", []), nivel + 1)
        self._linea(nivel, p["cerrar"])

    def _g_segun(self, paso: Paso, nivel: int) -> None:
        p = self.dic.robin("segun")
        self._linea(nivel, p["abrir"].format(valor=paso.params["valor"].pad))
        for clave, pasos in paso.bloques.items():
            if not clave.startswith("caso:"):
                continue
            self._linea(nivel + 1, p["caso"].format(valor=paso.params[clave].pad))
            self._bloque(pasos, nivel + 2)
        if paso.bloques.get("defecto"):
            self._linea(nivel + 1, p["defecto"])
            self._bloque(paso.bloques["defecto"], nivel + 2)
        self._linea(nivel, p["cerrar"])

    def _g_para_cada(self, paso: Paso, nivel: int) -> None:
        p = self.dic.robin(paso.accion)
        indice = paso.params.get("indice")
        asignar = self.dic.robin("asignar")
        if indice:
            # PAD no da el índice. Se suma al empezar la vuelta para que NEXT LOOP no lo descuadre.
            self._linea(nivel, asignar.format(variable=indice, valor=-1))
        self._linea(nivel, p["abrir"].format(elemento=paso.params["elemento"], lista=paso.params["lista"].pad))
        if indice:
            self._linea(nivel + 1, asignar.format(variable=indice, valor=f"{indice} + 1"))
        self._bloque(paso.bloques.get("cuerpo", []), nivel + 1)
        self._linea(nivel, p["cerrar"])

    _g_para_cada_fila = _g_para_cada

    def _simple(self, paso: Paso, nivel: int) -> None:
        """Acción de una línea cuyos huecos se llaman igual que sus parámetros."""
        valores = {k: v.pad if isinstance(v, Expresion) else v for k, v in paso.params.items()}
        self._linea(nivel, self.dic.robin(paso.accion).format(**valores))

    _g_bucle_salir = _g_bucle_siguiente = _g_esperar = _simple
    _g_archivo_leer_texto = _g_archivo_escribir_texto = _g_archivo_agregar_linea = _simple

    def _g_registro_escribir(self, paso: Paso, nivel: int) -> None:
        mensaje, gravedad = paso.params["mensaje"].pad, paso.params["nivel"]
        if self.op.registro_pad:
            self._comentario(nivel, "REVISAR: Log message necesita licencia premium de Power Automate")
            self._linea(nivel, self.dic.robin("registro.pad").format(mensaje=mensaje, nivel=_NIVELES_PAD[gravedad]))
            return
        contenido = mensaje[4:-3] if mensaje.startswith("$'''") else f"%{mensaje}%"
        self._linea(nivel, self.dic.robin("registro.escribir").format(
            archivo="RutaRegistro", mensaje=f"$'''[{gravedad}] {contenido}'''"))

    def _g_mensaje_mostrar(self, paso: Paso, nivel: int) -> None:
        titulo = paso.params.get("titulo")
        self._linea(
            nivel,
            self.dic.robin("mensaje.mostrar").format(
                titulo=titulo.pad if titulo else f"$'''{self.op.titulo_mensaje}'''",
                mensaje=paso.params["mensaje"].pad,
                boton=paso.params.get("boton") or self.op.variable_boton,
            ),
        )


def generar_robin(flujo: Flujo, opciones: OpcionesRobin | None = None) -> str:
    return GeneradorRobin(opciones).generar(flujo)
