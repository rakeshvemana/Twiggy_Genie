"""The single authoritative commerce service layer.

REST routes and MCP tools both call these classes, so business rules exist once. Every public
method is one transaction: it commits on success and leaves nothing behind on error.
"""
