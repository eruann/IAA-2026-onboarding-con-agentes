# andamiaje
# Este archivo es andamiaje: una ayuda para que el equipo de estudiantes
# construya, pruebe o entienda el producto (talleres, diagramas, guías).
# No es parte del producto.

"""Pruebas ad hoc del taller de Grafo: funciones armadas solo para probar o medir en
el taller, que no son parte del producto.

Hoy, autorizar lo pendiente del grafo con una tarjeta: `authorize` aprueba o
rechaza uno o varios, guarda la organización que se escriba y siempre muestra lo que
queda pendiente (`pending`, con «falta» si a la persona le falta la organización). La lógica es del
producto (`pending_reviews`, `review` y `set_organization`, en la knowledge layer);
acá solo se la pone en el taller.

Y ver el grafo: una página interactiva (`graph_page.py`, en `GRAPH_PAGE`) que el
taller muestra embebida. Importarla desde acá la registra.

Y medir la cobertura: `run_ground_truth` pasa las conversaciones de prueba
(eval/informal_network_conversations.yaml) por el agente completo, sobre un grafo
aparte, y mide cuánto del grafo esperado (eval/informal_network_ground_truth.yaml)
quedó en él.

Una nueva va acá, con su test en `checks_test.py`, y se suma en la sección 1 de
`workshop.py`.
"""

import json
import re
import tempfile
import threading
import unicodedata
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal
from unittest.mock import patch

import yaml
from langchain_core.language_models import BaseChatModel

from onboarding.agents.common import Models
from onboarding.agents.extract_knowledge.graph_page import GRAPH_PAGE as GRAPH_PAGE
from onboarding.agents.extract_knowledge.node import make_extract_knowledge
from onboarding.knowledge import (
    Review,
    load_graph,
    pending_reviews,
    person_profile,
    review,
    set_organization,
)
from onboarding.llm import get_structured_model
from onboarding.paths import CORPUS_DIR, EVAL_DIR, repo_relative

KINDS = {"relation": "Relación", "same_person": "¿Misma persona?", "conflict": "Contradicción"}
CRITICALITIES = {"high": "alta", "medium": "media", "low": "baja", "": ""}
MISSING = "falta"


@dataclass(frozen=True)
class PendingRow:
    """Una fila de la tabla: lo que espera revisión, con su id para autorizarlo."""

    edge_id: int
    kind: str
    summary: str
    evidence: str
    criticality: str
    detail: str
    # La de la persona; "falta" si no se sabe (ni organigrama, ni frase, ni su nodo).
    # Vacía en las dudas de identidad, que son dos personas
    organization: str


def pending() -> list[PendingRow]:
    """Lo que espera revisión: relaciones, dudas de identidad y contradicciones."""
    return [
        PendingRow(
            r.edge_id,
            KINDS[r.kind],
            r.summary,
            r.evidence,
            CRITICALITIES.get(r.criticality, r.criticality),
            r.detail,
            _organization(r),
        )
        for r in pending_reviews()
    ]


def authorize(
    decision: Literal["aprobar", "rechazar"], edge_ids: str = "", organization: str = ""
) -> str:
    """Aprueba o rechaza lo pendiente con esos ids ("3" o "3, 5, 7") y muestra lo que
    queda pendiente. Sin ids, solo muestra la lista: así se eligen. Si escribís la
    organización, se guarda en la persona de esas relaciones a la que le falta,
    aunque la relación se rechace."""
    ids = [int(found) for found in re.findall(r"\d+", edge_ids)]
    done = _decide(ids, decision, organization) if ids else ""
    return "\n\n".join(part for part in (done, _table(pending())) if part)


def _decide(ids: list[int], decision: str, organization: str) -> str:
    # La organización, antes de decidir: después ya no están en la lista de pendientes
    saved = 0
    if organization.strip():
        people = {r.person_id for r in pending_reviews() if r.edge_id in ids and r.person_id}
        missing = sorted(pid for pid in people if not _organization_of(pid))
        saved = sum(set_organization(pid, organization) for pid in missing)
    said = []
    for edge_id in ids:
        try:
            said.append(review(edge_id, approve=decision == "aprobar"))
        except ValueError as error:  # uno ya revisado o inexistente no frena a los demás
            said.append(str(error))
    if saved:
        said.append(f"Guardé la organización de {saved} persona{'s' if saved > 1 else ''}.")
    return "**" + " ".join(said) + "**"


def _table(rows: list[PendingRow]) -> str:
    """La lista de pendientes como tabla (la tarjeta muestra el texto como markdown)."""
    if not rows:
        return "No hay nada pendiente de revisar."

    def cell(text: object) -> str:
        return str(text).replace("|", "\\|").replace("\n", " ")

    lines = [
        "Pendientes (usá el `edge_id`):",
        "",
        "| edge_id | tipo | qué dice | frase | criticidad | detalle | organización |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        values = (
            r.edge_id,
            r.kind,
            r.summary,
            f"«{r.evidence}»",
            r.criticality,
            r.detail,
            r.organization,
        )
        lines.append("| " + " | ".join(cell(v) for v in values) + " |")
    return "\n".join(lines)


def _organization(r: Review) -> str:
    if r.kind == "same_person":
        return ""
    return r.organization or _organization_of(r.person_id) or MISSING


def _organization_of(person_id: str) -> str:
    # La del nodo o, si es de la empresa, la del organigrama
    return person_profile(person_id, person_id).organization


# Cobertura contra el grafo esperado ---------------------------------------------

GROUND_TRUTH = EVAL_DIR / "informal_network_ground_truth.yaml"
CONVERSATIONS = EVAL_DIR / "informal_network_conversations.yaml"
RUNS_DIR = EVAL_DIR / "runs"  # ignorada por git (eval/README.md, regla 3)
# Los estados de una relación en el grafo (store.py)
PENDING, REJECTED = 0, 2
# Las relaciones de conocimiento; las demás aristas del grafo (may_be_same,
# contradicts) son de la revisión
RELATIONS = {
    "knows_about": "sabe de",
    "introduced": "presentó a",
    "belongs_to": "pertenece a",
    "owns_process": "es responsable de",
    "works_with": "trabaja con",
}
# Durante una corrida, el grafo de toda la app se escribe en un archivo aparte: por
# eso va una corrida a la vez (comparar dos modelos en el taller las pone en fila)
_GRAPH_PATH = "onboarding.knowledge.informal_network.store.GRAPH_PATH"
# La marca de las relaciones esperadas sin `tags`, en la tabla por marca
UNTAGGED = "untagged"
_RUN_LOCK = threading.Lock()


@dataclass(frozen=True)
class Scores:
    """Precisión, recall y F1 de las relaciones guardadas contra las esperadas."""

    hits: int  # aciertos: las esperadas que están
    errors: int  # errores: lo que guardó de más y cada copia repetida de una esperada
    missing: int  # faltantes: las esperadas que no están
    precision: float  # aciertos / (aciertos + errores)
    recall: float  # aciertos / (aciertos + faltantes)
    f1: float


def scores(hits: int, errors: int, missing: int) -> Scores:
    """Las métricas a partir de los conteos. Sin nada guardado, la precisión es 0."""
    precision = hits / (hits + errors) if hits + errors else 0.0
    recall = hits / (hits + missing) if hits + missing else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return Scores(hits, errors, missing, precision, recall, f1)


@dataclass(frozen=True)
class Coverage:
    """Cuánto del grafo esperado hay en un grafo. Cada par: (encontradas, esperadas)."""

    relations: Scores  # todas las relaciones
    by_relation: dict[str, Scores]  # por tipo de relación (solo los que aparecen)
    # Por marca (`tags` del grafo esperado; UNTAGGED, las que no tienen): las que lleva
    # cada marca no tienen errores propios (lo de más no tiene marca), así que va el
    # par (encontradas, esperadas)
    by_tag: dict[str, tuple[int, int]]
    people: tuple[int, int]
    topics: tuple[int, int]
    pending: int  # de los aciertos, los que esperan revisión
    missing: tuple[str, ...]  # las esperadas que no están
    # Las esperadas que quedaron más de una vez (por ejemplo, con dos nombres del tema)
    duplicated: tuple[str, ...]
    # Las del grafo que no estaban en lo esperado: ruido, o algo que le falta a lo esperado
    extra: tuple[str, ...]
    forbidden: tuple[str, ...]  # de las de más, las que salen de una frase de must_not


def coverage(graph: dict, truth: dict) -> Coverage:
    """Compara un grafo (el de `load_graph`) con el grafo esperado. Una relación
    esperada está si el grafo la tiene sin rechazar: la misma persona (su id), la
    misma relación (o una de sus alternativas) y, si el objeto es un tema, uno cuyo
    nombre traiga alguna de sus keywords. works_with vale en los dos sentidos.

    Para las métricas, cada relación del grafo cuenta una vez: un acierto si es una
    esperada, un error si no lo es (o si es la segunda copia de una esperada). Si
    coincide con varias esperadas, cuenta para la que más keywords trae su tema (si
    empatan, para la primera del set)."""
    expected_nodes = {n["key"]: n for n in truth["nodes"]}
    names = {n["id"]: n["name"] for n in graph["nodes"]}
    types = {n["id"]: n["type"] for n in graph["nodes"]}
    live = [e for e in graph["edges"] if e["relation"] in RELATIONS and e["status"] != REJECTED]

    # A qué esperada (su índice en el set) corresponde cada relación del grafo. Una
    # sola: "seriales con ceros iniciales" trae keywords de dos temas de Carla, y no
    # es a la vez un acierto de uno y una copia del otro
    owner: dict[int, int] = {}
    for e in live:
        fits = [
            (_fit(e, expected, expected_nodes, names), i)
            for i, expected in enumerate(truth["edges"])
            if _matches(e, expected, expected_nodes, names)
        ]
        if fits:
            owner[e["id"]] = max(fits, key=lambda fit: fit[0])[1]  # max: el primero si empatan

    # Por tipo de relación: [aciertos, errores, faltantes]
    counts = {relation: [0, 0, 0] for relation in RELATIONS}
    # Por marca: [encontradas, esperadas]
    tagged: dict[str, list[int]] = {}
    pending, missing, duplicated = 0, [], []
    for i, expected in enumerate(truth["edges"]):
        hits = [e for e in live if owner.get(e["id"]) == i]
        for tag in expected.get("tags") or [UNTAGGED]:
            tagged.setdefault(tag, [0, 0])
            tagged[tag][0] += bool(hits)
            tagged[tag][1] += 1
        if not hits:
            missing.append(_expected_text(expected, expected_nodes))
            counts[_relations(expected)[0]][2] += 1
            continue
        counts[hits[0]["relation"]][0] += 1
        pending += all(e["status"] == PENDING for e in hits)
        if len(hits) > 1:
            duplicated.append(_expected_text(expected, expected_nodes) + f": {len(hits)} veces")
            for twin in hits[1:]:
                counts[twin["relation"]][1] += 1

    # Las personas y los temas de las relaciones esperadas
    people = {e[end] for e in truth["edges"] for end in ("source", "target")}
    people = {key for key in people if expected_nodes[key]["type"] == "person"}
    things = {e["target"] for e in truth["edges"]} - people
    in_graph = {e[end] for e in live for end in ("source", "target")}
    thing_names = [names.get(e["target"], "") for e in live if types.get(e["target"]) != "person"]

    extra = [e for e in live if e["id"] not in owner]
    for e in extra:
        counts[e["relation"]][1] += 1
    phrases = [_plain(m["phrase"]) for m in truth.get("must_not", [])]
    return Coverage(
        relations=scores(*(sum(c[i] for c in counts.values()) for i in range(3))),
        by_relation={r: scores(*c) for r, c in counts.items() if any(c)},
        # Las marcas en orden alfabético y las sin marca al final
        by_tag={
            tag: (tagged[tag][0], tagged[tag][1])
            for tag in sorted(tagged, key=lambda tag: (tag == UNTAGGED, tag))
        },
        people=(len(people & in_graph), len(people)),
        topics=(
            sum(any(_has_keyword(expected_nodes[t], n) for n in thing_names) for t in things),
            len(things),
        ),
        pending=pending,
        missing=tuple(missing),
        duplicated=tuple(duplicated),
        extra=tuple(_edge_text(e, names) for e in extra),
        forbidden=tuple(_edge_text(e, names) for e in extra if _from_phrase(e, phrases)),
    )


def ground_truth_problems() -> list[str]:
    """Lo que no cierra entre el grafo esperado y las conversaciones de prueba: una
    frase que no está letra por letra en su conversación, un tema cuya frase no trae
    ninguna de sus keywords, una conversación que termina en «?» (el agente la toma
    como pregunta y no la lee), alguien de la empresa que no está en el organigrama."""
    truth = _load(GROUND_TRUTH)
    texts = {c["id"]: c["text"] for c in _load(CONVERSATIONS)["conversations"]}
    org_chart = _plain((CORPUS_DIR / "organigrama.md").read_text(encoding="utf-8"))
    nodes = {n["key"]: n for n in truth["nodes"]}
    problems = [
        f"{cid} termina en «?»: el agente la toma como pregunta y no la lee"
        for cid, text in texts.items()
        if text.strip().endswith("?")
    ]
    for n in nodes.values():
        if n["type"] != "person":
            if not n.get("keywords"):
                problems.append(f"{n['key']}: le faltan las keywords")
        elif not n.get("organization") and _plain(n["name"]) not in org_chart:
            problems.append(f"{n['name']} no está en el organigrama ni dice de qué organización es")
    for e in truth["edges"]:
        label = f"{e['source']} {'/'.join(_relations(e))} {e['target']}"
        if e["source"] not in nodes or e["target"] not in nodes:
            problems.append(f"{label}: la persona o el tema no está en nodes")
            continue
        if any(r not in RELATIONS for r in _relations(e)):
            problems.append(f"{label}: relación desconocida")
        if not e.get("said_in"):
            problems.append(f"{label}: no dice en qué conversación se dice")
        target = nodes[e["target"]]
        for cid, phrase in (e.get("said_in") or {}).items():
            if phrase not in texts.get(cid, ""):
                problems.append(f"{label}: la frase de {cid} no está letra por letra")
            elif target["type"] != "person" and not _has_keyword(target, phrase):
                problems.append(f"{label}: la frase de {cid} no trae ninguna keyword del tema")
    for m in truth.get("must_not", []):
        if m["phrase"] not in texts.get(m["in"], ""):
            problems.append(f"must_not: la frase de {m['in']} no está letra por letra")
    return problems


def run_ground_truth(model: BaseChatModel | None = None) -> str:
    """Pasa las conversaciones de prueba, en orden y una por vez, por el agente
    completo (extracción, personas, guardado), sobre un grafo vacío aparte, y mide la
    cobertura de lo que quedó. No toca el grafo de la base: trabaja sobre un JSON
    temporal (`GRAPH_PATH` apuntando a un archivo). El grafo que quedó
    se guarda en eval/runs/. Gasta: unas 3 o 4 llamadas al modelo por conversación."""
    problems = ground_truth_problems()
    if problems:
        return "El set de prueba tiene problemas; corregilos antes de medir:\n\n" + "\n".join(
            f"- {p}" for p in problems
        )
    model = model or get_structured_model()
    node = make_extract_knowledge(Models.same(model))
    failed = []
    with _RUN_LOCK, tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "informal_network.json"
        with patch(_GRAPH_PATH, path):
            for conversation in _load(CONVERSATIONS)["conversations"]:
                try:
                    node({"input": conversation["text"]})
                except Exception as error:  # una que falla no frena a las demás
                    failed.append(f"{conversation['id']}: {error}")
        graph = load_graph(path)
    result = coverage(graph, _load(GROUND_TRUTH))
    saved = _save_run(graph, result, model, failed)
    text = _coverage_text(result)
    if failed:
        text += f"\n\n**Fallaron** ({len(failed)}):\n" + "\n".join(f"- {f}" for f in failed)
    return text + f"\n\nEl grafo que quedó: `{repo_relative(saved)}`"


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _plain(text: str) -> str:
    # Sin tildes ni mayúsculas: "Cámara 3" y "camara 3" son lo mismo
    without = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(without.lower().split())


def _keyword_count(node: dict, name: str) -> int:
    """Cuántas keywords del tema trae el nombre, como palabra entera o en plural."""
    plain = _plain(name)
    return sum(
        bool(re.search(rf"(?<![a-z0-9]){re.escape(_plain(k))}(?:s|es)?(?![a-z0-9])", plain))
        for k in node.get("keywords", [])
    )


def _has_keyword(node: dict, name: str) -> bool:
    return _keyword_count(node, name) > 0


def _relations(expected: dict) -> list[str]:
    relation = expected["relation"]
    return relation if isinstance(relation, list) else [relation]


def _matches(edge: dict, expected: dict, nodes: dict, names: dict) -> bool:
    if edge["relation"] not in _relations(expected):
        return False
    source, target = expected["source"], expected["target"]
    if nodes[target]["type"] == "person":
        if edge["relation"] == "works_with":
            return {edge["source"], edge["target"]} == {source, target}
        return (edge["source"], edge["target"]) == (source, target)
    return edge["source"] == source and _has_keyword(nodes[target], names.get(edge["target"], ""))


def _fit(edge: dict, expected: dict, nodes: dict, names: dict) -> int:
    """Qué tan bien coincide con la esperada: cuántas keywords de su tema trae (una
    persona coincide o no, así que vale 1)."""
    target = nodes[expected["target"]]
    if target["type"] == "person":
        return 1
    return _keyword_count(target, names.get(edge["target"], ""))


def _from_phrase(edge: dict, phrases: list[str]) -> bool:
    evidence = _plain(edge.get("evidence", ""))
    return bool(evidence) and any(evidence in p or p in evidence for p in phrases)


def _expected_text(expected: dict, nodes: dict) -> str:
    relation = RELATIONS[_relations(expected)[0]]
    source, target = nodes[expected["source"]]["name"], nodes[expected["target"]]["name"]
    return f"{source} {relation} {target} (en {', '.join(expected.get('said_in', {}))})"


def _edge_text(edge: dict, names: dict) -> str:
    source = names.get(edge["source"], edge["source"])
    target = names.get(edge["target"], edge["target"])
    status = " (pendiente)" if edge["status"] == PENDING else ""
    return f"{source} {RELATIONS[edge['relation']]} {target}{status}: «{edge.get('evidence', '')}»"


def _percent(value: float) -> str:
    return f"{100 * value:.1f} %".replace(".", ",")


def _coverage_text(result: Coverage) -> str:
    def row(label: str, s: Scores) -> str:
        values = (s.hits, s.errors, s.missing, *map(_percent, (s.precision, s.recall, s.f1)))
        return f"| {label} | " + " | ".join(str(v) for v in values) + " |"

    def found(label: str, pair: tuple[int, int]) -> str:
        share = _percent(pair[0] / pair[1]) if pair[1] else "—"
        return f"{label}: {pair[0]} de {pair[1]} ({share})"

    lines = [
        "| Relaciones | aciertos | errores | faltan | precisión | recall | F1 |",
        "|---|---|---|---|---|---|---|",
        row("**Todas**", result.relations),
        *(row(RELATIONS[r], s) for r, s in result.by_relation.items()),
        "",
        "Errores: lo que guardó de más y cada copia repetida de una esperada.",
        "",
        f"{found('Personas encontradas', result.people)} · {found('Temas', result.topics)} · "
        f"de los aciertos, {result.pending} esperan revisión (pendientes).",
    ]
    if set(result.by_tag) - {UNTAGGED}:  # la tabla por marca, solo si hay marcas
        lines += ["", "| Marca | encontradas | esperadas | recall |", "|---|---|---|---|"]
        for tag, (hits, total) in result.by_tag.items():
            label = "sin marca" if tag == UNTAGGED else tag
            share = _percent(hits / total) if total else "—"
            lines.append(f"| {label} | {hits} | {total} | {share} |")
    sections = (
        ("Faltan", result.missing),
        ("Quedaron repetidas", result.duplicated),
        ("De más (ruido, o algo que le falta al grafo esperado)", result.extra),
        ("No tenían que entrar (salen de una frase de must_not)", result.forbidden),
    )
    for title, items in sections:
        if items:
            lines += ["", f"**{title}** ({len(items)}):", *(f"- {item}" for item in items)]
    return "\n".join(lines)


def _save_run(graph: dict, result: Coverage, model: BaseChatModel, failed: list[str]) -> Path:
    name = getattr(model, "model_name", None) or getattr(model, "model", None) or "modelo"
    slug = re.sub(r"[^a-z0-9]+", "-", _plain(str(name))).strip("-")
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    path = RUNS_DIR / f"cobertura_{slug}_{datetime.now():%Y%m%d_%H%M%S}.json"
    run = {"model": str(name), "coverage": asdict(result), "failed": failed, "graph": graph}
    path.write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path
