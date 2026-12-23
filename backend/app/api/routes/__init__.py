"""Route modules. Each module exposes a `router`; `app.main` mounts them."""

from app.api.routes import accounts, commerce, system

routers = [system.router, accounts.router, commerce.router]
