"""Compatibility facade for the shared agent/provider architecture."""
import json
from app.provider_pool import chat_completion
from app.agents.supervisor import supervisor

def _json_from_text(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("Model did not return JSON")
    return json.loads(text[start:end+1])

def decide_reply(persona: str, incoming: str, memory: str, recent_history: list[dict], db=None) -> dict:
    return supervisor.route("reply").run(persona=persona, incoming=incoming, memory=memory, recent_history=recent_history, db=db)

def describe_image_bytes(image_bytes: bytes, mime_type: str = "image/jpeg", question: str = "Describe this image objectively.", db=None) -> str:
    # question intentionally not used to allow safe, consistent image-analysis boundaries.
    return supervisor.route("image_description").describe(image_bytes, mime_type, db=db)

def describe_image(image_url: str, question: str = "Describe this image objectively.") -> str:
    raise RuntimeError("Direct arbitrary image URLs are disabled. Fetch authorized media server-side with SSRF protection, then call describe_image_bytes().")

def refresh_memory(old_summary: str, interactions: list[dict], db=None) -> str:
    return supervisor.route("memory_refresh").refresh(old_summary, interactions, db=db)
