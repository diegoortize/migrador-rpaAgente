# Arquitectura

**Principio:** el agente decide y propone; el código determinista valida y escribe el Robin.

| Pieza | Función | Estado |
|---|---|---|
| Lector | XAML → IR | Hecho |
| Reglas (diccionario y traductor) | Resuelven lo conocido, sin coste y siempre igual | Hecho; por ampliar |
| Catálogo | Acciones de PAD con parámetros y valores permitidos | Hecho |
| Buscador (RAG) | Encuentra acciones por módulo y palabras clave; embeddings solo si no basta | Pendiente |
| Agente | Strands con la API de Anthropic. Busca y propone una acción en JSON | Pendiente |
| Validador | Rechaza acciones, parámetros, valores o sintaxis que PAD no acepte | Hecho |
| Revisión y memoria | El usuario aprueba; lo aprobado se reutiliza sin llamar al modelo | Pendiente |
| Generador | IR → Robin | Hecho |
| Informe | Qué se migra y cómo | Hecho; falta separar lo propuesto por IA |

## Fuentes de sintaxis, por prioridad

1. Capturas reales propias (`ejemplos/PAD/`).
2. [PAD Robin Action KB](https://github.com/JoeG592/pad-robin-action-kb), de Joe Green
   (CC BY 4.0): `PAD_Robin_ActionKB.json`, 1.135 acciones. Lo que solo venga de aquí se
   marcará «verificado por terceros» hasta pegarlo en nuestro PAD.

`PAD_Robin_Solutions_KB.md`, del mismo repositorio, trata de mover soluciones entre entornos:
no es el catálogo.

## Validador

Clasifica cada problema: **rechazo** (PAD descarta todo el pegado), **error** (la acción se
pega marcada con error) y **aviso** (puede ser correcto).

No detecta un `CALL` a un subflujo inexistente ni comprueba el tipo de cada valor.

## Qué sale a la nube

Solo el paso sin resolver, con rutas, correos y textos sustituidos por marcadores. El lector,
el catálogo, el validador y el generador corren en local. El proveedor del modelo será
configurable, para poder usar uno local.
