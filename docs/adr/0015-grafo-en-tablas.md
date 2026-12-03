# 0015 — El grafo de la red informal se guarda en las tablas nodes y edges

- Fecha: 2026-11-30
- Estado: aceptada
- Decide: rol Grafo cultural y datos

## Contexto

El grafo de la red informal (quién sabe de qué, quién presentó a quién) se guardaba
en `data/informal_network.json`. En local alcanza, pero la demo corre en Render con el
plan gratis, que no tiene disco persistente y apaga el servicio cuando nadie lo usa:
el archivo se borra en cada deploy y en cada reinicio, y el grafo vuelve a empezar
vacío. La base (Neon) sí persiste, y la arquitectura ya decía que Postgres guarda la
red informal ([ADR 0007](0007-knowledge-layer.md)).

Las tablas `nodes` y `edges` ya estaban diseñadas (`knowledge/informal_network/models.py`)
con los mismos campos que el JSON. Toda la lógica del grafo (`store.py`: evitar
duplicados, negaciones, conflictos entre relaciones exclusivas, unificar personas,
revisiones) trabaja sobre el grafo entero como diccionario: lo carga, lo modifica y
lo vuelve a escribir. Esa lógica tiene sus tests y anda; la entrega es en tres días.

## Decisión

El grafo se guarda en las tablas `nodes` y `edges`. El código sigue trabajando con el
mismo diccionario: `load_graph()` lo arma desde las tablas, y cada función que cambia
algo lo guarda entero en una transacción (borra y vuelve a escribir las filas, con un
lock de Postgres para que dos guardados no se crucen). Con una ruta, o con
`GRAPH_PATH` apuntando a un archivo, el mismo diccionario va a un JSON: así trabajan
los tests y la medición de cobertura, sin tocar la base.

El grafo que había en `data/informal_network.json` se trae una vez con
`python -m onboarding.knowledge.informal_network importar-json` (solo si la base no
tiene grafo).

## Consecuencias

- El grafo sobrevive a los deploys y reinicios de Render, y se puede consultar en
  SQL (por ejemplo, quién sabe de un tema y con qué frase).
- La lógica del grafo y sus tests no cambian: el cambio está en dos funciones
  (`load_graph` y `_save_graph`) y en la conversión entre diccionario y filas, con un
  test que comprueba que el grafo vuelve de la base igual que entró.
- Cada cambio reescribe el grafo entero. Con cientos de relaciones es instantáneo; con
  decenas de miles habría que escribir solo lo que cambia.
- Dos cambios al mismo tiempo (por ejemplo, Slack y la interfaz) no se rompen entre
  sí, pero gana el último: el que guardó primero puede perder su cambio. Pasaba igual
  con el JSON.
- Pendiente: que cada operación sea una consulta a la base (alta de una relación,
  revisión, unificar personas) en vez de cargar y guardar todo. Las tablas ya tienen
  los índices para eso.
- Quien tenga un grafo en el JSON local tiene que importarlo una vez.

## Alternativas descartadas

- **Seguir con el JSON:** el grafo se pierde en Render. Se podría pagar un disco, pero
  la base ya persiste.
- **Guardar el JSON entero en una fila (una columna JSONB):** era el cambio más chico,
  pero deja el grafo sin esquema: no se puede consultar en SQL ni la base valida
  tipos, relaciones y estados.
- **Reescribir cada operación como SQL ahora:** es lo que corresponde a largo plazo,
  pero toca toda la lógica de `store.py` a días de la entrega. Queda como paso
  siguiente.
- **Una base de grafos (Neo4j):** fuera del alcance desde el principio; dos tablas
  alcanzan para este tamaño.
