"""Tiny data-access helpers on top of SQLAlchemy Core (plain SQL, always parameterised)."""
from datetime import date, datetime, timedelta, timezone
from sqlalchemy import create_engine, event, text

from . import settings

engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True, pool_recycle=1800, pool_size=5, max_overflow=5, future=True)


@event.listens_for(engine, 'connect')
def _utc(dbapi_conn, _):
    # all DATETIME values are stored and read as UTC
    with dbapi_conn.cursor() as c:
        c.execute("SET time_zone = '+00:00'")


def rows(sql, **p):
    with engine.connect() as c:
        return [dict(r._mapping) for r in c.execute(text(sql), p)]


def one(sql, **p):
    r = rows(sql, **p)
    return r[0] if r else None


def run(sql, **p):
    """Execute a write; returns lastrowid (inserts) or rowcount."""
    with engine.begin() as c:
        res = c.execute(text(sql), p)
        return res.lastrowid if res.lastrowid else res.rowcount


def tx():
    return engine.begin()


def hhmm(v):
    """MySQL TIME comes back as timedelta."""
    if isinstance(v, timedelta):
        s = int(v.total_seconds())
        return f'{s // 3600:02d}:{(s % 3600) // 60:02d}'
    return str(v)[:5]


def iso(v):
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.replace(tzinfo=timezone.utc).isoformat().replace('+00:00', 'Z')
    if isinstance(v, date):
        return v.isoformat()
    return v
