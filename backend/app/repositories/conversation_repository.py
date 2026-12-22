from app.db.database import SessionLocal
from app.db.models import ConversationStateRecord
from app.schemas.conversation import ConversationUnderstanding


def get_conversation_state(
    account_id: str,
    thread_id: str
) -> ConversationStateRecord | None:

    with SessionLocal() as db:

        return db.query(ConversationStateRecord).filter(
            ConversationStateRecord.account_id == account_id,
            ConversationStateRecord.thread_id == thread_id
        ).first()


def save_conversation_state(
    account_id: str,
    thread_id: str,
    last_message_id: str,
    state: ConversationUnderstanding,
    model_used: str
) -> bool:

    with SessionLocal() as db:

        try:
            record = db.query(ConversationStateRecord).filter(
                ConversationStateRecord.account_id == account_id,
                ConversationStateRecord.thread_id == thread_id
            ).first()

            if record:

                if record.last_message_id == last_message_id:
                    return False

                record.state = state.model_dump(mode="json")
                record.last_message_id = last_message_id
                record.model_used = model_used
                record.version += 1

            else:

                record = ConversationStateRecord(
                    account_id=account_id,
                    thread_id=thread_id,
                    last_message_id=last_message_id,
                    state=state.model_dump(mode="json"),
                    model_used=model_used,
                    version=1
                )

                db.add(record)

            db.commit()

            return True

        except Exception:
            db.rollback()
            raise