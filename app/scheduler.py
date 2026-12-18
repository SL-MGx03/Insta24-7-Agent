from datetime import datetime, timezone, timedelta
from sqlalchemy import select, func
from app.db import SessionLocal
from app.models import ScheduledAction, Account, Person, Interaction
from app.instagram import InstagramAdapter
from app.config import settings
from app.ai import decide_reply
from app.memory import recent_history, maybe_refresh

adapter = InstagramAdapter()

def run_due_actions(limit: int = 10):
    """Small DB-backed poller. For reliable production, move to a dedicated worker/queue."""
    now = datetime.now(timezone.utc)
    processed = 0
    with SessionLocal() as db:
        actions = db.scalars(select(ScheduledAction).where(ScheduledAction.status == "queued", ScheduledAction.due_at <= now).order_by(ScheduledAction.due_at).limit(limit)).all()
        for action in actions:
            account = db.get(Account, action.account_id)
            person = db.get(Person, action.person_id) if action.person_id else None
            if not account or not account.enabled:
                action.status, action.result = "skipped", "Account disabled or missing"
                continue
            if action.action_type == "reply" and person:
                if not person.enabled or not account.auto_reply:
                    action.status, action.result = "skipped", "Person or auto-reply disabled"
                    continue
                incoming = action.payload.get("text", "")
                now_utc = datetime.now(timezone.utc)
                # Enforce a minimum gap between outbound replies for the whole account.
                last_outbound = db.scalar(select(Interaction).where(
                    Interaction.account_id == account.id,
                    Interaction.direction == "outbound"
                ).order_by(Interaction.created_at.desc()).limit(1))
                if last_outbound and last_outbound.created_at:
                    last_time = last_outbound.created_at
                    if last_time.tzinfo is None:
                        last_time = last_time.replace(tzinfo=timezone.utc)
                    next_allowed = last_time + timedelta(seconds=account.min_reply_interval_seconds)
                    if next_allowed > now_utc:
                        action.due_at = next_allowed
                        continue
                day_start = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
                sent_today = db.scalar(select(func.count(Interaction.id)).where(
                    Interaction.account_id == account.id,
                    Interaction.direction == "outbound",
                    Interaction.created_at >= day_start
                )) or 0
                if sent_today >= settings.max_actions_per_account_per_day:
                    action.status, action.result = "skipped", "Daily account action cap reached"
                    continue
                try:
                    decision = decide_reply(account.persona, incoming, person.memory_summary, recent_history(db, person.id), db=db)
                    if decision.get("action") != "reply" or not decision.get("response"):
                        action.status, action.result = "skipped", decision.get("reason", "AI chose to ignore")
                    else:
                        result = adapter.send_message(account, person.ig_scoped_id, decision["response"])
                        action.status = "done" if result.ok else "failed"
                        action.result = ("SIMULATED: " if settings.instagram_mode == "demo" else "") + result.detail
                        if result.ok:
                            db.add(Interaction(account_id=account.id, person_id=person.id, direction="outbound", kind="message", content=decision["response"]))
                            db.flush()
                            person.interaction_count += 1
                            maybe_refresh(db, person)
                except Exception as exc:
                    action.status, action.result = "failed", str(exc)[:500]
            else:
                action.status, action.result = "skipped", "Unsupported action type in prototype"
            processed += 1
        db.commit()
    return processed
