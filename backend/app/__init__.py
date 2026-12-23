"""Twiggy Genie commerce backend (modular monolith).

Package boundaries (see ARCHITECTURE.md):

    api/          HTTP adapters only: routing, request/response mapping, no business rules
    core/         configuration, logging, error types (no imports from other app packages)
    db/           engine/session plumbing and the declarative base
    models/       SQLAlchemy ORM models                                  (Phase 3)
    schemas/      Pydantic request/response models
    repositories/ database access, one place for queries                  (Phase 4+)
    services/     the single authoritative commerce service layer         (Phase 5+)
    guardrails/   deterministic safety policy (diet, allergens, budget)   (Phase 8)
    mcp_server/   MCP adapter over `services` (Streamable HTTP)           (Phase 11)
    agent/        LangGraph agent, an MCP *client* of the server          (Phase 13)
"""

__version__ = "0.1.0"
