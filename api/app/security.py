"""Tenant resolution, passwords, sessions, rate limiting and request guards."""
import hashlib, hmac, secrets, time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)

import bcrypt
from fastapi import Depends, HTTPException, Request, Response

from . import db, settings

COOKIE = 'pp_session'
_DUMMY_HASH = bcrypt.hashpw(b'not-a-real-password', bcrypt.gensalt(12))


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def hash_pw(pw: str) -> str:
    return bcrypt.hashpw(pw.encode()[:72], bcrypt.gensalt(12)).decode()


def check_pw(pw: str, h: str | None) -> bool:
    try:
        return bcrypt.checkpw(pw.encode()[:72], (h or '').encode() if h else _DUMMY_HASH) and bool(h)
    except ValueError:
        return False


def client_ip(request: Request) -> str:
    return (request.client.host if request.client else '') or '0.0.0.0'


# ---------------------------------------------------------------- tenant
def host_of(request: Request) -> str:
    return (request.headers.get('host') or '').split(':')[0].strip().lower()


def get_practice(request: Request) -> dict:
    p = db.one("""SELECT p.* FROM practice_domains d JOIN practices p ON p.id = d.practice_id
                  WHERE d.domain = :h AND p.active = 1""", h=host_of(request))
    if not p:
        raise HTTPException(404, 'Onbekende praktijk.')
    return p


# ---------------------------------------------------------------- sessions
def create_session(response: Response, request: Request, user_id: int) -> None:
    token = secrets.token_urlsafe(32)
    db.run("""INSERT INTO sessions (token_hash, user_id, expires_at, ip, user_agent)
              VALUES (:t, :u, :e, :ip, :ua)""",
           t=sha256(token), u=user_id, e=utcnow() + timedelta(days=settings.SESSION_DAYS),
           ip=client_ip(request), ua=(request.headers.get('user-agent') or '')[:255])
    response.set_cookie(COOKIE, token, max_age=settings.SESSION_DAYS * 86400, path='/api',
                        httponly=True, secure=settings.COOKIE_SECURE, samesite='strict')


def end_session(request: Request, response: Response) -> None:
    tok = request.cookies.get(COOKIE)
    if tok:
        db.run('DELETE FROM sessions WHERE token_hash = :t', t=sha256(tok))
    response.delete_cookie(COOKIE, path='/api', secure=settings.COOKIE_SECURE, httponly=True, samesite='strict')


def current_user(request: Request, practice: dict = Depends(get_practice)) -> dict:
    tok = request.cookies.get(COOKIE)
    if not tok or len(tok) > 100:
        raise HTTPException(401, 'Je bent afgemeld.')
    th = sha256(tok)
    u = db.one("""SELECT u.*, s.last_seen_at AS _seen FROM sessions s JOIN users u ON u.id = s.user_id
                  WHERE s.token_hash = :t AND s.expires_at > UTC_TIMESTAMP() AND u.active = 1 AND u.practice_id = :p""",
               t=th, p=practice['id'])
    if not u:
        raise HTTPException(401, 'Je bent afgemeld.')
    if u['_seen'] < utcnow() - timedelta(hours=1):   # sliding expiry
        db.run("""UPDATE sessions SET last_seen_at = UTC_TIMESTAMP(), expires_at = :e WHERE token_hash = :t""",
               e=utcnow() + timedelta(days=settings.SESSION_DAYS), t=th)
    u['_token_hash'] = th
    return u


def admin_user(user: dict = Depends(current_user)) -> dict:
    if user['role'] != 'admin':
        raise HTTPException(403, 'Enkel voor beheerders.')
    return user


# ---------------------------------------------------------------- rate limiting
def login_blocked(practice_id: int, username: str, ip: str) -> bool:
    r = db.one("""SELECT
        SUM(CASE WHEN practice_id = :p AND username = :u THEN 1 ELSE 0 END) AS by_user,
        COUNT(*) AS by_ip
        FROM login_attempts WHERE success = 0 AND created_at > UTC_TIMESTAMP() - INTERVAL 15 MINUTE
        AND (ip = :ip OR (practice_id = :p AND username = :u))""", p=practice_id, u=username, ip=ip)
    return (r['by_user'] or 0) >= 5 or (r['by_ip'] or 0) >= 20


def log_attempt(practice_id, username, ip, ok):
    db.run("INSERT INTO login_attempts (practice_id, username, ip, success) VALUES (:p, :u, :ip, :s)",
           p=practice_id, u=username[:60], ip=ip, s=1 if ok else 0)


class Throttle:
    """In-memory sliding window (per process) for public endpoints such as intake."""
    def __init__(self, limit, seconds):
        self.limit, self.seconds, self.hits = limit, seconds, defaultdict(deque)

    def allow(self, key) -> bool:
        now, q = time.monotonic(), self.hits[key]
        while q and q[0] < now - self.seconds:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True


def same_key(given: str, stored_hash: str | None) -> bool:
    return bool(stored_hash) and hmac.compare_digest(sha256(given or ''), stored_hash)


def audit(practice_id, user_id, action, entity=None, entity_id=None, detail=None, ip=None):
    db.run("""INSERT INTO audit_log (practice_id, user_id, action, entity, entity_id, detail, ip)
              VALUES (:p, :u, :a, :e, :i, :d, :ip)""",
           p=practice_id, u=user_id, a=action, e=entity, i=entity_id, d=(detail or '')[:255] or None, ip=ip)
