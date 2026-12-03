# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Carga los datos de la empresa ficticia en la base.

    docker compose run --rm app python -m onboarding.seed

Es idempotente: correrlo dos veces deja la base igual que correrlo una.
Hace falta porque hay más de una base: la local de cada integrante, la de CI
(que arranca vacía en cada corrida) y la de la demo.

Los datos viven en data/*.yaml y el corpus en corpus/*.md: los escribe quien
arma la empresa ficticia, sin tocar este archivo.

El grafo informal (quién sabe qué) sale del grafo esperado de la evaluación,
eval/informal_network_ground_truth.yaml: así la derivación y "Ver el grafo" tienen
datos desde el primer arranque. La medición de cobertura no cambia: corre sobre un
grafo aparte. eval/ está solo en la imagen de desarrollo; si falta, se avisa y sigue.
"""

import argparse
import logging
from pathlib import Path

import yaml
from sqlalchemy.orm import Session

from onboarding.db.session import session_scope
from onboarding.game import check_quests, org_chart_problems, sync_game_data
from onboarding.knowledge import KnowledgeTriple, ingest_directory, save_triples
from onboarding.paths import EVAL_DIR, load_data_yaml, repo_relative

logger = logging.getLogger(__name__)

# De acá sale el grafo informal que siembra el seed
GRAPH_SEED = EVAL_DIR / "informal_network_ground_truth.yaml"


def graph_seed_triples(truth: dict) -> list[KnowledgeTriple]:
    """Las relaciones del grafo esperado, listas para guardar. Cada una con su primera
    frase de `said_in` como respaldo; si la relación trae alternativas, la primera. La
    organización de la gente de afuera va con la persona cuando es el sujeto."""
    nodes = {node["key"]: node for node in truth.get("nodes", [])}
    triples = []
    for edge in truth.get("edges", []):
        source, target = nodes[edge["source"]], nodes[edge["target"]]
        relation = edge["relation"]
        if isinstance(relation, list):
            relation = relation[0]
        triples.append(
            KnowledgeTriple(
                source["name"],
                relation,
                target["name"],
                next(iter(edge["said_in"].values())),
                # belongs_to no lleva criticidad en el grafo esperado
                edge.get("criticality") or "low",
                exclusive=bool(edge.get("exclusive", False)),
                subject_organization=source.get("organization", ""),
            )
        )
    return triples


def seed_graph(path: Path = GRAPH_SEED) -> str:
    """Siembra el grafo informal desde `path`. Es idempotente: lo que ya está no se
    duplica y lo que alguien rechazó sigue rechazado. Lo de criticidad baja entra
    confirmado; lo de media y alta, pendiente, para que lo confirme una persona en
    "Autorizar" (la regla de siempre del guardado). Devuelve qué hizo."""
    if not path.exists():
        return f"Falta {repo_relative(path)}: el grafo informal no se siembra."
    truth = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    report = save_triples(graph_seed_triples(truth))
    return f"Grafo informal: {report.summary()}."


def seed(with_corpus: bool = True, with_graph: bool = True, session: Session | None = None) -> None:
    positions = load_data_yaml("positions.yaml")
    people = load_data_yaml("people.yaml")
    quests = load_data_yaml("quests.yaml")
    rewards = load_data_yaml("rewards.yaml")
    logger.info(
        "positions=%s people=%s quests=%s rewards=%s",
        len(positions),
        len(people),
        len(quests),
        len(rewards),
    )
    for problem in org_chart_problems(positions, people, quests):
        logger.warning("Organigrama: %s", problem)
    # Las mismas reglas que revisa el taller de Experiencia: se avisa, no se frena
    for quest, problems in zip(quests, check_quests(quests), strict=True):
        if problems:
            logger.warning("Misión %s: %s", quest.get("key", "?"), "; ".join(problems))

    with session_scope(session, commit=True) as db_session:
        sync_game_data(db_session, positions, people, quests)

    if with_graph:
        logger.info(seed_graph())

    if with_corpus:
        ingest_directory(session=session)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description="Carga la empresa ficticia en la base")
    parser.add_argument("--sin-corpus", action="store_true", help="no reindexar los documentos")
    parser.add_argument("--sin-grafo", action="store_true", help="no sembrar el grafo informal")
    args = parser.parse_args()
    seed(with_corpus=not args.sin_corpus, with_graph=not args.sin_grafo)


if __name__ == "__main__":
    main()
