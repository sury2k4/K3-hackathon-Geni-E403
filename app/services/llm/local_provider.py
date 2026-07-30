class LocalProvider:
    """Reserved provider boundary for a future Ollama deployment."""

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        raise RuntimeError(
            "LLM_PROVIDER=local chưa hỗ trợ embedding; hiện hãy dùng openai"
        )

    async def analyze_messages(
        self, messages, active_deadlines, recent_items, focus_user_id=None
    ):
        raise RuntimeError(
            "LLM_PROVIDER=local chưa được triển khai; hiện hãy dùng LLM_PROVIDER=openai"
        )

    async def plan_task(self, title, estimated_minutes, context=""):
        raise RuntimeError(
            "LLM_PROVIDER=local chưa được triển khai; hiện hãy dùng LLM_PROVIDER=openai"
        )

    async def verify_briefing(
        self,
        messages,
        candidate,
        active_deadlines,
        recent_items,
        focus_user_id=None,
    ):
        return candidate
