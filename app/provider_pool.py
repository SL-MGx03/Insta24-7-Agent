"""Shared OpenAI-compatible provider pool with ordered failover.

Provider secrets are encrypted at rest using APP_ENCRYPTION_KEY. This is a
prototype secret vault; production should use a managed KMS/secrets manager.
"""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select, func
from app.config import settings
from app.models import AIProvider, UsageEvent

class ProviderPoolError(RuntimeError):
    pass


def _fernet() -> Fernet:
    key = settings.app_encryption_key
    if not key:
        raise ProviderPoolError("APP_ENCRYPTION_KEY is required to store provider API keys")
    try:
        return Fernet(key.encode())
    except Exception as exc:
        raise ProviderPoolError("APP_ENCRYPTION_KEY must be a valid Fernet key") from exc


def encrypt_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def decrypt_secret(secret: str) -> str:
    try:
        return _fernet().decrypt(secret.encode()).decode()
    except InvalidToken as exc:
        raise ProviderPoolError("Could not decrypt provider key; check APP_ENCRYPTION_KEY") from exc


def provider_status(db) -> list[dict[str, Any]]:
    rows = db.scalars(select(AIProvider).order_by(AIProvider.priority, AIProvider.id)).all()
    return [{"id": p.id, "name": p.name, "provider_type": p.provider_type,
             "base_url": p.base_url, "model": p.model, "vision_model": p.vision_model,
             "priority": p.priority, "enabled": p.enabled,
             "daily_request_budget": p.daily_request_budget,
             "key_configured": bool(p.encrypted_api_key)} for p in rows]


def _candidates(db, task_type: str):
    rows = db.scalars(select(AIProvider).where(AIProvider.enabled.is_(True)).order_by(AIProvider.priority, AIProvider.id)).all() if db else []
    candidates = []
    for p in rows:
        model = p.vision_model if task_type == "vision" and p.vision_model else p.model
        if task_type == "vision" and not p.vision_model:
            continue
        today = datetime.now(timezone.utc).date()
        used = db.scalar(select(func.count(UsageEvent.id)).where(
            UsageEvent.provider == p.name,
            UsageEvent.created_at >= datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc)
        )) or 0
        if used >= p.daily_request_budget:
            continue
        candidates.append({"name": p.name, "base_url": p.base_url, "model": model,
                           "api_key": decrypt_secret(p.encrypted_api_key), "db_id": p.id})
    # Environment fallback is available only if no DB provider of the same configured key
    if settings.groq_api_key:
        today = datetime.now(timezone.utc).date()
        env_used = (db.scalar(select(func.count(UsageEvent.id)).where(
            UsageEvent.provider == "Groq (environment fallback)",
            UsageEvent.created_at >= datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc)
        )) or 0) if db else 0
        if env_used < settings.groq_daily_budget:
            candidates.append({"name": "Groq (environment fallback)",
                               "base_url": "https://api.groq.com/openai/v1",
                               "model": settings.groq_vision_model if task_type == "vision" else settings.groq_text_model,
                               "api_key": settings.groq_api_key, "db_id": None})
    return candidates


def chat_completion(messages: list[dict], *, task_type: str = "text", db=None,
                    temperature: float = 0.4, max_tokens: int = 300):
    candidates = _candidates(db, task_type)
    if not candidates:
        raise ProviderPoolError(f"No enabled provider configured for {task_type}")
    errors = []
    for candidate in candidates:
        try:
            from groq import Groq
            client = Groq(api_key=candidate["api_key"], base_url=candidate["base_url"], timeout=35.0, max_retries=0)
            response = client.chat.completions.create(
                model=candidate["model"], messages=messages,
                temperature=temperature, max_completion_tokens=max_tokens,
            )
            if db:
                usage = getattr(response, "usage", None)
                db.add(UsageEvent(provider=candidate["name"], model=candidate["model"],
                                  tokens_estimate=getattr(usage, "total_tokens", 0) or 0))
                db.flush()
            return response.choices[0].message.content or "", candidate["name"], candidate["model"]
        except Exception as exc:
            # Never rotate around policy/permission problems. Model/provider failover is
            # only a reliability mechanism for transient, quota and model availability errors.
            status = getattr(exc, "status_code", None)
            if status in (401, 403):
                errors.append(f'{candidate["name"]}: authentication/permission error; disabled from this attempt')
                continue
            errors.append(f'{candidate["name"]}: {type(exc).__name__}: {str(exc)[:180]}')
    raise ProviderPoolError("All configured providers failed: " + " | ".join(errors))


def test_one_provider(provider: AIProvider) -> dict:
    from groq import Groq
    key = decrypt_secret(provider.encrypted_api_key)
    client = Groq(api_key=key, base_url=provider.base_url, timeout=20.0, max_retries=0)
    response = client.chat.completions.create(
        model=provider.model,
        messages=[{"role": "user", "content": "Reply with exactly: connection_ok"}],
        temperature=0, max_completion_tokens=20,
    )
    return {"ok": True, "provider": provider.name, "model": provider.model,
            "response": response.choices[0].message.content or ""}
