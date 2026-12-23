"""The language model behind Genie, chosen entirely by configuration."""

from __future__ import annotations

from langchain_core.language_models import BaseChatModel

from app.core.config import Settings


def create_models(settings: Settings) -> tuple[BaseChatModel, ...]:
    """The main model, then the backup. Empty without an API key: only the chat needs one."""
    if settings.gemini_api_key is None:
        return ()
    from langchain_google_genai import ChatGoogleGenerativeAI  # slow to import

    names = dict.fromkeys([settings.llm_model, settings.llm_backup_model])  # no duplicates
    return tuple(
        # One attempt each: the graph switches models and waits, and shows the user that it does.
        ChatGoogleGenerativeAI(
            model=name, api_key=settings.gemini_api_key, max_retries=1, timeout=20
        )
        for name in names
    )
