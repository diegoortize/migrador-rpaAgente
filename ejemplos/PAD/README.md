# Ejemplos de Power Automate Desktop (texto Robin)

Aquí van muestras **reales** de texto Robin copiadas desde el diseñador de PAD
(seleccionar acciones → Ctrl+C → pegar en un `.txt`). Son la fuente de verdad del
diccionario de acciones: ninguna plantilla se escribe de memoria.

## Cómo capturar una acción

1. En un flujo vacío de PAD, añade la acción y configúrala con valores de ejemplo.
   Usa nombres de variables claros (`Ruta`, `Hoja`, `Datos`).
2. Si la acción tiene valores fijos (iconos, modos, tipos de clic), añade una copia
   de la acción por cada valor, para tenerlos todos.
3. Copia y pega en `<accion>.txt` dentro de esta carpeta, con un comentario `#` arriba que diga qué es.
4. No uses archivos ni ventanas con datos reales: las capturas incluyen nombres de
   archivo, títulos de ventana y, en los selectores, capturas de pantalla en base64.

## Flujos completos

Si migras a mano un ejemplo de `ejemplos/uipath/`, guárdalo en una subcarpeta con el
mismo nombre (por ejemplo `01_basico/`), con un `.txt` por subflujo (`Main.txt`,
`Procesar.txt`): Ctrl+C copia solo el subflujo abierto.

## Capturas pendientes para el MVP

| Archivo | Acciones de PAD |
|---|---|
| `excel.txt` | Leer un rango concreto, Excel moderno (Use Excel File) y clásico (Excel Application Scope) |
| `archivos.txt` | Leer texto de archivo, Escribir texto en archivo, Copiar y mover archivos |
| `bucles.txt` | Para cada (sobre lista y sobre filas de una tabla), Bucle mientras, Salir del bucle, Siguiente iteración |
| `variables.txt` | Crear lista, Agregar elemento a lista, Aumentar variable |
| `errores.txt` | Bloque "En caso de error" (try/catch) |
| `utilidades.txt` | Esperar (delay), Registrar mensaje / comentario, Mostrar mensaje con cada icono |
| `subflujos.txt` | Ejecutar otro flujo de escritorio (no un subflujo) |

## Validadas

| Archivo | Qué demuestra |
|---|---|
| `control_flujo.txt` | Variables, bucle, condición, región y comentarios |
| `mensaje.txt` | Mensaje con icono de información (el de error no es válido así) |
| `anotacion_y_subflujo.txt` | `@@source` propio y `CALL` a subflujo |
| `selector_escritorio_excel.txt` | Selectores escritos a mano, sin capturas y con `Contains` |
| `demo_mixto_validado.txt` | `SET` con booleanos, `AND`/`NOT`, `LOOP WHILE` compuesto y `CASE` con texto |
| `Poc_04_Excel/` | Excel (abrir, hoja, leer, escribir, celda, filas, cerrar), `CALL` con argumentos, fecha con formato, renombrar archivo y filtrar tabla |
