"""Route modules. Each module exposes a `router`; `app.main` mounts them."""

from app.api.routes import system

routers = [system.router]
