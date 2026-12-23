# Contexto del proyecto (para retomar en otra sesión)

Actualiza este archivo al cerrar cada etapa. Lo verificado en PAD está en `hallazgos_pad.md`.

## Objetivo

Convertir proyectos de UiPath a Power Automate Desktop y medir qué parte se puede migrar,
para estimar el esfuerzo de cada migración.

## Decisiones

Tomadas por el usuario:

1. Repositorio nuevo; `migrador-rpa` queda como histórico.
2. Agente con Strands entre UiPath y PAD, con las acciones de PAD leídas de un catálogo (RAG).
3. Modelo en la nube, por el momento, con la API de Anthropic.
4. Python 3.10 o superior.

Heredadas de `migrador-rpa`:

- La importación en PAD se hace pegando texto Robin.
- Todo en español. El usuario valida en PAD, y lo validado se guarda como captura.
- Preguntar antes de modificar los ejemplos y capturas del usuario.

Tomadas al programar:

- Lo que usa sintaxis del catálogo sale en **amarillo** hasta pegarlo en nuestro PAD.
- Log Message → archivo de texto, porque la acción de PAD exige licencia premium y la
  migración busca ahorrar licencias. Con `--registro pad` se usa la de PAD.
- El índice de For Each no existe en PAD: se lleva con una variable que suma en cada vuelta.
- Archivos de texto sin codificación indicada: UTF-8, por confirmar con un caso real.

Propuestas, por confirmar al llegar a su paso:

- Empezar con Claude Sonnet 5.6 y compararlo con Opus 5.6 en lo que falle.
- Usar solo los ejemplos `Poc_*` hasta tener autorización del cliente.

## Plan

1. ✅ Crear el proyecto.
2. ✅ Traer lo útil de `migrador-rpa` (commit `7b1369a`).
3. ✅ Incorporar el catálogo, con versión fija y atribución.
4. ✅ Validador: acepta todas las capturas y rechaza `Display.Icon.Error`.
5. ✅ Ampliar reglas sin IA: For Each (listas y filas), Break, Continue, Delay, Log Message,
   Default del Switch y archivos de texto. Validado en PAD el 2026-12-23.
6. ✅ Buscador por palabras clave (BM25), sin embeddings. Medido con `tests/casos_buscador.yaml`:

   | Casos | 1.º | Entre 5 | Entre 10 |
   |---|---|---|---|
   | Ajuste (60) | 87 % | 98 % | 98 % |
   | Control (40), no usados para ajustar | 68 % | 88 % | 90 % |

   El agente debe pedir 10 resultados y poder reformular la consulta. Si en el paso 8 falla por
   no encontrar la acción, se añaden embeddings.
7. Configurar la API (`ANTHROPIC_API_KEY`) y comparar modelos.
8. Agente. Objetivo: resolver `Poc_04_Excel/Filtrar_Pendientes.xaml` igual que la captura.
9. Revisión humana y memoria de lo aprobado.
10. Informe por origen (reglas, IA, manual) y prueba con un proyecto real.

## Pendiente de comprobar en PAD

- `@@source` antes de `IF`, `LOOP` o `END`. Antes de una acción sí funciona, en contra de lo
  que dice el catálogo.
- Celdas de una fila por posición (`row[0]`).
- Si cerrar Excel con `Close` tras modificar el libro pierde los cambios.
