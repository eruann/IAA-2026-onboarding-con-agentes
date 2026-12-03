# Decisiones de arquitectura (ADR)

Un archivo por decisión, numerado, de una página, con fecha y motivo. Sirve para
dos cosas: que en noviembre nadie tenga que recordar por qué se eligió algo, y
que el informe final se arme copiando estos archivos.

**No se editan una vez aceptados.** Si la decisión cambia, se escribe un ADR
nuevo y se marca el anterior como reemplazado.

Estados: `propuesta` → `aceptada` → `reemplazada por 000X`.

| # | Decisión | Estado |
|---|---|---|
| [0001](0001-stack.md) | Stack: Python, LangGraph, Postgres + pgvector, Slack | aceptada |
| [0002](0002-estructura-monorepo.md) | Monorepo, un paquete por área, una imagen Docker | aceptada |
| [0003](0003-slack-events-api.md) | Slack por Events API en vez de Socket Mode | aceptada |
| [0004](0004-deploy-render-neon.md) | Deploy en Render + Neon | aceptada; la parte de migraciones, reemplazada por 0008 |
| [0005](0005-embeddings.md) | Modelo de embeddings | **abierta** |
| [0006](0006-llm-via-openrouter.md) | Acceso a modelos vía OpenRouter | aceptada |
| [0007](0007-knowledge-layer.md) | Knowledge layer: documentos y red informal detrás de una sola puerta | aceptada |
| [0008](0008-migraciones-al-arrancar.md) | Migraciones al arrancar el contenedor, no como pre-deploy | aceptada |
| [0009](0009-interfaz-nicegui-y-talleres.md) | Interfaz web con NiceGUI y un taller por rol | aceptada |
| [0010](0010-entrada-por-persona.md) | Entrada por persona, pantallas de Empleado y Jefe, talleres aparte | aceptada; la jefatura, reemplazada por 0016 |
| [0011](0011-una-carpeta-por-agente.md) | Una carpeta por agente, prompts al lado del código y la misma estructura en cada rol | aceptada; la parte de talleres, reemplazada por 0012 |
| [0012](0012-taller-en-la-carpeta-del-agente.md) | El taller de cada rol vive en la carpeta de su agente | aceptada |
| [0013](0013-producto-sin-andamiaje.md) | El producto funciona sin el andamiaje | aceptada |
| [0014](0014-perfiles-de-modelo.md) | Perfiles de modelo: cada tarea pide lo que necesita | aceptada |
| [0015](0015-grafo-en-tablas.md) | El grafo de la red informal se guarda en las tablas nodes y edges | aceptada |
| [0016](0016-personas-y-puestos.md) | Personas con legajo y puestos: el organigrama y quién aprueba van por puesto | aceptada |
| [0018](0018-coordinador-clasifica-con-el-modelo.md) | El coordinador clasifica con el modelo y el código pone los límites | propuesta |

Plantilla: [_plantilla.md](_plantilla.md)
