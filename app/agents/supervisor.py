"""Main supervisor: deterministic task routing with specialized agent delegation."""
from app.agents.conversation import ConversationAgent
from app.agents.memory_agent import MemoryAgent
from app.agents.vision import VisionAgent
from app.agents.community import CommunityAgent

class MainSupervisor:
    def __init__(self):
        self.conversation = ConversationAgent()
        self.memory = MemoryAgent()
        self.vision = VisionAgent()
        self.community = CommunityAgent()

    def route(self, task_type: str):
        routes = {"reply": self.conversation, "memory_refresh": self.memory,
                  "image_description": self.vision, "community_eligibility": self.community}
        if task_type not in routes:
            raise ValueError(f"Unsupported task type: {task_type}")
        return routes[task_type]

supervisor = MainSupervisor()
