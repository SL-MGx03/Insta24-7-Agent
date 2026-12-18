"""Instagram adapter boundary.

The demo adapter is fully usable locally. Live API sending is intentionally disabled
until Meta OAuth, App Review, permissions, token encryption and webhook validation
are configured. Never automate Instagram consumer login/password sessions.
"""
from dataclasses import dataclass
from app.config import settings

@dataclass
class SendResult:
    ok: bool
    external_id: str = ""
    detail: str = ""

class InstagramAdapter:
    def send_message(self, account, recipient_id: str, text: str) -> SendResult:
        if settings.instagram_mode == "demo":
            return SendResult(True, "demo-message", "Simulated; not sent to Instagram")
        if not settings.allow_live_send:
            return SendResult(False, detail="Live sending is disabled by configuration")
        return SendResult(False, detail="Live Meta adapter is not configured. Complete OAuth and App Review first.")

    def follow_user(self, account, username: str) -> SendResult:
        return SendResult(False, detail="Following arbitrary Instagram users is not exposed by the official Instagram API.")

    def comment_on_external_post(self, account, media_id: str, text: str) -> SendResult:
        return SendResult(False, detail="The prototype does not support arbitrary comments on other users' posts. Only eligible supported API surfaces may be added after review.")
