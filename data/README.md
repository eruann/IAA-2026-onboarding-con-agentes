# Datos de la empresa ficticia

Lo que carga el seed. Son datos, no documentación: la documentación va en
`corpus/`.

```bash
docker compose run --rm app python -m onboarding.seed
```

| Archivo | Qué tiene |
|---|---|
| `positions.yaml` | el organigrama: código del puesto, título, área y puesto de arriba |
| `people.yaml` | personas: legajo, nombre, puesto que ocupan y si son ingresantes |
| `quests.yaml` | las 6-8 misiones: título, puntos, evidencia, quién aprueba y, si hace falta, con qué puesto hablar |
| `rewards.yaml` | catálogo ficticio de canje |

El seed también siembra el grafo informal (quién sabe qué), pero no desde acá: lo
toma de `eval/informal_network_ground_truth.yaml`. Lo de criticidad baja entra
confirmado y lo de media y alta, pendiente de autorizar en el taller de Grafo.
`--sin-grafo` lo saltea.

El seed es idempotente: se puede correr todas las veces que haga falta. Por eso
la base local es descartable — si algo se ensucia, `docker compose down -v` y de
nuevo.

Titular: PM (contenido) y rol Experiencia (carga).
