"""Las tablas del grafo: que tengan lugar para todo lo que guarda store.py y que la
base rechace lo que no vale. Los de la base corren en una transacción que se
revierte (db_session): no dejan nada."""

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from onboarding.knowledge.informal_network.models import GraphEdge, GraphNode
from onboarding.knowledge.informal_network.store import (
    load_graph,
    save_possible_match,
    save_triples,
)
from onboarding.knowledge.informal_network.triples import KnowledgeTriple

# En el JSON, la arista dice `source` y `target`; en la tabla, son claves foráneas
_JSON_TO_COLUMN = {"source": "source_id", "target": "target_id"}


def _graph_with_everything(path: Path) -> dict:
    """Un grafo con todo lo que store.py sabe escribir: relaciones dichas y
    deducidas, una con nota, una duda de identidad y un conflicto."""
    save_triples(
        [
            KnowledgeTriple(
                "Diego",
                "owns_process",
                "compra de lápices",
                "Diego es el único que compra lápices.",
                "medium",
                exclusive=True,
                subject_position="Comprador",
                subject_organization="Farmalog Sur",
            ),
            KnowledgeTriple(
                "Ana",
                "owns_process",
                "compra de lápices",
                "Ana es la única que compra lápices.",
                "medium",
                exclusive=True,
            ),
            KnowledgeTriple(
                "Ana",
                "knows_about",
                "Excel",
                "Ana hizo la tabla dinámica.",
                "low",
                needs_review=True,
                review_note="deducido: la tabla es de un Excel",
                inferred=True,
            ),
        ],
        path,
    )
    save_possible_match("Diego F", "Diego", "Diego F nos llamó.", 0.7, 0.5, path)
    return load_graph(path)


def test_cada_campo_del_json_tiene_su_columna(tmp_path: Path) -> None:
    graph = _graph_with_everything(tmp_path / "grafo.json")

    node_fields = {key for n in graph["nodes"] for key in n}
    edge_fields = {_JSON_TO_COLUMN.get(key, key) for e in graph["edges"] for key in e}

    assert node_fields <= set(GraphNode.__table__.columns.keys())
    assert edge_fields <= set(GraphEdge.__table__.columns.keys())
    # Y el grafo de prueba de verdad tiene de todo
    assert {"conflict", "person", "process", "topic"} <= {n["type"] for n in graph["nodes"]}
    assert {"may_be_same", "contradicts", "owns_process", "knows_about"} <= {
        e["relation"] for e in graph["edges"]
    }


def _nodo(node_id: str, node_type: str = "person") -> GraphNode:
    return GraphNode(id=node_id, type=node_type, name=node_id.replace("-", " ").title())


def _arista(relation: str = "knows_about", **campos) -> GraphEdge:
    # El id lo pone store.py (la base no lo numera): uno que no use el grafo local
    return GraphEdge(
        id=1_000_000,
        source_id="diego",
        relation=relation,
        target_id="excel",
        evidence="Diego sabe.",
        **campos,
    )


@pytest.mark.db
def test_una_relacion_se_guarda_con_sus_valores_por_defecto(db_session: Session) -> None:
    db_session.add_all([_nodo("diego"), _nodo("excel", "topic")])
    db_session.flush()
    db_session.add(_arista(criticality="low"))
    db_session.flush()

    edge = db_session.get(GraphEdge, 1_000_000)
    assert (edge.status, edge.exclusive, edge.inferred, edge.history) == (0, False, False, [])
    assert edge.created_at is not None
    assert db_session.get(GraphNode, "diego").attributes == {}


@pytest.mark.db
@pytest.mark.parametrize(
    "campos",
    [
        {"relation": "es_amigo_de"},
        {"criticality": "altisima"},
        {"status": 3},
    ],
)
def test_la_base_rechaza_valores_que_no_existen(db_session: Session, campos: dict) -> None:
    db_session.add_all([_nodo("diego"), _nodo("excel", "topic")])
    db_session.flush()
    db_session.add(_arista(**campos))

    with pytest.raises(IntegrityError):
        db_session.flush()


@pytest.mark.db
def test_al_borrar_un_nodo_se_van_sus_relaciones(db_session: Session) -> None:
    db_session.add_all([_nodo("diego"), _nodo("excel", "topic")])
    db_session.flush()
    db_session.add(_arista())
    db_session.flush()

    db_session.delete(db_session.get(GraphNode, "diego"))
    db_session.flush()
    db_session.expire_all()

    # Solo las de diego: la base local puede tener otro grafo
    assert db_session.scalars(select(GraphEdge).where(GraphEdge.source_id == "diego")).all() == []
