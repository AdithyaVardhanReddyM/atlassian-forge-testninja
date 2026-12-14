"""Neon Postgres access: one async connection pool and simple ordered SQL migrations."""

from __future__ import annotations

import os
from pathlib import Path

from psycopg_pool import AsyncConnectionPool

MIGRATIONS_DIR = Path(os.environ.get(
    "TESTNINJA_MIGRATIONS_DIR", Path(__file__).resolve().parents[2] / "migrations"))

pool: AsyncConnectionPool | None = None


async def open_pool() -> AsyncConnectionPool:
    global pool
    pool = AsyncConnectionPool(os.environ["DATABASE_URL"], min_size=1, max_size=5, open=False,
                               kwargs={"autocommit": True})
    await pool.open(wait=True, timeout=30)
    return pool


async def close_pool() -> None:
    if pool is not None:
        await pool.close()


async def migrate() -> list[str]:
    """Apply migrations/*.sql in name order, each once, in its own transaction."""
    applied_now: list[str] = []
    async with pool.connection() as conn:
        await conn.execute("""create table if not exists schema_migrations (
            name text primary key, applied_at timestamptz not null default now())""")
        done = {r[0] async for r in await conn.execute("select name from schema_migrations")}
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if path.name in done:
                continue
            async with conn.transaction():
                await conn.execute(path.read_text())
                await conn.execute("insert into schema_migrations (name) values (%s)", (path.name,))
            applied_now.append(path.name)
    return applied_now
