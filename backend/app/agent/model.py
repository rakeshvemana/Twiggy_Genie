"""The language model behind Genie, chosen entirely by configuration."""

from __future__ import annotations

from langchain_core.language_models import BaseChatModel

from app.core.config import Settings


def create_model(settings: Settings) -> BaseChatModel | None:
    """None without an API key: the rest of the application does not need one."""
    if settings.gemini_api_key is None:
        return None
    from langchain_google_genai import ChatGoogleGenerativeAI  # slow to import

    return ChatGoogleGenerativeAI(
        model=settings.llm_model,
        api_key=settings.gemini_api_key,
        max_retries=2,
        timeout=60,
    )
