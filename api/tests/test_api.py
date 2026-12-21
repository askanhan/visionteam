"""End-to-end API tests against a real MariaDB/MySQL with sql/schema.sql loaded.
Run:  TEST_DB_RESET=1 pytest -q   (recreates the database visionteam_test via the mysql CLI as root:
      runs every migration in sql/ and loads tests/seed.sql)"""
import io, os, subprocess, sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault('DATABASE_URL', 'mysql+pymysql://vt_test:vt-test@127.0.0.1/visionteam_test?charset=utf8mb4')
os.environ['COOKIE_SECURE'] = 'false'
os.environ['UPLOAD_DIR'] = '/tmp/vt-test/uploads'
os.environ['BRAND_DIR'] = '/tmp/vt-test/brands'
os.environ['VISIONTEAM_ENV'] = '/nonexistent'

if os.environ.get('TEST_DB_RESET') == '1':
    subprocess.run('mysql -uroot -e "DROP DATABASE IF EXISTS visionteam_test; CREATE DATABASE visionteam_test CHARACTER SET utf8mb4 '
                   'COLLATE utf8mb4_unicode_ci; CREATE USER IF NOT EXISTS vt_test@127.0.0.1 IDENTIFIED BY \'vt-test\'; '
                   'GRANT ALL ON visionteam_test.* TO vt_test@127.0.0.1"; rm -rf /tmp/vt-test', shell=True, check=True)
    _reset = True
else:
    _reset = False

import pytest
from fastapi.testclient import TestClient
from PIL import Image

sys.path.insert(0, str(ROOT / 'api'))
from app.main import app          # noqa: E402
from app import db, cli           # noqa: E402

if _reset:
    cli.main(['migrate'])
    subprocess.run(f'mysql -uroot visionteam_test < {ROOT / "api/tests/seed.sql"}', shell=True, check=True)

DEMO, ANKA = 'http://demo.visiontree.be', 'http://agenda.praktijkanka.be'
H = {'X-Requested-With': 'planner'}


def client(base=DEMO):
    return TestClient(app, base_url=base, headers=H)


def login(username, password='demo', base=DEMO):
    c = client(base)
    r = c.post('/api/auth/login', json={'username': username, 'password': password})
    assert r.status_code == 200, r.text
    return c, r.json()


def next_weekday(n=1):
    d = date.today() + timedelta(days=n)
    while d.isoweekday() == 7:
        d += timedelta(days=1)
    return d


@pytest.fixture(scope='module')
def admin():
    return login('demo-admin')


@pytest.fixture(scope='module')
def psy():
    return login('demo-psy')


@pytest.fixture(scope='module')
def camille():
    return login('camille')


# ------------------------------------------------------------------ basics
def test_docs_hidden():
    c = client()
    assert c.get('/docs').status_code == 404 and c.get('/openapi.json').status_code == 404


def test_unknown_host():
    assert client('http://evil.example').post('/api/auth/login', json={'username': 'x', 'password': 'y'}).status_code == 404


def test_login_and_cookie(admin):
    c, s = admin
    assert s['user']['role'] == 'admin' and len(s['rooms']) == 3
    assert [o['start'] for o in s['blocks'][2]['options']] == ['16:00', '17:00']
    assert 'password_hash' not in str(s) and 'ical_token' not in str(s)
    assert c.get('/api/session').status_code == 200


def test_wrong_password_and_no_cookie():
    c = client()
    assert c.post('/api/auth/login', json={'username': 'anna', 'password': 'wrong'}).status_code == 400
    assert c.get('/api/session').status_code == 401
    assert c.get('/api/bookings?from=2026-01-01&to=2026-01-07').status_code == 401


def test_csrf_guard(admin):
    c, _ = admin
    r = c.post('/api/threads', json={'title': 'x'}, headers={'X-Requested-With': ''})
    assert r.status_code == 403
    r = c.post('/api/threads', json={'title': 'x'}, headers={'Origin': 'https://evil.example'})
    assert r.status_code == 403


# ------------------------------------------------------------------ agenda
def test_bookings_rules(admin, psy, camille):
    a, s = admin; p, ps = psy; cam, _ = camille
    d = next_weekday(20).isoformat()
    room = s['rooms'][1]['id']
    # member books "for" someone else -> stored for himself
    r = p.post('/api/bookings', json={'date': d, 'room_id': room, 'slot': 2, 'start': '17:00', 'end': '21:00', 'user_id': s['user']['id']})
    assert r.status_code == 200, r.text
    b = r.json()['created'][0]
    assert b['user_id'] == ps['user']['id'] and b['start'] == '17:00'
    # double booking
    assert a.post('/api/bookings', json={'date': d, 'room_id': room, 'slot': 2, 'start': '16:00', 'end': '20:00',
                                         'user_id': s['user']['id']}).status_code == 409
    # invented times
    assert p.post('/api/bookings', json={'date': d, 'room_id': room, 'slot': 0, 'start': '07:00', 'end': '12:00',
                                         'user_id': 0}).status_code == 400
    # past
    assert p.post('/api/bookings', json={'date': (date.today() - timedelta(days=2)).isoformat(), 'room_id': room, 'slot': 0,
                                         'start': '08:00', 'end': '12:00', 'user_id': 0}).status_code == 400
    # someone else cannot cancel, admin can
    assert cam.delete(f"/api/bookings/{b['id']}").status_code == 403
    assert a.delete(f"/api/bookings/{b['id']}").status_code == 200


def test_booking_series(psy):
    p, ps = psy
    d = next_weekday(40)
    r = p.post('/api/bookings', json={'date': d.isoformat(), 'room_id': ps['rooms'][2]['id'], 'slot': 0, 'start': '08:00', 'end': '12:00',
                                      'user_id': 0, 'repeat_weeks': 3, 'note': 'reeks'})
    j = r.json()
    assert r.status_code == 200 and len(j['created']) == 3 and j['created'][0]['series_id']
    r = p.delete(f"/api/bookings/{j['created'][1]['id']}?series=1")
    assert r.json()['deleted'] == 2
    # a room of another practice is refused
    other = db.one("SELECT r.id FROM rooms r JOIN practices p ON p.id = r.practice_id WHERE p.slug = 'anka' LIMIT 1")['id']
    assert p.post('/api/bookings', json={'date': d.isoformat(), 'room_id': other, 'slot': 0, 'start': '08:00', 'end': '12:00',
                                         'user_id': 0}).status_code == 400


# ------------------------------------------------------------------ aanmeldingen
def test_requests_visibility(admin, psy, camille):
    a, s = admin; p, ps = psy; cam, cs = camille
    open_ids = [r['id'] for r in p.get('/api/requests?scope=open').json()]
    assert open_ids and all(r['assigned_to'] is None for r in p.get('/api/requests?scope=open').json())
    rid = open_ids[0]
    # member cannot give it to a colleague
    assert p.patch(f'/api/requests/{rid}', json={'assigned_to': cs['user']['id']}).status_code == 403
    # member takes it
    assert p.patch(f'/api/requests/{rid}', json={'assigned_to': ps['user']['id']}).status_code == 200
    assert rid in [r['id'] for r in p.get('/api/requests?scope=mine').json()]
    # now invisible for everyone else, admin included
    for other in (a, cam):
        assert rid not in [r['id'] for r in other.get('/api/requests?scope=open').json()]
        assert rid not in [r['id'] for r in other.get('/api/requests?scope=mine').json()]
        assert other.patch(f'/api/requests/{rid}', json={'status': 'afgesloten'}).status_code == 404
    # status by owner, closed disappears
    assert p.patch(f'/api/requests/{rid}', json={'status': 'gecontacteerd'}).status_code == 200
    assert p.patch(f'/api/requests/{rid}', json={'status': 'nieuw'}).status_code == 400
    assert p.patch(f'/api/requests/{rid}', json={'status': 'afgesloten'}).status_code == 200
    assert rid not in [r['id'] for r in p.get('/api/requests?scope=mine').json()]
    # admin assigns another open one to camille
    rid2 = [r['id'] for r in a.get('/api/requests?scope=open').json()][0]
    assert a.patch(f'/api/requests/{rid2}', json={'assigned_to': cs['user']['id']}).status_code == 200
    assert rid2 in [r['id'] for r in cam.get('/api/requests?scope=mine').json()]
    assert a.patch(f'/api/requests/{rid2}', json={'assigned_to': None}).status_code == 404
    # unknown fields are refused
    assert cam.patch(f'/api/requests/{rid2}', json={'practice_id': 1}).status_code == 422


def test_counts(psy):
    c = psy[0].get('/api/counts').json()
    assert set(c) == {'open', 'mine_new', 'unread'}


def test_intake_requires_key(admin):
    c = client()
    body = {'full_name': 'Test Persoon', 'email': 't@example.com', 'language': 'nl', 'message': 'hulpvraag'}
    assert c.post('/api/intake/site', json=body).status_code == 403
    assert c.post('/api/intake/site', json=body, headers={'X-Api-Key': 'wrong'}).status_code == 403
    import contextlib
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        cli.main(['source-key', '--practice', 'demo', '--code', 'site'])
    key = out.getvalue().strip().splitlines()[-1]
    r = c.post('/api/intake/site', json=body, headers={'X-Api-Key': key})
    assert r.status_code == 200
    assert r.json()['id'] in [x['id'] for x in admin[0].get('/api/requests?scope=open').json()]


# ------------------------------------------------------------------ chat + files
def _jpeg_with_exif():
    im = Image.new('RGB', (2400, 1200), (200, 80, 60))
    exif = Image.Exif(); exif[0x8825] = {2: (50, 50, 50)}; exif[0x010F] = 'PhoneMaker'
    buf = io.BytesIO(); im.save(buf, 'JPEG', exif=exif); return buf.getvalue()


def test_chat_and_files(admin, psy):
    a, _ = admin; p, _ = psy
    t = a.post('/api/threads', json={'title': 'Test thread', 'email_notify': False}).json()
    m = p.post(f"/api/threads/{t['id']}/messages", data={'body': 'hallo'}).json()
    assert m['body'] == 'hallo'
    r = p.post(f"/api/threads/{t['id']}/messages", data={'body': ''}, files={'image': ('x.jpg', _jpeg_with_exif(), 'image/jpeg')})
    assert r.status_code == 200, r.text
    url = r.json()['image_url']
    img = a.get(url)
    assert img.status_code == 200 and img.headers['content-type'] == 'image/jpeg'
    got = Image.open(io.BytesIO(img.content))
    assert max(got.size) == 1600 and len(got.getexif()) == 0          # resized, EXIF/GPS stripped
    assert client().get(url).status_code == 401                         # no session
    # fake image refused
    r = p.post(f"/api/threads/{t['id']}/messages", data={'body': ''}, files={'image': ('x.jpg', b'<?php echo 1; ?>', 'image/jpeg')})
    assert r.status_code == 400
    # unread for admin, then read
    assert a.get('/api/counts').json()['unread'] >= 2
    msgs = a.get(f"/api/threads/{t['id']}/messages").json()
    a.post(f"/api/threads/{t['id']}/read", json={'last_id': msgs[-1]['id']})
    assert [x for x in a.get('/api/threads').json() if x['id'] == t['id']][0]['unread'] == 0


# ------------------------------------------------------------------ me
def test_prefs_and_ical(psy):
    p, s = psy
    assert p.put('/api/me/prefs', json={'push_enabled': False, 'email_chat': False, 'email_request': True}).json()['email_chat'] is False
    url = p.get('/api/me/ical').json()['url']
    path = url.split('demo.visiontree.be')[1]
    feed = client().get(path)
    assert feed.status_code == 200 and 'BEGIN:VCALENDAR' in feed.text and 'VEVENT' in feed.text
    assert client(ANKA).get(path).status_code == 404       # token only valid on its own practice
    assert client().get('/api/ical/' + '0' * 40 + '.ics').status_code == 404


def test_push_subscribe(psy):
    r = psy[0].post('/api/push/subscribe', json={'endpoint': 'https://push.example/abc', 'keys': {'p256dh': 'x', 'auth': 'y'}})
    assert r.status_code == 200
    assert psy[0].post('/api/push/subscribe', json={'endpoint': 'http://insecure', 'keys': {'p256dh': 'x', 'auth': 'y'}}).status_code == 422


# ------------------------------------------------------------------ admin
def test_admin_users(admin, psy):
    a, s = admin; p, _ = psy
    assert p.get('/api/admin/users').status_code == 403
    r = a.post('/api/admin/users', json={'username': 'nieuw', 'full_name': 'Nieuwe Collega', 'email': 'n@example.com',
                                         'password': 'tijdelijk-123', 'role': 'member'})
    assert r.status_code == 200, r.text
    assert a.post('/api/admin/users', json={'username': 'nieuw', 'full_name': 'X Y', 'password': 'tijdelijk-123'}).status_code == 409
    n, ns = login('nieuw', 'tijdelijk-123')
    assert ns['user']['must_change_pw'] is True
    assert n.post('/api/me/password', json={'old_password': 'fout', 'new_password': 'eigen-wachtwoord-1'}).status_code == 400
    assert n.post('/api/me/password', json={'old_password': 'tijdelijk-123', 'new_password': 'kort'}).status_code == 400
    assert n.post('/api/me/password', json={'old_password': 'tijdelijk-123', 'new_password': 'eigen-wachtwoord-1'}).status_code == 200
    assert a.patch(f"/api/admin/users/{s['user']['id']}", json={'role': 'member'}).status_code == 400
    # admin resets a password -> sessions end, must change again
    assert a.patch(f"/api/admin/users/{r.json()['id']}", json={'password': 'nog-een-tijdelijk-1'}).status_code == 200
    assert n.get('/api/session').status_code == 401
    n, ns = login('nieuw', 'nog-een-tijdelijk-1')
    assert ns['user']['must_change_pw'] is True
    assert a.patch(f"/api/admin/users/{s['user']['id']}", json={'password': 'eigen-via-admin-1'}).status_code == 400
    # deactivate -> session dies immediately
    assert a.patch(f"/api/admin/users/{r.json()['id']}", json={'active': False}).status_code == 200
    assert n.get('/api/session').status_code == 401


# ------------------------------------------------------------------ tenants
def test_tenant_isolation(admin):
    a, s = admin
    cli.main(['add-domain', '--practice', 'anka', '--domain', 'agenda.praktijkanka.be'])
    os.environ['_'] = ''
    import contextlib, sys as _s
    _s.stdin = io.StringIO('anka-wachtwoord-1\n')
    with contextlib.redirect_stdout(io.StringIO()):
        cli.main(['create-user', '--practice', 'anka', '--username', 'ankaadmin', '--name', 'Anka Admin', '--admin', '--keep-password'])
    k, ks = login('ankaadmin', 'anka-wachtwoord-1', base=ANKA)
    # demo user cannot log in on anka, anka user cannot log in on demo
    assert client(ANKA).post('/api/auth/login', json={'username': 'demo-admin', 'password': 'demo'}).status_code == 400
    assert client().post('/api/auth/login', json={'username': 'ankaadmin', 'password': 'anka-wachtwoord-1'}).status_code == 400
    # a demo session cookie is worthless on the anka domain
    cookie = a.cookies.get('pp_session')
    x = client(ANKA); x.cookies.set('pp_session', cookie, domain='agenda.praktijkanka.be', path='/api')
    assert x.get('/api/session').status_code == 401
    # anka admin sees no demo data and cannot touch demo ids
    demo_b = a.get(f'/api/bookings?from={date.today()}&to={date.today() + timedelta(days=13)}').json()
    assert demo_b
    assert k.get(f'/api/bookings?from={date.today()}&to={date.today() + timedelta(days=13)}').json() == []
    assert k.delete(f"/api/bookings/{demo_b[0]['id']}").status_code == 404
    assert k.get('/api/requests?scope=open').json() == []
    assert k.get('/api/threads').json() == []
    assert len(k.get('/api/admin/users').json()) == 1


def test_rate_limit():
    c = client()
    for _ in range(5):
        assert c.post('/api/auth/login', json={'username': 'nobody', 'password': 'nope'}).status_code == 400
    assert c.post('/api/auth/login', json={'username': 'nobody', 'password': 'demo'}).status_code == 429


# ---------------------------------------------------------------- branding and tenants
def test_brand_unknown_host_gets_default():
    b = TestClient(app, base_url='http://nobody.example').get('/api/brand').json()
    assert b['known'] is False and b['name'] == 'Vision Team' and b['logo'].startswith('/api/brand/logo.png')
    r = TestClient(app, base_url='http://nobody.example').get('/api/brand/mark.png')
    assert r.status_code == 200 and r.headers['content-type'] == 'image/png'
    assert TestClient(app, base_url='http://nobody.example').get('/api/brand/../../etc/passwd').status_code == 404
    assert TestClient(app, base_url='http://nobody.example').get('/api/brand/secret.png').status_code == 404


def test_new_tenant_brand_and_admin(capsys):
    cli.main(['new-tenant', '--slug', 'linde', '--name', 'Groepspraktijk De Linde', '--short', 'De Linde',
              '--domain', 'linde.visionteam.be', '--color', '#7a3e8e', '--admin-user', 'Eva', '--admin-name', 'Eva Peeters',
              '--admin-email', 'eva@example.org'])
    out = capsys.readouterr().out
    pw = out.split('temporary password: ')[1].split()[0]
    base = 'http://linde.visionteam.be'
    b = client(base).get('/api/brand').json()
    assert b['known'] and b['short_name'] == 'De Linde' and b['theme']['--pri'] == '#7a3e8e' and not b['is_demo']
    m = client(base).get('/api/manifest.webmanifest')
    assert m.headers['content-type'].startswith('application/manifest+json') and m.json()['theme_color'] == '#7a3e8e'
    assert client(base).get('/api/brand/icon-512.png').status_code == 200
    c, s = login('eva', pw, base=base)
    assert s['user']['must_change_pw'] and s['user']['role'] == 'admin' and len(s['rooms']) == 3
    assert [o['start'] for o in s['blocks'][2]['options']] == ['16:00', '17:00']
    # running it again updates instead of duplicating
    cli.main(['new-tenant', '--slug', 'linde', '--name', 'Groepspraktijk De Linde', '--domain', 'agenda.delinde.be', '--admin-user', 'eva'])
    assert 'already exists' in capsys.readouterr().out
    assert db.one("SELECT COUNT(*) AS n FROM rooms r JOIN practices p ON p.id = r.practice_id WHERE p.slug = 'linde'")['n'] == 3
    assert client('http://agenda.delinde.be').get('/api/brand').json()['slug'] == 'linde'
    # other tenants' users cannot log in here
    assert client(base).post('/api/auth/login', json={'username': 'demo-admin', 'password': 'demo'}).status_code == 400


def test_demo_tenant_has_no_accounts(capsys):
    cli.main(['new-tenant', '--slug', 'vtdemo', '--name', 'Demo Groepspraktijk', '--domain', 'demo.visionteam.be',
              '--brand-dir', str(ROOT / 'brands/visionteam'), '--demo', '--admin-user', 'x'])
    assert 'temporary password' not in capsys.readouterr().out
    b = client('http://demo.visionteam.be').get('/api/brand').json()
    assert b['is_demo'] and b['theme']['headings'] == 'sans'


def test_migrate_is_idempotent(capsys):
    cli.main(['migrate'])
    assert 'up to date' in capsys.readouterr().out


# ---------------------------------------------------------------- sundays and documents
def test_sunday_is_open(psy):
    c, _ = psy
    d = date.today() + timedelta(days=(6 - date.today().weekday()) % 7 or 7)   # next Sunday
    assert d.isoweekday() == 7
    r = c.post('/api/bookings', json={'date': d.isoformat(), 'room_id': c.get('/api/session').json()['rooms'][1]['id'],
                                      'slot': 0, 'start': '08:00', 'end': '12:00', 'user_id': 0})
    assert r.status_code == 200, r.text
    assert all(7 in b['weekdays'] for b in c.get('/api/session').json()['blocks'])


PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'


@pytest.fixture(scope='module')
def docteam(capsys_module=None):
    import contextlib, io as _io
    buf = _io.StringIO()
    with contextlib.redirect_stdout(buf):
        cli.main(['new-tenant', '--slug', 'docs', '--name', 'Praktijk Docs', '--domain', 'docs.visionteam.be', '--color', '#1d6b66',
                  '--admin-user', 'boss', '--admin-name', 'Bo Baas'])
    pw = buf.getvalue().split('temporary password: ')[1].split()[0]
    base = 'http://docs.visionteam.be'
    a, _ = login('boss', pw, base=base)
    r = a.post('/api/admin/users', json={'username': 'mem', 'full_name': 'Mo Lid', 'role': 'member', 'password': 'lid-wachtwoord-1'})
    assert r.status_code == 200, r.text
    m, _ = login('mem', 'lid-wachtwoord-1', base=base)
    return a, m


def test_documents_flow(docteam):
    a, m = docteam
    f = m.post('/api/docs/folders', json={'name': 'Protocollen'}).json()
    sub = m.post('/api/docs/folders', json={'name': 'Intake', 'parent_id': f['id']}).json()
    t1 = m.post('/api/docs/tags', json={'name': 'Privacy'}).json()
    t2 = m.post('/api/docs/tags', json={'name': 'Formulier', 'color': '#2f4fa2'}).json()
    assert m.post('/api/docs/tags', json={'name': 'Privacy'}).status_code == 409
    r = m.post('/api/docs', data={'title': 'GDPR-afspraken', 'folder_id': str(sub['id']), 'tags': f"{t1['id']},{t2['id']},99999"},
               files={'file': ('gdpr.pdf', PDF, 'application/pdf')})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d['folder_id'] == sub['id'] and sorted(d['tags']) == sorted([t1['id'], t2['id']]) and d['ext'] == 'pdf'
    m.post('/api/docs', data={'tags': str(t2['id'])}, files={'file': ('lijst.csv', b'naam;tel\nA;1\n', 'text/csv')})
    # listing: root shows the folder, the subfolder shows the file with its path
    root = m.get('/api/docs').json()
    assert [x['name'] for x in root['folders']] == ['Protocollen'] and root['folders'][0]['count'] == 1 and len(root['docs']) == 1
    inner = m.get(f"/api/docs?folder={sub['id']}").json()
    assert [x['name'] for x in inner['path']] == ['Protocollen', 'Intake'] and inner['docs'][0]['title'] == 'GDPR-afspraken'
    # a tag shows its documents from every folder
    assert len(m.get(f"/api/docs?tag={t2['id']}").json()['docs']) == 2
    assert {t['name']: t['count'] for t in root['tags']} == {'Formulier': 2, 'Privacy': 1}
    # the file itself
    fr = m.get(d['url'])
    assert fr.status_code == 200 and fr.content == PDF and fr.headers['content-type'] == 'application/pdf'
    assert 'inline' in fr.headers['content-disposition']
    assert 'attachment' in m.get(d['url'] + '?download=1').headers['content-disposition']
    # edit tags and move to top level
    e = m.patch(f"/api/docs/{d['id']}", json={'tags': [t1['id']], 'move': True, 'folder_id': None}).json()
    assert e['tags'] == [t1['id']] and e['folder_id'] is None
    # private: a colleague, even an admin, sees nothing of it and cannot touch it
    other = a.get('/api/docs').json()
    assert other['docs'] == [] and other['folders'] == [] and other['tags'] == []
    assert a.get(f"/api/docs?folder={f['id']}").status_code == 404
    assert a.get(f"/api/docs?tag={t1['id']}").json()['docs'] == []
    assert a.get(d['url']).status_code == 404
    assert a.patch(f"/api/docs/{d['id']}", json={'title': 'x'}).status_code == 404
    assert a.delete(f"/api/docs/{d['id']}").status_code == 404
    assert a.delete(f"/api/docs/folders/{f['id']}").status_code == 404
    assert a.delete(f"/api/docs/tags/{t1['id']}").status_code == 404
    assert a.post('/api/docs/folders', json={'name': 'Mijn map', 'parent_id': f['id']}).status_code == 404
    up = a.post('/api/docs', data={'folder_id': str(f['id'])}, files={'file': ('a.txt', b'x', 'text/plain')})
    assert up.status_code == 404
    # the admin may use the same tag name for their own tags; their tags do not reach the member's documents
    at = a.post('/api/docs/tags', json={'name': 'Privacy'}).json()
    assert a.post('/api/docs', data={'tags': f"{at['id']},{t2['id']}"}, files={'file': ('b.txt', b'y', 'text/plain')}).json()['tags'] == [at['id']]
    assert [x['file_name'] for x in m.get(f"/api/docs?tag={t2['id']}").json()['docs']] == ['lijst.csv']
    # folder with content cannot be removed; the owner removes their own document
    assert m.delete(f"/api/docs/folders/{f['id']}").status_code == 409
    assert m.delete(f"/api/docs/{d['id']}").status_code == 200
    assert m.get(d['url']).status_code == 404


def test_documents_rejects_bad_files(docteam):
    _, m = docteam
    up = lambda name, raw: m.post('/api/docs', files={'file': (name, raw, 'application/octet-stream')})
    assert up('script.html', b'<script>alert(1)</script>').status_code == 415
    assert up('page.svg', b'<svg/>').status_code == 415
    assert up('fake.pdf', b'MZ\x90\x00 not a pdf').status_code == 415
    assert up('leeg.pdf', b'').status_code == 400
    big = b'%PDF-' + b'0' * (15 * 1024 * 1024)
    assert up('groot.pdf', big).status_code == 413
    ok = up('notitie.txt', 'Afspraken team\n'.encode())
    assert ok.status_code == 200
    # an attachment for text, with a sandbox so the browser never runs it as a page
    fr = m.get(ok.json()['url'])
    assert 'attachment' in fr.headers['content-disposition'] and 'sandbox' in fr.headers['content-security-policy']


def test_documents_isolated_and_demo_read_only(docteam, admin):
    _, m = docteam
    did = m.post('/api/docs', files={'file': ('a.txt', b'x', 'text/plain')}).json()['id']
    demo, _ = admin                       # logged in on the demo practice of the test data
    assert demo.get(f'/api/docs/{did}/file').status_code == 404
    assert demo.get('/api/docs').status_code == 200
    assert demo.post('/api/docs/folders', json={'name': 'X'}).status_code == 403
    assert demo.post('/api/docs/tags', json={'name': 'X'}).status_code == 403
    assert demo.post('/api/docs', files={'file': ('a.txt', b'x', 'text/plain')}).status_code == 403
    assert client('http://docs.visionteam.be').get('/api/docs').status_code == 401


def test_own_colour(camille):
    c, s = camille
    pal = s['palette']
    assert len(pal) == 12
    assert c.put('/api/me/color', json={'color': pal[3]}).json()['color'] == pal[3]
    assert c.get('/api/session').json()['user']['color'] == pal[3]
    assert c.put('/api/me/color', json={'color': '#ff00ff'}).status_code == 400


# ---------------------------------------------------------------- website form routing
def test_intake_routing_file(tmp_path, capsys, monkeypatch, docteam):
    import json as _json
    from app import routing, settings as st
    monkeypatch.setattr(st, 'INTAKE_ROUTING_DIR', tmp_path)
    (tmp_path / 'docs.json').write_text(_json.dumps({'psychologists': {'Mo Lid': 'mem', 'Oud Lid': 'weg'}}))
    cli.main(['source-key', '--practice', 'docs', '--code', 'site'])
    key = capsys.readouterr().out.strip().splitlines()[-1]
    base = 'http://docs.visionteam.be'
    send = lambda **kw: TestClient(app, base_url=base).post('/api/intake/site', headers={'X-Api-Key': key},
                                                           json={'full_name': 'Test Persoon', 'email': 't@example.org', **kw})
    a, m = docteam
    # a chosen psychologist gets it directly ("Mõ  lid" matches "Mo Lid": accents, case and spaces do not matter)
    r = send(psychologist='Mõ  lid', message='Graag een afspraak')
    assert r.status_code == 200 and r.json()['assigned'] is True
    mine = m.get('/api/requests?scope=mine').json()
    assert mine[0]['full_name'] == 'Test Persoon' and mine[0]['status'] == 'toegewezen'
    assert all(q['id'] != r.json()['id'] for q in a.get('/api/requests?scope=open').json())
    # no preference: open for everyone
    r2 = send(psychologist='Geen voorkeur')
    assert r2.json()['assigned'] is False
    assert any(q['id'] == r2.json()['id'] for q in a.get('/api/requests?scope=open').json())
    # a name the file does not know (or a user that does not exist): open, and the choice is kept in the message
    r3 = send(psychologist='Oud Lid', message='Hallo')
    assert r3.json()['assigned'] is False
    q = next(q for q in m.get('/api/requests?scope=open').json() if q['id'] == r3.json()['id'])
    assert q['message'].startswith('Gekozen psycholoog op de website: Oud Lid')
    # the file is re-read when it changes
    (tmp_path / 'docs.json').write_text(_json.dumps({'psychologists': {'Oud Lid': 'mem'}}))
    import os as _os, time as _time
    _os.utime(tmp_path / 'docs.json', (_time.time() + 5, _time.time() + 5))
    assert send(psychologist='Oud Lid').json()['assigned'] is True
    # the check command
    cli.main(['intake-routing', '--practice', 'docs'])
    out = capsys.readouterr().out
    assert 'ok         Oud Lid' in out and 'boss' in out
