"""PostgreSQL connection-string handling.

Providers hand out URLs in different dialects:

    postgres://user:pw@host/db                  Heroku-style / many dashboards
    postgresql://user:pw@host/db?sslmode=require  Neon, libpq-style
    postgresql+psycopg://user:pw@host/db        explicit SQLAlchemy driver (what we run on)

SQLAlchemy needs the driver named explicitly, so everything is normalised to
`postgresql+psycopg://` (psycopg 3, async-capable). Drivers we do not run (asyncpg, ...) are
rejected with a clear message instead of being silently mangled, because their query
parameters (e.g. `ssl=`) differ from libpq's (`sslmode=`).

Remote databases must use TLS. If the URL does not say, we add `sslmode=require` for any host
that is not clearly local (localhost, loopback/private IPs, single-label Docker service names).
"""

from __future__ import annotations

import ipaddress

from sqlalchemy.engine import URL, make_url

DRIVER = "postgresql+psycopg"
# Dialect aliases we can safely rewrite: they share libpq parameters with psycopg 3.
_REWRITABLE = {"postgres", "postgresql", "postgresql+psycopg", "postgresql+psycopg2"}


class DatabaseUrlError(ValueError):
    """Invalid or unsupported database URL. Messages never include the URL itself."""


def is_local_host(host: str | None) -> bool:
    """True for hosts where TLS is not enforced by default (laptop and Docker network)."""
    if not host:  # unix socket
        return True
    if host == "localhost":
        return True
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host  # single-label name such as the Compose service `db`
    return addr.is_loopback or addr.is_private or addr.is_link_local


def normalize_database_url(raw: str, ssl_mode: str | None = None) -> URL:
    """Return a `postgresql+psycopg` URL with sane TLS defaults. Raises `DatabaseUrlError`."""
    raw = raw.strip()
    if not raw:
        raise DatabaseUrlError("database URL is empty")
    try:
        url = make_url(raw)
    except Exception:  # sqlalchemy.exc.ArgumentError; do not chain: the cause quotes the input
        raise DatabaseUrlError("database URL could not be parsed") from None

    if url.drivername not in _REWRITABLE:
        raise DatabaseUrlError(
            f"unsupported database driver {url.drivername!r}: use postgresql:// or "
            "postgresql+psycopg:// (psycopg 3)"
        )
    if not url.host and not url.query.get("host"):
        raise DatabaseUrlError("database URL has no host")
    if not url.database:
        raise DatabaseUrlError("database URL has no database name")

    url = url.set(drivername=DRIVER)
    if "sslmode" not in url.query:
        if ssl_mode:
            url = url.update_query_dict({"sslmode": ssl_mode})
        elif not is_local_host(url.host):
            url = url.update_query_dict({"sslmode": "require"})
    return url


def redact_database_url(url: URL) -> str:
    """Printable form of the URL with the password masked (safe for logs and `alembic.ini`)."""
    return url.render_as_string(hide_password=True)


def uses_pooler(url: URL) -> bool:
    """Neon's pooled endpoints contain `-pooler` in the host name (PgBouncer, transaction mode)."""
    return bool(url.host and "-pooler" in url.host)
