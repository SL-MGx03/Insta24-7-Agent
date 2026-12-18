import base64
from app.provider_pool import chat_completion

class VisionAgent:
    name = "vision"
    def describe(self, image_bytes: bytes, mime_type: str = "image/jpeg", db=None) -> str:
        if mime_type not in {"image/jpeg", "image/png", "image/webp"}:
            raise ValueError("Only JPEG, PNG and WebP images are accepted")
        if not image_bytes or len(image_bytes) > 8 * 1024 * 1024:
            raise ValueError("Image must be between 1 byte and 8 MB")
        data_url = f"data:{mime_type};base64," + base64.b64encode(image_bytes).decode("ascii")
        messages = [{"role":"user","content":[
            {"type":"text","text":"Describe the visible scene objectively for conversational context. Mention ordinary objects, activities, food, pets, places or events when apparent. Do not identify people, infer sensitive traits, age, health, relationships or personality. If uncertain, say so."},
            {"type":"image_url","image_url":{"url":data_url}}
        ]}]
        content, _, _ = chat_completion(messages, task_type="vision", db=db, temperature=0.2, max_tokens=250)
        return content
