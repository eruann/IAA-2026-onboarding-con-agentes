"""Las tarjetas del taller se prueban sobre un grafo temporal: nada toca data/."""

import json
import re
from pathlib import Path

import pytest
import yaml
from langchain_core.language_models import FakeListChatModel

from onboarding.agents.extract_knowledge.checks import (
    GROUND_TRUTH,
    Scores,
    _has_keyword,
    authorize,
    coverage,
    ground_truth_problems,
    pending,
    run_ground_truth,
    scores,
)
from onboarding.knowledge import (
    KnowledgeTriple,
    load_graph,
    review,
    save_possible_match,
    save_triples,
)
from onboarding.paths import CORPUS_DIR


@pytest.fixture(autouse=True)
def grafo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "grafo.json"
    monkeypatch.setattr("onboarding.knowledge.informal_network.store.GRAPH_PATH", path)
    return path


def _pendiente(subject: str, organization: str = "") -> KnowledgeTriple:
    return KnowledgeTriple(
        subject,
        "knows_about",
        "impuestos",
        f"{subject} sabe de impuestos.",
        "high",
        subject_organization=organization,
    )


def test_la_lista_dice_si_falta_la_organizacion() -> None:
    save_triples(
        [
            _pendiente("Flavio Zandoná"),
            _pendiente("Julio Cesar", "Banco Micro"),
            _pendiente("Ignacio Pereyra"),  # del organigrama
        ]
    )
    save_possible_match("Diego F", "Diego Fernández", "Diego F nos llamó.", 0.7, 0.5)

    filas = {(f.kind, f.summary): f.organization for f in pending()}

    assert filas == {
        ("Relación", "Flavio Zandoná sabe de impuestos"): "falta",
        ("Relación", "Julio Cesar sabe de impuestos"): "Banco Micro",
        ("Relación", "Ignacio Pereyra sabe de impuestos"): "Farmalog Sur",
        ("¿Misma persona?", "¿Diego F es Diego Fernández?"): "",
    }
    assert {f.criticality for f in pending()} == {"alta", ""}


def test_sin_ids_muestra_la_lista_para_elegir() -> None:
    save_triples([_pendiente("Flavio Zandoná")])
    (flavio,) = (f.edge_id for f in pending())

    lista = authorize("aprobar")

    assert lista.startswith("Pendientes (usá el `edge_id`):")
    fila = f"| {flavio} | Relación | Flavio Zandoná sabe de impuestos | «Flavio Zandoná sabe"
    assert fila in lista
    assert lista.endswith("| alta |  | falta |")
    assert [f.edge_id for f in pending()] == [flavio]  # no decidió nada


def test_autoriza_varios_y_muestra_lo_que_queda() -> None:
    save_triples([_pendiente("Flavio Zandoná"), _pendiente("Ana"), _pendiente("Beto")])
    flavio, ana, beto = (f.edge_id for f in pending())

    resultado = authorize("aprobar", f"{flavio}, {ana}")

    hizo, queda = resultado.split("\n\n", 1)
    assert hizo == f"**Relación #{flavio} aprobada. Relación #{ana} aprobada.**"
    assert f"| {beto} | Relación | Beto sabe de impuestos |" in queda
    assert [f.edge_id for f in pending()] == [beto]
    assert authorize("rechazar", str(beto)) == (
        f"**Relación #{beto} rechazada.**\n\nNo hay nada pendiente de revisar."
    )


def test_la_organizacion_se_guarda_aunque_se_rechace() -> None:
    save_triples([_pendiente("Flavio Zandoná"), _pendiente("Julio Cesar", "Banco Micro")])
    flavio, julio = (f.edge_id for f in pending())

    resultado = authorize("rechazar", f"{flavio} {julio}", "Farmalog Sur")

    # Solo a quien le faltaba: Julio Cesar ya era del Banco Micro
    assert "Guardé la organización de 1 persona.**" in resultado
    nodos = {n["id"]: n.get("attributes", {}) for n in load_graph()["nodes"]}
    assert nodos["flavio-zandona"]["organization"] == "Farmalog Sur"
    assert nodos["julio-cesar"]["organization"] == "Banco Micro"


def test_un_id_que_no_esta_no_frena_a_los_demas() -> None:
    save_triples([_pendiente("Ana")])
    (ana,) = (f.edge_id for f in pending())

    assert authorize("aprobar", f"99, {ana}") == (
        f"**No hay nada pendiente de revisar con el id 99. Relación #{ana} aprobada.**"
        "\n\nNo hay nada pendiente de revisar."
    )


# Cobertura contra el grafo esperado ---------------------------------------------

CONVERSACIONES = [
    {"id": "c01", "day": 1, "text": "Sergio Arriaga: Daniela Foglia sabe leer el burlete.\n"},
    {"id": "c02", "day": 2, "text": "Ana Ruiz: Daniela Foglia trabaja con Sergio Arriaga.\n"},
    {"id": "c03", "day": 3, "text": "Ana Ruiz: Lucía Paredes sabe sacar el eco.\n"},
    {"id": "c04", "day": 4, "text": "Ana Ruiz: Sergio es un genio.\n"},
]
ESPERADO = {
    "nodes": [
        {"key": "daniela-foglia", "type": "person", "name": "Daniela Foglia"},
        {"key": "sergio-arriaga", "type": "person", "name": "Sergio Arriaga"},
        {"key": "lucia-paredes", "type": "person", "name": "Lucía Paredes"},
        {"key": "burlete", "type": "topic", "name": "Burlete de C2", "keywords": ["burlete"]},
        {"key": "eco", "type": "topic", "name": "Eco de la sala chica", "keywords": ["eco"]},
    ],
    "edges": [
        {
            "source": "daniela-foglia",
            "relation": "knows_about",
            "target": "burlete",
            "criticality": "high",
            "tags": ["beyond_role"],
            "said_in": {"c01": "Daniela Foglia sabe leer el burlete."},
        },
        {
            "source": "daniela-foglia",
            "relation": "works_with",
            "target": "sergio-arriaga",
            "criticality": "medium",
            "said_in": {"c02": "Daniela Foglia trabaja con Sergio Arriaga."},
        },
        {
            "source": "lucia-paredes",
            "relation": ["knows_about", "owns_process"],
            "target": "eco",
            "criticality": "low",
            "said_in": {"c03": "Lucía Paredes sabe sacar el eco."},
        },
    ],
    "must_not": [{"in": "c04", "phrase": "Sergio es un genio.", "why": "opinión"}],
}


def _relacion(
    subject: str, relation: str, obj: str, evidence: str, criticality: str = "low"
) -> KnowledgeTriple:
    return KnowledgeTriple(subject, relation, obj, evidence, criticality)


def _persona(name: str) -> dict:
    return {"key": name.lower().replace(" ", "-"), "type": "person", "name": name}


@pytest.fixture
def set_de_prueba(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Escribe el grafo esperado y las conversaciones en archivos temporales."""

    def escribir(esperado: dict = ESPERADO, conversaciones: list = CONVERSACIONES) -> None:
        for name, data, attr in (
            ("esperado.yaml", esperado, "GROUND_TRUTH"),
            ("conversaciones.yaml", {"conversations": conversaciones}, "CONVERSATIONS"),
        ):
            path = tmp_path / name
            path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
            monkeypatch.setattr(f"onboarding.agents.extract_knowledge.checks.{attr}", path)

    return escribir


def test_la_cobertura_cuenta_lo_esperado_y_lista_lo_demas() -> None:
    save_triples(
        [
            # Alta: queda pendiente
            _relacion("Daniela Foglia", "knows_about", "el burlete de C2", "Lee.", "high"),
            # La misma, con otro nombre del tema: queda dos veces
            _relacion("Daniela Foglia", "knows_about", "los burletes", "Sabe de burletes.", "high"),
            # Al revés también vale: works_with es en los dos sentidos
            _relacion("Sergio Arriaga", "works_with", "Daniela Foglia", "Trabajan juntos."),
            # "eco" es una palabra entera: "economía" no es el tema
            _relacion("Lucía Paredes", "knows_about", "economía", "Lucía sabe de economía."),
            # De una frase de must_not
            _relacion("Sergio Arriaga", "knows_about", "ser un genio", "Sergio es un genio."),
        ]
    )

    resultado = coverage(load_graph(), ESPERADO)

    # Errores: las dos de más y la segunda copia del burlete
    assert resultado.relations == scores(hits=2, errors=3, missing=1)
    assert resultado.relations.precision == pytest.approx(2 / 5)
    assert resultado.relations.recall == pytest.approx(2 / 3)
    assert resultado.relations.f1 == pytest.approx(0.5)
    # Lo que falta cuenta en su primera alternativa: "eco" es knows_about u owns_process
    assert resultado.by_relation == {
        "knows_about": scores(hits=1, errors=3, missing=1),
        "works_with": scores(hits=1, errors=0, missing=0),
    }
    # Por marca: el burlete es beyond_role; trabaja con y el eco, sin marca
    assert resultado.by_tag == {"beyond_role": (1, 1), "untagged": (1, 2)}
    assert list(resultado.by_tag) == ["beyond_role", "untagged"]  # sin marca, al final
    assert resultado.people == (3, 3)  # Lucía está en el grafo, aunque no su relación
    assert resultado.topics == (1, 2)
    assert resultado.pending == 1
    assert resultado.missing == ("Lucía Paredes sabe de Eco de la sala chica (en c03)",)
    assert resultado.duplicated == ("Daniela Foglia sabe de Burlete de C2 (en c01): 2 veces",)
    assert resultado.extra == (
        "Lucía Paredes sabe de economía: «Lucía sabe de economía.»",
        "Sergio Arriaga sabe de ser un genio: «Sergio es un genio.»",
    )
    assert resultado.forbidden == ("Sergio Arriaga sabe de ser un genio: «Sergio es un genio.»",)


def test_una_relacion_guardada_cuenta_para_una_sola_esperada() -> None:
    # "serial" es keyword de los prefijos, y "seriales con ceros…" la trae: es otro
    # dato de Carla, no una copia de los prefijos
    temas = {"prefijos": ["prefijos", "serial"], "ceros": ["ceros", "planilla"]}
    esperado = {
        "nodes": [_persona("Carla Bianchi")]
        + [{"key": k, "type": "topic", "name": k, "keywords": kws} for k, kws in temas.items()],
        "edges": [
            {"source": "carla-bianchi", "relation": "knows_about", "target": k, "said_in": {}}
            for k in temas
        ],
    }
    save_triples(
        [
            _relacion("Carla Bianchi", "knows_about", "prefijos del cliente en el serial", "P."),
            # Trae dos keywords de los ceros y una de los prefijos: va a los ceros
            _relacion("Carla Bianchi", "knows_about", "seriales con ceros de la planilla", "C."),
        ]
    )

    resultado = coverage(load_graph(), esperado)

    assert resultado.relations == scores(hits=2, errors=0, missing=0)
    assert resultado.duplicated == ()


def test_una_relacion_rechazada_no_cuenta() -> None:
    save_triples([_relacion("Daniela Foglia", "knows_about", "el burlete", "Lee.", "high")])
    (fila,) = pending()
    review(fila.edge_id, approve=False)

    assert coverage(load_graph(), ESPERADO).relations == scores(hits=0, errors=0, missing=3)


def test_las_metricas_sin_nada_guardado_dan_cero() -> None:
    assert scores(0, 0, 3) == Scores(0, 0, 3, precision=0.0, recall=0.0, f1=0.0)
    assert scores(3, 0, 0) == Scores(3, 0, 0, precision=1.0, recall=1.0, f1=1.0)
    assert scores(1, 1, 0).f1 == pytest.approx(2 / 3)  # precisión 1/2, recall 1


def test_los_problemas_del_set_se_ven_antes_de_medir(set_de_prueba) -> None:
    conversaciones = [dict(c) for c in CONVERSACIONES]
    conversaciones[1]["text"] = "Ana Ruiz: Daniela Foglia trabaja con Sergio Arriaga. ¿Seguro?\n"
    conversaciones[2]["text"] = "Ana Ruiz: Lucía Paredes sabe sacar el ego.\n"
    esperado = {**ESPERADO, "nodes": [*ESPERADO["nodes"], _persona("Julio Gómez")]}
    esperado["edges"] = [dict(e) for e in ESPERADO["edges"]]
    esperado["edges"][2]["said_in"] = {"c03": "Lucía Paredes sabe sacar el ego."}
    set_de_prueba(esperado, conversaciones)

    assert ground_truth_problems() == [
        "c02 termina en «?»: el agente la toma como pregunta y no la lee",
        "Julio Gómez no está en el organigrama ni dice de qué organización es",
        "lucia-paredes knows_about/owns_process eco: la frase de c03 no trae ninguna "
        "keyword del tema",
    ]
    # Con problemas, no mide (ni llama al modelo)
    assert run_ground_truth(FakeListChatModel(responses=["x"])).startswith(
        "El set de prueba tiene problemas; corregilos antes de medir:"
    )


def test_la_corrida_lee_todo_en_orden_sobre_un_grafo_aparte(
    grafo: Path, set_de_prueba, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_de_prueba()
    monkeypatch.setattr("onboarding.agents.extract_knowledge.checks.RUNS_DIR", tmp_path / "runs")
    leidas = []

    def agente(models):  # en lugar de make_extract_knowledge, sin modelo
        def node(state: dict) -> dict:
            leidas.append(state["input"])
            if "burlete" in state["input"]:
                save_triples([_relacion("Daniela Foglia", "knows_about", "el burlete", "Lee.")])
            if "eco" in state["input"]:
                raise RuntimeError("se cortó")
            return {"output": ""}

        return node

    monkeypatch.setattr("onboarding.agents.extract_knowledge.checks.make_extract_knowledge", agente)

    texto = run_ground_truth(FakeListChatModel(responses=["x"]))

    assert leidas == [c["text"] for c in CONVERSACIONES]  # todas, en orden
    assert "| **Todas** | 1 | 0 | 2 | 100,0 % | 33,3 % | 50,0 % |" in texto
    assert "| sabe de | 1 | 0 | 1 | 100,0 % | 50,0 % | 66,7 % |" in texto
    assert "| trabaja con | 0 | 0 | 1 | 0,0 % | 0,0 % | 0,0 % |" in texto
    assert "Personas encontradas: 1 de 3 (33,3 %) · Temas: 1 de 2 (50,0 %)" in texto
    assert "de los aciertos, 0 esperan revisión (pendientes)." in texto
    assert "| beyond_role | 1 | 1 | 100,0 % |" in texto
    assert "| sin marca | 0 | 2 | 0,0 % |" in texto
    assert "**Faltan** (2):" in texto
    assert "**Fallaron** (1):\n- c03: se cortó" in texto  # una que falla no frena al resto
    assert not grafo.exists()  # el grafo de siempre ni se creó
    (corrida,) = (tmp_path / "runs").glob("cobertura_*.json")
    assert texto.endswith(f"`{corrida}`")
    guardada = json.loads(corrida.read_text(encoding="utf-8"))
    assert guardada["coverage"]["relations"]["hits"] == 1
    assert guardada["coverage"]["relations"]["recall"] == pytest.approx(1 / 3)
    assert len(guardada["graph"]["edges"]) == 1


# El set de verdad, el de eval/ ---------------------------------------------------


def test_el_set_de_prueba_es_coherente() -> None:
    assert ground_truth_problems() == []


def test_ninguna_relacion_esperada_esta_escrita_en_el_corpus() -> None:
    # Aproximado: una oración del corpus con el apellido de la persona y una keyword
    # del tema (o el apellido de la otra persona) ya lo dice, y lo informal no está
    # escrito en ningún lado. Las org_chart_link están en el organigrama a propósito:
    # las dos personas ya están vinculadas, pero trabajan juntas en algo que no dice
    truth = yaml.safe_load(GROUND_TRUTH.read_text(encoding="utf-8"))
    nodes = {n["key"]: n for n in truth["nodes"]}
    oraciones = [
        oracion
        for doc in CORPUS_DIR.glob("*.md")
        for oracion in re.split(r"(?<=[.!?])\s+|\n+", doc.read_text(encoding="utf-8"))
    ]
    escritas = []
    for e in truth["edges"]:
        if "org_chart_link" in e.get("tags", []):
            continue
        persona, otro = nodes[e["source"]], nodes[e["target"]]
        apellido = persona["name"].split()[-1]
        for oracion in oraciones:
            if apellido not in oracion:
                continue
            if otro["type"] == "person":
                dice = otro["name"].split()[-1] in oracion
            else:
                dice = _has_keyword(otro, oracion)
            if dice:
                escritas.append(f"{persona['name']} → {otro['name']}: {oracion.strip()[:100]}")
    assert not escritas, "Ya está escrito en el corpus:\n" + "\n".join(escritas)
