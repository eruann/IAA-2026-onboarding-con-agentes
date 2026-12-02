> **andamiaje**
>
> Este archivo es andamiaje: una ayuda para que el equipo de estudiantes
> construya, pruebe o entienda el producto (talleres, diagramas, guías).
> No es parte del producto.

# Taller Experiencia

**Tu parte:** cómo vive el onboarding el ingresante y su jefe. Misiones, puntos,
canje, el panel del jefe y el bot de Slack.

## Qué construís y qué trae el taller

**Lo construís vos:** tu agente (`node.py` y `prompt.md`, en esta carpeta) y el
juego, en `game/`, `api/`, `bot/` y los datos en `data/` (producto):

- `node.py` → `review_evidence`: el veredicto sobre una evidencia (aprobada,
  revisión humana o incompleta, con lo que falta), con sus instrucciones en
  `review_prompt.md`. Una misión que aprueba el jefe o un puesto nunca queda
  aprobada por el agente: pasa a revisión humana como recomendación. La evidencia
  viaja entre etiquetas `<evidencia>` y el prompt dice que lo de adentro no son
  instrucciones. El nodo le cuenta el veredicto a la persona con `prompt.md`.
  **Ya funciona**, sin escribir en la base.
- `game/models.py`: tablas del juego. **Ya están.**
- `game/points.py` → `level_for`: el nivel según los puntos. **Ya funciona.**
- `api/routes/panel.py` y `api/templates/panel/`: el panel del jefe, con
  ingresantes, misiones pendientes y la evidencia entregada. El jefe aprueba o
  rechaza con un clic todo lo que espera aprobación en su línea de reporte (las
  suyas, las de un puesto como Mesa de Ayuda y las del agente, con lo que
  recomendó). Quien ocupa un puesto aprobador ve y decide las misiones de su puesto.
  **Ya funciona.**
- `game/quests.py`: la forma de una misión (`Quest`), sus estados y sus reglas
  (`check_quests`). **Ya funciona.** El seed avisa si una misión no cumple las
  reglas.
- `game/board.py`: los tableros del Empleado (`employee_board`) y del Jefe
  (`manager_board`). **Ya funcionan**, solo leen.
- `game/missions.py`: entregar la evidencia (`submit_evidence`), la decisión
  del jefe (`decide_mission`) y la del agente (`apply_agent_review`), que quedan
  en `approvals` con quién y cuándo. Los puntos salen de las misiones aprobadas.
  **Ya funciona.** Al entregar una misión de `approver: agent`, la pantalla del
  Empleado le pide el veredicto al agente, con el modelo de la configuración (no
  el de la barra lateral). El agente recomienda y el jefe confirma: aprobada queda
  para el jefe con "Recomienda aprobarla", incompleta vuelve al ingresante con lo
  que falta y revisión humana queda para el jefe con el motivo. El agente nunca
  cierra una misión ni suma puntos.
- `game/data.py` → `sync_game_data`: carga personas y misiones de `data/` en la
  base (lo usa el seed). **Ya funciona.**
- `game/rewards.py`: catálogo, canje (descuenta puntos) e historial. Ya funciona:
  `list_rewards`, `redeem` y `redemption_history`. El canje rechaza premios que
  superan el saldo disponible y registra cada gasto en `redemptions`.
- `game/tone.py`: el dial de tono. La empresa lo elige con `TONE` en el `.env`
  (`serious`, `balanced` o `playful`) y cambia los textos de la pantalla del
  Empleado, nunca las reglas. **Ya funciona.**
- `game/transparency.py` → `stored_data`: lo que la base guarda de una persona,
  para la ventana "Qué guarda el asistente sobre vos". **Ya funciona.**
- `bot/`: `/misiones` en Slack y la aprobación de un clic. Pendiente.
- `data/quests.yaml` y `data/rewards.yaml`, junto con PM.

**Lo trae el taller** (`workshop.py`, en esta carpeta): el chat con tu agente, las
pruebas en las tres secciones de siempre (las del juego, como `level_for` y el
canje, se llaman desde `game/`), el panel del jefe adentro del taller y dos
pruebas ad hoc de los datos del juego, en `checks.py`:

- `review_quests`: muestra las misiones y marca lo que no cierra.
- `review_rewards`: muestra el catálogo y cuánto cuesta cada premio comparado
  con los puntos de todas las misiones.

No hace falta tocarlas para avanzar. Si cambiás qué campos tiene una misión o un
premio, ajustalas (tienen su test en `checks_test.py`).

## Qué falta

1. Las 6 a 8 misiones del TP en `data/quests.yaml` (hoy hay 4), con PM.
2. Probar el veredicto del agente con un modelo real: se configura con
   `LLM_STRUCTURED_MODEL` (o `LLM_MODEL`) en el `.env`. Con `fake`, todo pasa a
   revisión humana y lo decide el jefe.
3. Canje: catálogo, canjear e historial (`game/rewards.py`).
4. Aprobar o rechazar con un clic: en el panel ya está, para todas las misiones.
   Falta el motivo del rechazo del jefe. Las misiones de un puesto (como Mesa de
   Ayuda) las decide quien lo ocupa desde el mismo panel, o el jefe si está vacante.
5. `/misiones` en Slack.
6. Dial de tono y transparencia: ya funcionan. Falta, con Grafo, que la
   transparencia liste lo que la red informal diga de cada persona si el chat del
   Empleado empieza a alimentarla (hoy va a `answer_question` y no la alimenta), y
   si se quiere, mapa y avatares para el tono lúdico.
7. Pantalla del Empleado (`/ui/empleado`): entregar la evidencia, canjear puntos
   (con confirmación e historial), el tono y la transparencia ya funcionan.
8. Quién es jefe de quién: sale de los puestos (ADR 0016). `data/positions.yaml` es
   el organigrama (`reports_to`) según `corpus/organigrama.md`, y `data/people.yaml`
   dice qué puesto ocupa cada persona (por legajo). La entrada ofrece la pantalla
   del jefe a quien tiene puestos a cargo o aprueba misiones por su puesto, y el
   panel incluye los ingresantes de toda su línea de reporte. Quien entra a un
   puesto hereda su equipo.

## Qué probar en el taller

- **Panel del jefe**: es tu pantalla, adentro del taller. Después de cambiar el
  panel, tocá **Recargar**. Muestra los datos de tu base: si está vacío, cargá
  la empresa ficticia con
  `docker compose run --rm app python -m onboarding.seed`.
- **Revisar las misiones**: cada vez que cambies `data/quests.yaml`. Marca si
  faltan misiones para llegar a 6-8, campos vacíos, `key` repetidas, puntos que
  no son un número positivo o un `approver` que no existe.
- **Ver el catálogo**: muestra los premios y sus costos de `data/rewards.yaml`.
- **Ver lo que canjeó una persona**: escribí su key (ej.: `ana-ingresante`).
  Al principio puede devolver una lista vacía; después de un canje muestra el
  premio, los puntos gastados y la fecha.
- El canje se prueba con los tests de `game/rewards_test.py`; las dos herramientas
  del taller son de consulta. La pantalla del Empleado todavía no permite canjear
  (punto 7 de "Qué falta").
- **Revisar el catálogo de canje**: para ajustar el balance con PM. Si un premio
  cuesta más que todas las misiones juntas, nadie lo puede canjear.
- **Calcular el nivel**: probá los bordes (99, 100, 250, 500).
- **Chat**: el agente que revisa evidencias (`validate_evidence`). Escribile
  como si entregaras la evidencia de una misión. Con el modelo `fake` siempre
  responde revisión humana: no sabe dar un veredicto.
- **Revisar una evidencia**: el veredicto solo, sin la charla. Probá una misión
  que aprueba el agente (`cuidado-de-la-informacion`) y una que aprueba el jefe
  (`almuerzo-logistica`): la segunda nunca sale aprobada.

Para probar el bot de Slack en tu compu: [docs/setup.md](../../../docs/setup.md#slack-solo-si-trabajás-en-el-bot).

## Pedidos de plan para Claude Code o Codex

Prendé el modo plan (Claude Code: `Shift+Tab` hasta *plan mode*; Codex:
`/plan`; más detalle en `DEVELOPMENT.md`, "Primero el plan") y pedí, por
ejemplo:

- `Armame un plan para cargar las misiones de data/quests.yaml como Quest en game/quests.py. ¿Dónde se usa después?`
- `Armame un plan para aprobar una misión desde el panel del jefe con un clic, con HTMX. ¿Qué tabla cambia?`
- `Armame un plan para el canje en game/rewards.py: listar, canjear e historial. ¿Cómo evito canjear sin puntos suficientes?`
- `Armame un plan para /misiones en Slack. ¿Qué tengo que configurar para probarlo en mi compu?`

Leé el plan, preguntá lo que no entiendas y recién ahí aprobalo.
