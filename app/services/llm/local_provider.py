class LocalProvider:
    """Reserved provider boundary for a future Ollama deployment."""

    async def analyze_messages(
        self, messages, active_deadlines, focus_user_id=None
    ):
        raise RuntimeError(
            "LLM_PROVIDER=local chưa được triển khai; hiện hãy dùng LLM_PROVIDER=openai"
        )

    async def plan_task(self, title, estimated_minutes, context=""):
        raise RuntimeError(
            "LLM_PROVIDER=local chưa được triển khai; hiện hãy dùng LLM_PROVIDER=openai"
        )
