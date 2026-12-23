# migrador-agente

Migrador de UiPath a Power Automate Desktop (PAD) con reglas y un agente de Strands.
Documentación y código en español.

Al empezar una sesión, lee `docs/contexto.md`: objetivo, decisiones, estado y pendientes.

- El agente **propone** acciones en JSON; el texto Robin lo escribe siempre el generador.
- Nunca escribir sintaxis de PAD de memoria: una línea inválida hace que PAD descarte todo
  el pegado. Fuentes válidas, por prioridad: capturas de `ejemplos/PAD/` y, después, el
  catálogo (`migrar catalogo <acción>`). Comprobar siempre con `migrar validar`.
- `src/migrador/catalogo/datos/` son archivos de terceros: no se editan. Lo nuestro va en
  `catalogo/propias.yaml`.
- El repositorio remoto es público: nada de clientes, claves ni capturas con datos reales.
- Pruebas: `pytest`. Python 3.10 o superior.
