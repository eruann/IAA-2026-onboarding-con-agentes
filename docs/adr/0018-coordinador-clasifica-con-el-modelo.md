# 0018 — El coordinador clasifica con el modelo y el código pone los límites

- Fecha: 2026-12-03
- Estado: propuesta
- Decide: rol Agentes y orquestación

## Contexto

El coordinador (`route`, en `agents/graph.py`) mandaba cada mensaje al nodo que
pedía quien llamaba (`intent`) y, sin `intent`, a `answer_question`. Las pantallas
de Empleado y Jefe no pasan `intent`, así que todo terminaba en `answer_question`:
"¿quién sabe de X?" no llegaba al grafo, la evidencia pegada en el chat no se
revisaba y el pedido de una misión del jefe no llegaba a `generate_quest`.

Restricciones:

- Los talleres eligen el nodo a propósito y tienen que seguir haciéndolo.
- Lo que pide una persona depende de quién es: el Empleado entrega evidencia, el
  Jefe pide misiones.
- `extract_knowledge` escribe en el grafo cuando el texto no es una pregunta.
- Los modelos gratis devuelven 429 seguido: el chat no puede caerse por eso.
- Los tests no llaman a modelos reales.

## Decisión

El coordinador decide con el modelo del perfil estructurado (ADR 0014): una llamada
corta que devuelve qué quiere la persona (`Kind`, un enum cerrado), con las
opciones limitadas a lo que permite la pantalla desde la que escribe. El código
pasa de eso al nodo con una tabla fija y pone los límites: el `intent` explícito
gana, "¿quién sabe…?" va al grafo solo si termina en "?" y, si el modelo falla,
el mensaje va a `answer_question`. La pantalla viaja en el estado (`screen`).

Vive en `agents/routing.py`, con su prompt al lado (`routing_prompt.md`). El set
fijo `eval/routing_messages.yaml` mide qué tan bien clasifica cada modelo, desde
el taller de Agentes.

## Consecuencias

- Las pantallas de Empleado y Jefe llegan a los cuatro agentes según lo que dice
  la persona, sin que nadie elija el nodo.
- Lo que no se puede pedir desde una pantalla no se puede elegir: el modelo no lo
  ve entre las opciones y, si igual lo devuelve, el código lo descarta.
- Una llamada más al modelo por mensaje (corta: una palabra y una línea).
- Si el modelo falla o no sabe dar salida estructurada, todo va a
  `answer_question`, como antes. El chat no se cae, pero tampoco rutea.
- Pendiente: que el chat también alimente el grafo (una afirmación sobre quién sabe
  qué) y responder "¿cómo va mi equipo?" desde la pantalla del Jefe.

## Alternativas descartadas

- **Reglas por palabras.** No suman llamadas, pero se rompen con cualquier forma de
  decir lo mismo y no entienden la conversación previa ("¿y quién sabe de eso?").
- **Un nodo coordinador en el grafo.** Sumaría un paso al recorrido de cada mensaje
  y cambiaría el dibujo y la prueba A/B, sin ganar nada: decidir el camino es lo que
  hace una arista condicional.
- **Que el modelo elija el nodo directamente.** Ata el prompt a los nombres de los
  nodos. Con `Kind`, el modelo describe el pedido y el código decide adónde va: se
  puede cambiar un nodo sin tocar el prompt.
