class CommunityAgent:
    """Routes eligible inbound interactions; does not scrape timelines or mass-comment."""
    name = "community"
    def eligible_inbound_message(self, *, account_enabled: bool, person_enabled: bool,
                                 auto_reply: bool, platform_eligible: bool) -> tuple[bool, str]:
        checks = [(account_enabled, "Account disabled"), (person_enabled, "Person disabled"),
                  (auto_reply, "Automatic replies disabled"), (platform_eligible, "Platform interaction not eligible")]
        for ok, reason in checks:
            if not ok:
                return False, reason
        return True, "Eligible inbound interaction"
