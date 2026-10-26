# producto
# Este archivo es parte del producto: el asistente de onboarding que se
# entrega y se evalúa.

"""Comandos de misiones: ver las propias, entregar evidencia."""

from slack_bolt import App
from sqlalchemy import select
from sqlalchemy.orm import Session

from onboarding.db.session import get_engine
from onboarding.game.models import Evidence, Person, QuestAssignment, QuestRow


def register(app: App) -> None:
    # recorrido: comando-misiones
    @app.command("/misiones")
    def list_quests(ack, respond, command):
        # ack() primero y siempre: Slack corta a los 3 segundos.
        ack()
        slack_user_id = command.get("user_id")
        with Session(get_engine()) as session:
            person = session.scalar(select(Person).where(Person.slack_user_id == slack_user_id))
            if person is None:
                respond(
                    "Todavía no encontramos tu perfil de ingresante asociado a Slack. "
                    "Pedile a tu responsable que vincule tu usuario.",
                    response_type="ephemeral",
                )
                return

            assignments = session.execute(
                select(QuestAssignment, QuestRow)
                .join(QuestRow, QuestAssignment.quest_id == QuestRow.id)
                .where(QuestAssignment.person_id == person.id)
                .order_by(QuestRow.title)
            ).all()

            if not assignments:
                respond(
                    "Todavía no tenés misiones asignadas. Consultá con tu responsable.",
                    response_type="ephemeral",
                )
                return

            blocks = [{"type": "section", "text": {"type": "mrkdwn", "text": "*Tus misiones*"}}]
            status_labels = {
                "pending": "Pendiente",
                "submitted": "Evidencia enviada; pendiente de revisión",
                "approved": "Aprobada",
                "rejected": "Necesita otra evidencia",
            }
            for assignment, quest in assignments:
                status = status_labels.get(assignment.status, "Estado desconocido")
                text = (
                    f"*{quest.title}* · {quest.points} puntos\n"
                    f"{quest.description}\n"
                    f"_Evidencia: {quest.evidence_required}_\n"
                    f"Estado: *{status}*"
                )
                block = {"type": "section", "text": {"type": "mrkdwn", "text": text}}
                if assignment.status in {"pending", "rejected"}:
                    block["accessory"] = {
                        "type": "button",
                        "action_id": "submit_quest_evidence",
                        "text": {"type": "plain_text", "text": "Entregar evidencia"},
                        "value": str(assignment.id),
                    }
                blocks.extend([block, {"type": "divider"}])

        respond(
            text="Tus misiones de onboarding",
            blocks=blocks,
            response_type="ephemeral",
        )

    @app.action("submit_quest_evidence")
    def open_evidence_modal(ack, body, client):
        ack()
        assignment_id = int(body["actions"][0]["value"])
        slack_user_id = body["user"]["id"]
        with Session(get_engine()) as session:
            assignment = session.get(QuestAssignment, assignment_id)
            person = session.scalar(select(Person).where(Person.slack_user_id == slack_user_id))
            if assignment is None or person is None or assignment.person_id != person.id:
                return
            quest = session.get(QuestRow, assignment.quest_id)
            evidence_hint = quest.evidence_required if quest else "Contá qué completaste."

        client.views_open(
            trigger_id=body["trigger_id"],
            view={
                "type": "modal",
                "callback_id": "submit_quest_evidence",
                "private_metadata": str(assignment_id),
                "title": {"type": "plain_text", "text": "Entregar evidencia"},
                "submit": {"type": "plain_text", "text": "Enviar"},
                "close": {"type": "plain_text", "text": "Cancelar"},
                "blocks": [
                    {
                        "type": "input",
                        "block_id": "evidence_input",
                        "label": {"type": "plain_text", "text": "Tu evidencia"},
                        "hint": {"type": "plain_text", "text": evidence_hint[:150]},
                        "element": {
                            "type": "plain_text_input",
                            "action_id": "evidence_text",
                            "multiline": True,
                            "max_length": 3000,
                        },
                    }
                ],
            },
        )

    @app.view("submit_quest_evidence")
    def save_evidence(ack, body, client):
        assignment_id = int(body["view"]["private_metadata"])
        slack_user_id = body["user"]["id"]
        evidence_text = (
            body["view"]["state"]["values"]["evidence_input"]["evidence_text"]["value"]
        )
        with Session(get_engine()) as session, session.begin():
            assignment = session.get(QuestAssignment, assignment_id)
            person = session.scalar(select(Person).where(Person.slack_user_id == slack_user_id))
            if assignment is None or person is None or assignment.person_id != person.id:
                ack(response_action="clear")
                return
            if assignment.status not in {"pending", "rejected"}:
                ack(response_action="clear")
                return
            session.add(Evidence(assignment_id=assignment.id, text=evidence_text))
            assignment.status = "submitted"

        ack(response_action="clear")
        client.chat_postMessage(
            channel=slack_user_id,
            text="Listo, recibimos tu evidencia. Tu responsable la va a revisar.",
        )
