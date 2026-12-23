# migrador-agente

Migra automatizaciones de **UiPath** a **Power Automate Desktop (PAD)**: resuelve con reglas
lo conocido y deja a un agente de IA solo lo que las reglas no cubren.

> **Estado:** funcionan las reglas (heredadas de `migrador-rpa`), el catálogo de acciones y el
> validador. El agente todavía no está programado. Ver el plan en `docs/contexto.md`.

## Arquitectura

```
XAML → lector → IR ─┬─ resuelto por reglas ─────────────┐
                    └─ sin resolver → agente (Strands)  │
                                        ↕ catálogo PAD  │
                                      propuesta en JSON │
                                        ↓               ↓
                                      validador ──→ generador → Robin + informe
```

Detalle en `docs/arquitectura.md`.

## Uso

Requiere Python 3.10 o superior.

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
```

```bash
migrar inventario ruta/al/proyecto_uipath
migrar analizar ruta/al/proyecto_uipath --informe informe.md
migrar convertir ruta/al/proyecto_uipath
```

`convertir` deja en `salida/<proyecto>/` un `.robin.txt` por XAML (para pegar en PAD), la IR
en `.ir.json` y el `informe.md`. Antes de terminar, valida el Robin generado.

Los Log Message se escriben en un archivo de texto (`--archivo-registro` cambia la ruta). Con
`--registro pad` usan el registro de PAD, que exige licencia premium.

Para comprobar cualquier texto Robin antes de pegarlo, o consultar una acción:

```bash
migrar validar flujo.robin.txt
migrar catalogo Excel.CloseExcel.Close
migrar buscar "filtrar una tabla"
```

- 🟢 **Verde:** plantilla verificada en PAD.
- 🟡 **Amarillo:** sintaxis del catálogo o sin verificar en nuestro PAD; lleva un `# REVISAR`.
- 🔴 **Rojo:** sin resolver; queda un `# TODO`. Es lo que recibirá el agente.

Pruebas:

```bash
pytest
```

## Estructura

| Carpeta | Contenido |
|---|---|
| `src/migrador/lector/` | UiPath → IR |
| `src/migrador/ir.py` | Representación intermedia |
| `src/migrador/traductor/` | Expresiones VB → PAD |
| `src/migrador/diccionario/` | Equivalencias y plantillas verificadas |
| `src/migrador/catalogo/` | 1.135 acciones de PAD y cuáles hemos capturado nosotros |
| `src/migrador/buscador/` | Encuentra acciones de PAD con una descripción en español |
| `src/migrador/validador/` | Comprueba el Robin antes de pegarlo |
| `src/migrador/generador/` | IR → Robin |
| `src/migrador/analizador/` | Informe de migrabilidad |
| `ejemplos/` | Proyectos UiPath de prueba y capturas reales de PAD |
| `docs/` | Contexto, arquitectura y hallazgos sobre PAD |

## Créditos

El catálogo de acciones es [PAD Robin Action KB](https://github.com/JoeG592/pad-robin-action-kb),
de Joe Green, con licencia [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Se
incluye sin cambios; versión y detalles en `src/migrador/catalogo/ORIGEN.md`.

## Confidencialidad

No subas proyectos ni capturas con datos de clientes. La carpeta `clientes/` y los archivos
`.env` están excluidos de Git.
