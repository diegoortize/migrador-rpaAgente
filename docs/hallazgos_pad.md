# Hallazgos sobre la importación en Power Automate Desktop

Validado en el entorno de pruebas copiando y pegando texto en el diseñador de PAD.

## Formato

- El portapapeles de PAD usa un lenguaje de texto (Robin):
  `Modulo.Accion.Variante Parametro: valor ... Salida=> Variable`.
- Texto literal `$'''...'''`, variables `%Variable%`, valores fijos como
  `Excel.GetCellContentsMode.PlainText`.
- Comentarios `#`, regiones `**REGION nombre` / `**ENDREGION`.
- Anotaciones `@@clave: 'valor'` delante de una acción. Las propias (`@@source: 'MigradorUiPath'`)
  se conservan al volver a copiar: sirven para rastrear cada acción hasta su actividad de UiPath.
- Los elementos de UI se referencian como `repositorio['Pantalla']['Control']` y su
  definición viaja al final, tras `# [ControlRepository][PowerAutomateDesktop]`, como JSON.
  El campo `Repository` es JSON guardado como texto dentro de otro JSON.

## Comportamiento

- **Todo o nada:** si una línea no es válida, PAD descarta todo el bloque pegado sin avisar.
  El generador solo debe emitir plantillas verificadas y entregar por bloques.
- Los valores fijos no se pueden adivinar: `Display.Icon.Error` no es válido; `Display.Icon.None`
  y `Display.Icon.Information` sí.
- PAD copia con saltos de línea de Windows (CRLF); el generador escribe igual.
- `IF a > 3 THEN` va sin paréntesis, pero `LOOP WHILE (a) < (3)` lleva cada lado entre paréntesis.
- Un parámetro de texto que es solo una variable va sin `$'''...'''` ni `%`: `Message: int_Contador`.
  El `x.ToString` de UiPath desaparece: PAD convierte a texto solo.
- `SWITCH x` / `CASE = 1` / `END`, con 4 espacios de sangría por nivel.
- El título y la variable del botón de «Mostrar mensaje» son obligatorios en PAD, aunque en UiPath
  queden vacíos.
- En PAD las variables no se declaran: existen desde el primer `SET` y valen para todo el flujo.
  UiPath, en cambio, da 0 / False por defecto; el migrador añade un `SET` inicial cuando hace falta.
- Los selectores funcionan escritos a mano: sin capturas (`ScreenShot: null`,
  `IgnoreImagesOnSerialization: true`), solo con los atributos necesarios y con
  `Operation: "Contains"` como comodín.
- `CALL Subflujo` se pega aunque el subflujo no exista todavía.

## Equivalencia de selectores de escritorio (UiPath → PAD, protocolo UIA3)

| UiPath | PAD |
|---|---|
| `app='excel.exe'` | `Process = EXCEL` |
| `cls='XLMAIN'` | `Class = XLMAIN` |
| `title='...'` | `Name = ...` |
| `automationid='...'` | `Id = ...` |
| `role='...'` | `Tag` |
| `idx='n'` | `Ordinal` |
| comodín `*` | `Operation: Contains` (otros operadores por validar) |

## Validado con la demo mixta (`ejemplos/PAD/demo_mixto_validado.txt`)

- `SET x TO True` / `SET x TO False`.
- Condición compuesta en bucle: `LOOP WHILE (a < 3 AND NOT b)`.
- `CASE = $'''texto'''` en un `SWITCH` sobre texto.
- Texto con variables interpoladas: `$'''Procesando %in_Cliente%'''`.
- Los comentarios `# TODO` y `# REVISAR` largos y con caracteres como «» se pegan sin problema.
- Un argumento de UiPath (`in_Cliente`) funciona si en PAD se crea como variable de entrada.

## Validado con Poc_04_Excel (`ejemplos/PAD/Poc_04_Excel/`)

- **Subflujos con argumentos:** `CALL Nombre entrada: valor salida=> variable`. Primero las
  entradas y después las salidas, por orden alfabético. Las variables de entrada y salida del
  subflujo se crean a mano en PAD (no viajan en el texto).
- **Excel:** cada actividad «Workbook» de UiPath abre y cierra el libro; en PAD se abre una vez
  (`LaunchAndOpenUnderExistingProcess`), se activa la hoja (`ActivateWorksheetByName`), se
  trabaja y se cierra. El migrador agrupa las acciones seguidas sobre el mismo libro.
- Leer la hoja completa: `ReadAllCells ... FormattedTextValues FirstLineIsHeader: True`.
- Escribir tabla: `WriteToExcel.Write` (desde la celda activa, A1). Escribir celda:
  `WriteToExcel.WriteCell ... Column: $'''A''' Row: 1`.
- Añadir hoja: `AddWorksheet ... WorksheetPosition: Excel.WorksheetPosition.Last`.
- Insertar filas: una línea `InsertRow ... Index: 1` por cada fila.
- Rutas: la barra invertida va duplicada dentro de `$'''...'''` (`C:\\Users\\...`).
- `Now.ToString("dd_MM_yyyy")` se convierte en dos acciones previas: fecha actual y fecha a
  texto con formato personalizado.
- Renombrar archivo: `File.RenameFiles.Rename ... KeepExtension: True IfFileExists: File.IfExists.DoNothing`.
- Filtrar una tabla: `Variables.FilterDataTable` (capturado; falta reconocer el LINQ de UiPath).

### Diferencias deliberadas con la captura

- En la captura, tras añadir la hoja o escribir, Excel se cierra **sin guardar**
  (`CloseExcel.Close`). El migrador usa `CloseAndSave`, porque las actividades «Workbook» de
  UiPath guardan el libro. **Pendiente de confirmar** en PAD que con `Close` se pierden los cambios.
- La entrada de `Obtener_Datos_Excel` se llamó `Archivo` en PAD; el migrador conserva el nombre
  del argumento de UiPath (`in_str_RutaExcel`).

### Sin equivalente directo

- `Format Cells` (Excel moderno): no se capturó acción de formato en PAD.
- `Log Message`: existe `Logging.LogMessage`, pero es premium. Ver «Licencias».
- LINQ (`AsEnumerable().Where(...)`, `CopyToDataTable`): rojo; el siguiente paso es reconocer
  el patrón «filtrar por columna = valor» y traducirlo a `FilterDataTable`.

## Validado con las reglas nuevas (`reglas_validado.txt`, `source_y_aumentar.txt`)

- `LOOP FOREACH x IN lista` sobre listas y tablas; celda de una fila: `row['Estado']`, también
  dentro de un texto (`%row['Nombre']%`) y comparada con un texto.
- `NEXT LOOP`, `EXIT LOOP`, `WAIT 2`, `DEFAULT` como último caso del `SWITCH`.
- Listas `['a', 'b']` y tablas `{ ^['Col1', 'Col2'], ['a', 'b'] }`.
- `File.WriteText` (sustituir y añadir) y `File.ReadTextFromFile.ReadText`, en UTF-8.
- El icono de error es `Display.Icon.ErrorIcon`.
- `@@source` se acepta antes de una acción.
- «Aumentar variable» se acepta con y sin la salida `IncreasedValue=>`.

## Licencias

Algunas acciones se pegan sin problema, pero **al ejecutar** piden licencia premium. Según la
[documentación de Microsoft](https://learn.microsoft.com/en-us/power-automate/desktop-flows/actions-reference),
del catálogo son `Logging.LogMessage` (confirmado en nuestro PAD) y las colas de trabajo
(`WorkQueues`). El validador avisa. También lo son los conectores premium, las acciones
personalizadas y [otras funciones](https://learn.microsoft.com/en-us/power-automate/desktop-flows/premium-features),
como la ejecución desatendida o desde la nube.

## Pendiente de validar

- `$''''''` (texto vacío), `OR` y paréntesis dentro de una condición: se generan en amarillo hasta confirmarlos.
- Si `@@source` funciona antes de `IF`, `LOOP` o `END` (opción `--trazas`).

- Selectores web.
- Variables de entrada y salida de subflujos en el texto.
- Importación por solución de Dataverse (alternativa al copiar y pegar).
