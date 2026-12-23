# migrador-agente

Migra automatizaciones de **UiPath** a **Power Automate Desktop (PAD)**: resuelve con reglas
lo conocido y deja a un agente de IA solo lo que las reglas no cubren.

> **Estado:** funciona la parte de reglas, heredada de `migrador-rpa`. El catálogo, el
> validador y el agente todavía no están programados. Ver el plan en `docs/contexto.md`.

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
en `.ir.json` y el `informe.md`.

- 🟢 **Verde:** plantilla verificada en PAD.
- 🟡 **Amarillo:** sintaxis sin verificar; lleva un `# REVISAR`.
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
| `src/migrador/generador/` | IR → Robin |
| `src/migrador/analizador/` | Informe de migrabilidad |
| `ejemplos/` | Proyectos UiPath de prueba y capturas reales de PAD |
| `docs/` | Contexto, arquitectura y hallazgos sobre PAD |

## Confidencialidad

No subas proyectos ni capturas con datos de clientes. La carpeta `clientes/` y los archivos
`.env` están excluidos de Git.
