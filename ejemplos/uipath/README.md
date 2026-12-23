# Proyectos UiPath de ejemplo

Proyectos pequeños, sin datos reales, para probar el migrador. Cada uno en su
carpeta, completa (con `project.json`), tal como la crea UiPath Studio.

| Carpeta | Qué debe contener |
|---|---|
| `01_basico/` | Variables, Assign, If, While, For Each sobre una lista, Log Message, Message Box |
| `02_datos/` | Abrir un Excel, leer un rango, recorrer filas, escribir en otra hoja, guardar un `.txt` |
| `03_estructura/` | Main que invoca otro XAML con argumentos de entrada y de salida |
| `04_reframework/` | (después del MVP) Plantilla REFramework estándar |

Para cada proyecto, añade un `ESPERADO.md` corto: qué hace al ejecutarlo
(qué mensaje sale, qué archivo crea). Sirve para comprobar que el flujo
migrado a PAD hace lo mismo.
