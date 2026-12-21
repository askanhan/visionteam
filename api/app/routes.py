"""All /api endpoints. Every query is scoped to the practice resolved from the Host header."""
import io, re, secrets, uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy import text

from . import db, notify, routing, settings
from .security import (Throttle, admin_user, audit, check_pw, client_ip, create_session, current_user, end_session,
                       get_practice, hash_pw, host_of, log_attempt, login_blocked, same_key, sha256)

api = APIRouter(prefix='/api')
STATUSES = ('nieuw', 'toegewezen', 'gecontacteerd', 'ingepland', 'afgesloten')
HEX = re.compile(r'^#[0-9a-fA-F]{6}$')
USERNAME = re.compile(r'^[a-z0-9._-]{3,30}$')
FILEKEY = re.compile(r'^[A-Za-z0-9_-]{20,64}$')
intake_throttle = Throttle(30, 3600)
# personal colours: harmonious, and white initials stay readable on each (contrast 5:1 or more)
PALETTE = ('#1d6b66', '#2e6b3f', '#4f6b2a', '#7d6414', '#9a5a1f', '#b0482f',
           '#a8445f', '#8a3b5a', '#6c4f96', '#4b5aa0', '#2f5f9e', '#4a5d70')


def bad(msg, code=400):
    raise HTTPException(code, msg)


def today_local(p):
    return datetime.now(ZoneInfo(p['timezone'] or settings.PRACTICE_TZ_DEFAULT)).date()


def parse_day(s):
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        bad('Ongeldige datum.')


# ================================================================ session
def blocks_of(pid):
    out = {}
    for b in db.rows('SELECT * FROM time_blocks WHERE practice_id = :p ORDER BY slot_index, is_default DESC, start_time', p=pid):
        s = out.setdefault(b['slot_index'], {'slot': b['slot_index'], 'label': b['label'],
                                              'weekdays': [int(x) for x in b['weekdays'].split(',') if x], 'options': []})
        s['options'].append({'start': db.hhmm(b['start_time']), 'end': db.hhmm(b['end_time']), 'default': bool(b['is_default'])})
    return list(out.values())


def session_payload(p, u):
    return {
        'user': {'id': u['id'], 'username': u['username'], 'full_name': u['full_name'], 'initials': u['initials'],
                 'color': u['color'], 'role': u['role'], 'email': u['email'], 'must_change_pw': bool(u['must_change_pw'])},
        'practice': {'name': p['name'], 'short_name': p['short_name'], 'is_demo': bool(p['is_demo'])},
        'users': db.rows("""SELECT id, full_name, initials, color, role FROM users
                            WHERE practice_id = :p AND active = 1 ORDER BY full_name""", p=p['id']),
        'rooms': db.rows('SELECT id, name FROM rooms WHERE practice_id = :p AND active = 1 ORDER BY sort_order, id', p=p['id']),
        'blocks': blocks_of(p['id']),
        'vapid_public_key': settings.VAPID_PUBLIC_KEY,
        'palette': PALETTE,
    }


@api.get('/health')
def health():
    db.one('SELECT 1 AS ok')
    return {'ok': True}


@api.get('/session')
def session(p=Depends(get_practice), u=Depends(current_user)):
    return session_payload(p, u)


class Login(BaseModel):
    username: str = Field(max_length=60)
    password: str = Field(max_length=200)


@api.post('/auth/login')
def login(body: Login, request: Request, response: Response, p=Depends(get_practice)):
    uname, ip = body.username.strip().lower(), client_ip(request)
    if login_blocked(p['id'], uname, ip):
        bad('Te veel pogingen. Probeer het over 15 minuten opnieuw.', 429)
    u = db.one('SELECT * FROM users WHERE practice_id = :p AND username = :u AND active = 1', p=p['id'], u=uname)
    ok = check_pw(body.password, u['password_hash'] if u else None)
    log_attempt(p['id'], uname, ip, ok)
    if not ok:
        bad('Gebruikersnaam of wachtwoord klopt niet.')
    create_session(response, request, u['id'])
    db.run('UPDATE users SET last_login_at = UTC_TIMESTAMP() WHERE id = :i', i=u['id'])
    audit(p['id'], u['id'], 'user.login', ip=ip)
    return session_payload(p, u)


@api.post('/auth/logout')
def logout(request: Request, response: Response):
    end_session(request, response)
    return {'ok': True}


class PwChange(BaseModel):
    old_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


@api.post('/me/password')
def change_password(body: PwChange, request: Request, u=Depends(current_user)):
    if not check_pw(body.old_password, u['password_hash']):
        bad('Je huidige wachtwoord klopt niet.')
    if len(body.new_password) < 10 or body.new_password.lower() == u['username']:
        bad('Kies een wachtwoord van minstens 10 tekens, anders dan je gebruikersnaam.')
    db.run('UPDATE users SET password_hash = :h, must_change_pw = 0 WHERE id = :i', h=hash_pw(body.new_password), i=u['id'])
    db.run('DELETE FROM sessions WHERE user_id = :i AND token_hash <> :t', i=u['id'], t=u['_token_hash'])
    audit(u['practice_id'], u['id'], 'user.password', ip=client_ip(request))
    return {'ok': True}


# ================================================================ agenda
def booking_out(b):
    return {'id': b['id'], 'date': db.iso(b['booking_date']), 'room_id': b['room_id'], 'slot': b['slot_index'],
            'start': db.hhmm(b['start_time']), 'end': db.hhmm(b['end_time']), 'user_id': b['user_id'],
            'note': b['note'] or '', 'series_id': b['series_id']}


@api.get('/bookings')
def list_bookings(request: Request, p=Depends(get_practice), u=Depends(current_user)):
    f, t = parse_day(request.query_params.get('from')), parse_day(request.query_params.get('to'))
    if t < f or (t - f).days > 62:
        bad('Ongeldige periode.')
    return [booking_out(b) for b in db.rows("""SELECT * FROM bookings WHERE practice_id = :p
            AND booking_date BETWEEN :f AND :t ORDER BY booking_date, slot_index, room_id""", p=p['id'], f=f, t=t)]


class NewBooking(BaseModel):
    date: str
    room_id: int
    slot: int
    start: str = Field(pattern=r'^\d{2}:\d{2}$')
    end: str = Field(pattern=r'^\d{2}:\d{2}$')
    user_id: int
    note: str = Field('', max_length=160)
    repeat_weeks: int = Field(1, ge=1, le=26)


@api.post('/bookings')
def create_booking(b: NewBooking, request: Request, p=Depends(get_practice), u=Depends(current_user)):
    day = parse_day(b.date)
    if day < today_local(p):
        bad('Je kan geen kamer in het verleden reserveren.')
    if not db.one('SELECT id FROM rooms WHERE id = :r AND practice_id = :p AND active = 1', r=b.room_id, p=p['id']):
        bad('Onbekende kamer.')
    opt = db.one("""SELECT weekdays FROM time_blocks WHERE practice_id = :p AND slot_index = :s
                    AND start_time = :st AND end_time = :et""", p=p['id'], s=b.slot, st=b.start + ':00', et=b.end + ':00')
    if not opt:
        bad('Onbekend blok of uur.')
    days = {int(x) for x in opt['weekdays'].split(',') if x}
    who = b.user_id if u['role'] == 'admin' else u['id']
    if who != u['id'] and not db.one('SELECT id FROM users WHERE id = :i AND practice_id = :p AND active = 1', i=who, p=p['id']):
        bad('Onbekende collega.')
    series = str(uuid.uuid4()) if b.repeat_weeks > 1 else None
    created, skipped = [], []
    for i in range(b.repeat_weeks):
        d = day + timedelta(weeks=i)
        if d.isoweekday() not in days:
            skipped.append(d.isoformat()); continue
        try:
            bid = db.run("""INSERT INTO bookings (practice_id, room_id, user_id, booking_date, slot_index, start_time, end_time,
                            note, series_id, created_by) VALUES (:p, :r, :w, :d, :s, :st, :et, :n, :sr, :c)""",
                         p=p['id'], r=b.room_id, w=who, d=d, s=b.slot, st=b.start, et=b.end,
                         n=b.note.strip() or None, sr=series, c=u['id'])
            created.append(booking_out(db.one('SELECT * FROM bookings WHERE id = :i', i=bid)))
        except IntegrityError:
            skipped.append(d.isoformat())
    if not created:
        bad('Dit blok is al bezet.', 409)
    audit(p['id'], u['id'], 'booking.create', 'booking', created[0]['id'], f'{len(created)}x', client_ip(request))
    return {'created': created, 'skipped': skipped}


@api.delete('/bookings/{bid}')
def delete_booking(bid: int, request: Request, p=Depends(get_practice), u=Depends(current_user)):
    b = db.one('SELECT * FROM bookings WHERE id = :i AND practice_id = :p', i=bid, p=p['id'])
    if not b:
        bad('Niet gevonden.', 404)
    if b['user_id'] != u['id'] and u['role'] != 'admin':
        bad('Je kan enkel je eigen reservaties annuleren.', 403)
    if request.query_params.get('series') == '1' and b['series_id']:
        n = db.run('DELETE FROM bookings WHERE practice_id = :p AND series_id = :s AND booking_date >= :d',
                   p=p['id'], s=b['series_id'], d=b['booking_date'])
    else:
        n = db.run('DELETE FROM bookings WHERE id = :i', i=bid)
    audit(p['id'], u['id'], 'booking.delete', 'booking', bid, f'{n}x', client_ip(request))
    return {'ok': True, 'deleted': n}


# ================================================================ aanmeldingen
REQ_SQL = """SELECT r.id, r.full_name, r.email, r.phone, r.language, s.label AS source, r.preferred_user_id, r.message,
                    r.status, r.assigned_to, r.created_at
             FROM intake_requests r JOIN request_sources s ON s.id = r.source_id
             WHERE r.practice_id = :p AND r.status <> 'afgesloten' """


def req_out(r):
    r = dict(r)
    r['created_at'] = db.iso(r['created_at'])
    return r


@api.get('/requests')
def list_requests(scope: str = 'mine', p=Depends(get_practice), u=Depends(current_user)):
    if scope == 'open':
        rs = db.rows(REQ_SQL + 'AND r.assigned_to IS NULL ORDER BY r.created_at DESC', p=p['id'])
    elif scope == 'mine':
        rs = db.rows(REQ_SQL + 'AND r.assigned_to = :u ORDER BY r.created_at DESC', p=p['id'], u=u['id'])
    else:
        bad('Onbekende lijst.')
    return [req_out(r) for r in rs]


class ReqPatch(BaseModel):
    model_config = {'extra': 'forbid'}
    assigned_to: int | None = None
    status: str | None = None


@api.patch('/requests/{rid}')
def patch_request(rid: int, body: ReqPatch, request: Request, bg: BackgroundTasks, p=Depends(get_practice), u=Depends(current_user)):
    r = db.one('SELECT * FROM intake_requests WHERE id = :i AND practice_id = :p', i=rid, p=p['id'])
    # someone else's request is invisible: answer as if it does not exist
    if not r or (r['assigned_to'] and r['assigned_to'] != u['id']):
        bad('Niet gevonden.', 404)
    sent = body.model_fields_set
    if 'assigned_to' in sent:
        target = body.assigned_to
        if target is not None:
            if target != u['id'] and u['role'] != 'admin':
                bad('Enkel beheerders kunnen aan collega\'s toewijzen.', 403)
            t = db.one('SELECT id, email FROM users WHERE id = :i AND practice_id = :p AND active = 1', i=target, p=p['id'])
            if not t:
                bad('Onbekende collega.')
            db.run("""UPDATE intake_requests SET assigned_to = :t, assigned_by = :b, assigned_at = UTC_TIMESTAMP(),
                      status = 'toegewezen' WHERE id = :i""", t=target, b=u['id'], i=rid)
            if target != u['id']:
                prefs = db.one('SELECT email_request FROM notification_prefs WHERE user_id = :i', i=target)
                bg.add_task(notify.push, [target], p['short_name'], 'Er is een nieuwe aanmelding aan jou toegewezen.', '/#aanmeldingen', 'req')
                if not prefs or prefs['email_request']:
                    bg.add_task(notify.email, [t['email']], f"{p['short_name']}: nieuwe aanmelding voor jou",
                                f"Er is een aanmelding aan jou toegewezen.\nOpen de app om ze te bekijken: https://{host_of(request)}/#aanmeldingen\n")
            audit(p['id'], u['id'], 'request.assign', 'request', rid, str(target), client_ip(request))
        else:
            db.run("""UPDATE intake_requests SET assigned_to = NULL, assigned_by = NULL, assigned_at = NULL, status = 'nieuw'
                      WHERE id = :i""", i=rid)
            audit(p['id'], u['id'], 'request.release', 'request', rid, None, client_ip(request))
    if body.status is not None:
        cur = db.one('SELECT assigned_to FROM intake_requests WHERE id = :i', i=rid)
        if body.status not in ('gecontacteerd', 'ingepland', 'afgesloten') or cur['assigned_to'] != u['id']:
            bad('Deze status kan je niet instellen.')
        db.run("""UPDATE intake_requests SET status = :s,
                  closed_at = CASE WHEN :s = 'afgesloten' THEN UTC_TIMESTAMP() ELSE NULL END WHERE id = :i""", s=body.status, i=rid)
        audit(p['id'], u['id'], 'request.status', 'request', rid, body.status, client_ip(request))
    return {'ok': True}


@api.get('/counts')
def counts(p=Depends(get_practice), u=Depends(current_user)):
    c = db.one("""SELECT
        (SELECT COUNT(*) FROM intake_requests WHERE practice_id = :p AND assigned_to IS NULL AND status <> 'afgesloten') AS open,
        (SELECT COUNT(*) FROM intake_requests WHERE practice_id = :p AND assigned_to = :u AND status = 'toegewezen') AS mine_new,
        (SELECT COUNT(*) FROM chat_messages m JOIN chat_threads t ON t.id = m.thread_id
           LEFT JOIN chat_reads cr ON cr.thread_id = t.id AND cr.user_id = :u
           WHERE t.practice_id = :p AND t.archived = 0 AND m.deleted_at IS NULL AND m.user_id <> :u
             AND m.id > COALESCE(cr.last_read_message_id, 0)) AS unread""", p=p['id'], u=u['id'])
    return {k: int(v or 0) for k, v in c.items()}


class Intake(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str | None = Field(None, max_length=190)
    phone: str | None = Field(None, max_length=40)
    language: str | None = Field(None, pattern=r'^[a-z]{2}$')
    preferred_user_id: int | None = None
    psychologist: str | None = Field(None, max_length=120)   # name as chosen on the website form
    message: str | None = Field(None, max_length=4000)
    external_ref: str | None = Field(None, max_length=80)


@api.post('/intake/{code}')
def intake(code: str, body: Intake, request: Request, bg: BackgroundTasks, p=Depends(get_practice)):
    """Called by website forms and the phone agent. Needs header X-Api-Key."""
    if not intake_throttle.allow(client_ip(request)):
        bad('Te veel aanvragen.', 429)
    src = db.one('SELECT * FROM request_sources WHERE practice_id = :p AND code = :c AND active = 1', p=p['id'], c=code[:40])
    if not src or not same_key(request.headers.get('x-api-key', ''), src['api_key_hash']):
        bad('Niet toegestaan.', 403)
    if not (body.email or body.phone):
        bad('E-mail of telefoon is verplicht.')
    # who gets it: a chosen psychologist (via the routing file) gets it directly; otherwise it stays open for everyone
    target, message = None, (body.message or '').strip()
    if body.preferred_user_id:
        target = db.one('SELECT id, email FROM users WHERE id = :i AND practice_id = :p AND active = 1', i=body.preferred_user_id, p=p['id'])
    elif body.psychologist:
        username, chosen = routing.username_for(p['slug'], body.psychologist)
        if username:
            target = db.one('SELECT id, email FROM users WHERE username = :u AND practice_id = :p AND active = 1', u=username, p=p['id'])
        if chosen and not target:
            # keep the visitor's choice visible for whoever picks it up
            message = f'Gekozen psycholoog op de website: {body.psychologist.strip()[:120]}\n\n{message}'.strip()
    rid = db.run("""INSERT INTO intake_requests (practice_id, source_id, full_name, email, phone, language, preferred_user_id,
                    message, external_ref, status, assigned_to, assigned_at)
                    VALUES (:p, :s, :n, :e, :ph, :l, :pr, :m, :x, :st, :at, IF(:at IS NULL, NULL, UTC_TIMESTAMP()))""",
                 p=p['id'], s=src['id'], n=body.full_name.strip(), e=body.email, ph=body.phone, l=body.language,
                 pr=target['id'] if target else None, m=message[:4000] or None, x=body.external_ref,
                 st='toegewezen' if target else 'nieuw', at=target['id'] if target else None)
    link = f"https://{host_of(request)}/#aanmeldingen"
    if target:
        pref = db.one('SELECT COALESCE(email_request, 1) AS mail FROM notification_prefs WHERE user_id = :u', u=target['id'])
        bg.add_task(notify.push, [target['id']], p['short_name'], 'Er is een nieuwe aanmelding voor jou.', '/#aanmeldingen', 'req')
        if target['email'] and (not pref or pref['mail']):
            bg.add_task(notify.email, [target['email']], f"{p['short_name']}: nieuwe aanmelding voor jou",
                        f"Er is een nieuwe aanmelding voor jou binnengekomen via {src['label']}.\nOpen de app: {link}\n")
    else:
        team = db.rows("""SELECT u.id, u.email, COALESCE(n.email_request, 1) AS mail FROM users u
                          LEFT JOIN notification_prefs n ON n.user_id = u.id
                          WHERE u.practice_id = :p AND u.active = 1""", p=p['id'])
        bg.add_task(notify.push, [m['id'] for m in team], p['short_name'], f"Nieuwe aanmelding via {src['label']}.", '/#aanmeldingen', 'req')
        bg.add_task(notify.email, [m['email'] for m in team if m['mail'] and m['email']], f"{p['short_name']}: nieuwe aanmelding",
                    f"Er is een nieuwe aanmelding binnengekomen via {src['label']}.\nOpen de app: {link}\n")
    return {'ok': True, 'id': rid, 'assigned': bool(target)}


# ================================================================ chat
def thread_of(tid, p):
    t = db.one('SELECT * FROM chat_threads WHERE id = :i AND practice_id = :p AND archived = 0', i=tid, p=p['id'])
    if not t:
        bad('Niet gevonden.', 404)
    return t


@api.get('/threads')
def list_threads(p=Depends(get_practice), u=Depends(current_user)):
    ts = db.rows("""SELECT t.id, t.title, t.email_notify, t.last_message_at,
          (SELECT COUNT(*) FROM chat_messages m WHERE m.thread_id = t.id AND m.deleted_at IS NULL AND m.user_id <> :u
             AND m.id > COALESCE((SELECT last_read_message_id FROM chat_reads WHERE thread_id = t.id AND user_id = :u), 0)) AS unread
        FROM chat_threads t WHERE t.practice_id = :p AND t.archived = 0
        ORDER BY COALESCE(t.last_message_at, t.created_at) DESC""", p=p['id'], u=u['id'])
    out = []
    for t in ts:
        last = db.one("""SELECT m.user_id, m.body, m.created_at, EXISTS(SELECT 1 FROM chat_attachments a WHERE a.message_id = m.id) AS img
                         FROM chat_messages m WHERE m.thread_id = :t AND m.deleted_at IS NULL ORDER BY m.id DESC LIMIT 1""", t=t['id'])
        out.append({'id': t['id'], 'title': t['title'], 'email_notify': bool(t['email_notify']), 'unread': int(t['unread']),
                    'last': {'user_id': last['user_id'], 'body': (last['body'] or '')[:140], 'has_image': bool(last['img']),
                             'created_at': db.iso(last['created_at'])} if last else None})
    return out


class NewThread(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    email_notify: bool = True


@api.post('/threads')
def create_thread(body: NewThread, p=Depends(get_practice), u=Depends(current_user)):
    tid = db.run('INSERT INTO chat_threads (practice_id, title, email_notify, created_by) VALUES (:p, :t, :e, :u)',
                 p=p['id'], t=body.title.strip(), e=1 if body.email_notify else 0, u=u['id'])
    return {'id': tid, 'title': body.title.strip(), 'email_notify': body.email_notify, 'unread': 0, 'last': None}


def msg_out(m):
    return {'id': m['id'], 'user_id': m['user_id'], 'body': m['body'] or '', 'created_at': db.iso(m['created_at']),
            'image_url': f"/api/files/{m['file_key']}" if m.get('file_key') else None}


@api.get('/threads/{tid}/messages')
def list_messages(tid: int, after_id: int = 0, p=Depends(get_practice), u=Depends(current_user)):
    thread_of(tid, p)
    ms = db.rows("""SELECT * FROM (SELECT m.id, m.user_id, m.body, m.created_at, a.file_key FROM chat_messages m
                    LEFT JOIN chat_attachments a ON a.message_id = m.id
                    WHERE m.thread_id = :t AND m.deleted_at IS NULL AND m.id > :a ORDER BY m.id DESC LIMIT 200) x ORDER BY id""",
                 t=tid, a=after_id)
    return [msg_out(m) for m in ms]


def _save_image(raw: bytes, pid: int) -> tuple[str, int, int, int]:
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = 40_000_000
    try:
        im = Image.open(io.BytesIO(raw)); im.verify()
        im = Image.open(io.BytesIO(raw))
        if im.format not in ('JPEG', 'PNG', 'WEBP', 'GIF', 'HEIF', 'MPO'):
            raise ValueError
        im = ImageOps.exif_transpose(im).convert('RGB')     # re-encode: drops EXIF/GPS and anything hidden
        im.thumbnail((1600, 1600))
    except Exception:
        bad('Dit bestand is geen geldige afbeelding.')
    key = secrets.token_urlsafe(24)
    folder = settings.UPLOAD_DIR / str(pid)
    folder.mkdir(parents=True, exist_ok=True, mode=0o750)
    buf = io.BytesIO(); im.save(buf, 'JPEG', quality=85, optimize=False)
    (folder / f'{key}.jpg').write_bytes(buf.getvalue())
    return key, buf.tell(), im.width, im.height


@api.post('/threads/{tid}/messages')
async def post_message(tid: int, request: Request, bg: BackgroundTasks, body: str = Form(''), image: UploadFile | None = File(None),
                       p=Depends(get_practice), u=Depends(current_user)):
    t = thread_of(tid, p)
    body = (body or '').strip()
    if len(body) > 4000:
        bad('Bericht is te lang.')
    att = None
    if image is not None and image.filename:
        raw = await image.read(settings.MAX_UPLOAD_MB * 1024 * 1024 + 1)
        if len(raw) > settings.MAX_UPLOAD_MB * 1024 * 1024:
            bad(f'Afbeelding is groter dan {settings.MAX_UPLOAD_MB} MB.', 413)
        att = _save_image(raw, p['id'])
    if not body and not att:
        bad('Leeg bericht.')
    with db.tx() as c:
        mid = c.execute(text('INSERT INTO chat_messages (thread_id, user_id, body) VALUES (:t, :u, :b)'),
                        {'t': tid, 'u': u['id'], 'b': body or None}).lastrowid
        if att:
            c.execute(text("""INSERT INTO chat_attachments (message_id, file_key, mime, size_bytes, width, height)
                              VALUES (:m, :k, 'image/jpeg', :s, :w, :h)"""), {'m': mid, 'k': att[0], 's': att[1], 'w': att[2], 'h': att[3]})
        c.execute(text('UPDATE chat_threads SET last_message_at = UTC_TIMESTAMP() WHERE id = :t'), {'t': tid})
        c.execute(text("""INSERT INTO chat_reads (thread_id, user_id, last_read_message_id) VALUES (:t, :u, :m)
                          ON DUPLICATE KEY UPDATE last_read_message_id = GREATEST(last_read_message_id, :m)"""), {'t': tid, 'u': u['id'], 'm': mid})
    others = db.rows("""SELECT u.id, u.email, COALESCE(n.email_chat, 1) AS mail FROM users u LEFT JOIN notification_prefs n ON n.user_id = u.id
                        WHERE u.practice_id = :p AND u.active = 1 AND u.id <> :u""", p=p['id'], u=u['id'])
    first = u['full_name'].split(' ')[0]
    bg.add_task(notify.push, [o['id'] for o in others], t['title'], f'Nieuw bericht van {first}', '/#chat', f'chat{tid}')
    if t['email_notify']:
        to = [o['email'] for o in others if o['mail'] and notify.mail_allowed(f"{tid}:{o['id']}")]
        bg.add_task(notify.email, to, f"{p['short_name']}: nieuw bericht in \"{t['title']}\"",
                    f"{first} schreef een nieuw bericht in \"{t['title']}\".\nOpen de chat: https://{host_of(request)}/#chat\n")
    m = db.one("""SELECT m.id, m.user_id, m.body, m.created_at, a.file_key FROM chat_messages m
                  LEFT JOIN chat_attachments a ON a.message_id = m.id WHERE m.id = :i""", i=mid)
    return msg_out(m)


class ReadMark(BaseModel):
    last_id: int


@api.post('/threads/{tid}/read')
def mark_read(tid: int, body: ReadMark, p=Depends(get_practice), u=Depends(current_user)):
    thread_of(tid, p)
    db.run("""INSERT INTO chat_reads (thread_id, user_id, last_read_message_id) VALUES (:t, :u, :m)
              ON DUPLICATE KEY UPDATE last_read_message_id = GREATEST(last_read_message_id, :m)""", t=tid, u=u['id'], m=body.last_id)
    return {'ok': True}


@api.get('/files/{key}')
def get_file(key: str, p=Depends(get_practice), u=Depends(current_user)):
    if not FILEKEY.match(key):
        bad('Niet gevonden.', 404)
    a = db.one("""SELECT a.file_key FROM chat_attachments a JOIN chat_messages m ON m.id = a.message_id
                  JOIN chat_threads t ON t.id = m.thread_id WHERE a.file_key = :k AND t.practice_id = :p AND m.deleted_at IS NULL""",
               k=key, p=p['id'])
    path = settings.UPLOAD_DIR / str(p['id']) / f'{key}.jpg'
    if not a or not path.is_file():
        bad('Niet gevonden.', 404)
    return FileResponse(path, media_type='image/jpeg', headers={'Cache-Control': 'private, max-age=86400'})


# ================================================================ me
class Prefs(BaseModel):
    push_enabled: bool
    email_chat: bool
    email_request: bool


def _prefs(uid):
    db.run('INSERT IGNORE INTO notification_prefs (user_id) VALUES (:u)', u=uid)
    r = db.one('SELECT push_enabled, email_chat, email_request FROM notification_prefs WHERE user_id = :u', u=uid)
    return {k: bool(v) for k, v in r.items()}


@api.get('/me/prefs')
def get_prefs(u=Depends(current_user)):
    return _prefs(u['id'])


@api.put('/me/prefs')
def put_prefs(body: Prefs, u=Depends(current_user)):
    _prefs(u['id'])
    db.run('UPDATE notification_prefs SET push_enabled = :a, email_chat = :b, email_request = :c WHERE user_id = :u',
           a=int(body.push_enabled), b=int(body.email_chat), c=int(body.email_request), u=u['id'])
    return _prefs(u['id'])


class MyColor(BaseModel):
    color: str


@api.put('/me/color')
def put_color(body: MyColor, u=Depends(current_user)):
    if body.color.lower() not in PALETTE:
        bad('Kies een kleur uit het palet.')
    db.run('UPDATE users SET color = :c WHERE id = :u', c=body.color.lower(), u=u['id'])
    return {'color': body.color.lower()}


class PushKeys(BaseModel):
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)


class PushSub(BaseModel):
    endpoint: str = Field(max_length=600, pattern=r'^https://')
    keys: PushKeys
    expirationTime: int | None = None


@api.post('/push/subscribe')
def push_subscribe(body: PushSub, request: Request, u=Depends(current_user)):
    db.run("""INSERT INTO push_subscriptions (user_id, endpoint, p256dh, auth, user_agent) VALUES (:u, :e, :p, :a, :ua)
              ON DUPLICATE KEY UPDATE user_id = :u, p256dh = :p, auth = :a""",
           u=u['id'], e=body.endpoint, p=body.keys.p256dh, a=body.keys.auth, ua=(request.headers.get('user-agent') or '')[:255])
    return {'ok': True}


@api.get('/me/ical')
def my_ical(request: Request, u=Depends(current_user)):
    return {'url': f"webcal://{host_of(request)}/api/ical/{u['ical_token']}.ics"}


def _ics_escape(s):
    return (s or '').replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')


@api.get('/ical/{token}.ics')
def ical_feed(token: str, p=Depends(get_practice)):
    if not re.fullmatch(r'[0-9a-f]{40}', token):
        bad('Niet gevonden.', 404)
    u = db.one('SELECT * FROM users WHERE ical_token = :t AND practice_id = :p AND active = 1', t=token, p=p['id'])
    if not u:
        bad('Niet gevonden.', 404)
    tz = ZoneInfo(p['timezone'] or settings.PRACTICE_TZ_DEFAULT)
    bs = db.rows("""SELECT b.*, r.name AS room FROM bookings b JOIN rooms r ON r.id = b.room_id
                    WHERE b.user_id = :u AND b.booking_date BETWEEN :f AND :t ORDER BY b.booking_date""",
                 u=u['id'], f=date.today() - timedelta(days=60), t=date.today() + timedelta(days=400))
    fmt = lambda d, t: datetime.combine(d, datetime.min.time(), tz).__add__(t).astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    now = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Vision Tree//Vision Team//NL', 'CALSCALE:GREGORIAN',
             f"X-WR-CALNAME:{_ics_escape(p['short_name'])}", 'X-PUBLISHED-TTL:PT1H', 'REFRESH-INTERVAL;VALUE=DURATION:PT1H']
    for b in bs:
        summary = b['room'] + (f" ({b['note']})" if b['note'] else '')
        lines += ['BEGIN:VEVENT', f"UID:booking-{b['id']}@{p['slug']}.visionteam", f'DTSTAMP:{now}',
                  f"DTSTART:{fmt(b['booking_date'], b['start_time'])}", f"DTEND:{fmt(b['booking_date'], b['end_time'])}",
                  f"SUMMARY:{_ics_escape(summary)}", f"LOCATION:{_ics_escape(p['name'])}", 'END:VEVENT']
    lines.append('END:VCALENDAR')
    return PlainTextResponse('\r\n'.join(lines) + '\r\n', media_type='text/calendar; charset=utf-8',
                             headers={'Cache-Control': 'no-store'})


# ================================================================ admin
def _user_out(r):
    return {'id': r['id'], 'username': r['username'], 'full_name': r['full_name'], 'initials': r['initials'], 'color': r['color'],
            'email': r['email'], 'role': r['role'], 'active': bool(r['active']), 'last_login_at': db.iso(r['last_login_at'])}


@api.get('/admin/users')
def admin_users(p=Depends(get_practice), a=Depends(admin_user)):
    return [_user_out(r) for r in db.rows('SELECT * FROM users WHERE practice_id = :p ORDER BY active DESC, full_name', p=p['id'])]


class NewUser(BaseModel):
    username: str
    full_name: str = Field(min_length=2, max_length=120)
    email: str | None = Field(None, max_length=190)
    password: str = Field(min_length=10, max_length=200)
    role: str = Field('member', pattern=r'^(admin|member)$')
    color: str = '#1d6b66'


def initials_of(name):
    parts = [x for x in re.split(r'\s+', name.strip()) if x]
    return ((parts[0][0] + (parts[-1][0] if len(parts) > 1 else '')) if parts else '?').upper()[:4]


@api.post('/admin/users')
def admin_create_user(body: NewUser, request: Request, p=Depends(get_practice), a=Depends(admin_user)):
    uname = body.username.strip().lower()
    if not USERNAME.match(uname):
        bad('Gebruikersnaam: 3 tot 30 tekens, kleine letters, cijfers, punt, streepje.')
    if body.email and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', body.email):
        bad('Ongeldig e-mailadres.')
    color = body.color if HEX.match(body.color or '') else '#1d6b66'
    try:
        uid = db.run("""INSERT INTO users (practice_id, username, password_hash, must_change_pw, full_name, initials, color, email, role, ical_token)
                        VALUES (:p, :u, :h, 1, :n, :i, :c, :e, :r, :t)""",
                     p=p['id'], u=uname, h=hash_pw(body.password), n=body.full_name.strip(), i=initials_of(body.full_name),
                     c=color, e=body.email or None, r=body.role, t=secrets.token_hex(20))
    except IntegrityError:
        bad('Deze gebruikersnaam bestaat al.', 409)
    db.run('INSERT IGNORE INTO notification_prefs (user_id) VALUES (:u)', u=uid)
    audit(p['id'], a['id'], 'user.create', 'user', uid, uname, client_ip(request))
    return _user_out(db.one('SELECT * FROM users WHERE id = :i', i=uid))


class UserPatch(BaseModel):
    model_config = {'extra': 'forbid'}
    role: str | None = Field(None, pattern=r'^(admin|member)$')
    active: bool | None = None
    color: str | None = None
    full_name: str | None = Field(None, min_length=2, max_length=120)
    password: str | None = Field(None, min_length=10, max_length=200)   # temporary password, must be changed at next login


@api.patch('/admin/users/{uid}')
def admin_patch_user(uid: int, body: UserPatch, request: Request, p=Depends(get_practice), a=Depends(admin_user)):
    t = db.one('SELECT * FROM users WHERE id = :i AND practice_id = :p', i=uid, p=p['id'])
    if not t:
        bad('Niet gevonden.', 404)
    if uid == a['id'] and (body.role == 'member' or body.active is False):
        bad('Je kan je eigen rol of account niet wijzigen.')
    sets, vals = [], {'i': uid}
    if body.role:
        sets.append('role = :role'); vals['role'] = body.role
    if body.active is not None:
        sets.append('active = :active'); vals['active'] = int(body.active)
    if body.color:
        if not HEX.match(body.color):
            bad('Ongeldige kleur.')
        sets.append('color = :color'); vals['color'] = body.color
    if body.full_name:
        sets += ['full_name = :fn', 'initials = :ini']; vals['fn'] = body.full_name.strip(); vals['ini'] = initials_of(body.full_name)
    if body.password:
        if uid == a['id']:
            bad('Wijzig je eigen wachtwoord via Wachtwoord wijzigen.')
        sets += ['password_hash = :ph', 'must_change_pw = 1']; vals['ph'] = hash_pw(body.password)
    if sets:
        db.run(f"UPDATE users SET {', '.join(sets)} WHERE id = :i", **vals)
        if not db.one("SELECT id FROM users WHERE practice_id = :p AND role = 'admin' AND active = 1 LIMIT 1", p=p['id']):
            db.run("UPDATE users SET role = :r, active = :a WHERE id = :i", r=t['role'], a=t['active'], i=uid)
            bad('Er moet minstens één actieve beheerder blijven.')
        if body.active is False or body.password:
            db.run('DELETE FROM sessions WHERE user_id = :i', i=uid)
        audit(p['id'], a['id'], 'user.update', 'user', uid, ','.join(sorted(body.model_fields_set)), client_ip(request))
    return _user_out(db.one('SELECT * FROM users WHERE id = :i', i=uid))
