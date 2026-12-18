from sqlalchemy.orm import Session
from sqlalchemy import select
from app.models import Person, Interaction
from app.ai import refresh_memory
from app.config import settings

def recent_history(db: Session, person_id: int, limit: int = 8):
    rows = db.scalars(select(Interaction).where(Interaction.person_id == person_id).order_by(Interaction.created_at.desc()).limit(limit)).all()
    return [{"direction": r.direction, "kind": r.kind, "content": r.content, "media_description": r.media_description} for r in reversed(rows)]

def maybe_refresh(db: Session, person: Person):
    if person.interaction_count == 0 or person.interaction_count % settings.memory_refresh_every_interactions != 0:
        return
    history = recent_history(db, person.id, 30)
    try:
        person.memory_summary = refresh_memory(person.memory_summary, history, db=db)
        db.commit()
    except Exception:
        # Preserve the old summary and raw history if Groq is unavailable.
        # Do not roll back the caller's pending interaction transaction.
        pass
