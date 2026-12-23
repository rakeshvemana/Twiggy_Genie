"""Route modules. Each module exposes a `router`; `app.main` mounts them."""

from app.api.routes import accounts, commerce, genie, groups, system

routers = [system.router, accounts.router, commerce.router, groups.router, genie.router]
