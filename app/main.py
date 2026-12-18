from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
import hashlib, hmac, json
from fastapi import FastAPI, Depends, HTTPException, Request, Query
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import select, func
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from app.db import Base, engine, get_db, SessionLocal
from app.models import Account, Person, Interaction, ScheduledAction, AIProvider
from app.security import require_admin
from app.config import settings
from app.scheduler import run_due_actions
from app.memory import maybe_refresh
from app.provider_pool import encrypt_secret, provider_status, chat_completion, test_one_provider, ProviderPoolError
from app.agents.supervisor import supervisor

scheduler = AsyncIOScheduler(timezone="UTC")

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    scheduler.add_job(run_due_actions, "interval", seconds=20, id="db-poller", max_instances=1, coalesce=True)
    scheduler.start()
    yield
    scheduler.shutdown(wait=False)

app = FastAPI(title="Instagram AI Hub", version="0.1.0", lifespan=lifespan)
templates = Jinja2Templates(directory="app/templates")

class AccountIn(BaseModel):
    name: str
    ig_user_id: str
    username: str = ""
    persona: str = "Friendly, grounded, casual and respectful general-purpose Instagram personality. Understand everyday life; do not assume technology interests."

class PersonIn(BaseModel):
    account_id: int
    ig_scoped_id: str
    username: str = ""

class DemoMessageIn(BaseModel):
    account_id: int
    ig_scoped_id: str
    username: str = "demo_user"
    text: str = Field(min_length=1, max_length=4000)
    delay_seconds: int = Field(default=0, ge=0, le=86400)

class ToggleIn(BaseModel):
    enabled: bool

class ScheduleFollowIn(BaseModel):
    account_ids: list[int]
    username: str

class ProviderIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    base_url: str = "https://api.groq.com/openai/v1"
    model: str = Field(min_length=2, max_length=150)
    vision_model: str = ""
    api_key: str = Field(min_length=8, max_length=500)
    priority: int = Field(default=100, ge=1, le=10000)
    daily_request_budget: int = Field(default=500, ge=1, le=100000)

class ProviderToggleIn(BaseModel):
    enabled: bool

@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    return templates.TemplateResponse("index.html", {"request": request, "demo": settings.instagram_mode == "demo"})

@app.get("/health")
def health():
    return {"ok": True, "mode": settings.instagram_mode, "live_send_enabled": settings.allow_live_send, "agent_architecture": "supervisor + specialized agents", "ai_provider_count": "configured via admin dashboard"}

@app.get("/api/providers", dependencies=[Depends(require_admin)])
def list_providers(db: Session = Depends(get_db)):
    return provider_status(db)

@app.post("/api/providers", dependencies=[Depends(require_admin)])
def add_provider(payload: ProviderIn, db: Session = Depends(get_db)):
    if not settings.app_encryption_key:
        raise HTTPException(500, "APP_ENCRYPTION_KEY is not configured. Generate a Fernet key and set it on the server.")
    if not payload.base_url.startswith("https://"):
        raise HTTPException(400, "Provider base_url must use HTTPS")
    row = AIProvider(name=payload.name, provider_type="openai_compatible", base_url=payload.base_url.rstrip("/"),
                     model=payload.model, vision_model=payload.vision_model,
                     encrypted_api_key=encrypt_secret(payload.api_key), priority=payload.priority,
                     daily_request_budget=payload.daily_request_budget, enabled=True)
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "name": row.name, "model": row.model, "key_configured": True}

@app.patch("/api/providers/{provider_id}/enabled", dependencies=[Depends(require_admin)])
def toggle_provider(provider_id: int, payload: ProviderToggleIn, db: Session = Depends(get_db)):
    row = db.get(AIProvider, provider_id)
    if not row: raise HTTPException(404, "Provider not found")
    row.enabled = payload.enabled; db.commit()
    return {"id": row.id, "enabled": row.enabled}

@app.delete("/api/providers/{provider_id}", dependencies=[Depends(require_admin)])
def delete_provider(provider_id: int, db: Session = Depends(get_db)):
    row = db.get(AIProvider, provider_id)
    if not row: raise HTTPException(404, "Provider not found")
    db.delete(row); db.commit()
    return {"deleted": True}

@app.post("/api/providers/{provider_id}/test", dependencies=[Depends(require_admin)])
def test_provider(provider_id: int, db: Session = Depends(get_db)):
    row = db.get(AIProvider, provider_id)
    if not row: raise HTTPException(404, "Provider not found")
    try:
        result = test_one_provider(row)
        return result
    except Exception as exc:
        return JSONResponse(status_code=502, content={"ok": False, "error": str(exc)[:500]})

@app.get("/api/agents", dependencies=[Depends(require_admin)])
def list_agents():
    return [{"name":"main_supervisor", "role":"Routes tasks to specialized agents"},
            {"name":"conversation", "role":"Everyday conversation and replies"},
            {"name":"memory", "role":"Evidence-based user memory"},
            {"name":"vision", "role":"Authorized image description"},
            {"name":"community", "role":"Eligibility and community interaction checks"},
            {"name":"api_manager", "role":"Shared provider selection and failover"},
            {"name":"scheduler", "role":"Deterministic durable task timing"}]

@app.get("/api/accounts", dependencies=[Depends(require_admin)])
def list_accounts(db: Session = Depends(get_db)):
    rows = db.scalars(select(Account).order_by(Account.id)).all()
    return [{"id": a.id, "name": a.name, "username": a.username, "ig_user_id": a.ig_user_id, "enabled": a.enabled, "auto_reply": a.auto_reply, "auto_comment": a.auto_comment, "people": len(a.people)} for a in rows]

@app.post("/api/accounts", dependencies=[Depends(require_admin)])
def create_account(payload: AccountIn, db: Session = Depends(get_db)):
    if db.scalar(select(Account).where(Account.ig_user_id == payload.ig_user_id)):
        raise HTTPException(409, "Account already exists")
    if db.scalar(select(func.count(Account.id))) >= 10:
        raise HTTPException(400, "Prototype limit is 10 accounts")
    row = Account(**payload.model_dump())
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "name": row.name}

@app.patch("/api/accounts/{account_id}/enabled", dependencies=[Depends(require_admin)])
def toggle_account(account_id: int, payload: ToggleIn, db: Session = Depends(get_db)):
    row = db.get(Account, account_id)
    if not row: raise HTTPException(404, "Account not found")
    row.enabled = payload.enabled; db.commit()
    return {"id": row.id, "enabled": row.enabled}

@app.patch("/api/accounts/{account_id}/auto-reply", dependencies=[Depends(require_admin)])
def toggle_auto_reply(account_id: int, payload: ToggleIn, db: Session = Depends(get_db)):
    row = db.get(Account, account_id)
    if not row: raise HTTPException(404, "Account not found")
    row.auto_reply = payload.enabled; db.commit()
    return {"id": row.id, "auto_reply": row.auto_reply}

@app.post("/api/people", dependencies=[Depends(require_admin)])
def create_person(payload: PersonIn, db: Session = Depends(get_db)):
    if not db.get(Account, payload.account_id): raise HTTPException(404, "Account not found")
    row = db.scalar(select(Person).where(Person.account_id == payload.account_id, Person.ig_scoped_id == payload.ig_scoped_id))
    if row: return {"id": row.id, "existing": True}
    row = Person(**payload.model_dump()); db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "existing": False}

@app.get("/api/accounts/{account_id}/people", dependencies=[Depends(require_admin)])
def list_people(account_id: int, db: Session = Depends(get_db)):
    rows = db.scalars(select(Person).where(Person.account_id == account_id).order_by(Person.last_interaction_at.desc())).all()
    return [{"id": p.id, "username": p.username, "enabled": p.enabled, "interaction_count": p.interaction_count, "memory_summary": p.memory_summary} for p in rows]

@app.patch("/api/people/{person_id}/enabled", dependencies=[Depends(require_admin)])
def toggle_person(person_id: int, payload: ToggleIn, db: Session = Depends(get_db)):
    row = db.get(Person, person_id)
    if not row: raise HTTPException(404, "Person not found")
    row.enabled = payload.enabled; db.commit()
    return {"id": row.id, "enabled": row.enabled}

@app.get("/api/people/{person_id}/history", dependencies=[Depends(require_admin)])
def person_history(person_id: int, db: Session = Depends(get_db)):
    person = db.get(Person, person_id)
    if not person: raise HTTPException(404, "Person not found")
    rows = db.scalars(select(Interaction).where(Interaction.person_id == person_id).order_by(Interaction.created_at)).all()
    return {"username": person.username, "memory_summary": person.memory_summary, "history": [{"direction": x.direction, "kind": x.kind, "content": x.content, "media_description": x.media_description, "created_at": x.created_at.isoformat()} for x in rows]}

@app.get("/api/people/{person_id}/memory.txt", dependencies=[Depends(require_admin)])
def export_person_memory(person_id: int, db: Session = Depends(get_db)):
    person = db.get(Person, person_id)
    if not person: raise HTTPException(404, "Person not found")
    rows = db.scalars(select(Interaction).where(Interaction.person_id == person_id).order_by(Interaction.created_at)).all()
    lines = [f"# Memory profile: @{person.username}", "", "## Current summary", person.memory_summary or "No summary generated yet.", "", "## Interaction history"]
    for row in rows:
        stamp = row.created_at.isoformat() if row.created_at else "unknown time"
        lines.append(f"- [{stamp}] {row.direction}/{row.kind}: {row.content}")
        if row.media_description:
            lines.append(f"  - Image description: {row.media_description}")
    return PlainTextResponse("\n".join(lines), media_type="text/plain; charset=utf-8")

@app.delete("/api/people/{person_id}", dependencies=[Depends(require_admin)])
def delete_person(person_id: int, db: Session = Depends(get_db)):
    person = db.get(Person, person_id)
    if not person: raise HTTPException(404, "Person not found")
    db.query(Interaction).filter(Interaction.person_id == person_id).delete()
    db.delete(person); db.commit()
    return {"deleted": True}

@app.post("/api/demo/message", dependencies=[Depends(require_admin)])
def demo_message(payload: DemoMessageIn, db: Session = Depends(get_db)):
    """Simulates a user-initiated inbound DM. No Instagram request is made."""
    account = db.get(Account, payload.account_id)
    if not account: raise HTTPException(404, "Account not found")
    person = db.scalar(select(Person).where(Person.account_id == account.id, Person.ig_scoped_id == payload.ig_scoped_id))
    if not person:
        person = Person(account_id=account.id, ig_scoped_id=payload.ig_scoped_id, username=payload.username)
        db.add(person); db.flush()
    if not person.enabled: raise HTTPException(403, "This person is disabled for this account")
    db.add(Interaction(account_id=account.id, person_id=person.id, direction="inbound", kind="message", content=payload.text))
    person.interaction_count += 1; person.last_interaction_at = datetime.now(timezone.utc)
    action = ScheduledAction(account_id=account.id, person_id=person.id, action_type="reply", payload={"text": payload.text}, due_at=datetime.now(timezone.utc) + timedelta(seconds=payload.delay_seconds))
    db.add(action); maybe_refresh(db, person); db.commit()
    return {"queued": True, "person_id": person.id, "action_id": action.id, "due_at": action.due_at.isoformat(), "note": "Demo event only; not received from Instagram."}

@app.post("/api/admin/tick", dependencies=[Depends(require_admin)])
def manual_tick():
    return {"processed": run_due_actions()}

@app.post("/api/admin/follow-request", dependencies=[Depends(require_admin)])
def follow_request(payload: ScheduleFollowIn):
    # Deliberately reject: Instagram's official API does not expose a general follow-user action.
    return JSONResponse(status_code=501, content={"supported": False, "message": "Following arbitrary Instagram users is not available through the official Instagram API. No account will attempt this action."})

@app.get("/webhooks/instagram")
def verify_webhook(mode: str = Query(default="", alias="hub.mode"), token: str = Query(default="", alias="hub.verify_token"), challenge: str = Query(default="", alias="hub.challenge")):
    if mode == "subscribe" and token == settings.meta_verify_token:
        return int(challenge)
    raise HTTPException(403, "Webhook verification failed")

@app.post("/webhooks/instagram")
async def receive_webhook(request: Request):
    raw = await request.body()
    if settings.meta_app_secret:
        signature = request.headers.get("X-Hub-Signature-256", "")
        expected = "sha256=" + hmac.new(settings.meta_app_secret.encode(), raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise HTTPException(403, "Invalid webhook signature")
    # Webhook ingestion is intentionally a safe stub: Meta payload formats and account
    # mapping must be configured and tested in the developer app before enabling live sends.
    try: payload = json.loads(raw or b"{}")
    except json.JSONDecodeError: raise HTTPException(400, "Invalid JSON")
    return {"received": True, "entry_count": len(payload.get("entry", [])), "note": "Webhook received. Map approved message events to the internal queue after Meta app setup."}
