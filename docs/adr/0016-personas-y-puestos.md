# 0016 — Personas con legajo y puestos: el organigrama y quién aprueba van por puesto

- Fecha: 2026-12-02
- Estado: aceptada
- Decide: Tech Lead

## Contexto

`people.key` mezclaba dos cosas: algunas claves nombraban a una persona
(`veronica-salgado`) y otras a un puesto (`jefe-operaciones`). Si alguien deja un
puesto y lo ocupa otra persona, reusar la clave del puesto pisa la fila de la
anterior, con sus evidencias, aprobaciones y canjes. Además, la jefatura (`is_manager`
y `manager_key`, de la migración 0005) y quién aprueba una misión (`helpdesk`, un
tipo fijo en el código que no apuntaba a nadie) dependían de personas o de etiquetas,
no del organigrama.

## Decisión

- **Persona:** su clave es el legajo (`E0001`). La columna sigue siendo `people.key`
  y nunca se reasigna.
- **Puesto:** tabla `positions`, con código (`P001`), `title`, `area` y `reports_to`
  (el puesto de arriba). `people.position_id` dice qué puesto ocupa cada persona;
  varias personas pueden ocupar el mismo. `role`, `area`, `is_manager` y
  `manager_key` salen de `people`.
- **Lo hecho queda con la persona; lo pendiente sigue al puesto.** `approvals.approved_by`,
  `quest_assignments.person_id` y `redemptions.person_id` siguen apuntando a
  `people.id`. El equipo de un jefe (`team_for_manager`) es la gente de los puestos
  que dependen del suyo, así que quien entra a un puesto hereda el equipo.
- **Quién aprueba una misión:** `approver` es `manager` (cualquier jefe de la línea
  de reporte del ingresante), `position` (quien ocupe hoy `quests.approver_position_id`)
  o `agent`. `helpdesk` deja de existir: es el puesto de Mesa de Ayuda (P020). Un
  jefe de la línea también puede decidir una misión de puesto, para que no se trabe
  si el puesto está vacante. `approvals.approver_type` guarda en qué carácter
  decidió la persona.
- **Quién entra como jefe:** quien ocupa un puesto con puestos a cargo o un puesto
  que aprueba alguna misión. Sale del organigrama, no de un tilde por persona.
- Los datos viven en `data/positions.yaml` (el organigrama) y `data/people.yaml`
  (quién ocupa qué). Salen del `data/people.yaml` anterior (roles y `manager_key`),
  separado en personas y puestos; por ahora no se controlan contra
  `corpus/organigrama.md`. La migración 0007 pasa las bases existentes: un puesto por
  persona con su rol de hoy, `manager_key` a `reports_to`, claves viejas a legajo y
  `helpdesk` a `position`.

## Consecuencias

- Un reemplazo es cambiar quién ocupa el puesto: no se pierde la historia de nadie.
- Las misiones pueden apuntar a un puesto (para aprobar, y más adelante para "andá a
  hablar con…"), sin sumar tipos al código.
- Se tira el modelo de la 0005 (`is_manager`, `manager_key`) a propósito.
- Seis personas que tenían `is_manager: true` y nadie a cargo dejan de entrar como
  jefe: su panel ya salía vacío.
- Los legajos son inventados (E0001…E0027, en el orden de people.yaml). La migración
  tiene la tabla de equivalencias congelada: si people.yaml cambia, la migración no.
- El downgrade vuelve atrás con pérdida: si un puesto tiene varias personas,
  `manager_key` queda con la más antigua, y toda misión `position` vuelve a ser
  `helpdesk`.
- El grafo de la red informal no usa `people.key`: sus ids salen del nombre
  (`_key("Diego Fernández")`). Si algún día hace falta cruzar una persona del grafo
  con su fila de `people`, falta ese vínculo.

## Alternativas descartadas

- **CUIL como clave:** es un dato personal. Terminaría en el repo, el navegador, las
  URLs y los prompts.
- **Slug del título como código de puesto** (`jefe-operaciones`): el título cambia y
  se repite entre áreas.
- **Seguir con `is_manager` por persona:** es lo que dejaba jefes sin equipo y no
  sirve para heredar un equipo.
- **Un tilde "puede aprobar" por puesto:** demasiado grueso; el referente de Mesa de
  Ayuda podría aprobar cualquier misión.
- **Que `manager` sea solo el jefe directo:** si su puesto queda vacante, la misión
  se traba. Se mantiene la línea de reporte completa, como antes.
- **Reescribir #46**, que agregó `is_manager` y `manager_key`: obligaba a rebasear la
  cadena de PRs que venía detrás.
