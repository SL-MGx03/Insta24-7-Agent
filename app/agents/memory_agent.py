import json
from app.provider_pool import chat_completion

class MemoryAgent:
    name = "memory"
    def refresh(self, old_summary: str, interactions: list[dict], db=None) -> str:
        system = """You maintain a concise, privacy-respecting memory for a normal person's conversations with an Instagram account. Most topics are ordinary life: photos, friends, family, food, pets, travel, celebrations, hobbies, school, work, entertainment and everyday events. Do not assume technical interests. Only retain useful information the person voluntarily shared in this account's conversation. Never infer or store sensitive traits, diagnoses, political/religious/sexual attributes, identity from images, or psychological profiles. Separate confirmed facts from uncertainty. Every fact must cite one or more supplied interaction IDs. Do not turn guesses into facts. Prefer newer explicit corrections. Return compact JSON with keys confirmed_context, interests_and_topics, communication_preferences, open_questions, uncertainties. Preserve dates where useful and keep the profile under roughly 900 words."""
        user = {"previous_profile": old_summary, "interaction_records": interactions[-40:]}
        content, _, _ = chat_completion([
            {"role":"system","content":system},
            {"role":"user","content":json.dumps(user, ensure_ascii=False)}],
            task_type="text", db=db, temperature=0.1, max_tokens=700)
        return content
