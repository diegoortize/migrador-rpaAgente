"""Lector de XAML de UiPath → IR.

Recorre el árbol de actividades de un .xaml y produce un `Flujo` de la IR.
Ignora todo lo que es del diseñador (espacios de nombres, referencias, posiciones,
`ViewState`). Lo que no reconoce no se pierde: queda como paso `no_soportado` (rojo).
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from migrador.diccionario import Diccionario, cargar
from migrador.ir import AMARILLO, ROJO, VERDE, Expresion, Flujo, Origen, Paso, Variable
from migrador.traductor.expresiones import traducir

NS_ACT = "http://schemas.microsoft.com/netfx/2009/xaml/activities"
NS_UI = "http://schemas.uipath.com/workflow/activities"
NS_X = "http://schemas.microsoft.com/winfx/2006/xaml"
NS_SAP2010 = "http://schemas.microsoft.com/netfx/2010/xaml/activities/presentation"
NS_MVA = "clr-namespace:Microsoft.VisualBasic.Activities;assembly=System.Activities"
NS_UEAB = "clr-namespace:UiPath.Excel.Activities.Business;assembly=UiPath.Excel.Activities"

_PREFIJOS = {NS_ACT: "", NS_UI: "ui:", NS_UEAB: "ueab:"}
_ID_REF = f"{{{NS_SAP2010}}}WorkflowViewState.IdRef"
_X_KEY = f"{{{NS_X}}}Key"
_X_TYPEARGS = f"{{{NS_X}}}TypeArguments"

_TIPOS = {
    "x:String": "texto", "x:Int32": "entero", "x:Int64": "entero", "x:Double": "decimal",
    "x:Decimal": "decimal", "x:Boolean": "booleano", "s:DateTime": "fecha", "x:Object": "otro:Object",
}

# Valor que UiPath da a una variable sin «Default» (el texto vacío aún no está verificado en PAD).
_POR_DEFECTO = {"entero": "0", "decimal": "0", "booleano": "False"}

# Actividades sin efecto en la ejecución que se pueden omitir sin avisar.
_IGNORADAS = {"ui:CommentOut"}

# `Archivo = LocalResource.FromPath(ruta)`: las actividades «Workbook» reciben el archivo
# como recurso. El lector lo resuelve a la ruta y no genera ningún paso.
_RECURSO = re.compile(r"(?:UiPath\.Platform\.ResourceHandling\.)?LocalResource\.FromPath\((.+)\)", re.I)

NOTA_CATALOGO = "sintaxis del catálogo, aún sin pegar en nuestro PAD"

_VARIABLE = re.compile(r"[A-Za-z_]\w*")

# Nivel de Log Message → nivel de PAD, que solo tiene tres.
_NIVELES = {
    "trace": "InfoLevel", "verbose": "InfoLevel", "info": "InfoLevel",
    "warn": "WarningLevel", "error": "ErrorLevel", "fatal": "ErrorLevel",
}
_CODIFICACIONES = {"utf-8": "UTF8", "utf8": "UTF8", "unicode": "Unicode", "utf-16": "Unicode"}

# Contenedores que no son actividades pero envuelven otras (cuerpo de los scopes).
_ENVOLTORIOS = {"ActivityAction", "DelegateInArgument"}


def _nombre_actividad(tag: str) -> str:
    if tag.startswith("{"):
        ns, local = tag[1:].split("}", 1)
        return _PREFIJOS.get(ns, "") + local if ns in _PREFIJOS else local
    return tag


def _es_propiedad(el: ET.Element) -> bool:
    """`<If.Then>`, `<Sequence.Variables>`, `<sap:WorkflowViewStateService.ViewState>`..."""
    return "." in _nombre_actividad(el.tag).split(":")[-1]


def _tipo_neutro(tipo_xaml: str | None) -> str:
    if not tipo_xaml:
        return "otro:desconocido"
    return _TIPOS.get(tipo_xaml, f"otro:{tipo_xaml}")


def _texto_expresion(valor: str | None) -> tuple[str | None, bool]:
    """Valor de atributo XAML → (texto, es_expresion). `[x]` es expresión VB; si no, literal."""
    if valor is None or valor.strip() == "{x:Null}":
        return None, False
    v = valor.strip()
    if v.startswith("[") and v.endswith("]"):
        return v[1:-1], True
    return valor, False


def _expresion_de_elemento(el: ET.Element | None) -> str | None:
    """`<InArgument>[x]</InArgument>` o `<InArgument><mva:VisualBasicValue ExpressionText="x"/>`."""
    if el is None:
        return None
    for hijo in el.iter():
        if hijo is not el and "ExpressionText" in hijo.attrib:
            return hijo.attrib["ExpressionText"]
    texto, es_expr = _texto_expresion(el.text)
    if texto is None:
        return None
    return texto if es_expr else '"' + texto.replace('"', '""') + '"'


class LectorXaml:
    def __init__(self, diccionario: Diccionario | None = None):
        self.dic = diccionario or cargar()
        self.tipos: dict[str, str] = {}
        self.flujo: Flujo | None = None

    # -- Entrada -----------------------------------------------------------------
    def leer(self, ruta: str | Path, archivo_relativo: str | None = None) -> Flujo:
        ruta = Path(ruta)
        raiz = ET.parse(ruta).getroot()
        self.flujo = Flujo(nombre=ruta.stem, archivo=archivo_relativo or ruta.name)
        self.tipos = {}
        self.ctx: dict = {}                 # Estado del traductor de expresiones en este flujo.
        self.recursos: dict[str, str] = {}  # Variable de recurso → expresión de la ruta.
        self._sin_inicializar: set[str] = set()
        self._argumentos(raiz)
        for hijo in raiz:
            if not _es_propiedad(hijo) and _nombre_actividad(hijo.tag) not in ("Members",):
                self.flujo.pasos.extend(self._actividad(hijo))
        self._inicializar_por_defecto()
        return self.flujo

    def _inicializar_por_defecto(self) -> None:
        """UiPath da 0/False a las variables sin «Default»; en PAD no existen hasta el primer SET.

        Si la primera vez que aparece la variable es un Assign a ella en el nivel principal,
        no hace falta nada. Si no (se lee antes, o se asigna dentro de un If o un bucle),
        se añade un SET inicial con el valor por defecto de UiPath.
        """
        pendientes = set(self._sin_inicializar)
        for paso in self.flujo.pasos:
            for p in paso.recorrer():
                usadas = {n for n in pendientes if _menciona(p, n)}
                if p is paso and p.accion == "asignar":
                    destino = p.params.get("variable")
                    if destino in usadas and not _menciona(p, destino, solo_valor=True):
                        # `x = ...` en el nivel principal sin leer x: es su primera asignación.
                        pendientes.discard(destino)
                        usadas.discard(destino)
                for n in usadas:
                    self._fijar_por_defecto(n)
                    pendientes.discard(n)
        # Variables declaradas que no se usan: no hace falta inicializarlas.

    def _fijar_por_defecto(self, nombre: str) -> None:
        var = next(v for v in self.flujo.variables if v.nombre == nombre)
        var.valor_inicial = self._t(_POR_DEFECTO[var.tipo], "valor", self.tipos)
        var.valor_inicial.nota = "; ".join(filter(None, [var.valor_inicial.nota, "valor por defecto de UiPath"]))

    def _argumentos(self, raiz: ET.Element) -> None:
        miembros = raiz.find(f"{{{NS_X}}}Members")
        if miembros is None:
            return
        for prop in miembros:
            tipo = prop.get("Type", "")
            m = re.fullmatch(r"(In|Out|InOut)Argument\((.+)\)", tipo)
            direccion = {"In": "entrada", "Out": "salida", "InOut": "entrada_salida"}[m.group(1)] if m else ""
            neutro = _tipo_neutro(m.group(2) if m else tipo)
            nombre = prop.get("Name", "")
            self.tipos[nombre] = neutro
            self.flujo.argumentos.append(Variable(nombre=nombre, tipo=neutro, direccion=direccion))

    def _variables(self, el: ET.Element) -> None:
        for prop in el:
            if not _nombre_actividad(prop.tag).endswith(".Variables"):
                continue
            for var in prop:
                nombre = var.get("Name", "")
                tipo = _tipo_neutro(var.get(_X_TYPEARGS))
                previa = next((v for v in self.flujo.variables if v.nombre == nombre), None)
                if previa and previa.tipo != tipo:
                    previa.tipo = f"{previa.tipo}|{tipo}"  # El informe lo señala como conflicto.
                if previa:
                    continue
                self.tipos[nombre] = tipo
                inicial = None
                texto, es_expr = _texto_expresion(var.get("Default"))
                if texto is not None:
                    fuente = texto if es_expr else ('"' + texto + '"' if tipo == "texto" else texto)
                    inicial = self._t(fuente, "valor", self.tipos)
                elif tipo in _POR_DEFECTO:
                    self._sin_inicializar.add(nombre)
                self.flujo.variables.append(Variable(nombre=nombre, tipo=tipo, valor_inicial=inicial))

    def _t(self, texto: str, contexto: str = "valor", tipos: dict | None = None) -> Expresion:
        return traducir(texto, contexto, self.tipos if tipos is None else tipos, self.ctx)

    # -- Actividades -------------------------------------------------------------
    def _origen(self, el: ET.Element) -> Origen:
        return Origen(actividad=_nombre_actividad(el.tag), id_ref=el.get(_ID_REF, ""), nombre=el.get("DisplayName", ""))

    def _expr(self, el: ET.Element, atributo: str, contexto: str, literal_es_texto: bool = False) -> Expresion | None:
        texto, es_expr = _texto_expresion(el.get(atributo))
        if texto is None:
            hijo = el.find(f"{el.tag}.{atributo}")
            fuente = _expresion_de_elemento(hijo[0] if hijo is not None and len(hijo) else hijo)
            return self._t(fuente, contexto, self.tipos) if fuente is not None else None
        if not es_expr and literal_es_texto:
            texto = '"' + texto.replace('"', '""') + '"'
        return self._t(texto, contexto, self.tipos)

    def _hijos(self, el: ET.Element) -> list[ET.Element]:
        return [h for h in el if not _es_propiedad(h)]

    def _bloque(self, contenedor: ET.Element | None) -> list[Paso]:
        pasos: list[Paso] = []
        if contenedor is None:
            return pasos
        for h in self._hijos(contenedor):
            if _nombre_actividad(h.tag) in _ENVOLTORIOS:
                pasos.extend(self._bloque(h))
            else:
                pasos.extend(self._actividad(h))
        return pasos

    def _actividad(self, el: ET.Element) -> list[Paso]:
        actividad = _nombre_actividad(el.tag)
        if actividad in _IGNORADAS:
            return []
        accion = self.dic.accion_de(actividad)
        origen = self._origen(el)
        manejador = getattr(self, "_a_" + (accion or "").replace(".", "_"), None)
        if manejador is None:
            motivo = self.dic.motivo_pendiente(actividad) or "Actividad sin equivalente en el diccionario."
            notas = [motivo]
            internas = _actividades_internas(el)
            if internas:
                notas.append("Contiene: " + ", ".join(internas) + ".")
            return [Paso("no_soportado", origen, estado=ROJO, notas=notas)]
        pasos = manejador(el, origen)
        for p in pasos:
            if p.accion == accion and p.estado == VERDE and self.dic.por_verificar(accion):
                p.estado = AMARILLO
                p.notas.append(NOTA_CATALOGO)
        return pasos

    def _a_bloque(self, el, origen) -> list[Paso]:
        self._variables(el)
        pasos = self._bloque(el)
        # Scopes como «Excel Process Scope» guardan su contenido en `<X.Body>`.
        for prop in el:
            if _nombre_actividad(prop.tag).endswith(".Body"):
                pasos.extend(self._bloque(prop))
        return pasos

    def _a_comentario(self, el, origen) -> list[Paso]:
        return [Paso("comentario", origen, params={"texto": el.get("Text", "")})]

    def _a_asignar(self, el, origen) -> list[Paso]:
        destino = _expresion_de_elemento(el.find(f"{el.tag}.To/*")) or _texto_expresion(el.get("To"))[0]
        fuente = _expresion_de_elemento(el.find(f"{el.tag}.Value/*")) or _texto_expresion(el.get("Value"))[0] or ""
        m = _RECURSO.fullmatch(fuente.strip())
        if destino and m:
            self.recursos[destino] = m.group(1)
            return []
        valor = self._expr(el, "Value", "valor")
        if valor is None:
            valor = self._t(_expresion_de_elemento(el.find(f"{el.tag}.Value/*")) or "", "valor", self.tipos)
        paso = Paso("asignar", origen, params={"variable": destino or "", "valor": valor})
        if not destino or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", destino):
            paso.estado = ROJO
            paso.notas.append(f"Destino «{destino}» no es una variable simple (p. ej. una celda o propiedad).")
        return [paso]

    def _a_si(self, el, origen) -> list[Paso]:
        paso = Paso("si", origen, params={"condicion": self._expr(el, "Condition", "condicion")})
        paso.bloques["entonces"] = self._bloque(el.find(f"{el.tag}.Then"))
        sino = self._bloque(el.find(f"{el.tag}.Else"))
        if sino:
            paso.bloques["sino"] = sino
        return [paso]

    def _a_mientras(self, el, origen) -> list[Paso]:
        paso = Paso("mientras", origen, params={"condicion": self._expr(el, "Condition", "condicion")})
        cuerpo = el.find(f"{el.tag}.Body")
        paso.bloques["cuerpo"] = self._bloque(cuerpo) if cuerpo is not None else self._bloque(el)
        return [paso]

    def _a_segun(self, el, origen) -> list[Paso]:
        tipo = _tipo_neutro(el.get(_X_TYPEARGS))
        paso = Paso("segun", origen, params={"valor": self._expr(el, "Expression", "valor"), "tipo": tipo})
        for h in self._hijos(el):
            clave = h.get(_X_KEY, "")
            literal = '"' + clave + '"' if tipo == "texto" else clave
            paso.params[f"caso:{clave}"] = self._t(literal, "valor", self.tipos)
            paso.bloques[f"caso:{clave}"] = self._actividad(h)
        defecto = self._bloque(el.find(f"{el.tag}.Default"))
        if defecto:
            paso.bloques["defecto"] = defecto
            paso.estado = AMARILLO
            paso.notas.append(f"DEFAULT: {NOTA_CATALOGO}")
        if tipo not in ("entero", "texto"):
            paso.estado = AMARILLO if paso.estado == VERDE else paso.estado
            paso.notas.append(f"Switch de tipo {tipo}: verificar en PAD.")
        return [paso]

    # -- Bucles «para cada» --------------------------------------------------------
    def _a_para_cada(self, el, origen) -> list[Paso]:
        return self._para_cada("para_cada", el, origen, "Values")

    def _a_para_cada_fila(self, el, origen) -> list[Paso]:
        return self._para_cada("para_cada.fila", el, origen, "DataTable")

    def _para_cada(self, accion: str, el, origen, atributo: str) -> list[Paso]:
        paso = Paso(accion, origen)
        variable = next((h for h in el.iter() if _nombre_actividad(h.tag) == "DelegateInArgument"), None)
        tipo = _tipo_neutro(variable.get(_X_TYPEARGS)) if variable is not None else ""
        es_fila = accion == "para_cada.fila" or tipo.endswith(":DataRow")
        elemento = variable.get("Name", "") if variable is not None else ""
        paso.params["elemento"] = elemento
        if not _VARIABLE.fullmatch(elemento):
            paso.estado = ROJO
            paso.notas.append("No se encontró la variable que recorre el bucle.")

        fuente = _texto_expresion(el.get(atributo))[0] or _expresion_de_elemento(el.find(f"{el.tag}.{atributo}/*"))
        if es_fila and fuente:
            # `tabla.Rows` y `tabla.AsEnumerable()` recorren la tabla: en PAD basta con la tabla.
            fuente = re.sub(r"^\s*(\w+)\.(?:Rows|AsEnumerable(?:\(\))?)\s*$", r"\1", fuente)
        if fuente:
            paso.params["lista"] = self._t(fuente, "valor")
        else:
            paso.estado = ROJO
            paso.notas.append("Falta la lista o tabla que se recorre.")

        indice = _texto_expresion(el.get("CurrentIndex"))[0]
        if indice and _VARIABLE.fullmatch(indice):
            paso.params["indice"] = indice
        elif indice:
            paso.estado = ROJO
            paso.notas.append(f"El índice «{indice}» no es una variable simple.")

        # Dentro del cuerpo el elemento tiene su propio tipo; al salir se recupera el anterior.
        previo = self.tipos.get(elemento)
        self.tipos[elemento] = "fila" if es_fila else tipo
        cuerpo = el.find(f"{el.tag}.Body")
        paso.bloques["cuerpo"] = self._bloque(cuerpo if cuerpo is not None else el)
        if previo is None:
            del self.tipos[elemento]
        else:
            self.tipos[elemento] = previo
        return [paso]

    def _a_bucle_salir(self, el, origen) -> list[Paso]:
        return [Paso("bucle.salir", origen)]

    def _a_bucle_siguiente(self, el, origen) -> list[Paso]:
        return [Paso("bucle.siguiente", origen)]

    # -- Esperar y registrar --------------------------------------------------------
    def _a_esperar(self, el, origen) -> list[Paso]:
        paso = Paso("esperar", origen)
        fuente, es_expr = _texto_expresion(el.get("Duration"))
        if fuente is None:
            fuente, es_expr = _expresion_de_elemento(el.find(f"{el.tag}.Duration/*")), True
        segundos = _segundos(fuente or "", es_expr)
        if segundos is None:
            paso.estado = ROJO
            paso.notas.append(f"Duración «{fuente or ''}»: no se sabe convertir a segundos.")
        else:
            paso.params["segundos"] = segundos
        return [paso]

    def _a_registro_escribir(self, el, origen) -> list[Paso]:
        paso = Paso("registro.escribir", origen)
        mensaje = self._expr(el, "Message", "texto", literal_es_texto=True)
        if mensaje is None:
            paso.estado = ROJO
            paso.notas.append("Falta el mensaje.")
        else:
            paso.params["mensaje"] = mensaje
        nivel = (_texto_expresion(el.get("Level"))[0] or "Info").split(".")[-1]
        paso.params["nivel"] = _NIVELES.get(nivel.lower(), "")
        if not paso.params["nivel"]:
            paso.estado = ROJO
            paso.notas.append(f"Nivel «{nivel}» desconocido.")
        elif nivel.lower() in ("trace", "verbose", "fatal"):
            paso.notas.append(f"PAD no tiene el nivel {nivel}: se usa {paso.params['nivel']}")
        return [paso]

    def _a_mensaje_mostrar(self, el, origen) -> list[Paso]:
        params = {"mensaje": self._expr(el, "Text", "texto", literal_es_texto=True)}
        titulo = self._expr(el, "Caption", "texto", literal_es_texto=True)
        if titulo is not None:
            params["titulo"] = titulo
        boton = _texto_expresion(el.get("ChosenButton"))[0]
        if boton:
            params["boton"] = boton
        paso = Paso("mensaje.mostrar", origen, params=params)
        if el.get("Buttons") not in (None, "Ok", "OK"):
            paso.estado = AMARILLO
            paso.notas.append(f"Botones «{el.get('Buttons')}»: solo está capturado OK.")
        return [paso]

    # -- Subflujos ---------------------------------------------------------------
    def _a_subflujo_llamar(self, el, origen) -> list[Paso]:
        """Invoke Workflow File → CALL. Cada XAML se pega en un subflujo de PAD con su nombre."""
        archivo = _texto_expresion(el.get("WorkflowFileName"))
        paso = Paso("subflujo.llamar", origen)
        if archivo[0] is None or archivo[1]:
            paso.estado = ROJO
            paso.notas.append("El nombre del archivo invocado es una expresión: no se sabe a qué subflujo llamar.")
            return [paso]
        paso.params["subflujo"] = nombre_subflujo(archivo[0])
        argumentos = el.find(f"{el.tag}.Arguments")
        for arg in list(argumentos) if argumentos is not None else []:
            nombre = arg.get(_X_KEY, "")
            clase = _nombre_actividad(arg.tag)
            fuente = _expresion_de_elemento(arg)
            if clase == "InArgument":
                paso.params[f"entrada:{nombre}"] = self._t(fuente or '""', "texto")
            elif clase == "OutArgument" and fuente and re.fullmatch(r"[A-Za-z_]\w*", fuente):
                paso.params[f"salida:{nombre}"] = fuente
            else:
                paso.estado = ROJO
                paso.notas.append(f"Argumento «{nombre}» ({clase}) aún no se migra.")
        return [paso]

    # -- Excel (actividades «Workbook») -------------------------------------------
    def _libro(self, el, paso: Paso) -> None:
        """Ruta del libro: `WorkbookPath` o un recurso creado con `LocalResource.FromPath`."""
        recurso, _ = _texto_expresion(el.get("WorkbookPathResource"))
        if recurso and recurso in self.recursos:
            paso.params["ruta"] = self._t(self.recursos[recurso], "texto")
        elif el.get("WorkbookPath") is not None:
            paso.params["ruta"] = self._expr(el, "WorkbookPath", "texto", literal_es_texto=True)
        else:
            paso.estado = ROJO
            paso.notas.append("No se encontró la ruta del libro de Excel.")

    def _hoja(self, el, paso: Paso, atributo: str = "SheetName") -> None:
        hoja = self._expr(el, atributo, "texto", literal_es_texto=True)
        if hoja is None:
            paso.estado = ROJO
            paso.notas.append("Falta el nombre de la hoja.")
        else:
            paso.params["hoja"] = hoja

    def _a_excel_leer_hoja(self, el, origen) -> list[Paso]:
        paso = Paso("excel.leer_hoja", origen)
        self._libro(el, paso)
        self._hoja(el, paso)
        salida = _texto_expresion(el.get("DataTable"))[0]
        paso.params["salida"] = salida or ""
        encabezados = el.get("AddHeaders", "True")
        paso.params["encabezados"] = "True" if encabezados == "True" else "False"
        if encabezados != "True":
            paso.estado = AMARILLO if paso.estado == VERDE else paso.estado
            paso.notas.append("Leer sin encabezados: solo está capturado con encabezados.")
        rango = _texto_expresion(el.get("Range"))[0]
        if rango:
            paso.estado = ROJO
            paso.notas.append(f"Leer el rango «{rango}»: solo está capturado leer la hoja completa.")
        if not salida or not re.fullmatch(r"[A-Za-z_]\w*", salida):
            paso.estado = ROJO
            paso.notas.append("La tabla de salida no es una variable simple.")
        return [paso]

    def _a_excel_escribir_hoja(self, el, origen) -> list[Paso]:
        paso = Paso("excel.escribir_hoja", origen)
        self._libro(el, paso)
        self._hoja(el, paso)
        paso.params["datos"] = self._expr(el, "DataTable", "texto")
        celda = _texto_expresion(el.get("StartingCell"))[0]
        if celda not in (None, "", "A1"):
            paso.estado = ROJO
            paso.notas.append(f"Escribir desde «{celda}»: solo está capturado escribir desde A1.")
        if el.get("AddHeaders") == "True":
            paso.estado = AMARILLO if paso.estado == VERDE else paso.estado
            paso.notas.append("Escribir con encabezados: verificar en PAD si se incluyen.")
        return [paso]

    def _a_excel_agregar_hoja(self, el, origen) -> list[Paso]:
        paso = Paso("excel.agregar_hoja", origen)
        self._libro(el, paso)
        self._hoja(el, paso, "NewSheetName")
        return [paso]

    def _a_excel_insertar_filas(self, el, origen) -> list[Paso]:
        paso = Paso("excel.insertar_filas", origen)
        self._libro(el, paso)
        self._hoja(el, paso)
        cantidad, es_expr = _texto_expresion(el.get("NumberOfRows"))
        if es_expr or not (cantidad or "").isdigit() or not 1 <= int(cantidad) <= 50:
            paso.estado = ROJO
            paso.notas.append(f"Número de filas «{cantidad}»: solo se migra una cantidad fija (1 a 50).")
        else:
            paso.params["cantidad"] = int(cantidad)
        if el.get("Position", "Start") != "Start":
            paso.estado = ROJO
            paso.notas.append(f"Insertar en la posición «{el.get('Position')}»: solo está capturado al principio.")
        return [paso]

    def _a_excel_escribir_celda(self, el, origen) -> list[Paso]:
        paso = Paso("excel.escribir_celda", origen)
        self._libro(el, paso)
        self._hoja(el, paso)
        paso.params["valor"] = self._expr(el, "Text", "texto", literal_es_texto=True)
        celda, es_expr = _texto_expresion(el.get("Cell"))
        m = re.fullmatch(r"([A-Za-z]{1,3})(\d+)", celda or "") if not es_expr else None
        if m:
            paso.params["columna"] = m.group(1).upper()
            paso.params["fila"] = int(m.group(2))
        else:
            paso.estado = ROJO
            paso.notas.append(f"Celda «{celda}»: solo se migran celdas fijas como A1.")
        return [paso]

    # -- Archivos -----------------------------------------------------------------
    def _archivo_de_texto(self, accion: str, el, origen) -> Paso:
        """Paso con la ruta (`FileName` o un recurso) y la codificación ya resueltas."""
        paso = Paso(accion, origen)
        recurso, _ = _texto_expresion(el.get("File"))
        if recurso and recurso in self.recursos:
            paso.params["archivo"] = self._t(self.recursos[recurso], "texto")
        elif (ruta := self._expr(el, "FileName", "texto", literal_es_texto=True)) is not None:
            paso.params["archivo"] = ruta
        else:
            paso.estado = ROJO
            paso.notas.append("No se encontró la ruta del archivo.")
        codificacion = _texto_expresion(el.get("Encoding"))[0]
        if not codificacion:
            paso.params["codificacion"] = "UTF8"
            paso.notas.append("UiPath no indica la codificación: se usa UTF-8")
        elif codificacion.lower() in _CODIFICACIONES:
            paso.params["codificacion"] = _CODIFICACIONES[codificacion.lower()]
        else:
            paso.estado = ROJO
            paso.notas.append(f"Codificación «{codificacion}» sin equivalencia conocida.")
        return paso

    def _a_archivo_leer_texto(self, el, origen) -> list[Paso]:
        paso = self._archivo_de_texto("archivo.leer_texto", el, origen)
        salida = _texto_expresion(el.get("Content"))[0] or _expresion_de_elemento(el.find(f"{el.tag}.Content/*"))
        paso.params["salida"] = salida or ""
        if not _VARIABLE.fullmatch(salida or ""):
            paso.estado = ROJO
            paso.notas.append("El contenido no se guarda en una variable simple.")
        return [paso]

    def _escribir_texto(self, accion: str, el, origen) -> list[Paso]:
        paso = self._archivo_de_texto(accion, el, origen)
        texto = self._expr(el, "Text", "texto", literal_es_texto=True)
        paso.params["texto"] = texto if texto is not None else self._t('""', "texto")
        return [paso]

    def _a_archivo_escribir_texto(self, el, origen) -> list[Paso]:
        return self._escribir_texto("archivo.escribir_texto", el, origen)

    def _a_archivo_agregar_linea(self, el, origen) -> list[Paso]:
        return self._escribir_texto("archivo.agregar_linea", el, origen)

    def _a_archivo_renombrar(self, el, origen) -> list[Paso]:
        paso = Paso("archivo.renombrar", origen)
        ruta = self._expr(el, "FilePath", "texto", literal_es_texto=True)
        if ruta is None:
            paso.estado = ROJO
            paso.notas.append("El archivo se indica como recurso: aún no se migra.")
        else:
            paso.params["archivo"] = ruta
        paso.params["nombre"] = self._expr(el, "NewName", "texto", literal_es_texto=True)
        if el.get("KeepExtension", "True") != "True":
            paso.estado = ROJO
            paso.notas.append("Renombrar cambiando la extensión: solo está capturado conservándola.")
        return [paso]


def _segundos(duracion: str, es_expresion: bool) -> str | None:
    """Duración de UiPath → segundos para PAD (número o expresión). None si no se reconoce."""
    if not es_expresion or duracion.strip().startswith('"'):
        m = re.fullmatch(r"(?:(\d+)\.)?(\d+):(\d+)(?::(\d+(?:\.\d+)?))?", duracion.strip(' "'))
        if not m:
            return None
        dias, horas, minutos, segundos = (float(x or 0) for x in m.groups())
        return _numero(((dias * 24 + horas) * 60 + minutos) * 60 + segundos)
    m = re.fullmatch(r"(?:System\.)?TimeSpan\.From(Milliseconds|Seconds|Minutes|Hours)\((\w+(?:\.\d+)?)\)", duracion.strip(), re.I)
    if m:
        factor = {"milliseconds": 0.001, "seconds": 1, "minutes": 60, "hours": 3600}[m[1].lower()]
        if m[2][0].isdigit():
            try:
                return _numero(float(m[2]) * factor)
            except ValueError:
                return None
        if factor == 1:
            return m[2]
        return f"{m[2]} / 1000" if factor < 1 else f"{m[2]} * {factor}"
    m = re.fullmatch(r"New\s+(?:System\.)?TimeSpan\((\d+),\s*(\d+),\s*(\d+)\)", duracion.strip(), re.I)
    return _numero(int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3])) if m else None


def _numero(valor: float) -> str:
    return f"{valor:.3f}".rstrip("0").rstrip(".")


def nombre_subflujo(archivo: str) -> str:
    """`Subflujos\\Procesar Datos.xaml` → `Procesar_Datos` (nombre del subflujo en PAD)."""
    base = re.split(r"[\\/]", archivo)[-1]
    base = re.sub(r"\.xaml$", "", base, flags=re.I)
    return re.sub(r"\W", "_", base)


def _actividades_internas(el: ET.Element) -> list[str]:
    """Nombres de las actividades que hay dentro de un elemento no soportado (para el informe)."""
    vistas: list[str] = []
    for h in el.iter():
        if h is el or _es_propiedad(h):
            continue
        nombre = _nombre_actividad(h.tag)
        if nombre in _ENVOLTORIOS or nombre in ("Sequence",) or not h.get(_ID_REF):
            continue
        if nombre not in vistas:
            vistas.append(nombre)
    return vistas


def _menciona(paso: Paso, nombre: str, solo_valor: bool = False) -> bool:
    patron = re.compile(rf"\b{re.escape(nombre)}\b")
    for clave, v in paso.params.items():
        if solo_valor and clave != "valor":
            continue
        texto = v.original if isinstance(v, Expresion) else (v if isinstance(v, str) else "")
        if patron.search(texto):
            return True
    return False


def leer_xaml(ruta: str | Path, archivo_relativo: str | None = None) -> Flujo:
    return LectorXaml().leer(ruta, archivo_relativo)
