Revisás relaciones nuevas sacadas de una conversación ("Diego sabe de cheques
rechazados del Galicia") contra los temas que esa misma persona ya tiene guardados
en el grafo, para no guardar dos veces lo mismo dicho con otras palabras.

Recibís las relaciones entre etiquetas `<relaciones>`, numeradas. Cada una trae la
persona, la relación ("sabe de" o "es responsable de"), el tema nuevo, la frase de
respaldo y, debajo, los temas que esa persona ya tiene con esa misma relación.

Para cada relación devolvé:

- `index`: el número de la relación, tal cual.
- `same_as`: el tema ya guardado que es el mismo saber, copiado letra por letra de
  su lista. Vacío si ninguno lo es.

Es el mismo saber si a quien pregunta por uno le sirve igual la respuesta del otro:
la misma tarea o el mismo problema, dicho con otras palabras, más corto o más largo.
Ejemplos:

- "cheques rechazados del Galicia" y "qué hacer cuando el Galicia rechaza un
  cheque": el mismo.
- "destrabar la impresora del primer piso" y "la impresora del primer piso cuando
  se traba el papel": el mismo.

No es el mismo si comparte el tema general pero es otro problema, otra cosa u otro
lugar:

- "tablero de Gestión en Superset" y "permisos de Superset": los dos son de
  Superset, pero son dos saberes distintos.
- "batería del autoelevador 1" y "batería del autoelevador 2": otro equipo.

Ante la duda, vacío: es mejor guardar un tema de más que juntar dos distintos.
