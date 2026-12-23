# Textos para probar en PAD

Comprueban en nuestro PAD lo que hasta ahora solo sabemos por el catálogo. Cada archivo se
pega en un flujo **nuevo y vacío**: abrir, copiar todo, pegar en el diseñador.

| Archivo | Qué comprueba | Resultado esperado |
|---|---|---|
| `1_reglas.txt` | For Each, filas, Continue, Break, Delay, Log, Default, leer y escribir texto, `ErrorIcon` | Al ejecutarlo, un mensaje con el texto de abajo |
| `2_source.txt` | Si PAD acepta `@@source` | Aparece un «Establecer variable» |
| `3_aumentar.txt` | «Aumentar variable» sin `IncreasedValue=>`, como dice el catálogo | Aparecen dos acciones |

Mensaje esperado en la prueba 1:

```
Inicio
1 Luis
Pendiente: Ana
Pendiente: Eva
Rama: por defecto
```

La prueba 1 crea `C:\Users\Public\Documents\prueba_migrador.txt`; se puede borrar después.

Si al pegar no aparece nada, PAD ha descartado el texto: hay una línea que no acepta.
Lo que funcione se guarda como captura en `ejemplos/PAD/` y pasa a verde.
