"""Server-side admin commands (run as: sudo -u www-data /opt/visionteam/venv/bin/python -m app.cli ...).

  python -m app.cli migrate                                           (apply new files in sql/, safe to repeat)
  python -m app.cli new-tenant --slug anka --name "Groepspraktijk Anka" --short "Praktijk Anka" --domain anka.visionteam.be \
        --brand-dir ../brands/anka --admin-user askan --admin-name "Askan" --admin-email a@x.be
  python -m app.cli brand --slug anka --color "#1d6b66"               (change colours / regenerate logo)
  python -m app.cli tenants                                           (list practices and domains)
  python -m app.cli intake-routing --practice anka                    (check /etc/visionteam/intake/anka.json against the team)
  python -m app.cli create-user --practice anka --username gokce --name "Gökçe Kumral" --email g@x.be --admin
  python -m app.cli set-password --practice anka --username gokce
  python -m app.cli source-key --practice anka --code site          (prints a new API key for a website / phone agent)
  python -m app.cli add-domain --practice anka --domain agenda.praktijkanka.be
  python -m app.cli vapid --out /etc/visionteam/vapid_private.pem       (web push keys)
  python -m app.cli cleanup                                           (cron: expired sessions, old attempts, GDPR retention)
"""
import argparse, getpass, json, re, secrets, sys
from pathlib import Path

from . import brandgen, db, routing, settings
from .routes import initials_of
from .security import hash_pw, sha256


def practice(slug):
    p = db.one('SELECT * FROM practices WHERE slug = :s', s=slug)
    if not p:
        sys.exit(f'Practice "{slug}" not found.')
    return p


def ask_password(confirm=True):
    pw = sys.stdin.readline().rstrip('\n') if not sys.stdin.isatty() else getpass.getpass('Wachtwoord (min. 10 tekens): ')
    if len(pw) < 10:
        sys.exit('Minstens 10 tekens.')
    if confirm and sys.stdin.isatty() and getpass.getpass('Herhaal: ') != pw:
        sys.exit('Niet gelijk.')
    return pw


# ---------------------------------------------------------------- migrations
def _statements(sql: str):
    """Split a migration file into statements (no ';' inside strings in our files)."""
    body = '\n'.join(l for l in sql.splitlines() if not l.strip().startswith('--'))
    return [s.strip() for s in re.split(r';\s*(?:\n|$)', body) if s.strip()]


def migrate():
    db.run("""CREATE TABLE IF NOT EXISTS schema_migrations (
                name VARCHAR(120) PRIMARY KEY, applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP) ENGINE=InnoDB""")
    done = {r['name'] for r in db.rows('SELECT name FROM schema_migrations')}
    if not done and db.one("SELECT 1 AS x FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name = 'practices'"):
        # database created earlier by hand from schema.sql: count the base schema as applied
        db.run("INSERT INTO schema_migrations (name) VALUES ('001_schema.sql')")
        done.add('001_schema.sql')
        print('existing database found: 001_schema.sql marked as applied')
    n = 0
    for f in sorted(settings.SQL_DIR.glob('[0-9][0-9][0-9]_*.sql')):
        if f.name in done:
            continue
        with db.engine.begin() as c:
            for st in _statements(f.read_text()):
                c.exec_driver_sql(st.replace('%', '%%'))
            c.exec_driver_sql('INSERT INTO schema_migrations (name) VALUES (%s)', (f.name,))
        print(f'applied {f.name}')
        n += 1
    print('database up to date' if not n else f'{n} migration(s) applied')


# ---------------------------------------------------------------- tenants
def _theme(a, current=None):
    theme = dict(current or {})
    if getattr(a, 'brand_dir', None):
        theme.update(brandgen.load_theme_file(Path(a.brand_dir) / 'theme.json'))
    if a.color:
        keep = {k: v for k, v in theme.items() if k in ('headings', 'mark')}
        theme = {**brandgen.palette(a.color, a.accent), 'headings': 'sans', 'mark': 'square', **keep}
    return brandgen.clean_theme(theme) or {**brandgen.palette('#2f4fa2'), 'headings': 'sans', 'mark': 'square'}


def _letters(name):
    words = [w for w in re.split(r'\s+', re.sub(r'(?i)\b(groeps)?praktijk\b|\bcabinet\b|\bcentrum\b', '', name)) if w]
    return ''.join(w[0] for w in words[:2]).upper() or name[:1].upper()


def install_brand(slug, a, theme, title, fresh=False):
    dest = settings.BRAND_DIR / slug
    if fresh and dest.exists():
        for f in dest.glob('*.png'):
            f.unlink()
    brandgen.install(dest, src=Path(a.brand_dir) if getattr(a, 'brand_dir', None) else None,
                     letters=a.letters or _letters(title), title=title, subtitle=a.subtitle or '', theme=theme)
    print(f'brand assets in {dest}')


def new_tenant(a):
    p = db.one('SELECT * FROM practices WHERE slug = :s', s=a.slug)
    short = a.short or a.name
    if p:
        theme = _theme(a, json.loads(p['theme_json'] or '{}'))
        db.run('UPDATE practices SET name = :n, short_name = :sn, theme_json = :t, color_primary = :c, is_demo = :d, active = 1 WHERE id = :id',
               n=a.name, sn=short, t=json.dumps(theme), c=theme['--pri'], d=1 if a.demo else p['is_demo'], id=p['id'])
        pid = p['id']
        print(f'practice "{a.slug}" exists: updated')
    else:
        theme = _theme(a)
        pid = db.run("""INSERT INTO practices (slug, name, short_name, color_primary, color_accent, theme_json, notify_email, is_demo, plan)
                        VALUES (:s, :n, :sn, :c, :ac, :t, :e, :d, :pl)""",
                     s=a.slug, n=a.name, sn=short, c=theme['--pri'], ac=theme['--acc'], t=json.dumps(theme),
                     e=a.admin_email, d=1 if a.demo else 0, pl='trial' if a.demo else 'basic')
        rooms = [r.strip() for r in a.rooms.split(',') if r.strip()]
        for i, r in enumerate(rooms, 1):
            db.run('INSERT INTO rooms (practice_id, name, sort_order) VALUES (:p, :n, :o)', p=pid, n=r, o=i)
        blocks = [(0, 'Ochtend', '08:00', '12:00', 1), (1, 'Namiddag', '12:00', '16:00', 1)]
        for j, ev in enumerate(a.evening.split(',')):
            s, e = [f'{int(x):02d}:00' for x in ev.strip().split('-')]
            blocks.append((2, 'Avond', s, e, 1 if j == 0 else 0))
        for b in blocks:
            db.run("""INSERT INTO time_blocks (practice_id, slot_index, label, start_time, end_time, is_default)
                      VALUES (:p, :i, :l, :s, :e, :d)""", p=pid, i=b[0], l=b[1], s=b[2], e=b[3], d=b[4])
        for code, label, kind in (('site', 'Website', 'website'), ('phone', 'Telefoon', 'phone'), ('manual', 'Manueel', 'manual')):
            db.run('INSERT INTO request_sources (practice_id, code, label, kind) VALUES (:p, :c, :l, :k)', p=pid, c=code, l=label, k=kind)
        print(f'practice "{a.slug}" created (id {pid}): {len(rooms)} rooms, blocks 8-12 / 12-16 / {a.evening}')
    for d in a.domain:
        db.run('INSERT INTO practice_domains (domain, practice_id) VALUES (:d, :p) ON DUPLICATE KEY UPDATE practice_id = :p',
               d=d.lower(), p=pid)
        print(f'domain {d.lower()} -> {a.slug}')
    install_brand(a.slug, a, theme, a.name if len(a.name) <= 22 else short, fresh=bool(a.color or a.brand_dir))
    if a.admin_user and not a.demo:
        if db.one('SELECT id FROM users WHERE practice_id = :p AND username = :u', p=pid, u=a.admin_user.lower()):
            print(f'admin {a.admin_user} already exists')
        else:
            pw = secrets.token_urlsafe(9)
            uid = db.run("""INSERT INTO users (practice_id, username, password_hash, must_change_pw, full_name, initials, color, email, role, ical_token)
                            VALUES (:p, :u, :h, 1, :n, :i, :c, :e, 'admin', :t)""",
                         p=pid, u=a.admin_user.lower(), h=hash_pw(pw), n=a.admin_name or a.admin_user, i=initials_of(a.admin_name or a.admin_user),
                         c=theme['--pri'], e=a.admin_email, t=secrets.token_hex(20))
            db.run('INSERT IGNORE INTO notification_prefs (user_id) VALUES (:u)', u=uid)
            print(f'\nADMIN  username: {a.admin_user.lower()}   temporary password: {pw}\n'
                  '       (shown once; the app asks for a new password at first login)')


def tenants():
    for p in db.rows("""SELECT p.slug, p.name, p.is_demo, p.active, GROUP_CONCAT(d.domain ORDER BY d.domain) AS domains,
                               (SELECT COUNT(*) FROM users u WHERE u.practice_id = p.id AND u.active = 1) AS users
                        FROM practices p LEFT JOIN practice_domains d ON d.practice_id = p.id GROUP BY p.id ORDER BY p.slug"""):
        flags = ('demo ' if p['is_demo'] else '') + ('' if p['active'] else 'INACTIVE')
        print(f"{p['slug']:<14} {p['name']:<32} users={p['users']:<3} {flags:<9} {p['domains'] or '-'}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python -m app.cli')
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('create-user'); c.add_argument('--practice', required=True); c.add_argument('--username', required=True)
    c.add_argument('--name', required=True); c.add_argument('--email'); c.add_argument('--admin', action='store_true')
    c.add_argument('--color', default='#1d6b66'); c.add_argument('--keep-password', action='store_true', help='do not force change at first login')
    s = sub.add_parser('set-password'); s.add_argument('--practice', required=True); s.add_argument('--username', required=True)
    k = sub.add_parser('source-key'); k.add_argument('--practice', required=True); k.add_argument('--code', required=True)
    d = sub.add_parser('add-domain'); d.add_argument('--practice', required=True); d.add_argument('--domain', required=True)
    v = sub.add_parser('vapid'); v.add_argument('--out', required=True)
    sub.add_parser('cleanup')
    sub.add_parser('migrate')
    sub.add_parser('tenants')
    ir = sub.add_parser('intake-routing', help='check the website-name -> user file of a practice'); ir.add_argument('--practice', required=True)
    n = sub.add_parser('new-tenant', help='create or update a practice')
    n.add_argument('--slug', required=True, help='short id, a-z0-9-, e.g. anka')
    n.add_argument('--name', required=True); n.add_argument('--short')
    n.add_argument('--domain', action='append', default=[], help='repeatable')
    n.add_argument('--brand-dir', help='folder with theme.json and/or logo.png, mark.png, icons')
    n.add_argument('--color', help='main colour #rrggbb (palette is derived from it)'); n.add_argument('--accent')
    n.add_argument('--letters', help='letters on a generated mark (default: initials)'); n.add_argument('--subtitle', default='')
    n.add_argument('--rooms', default='Kamer 1,Kamer 2,Kamer 3'); n.add_argument('--evening', default='16-20,17-21')
    n.add_argument('--demo', action='store_true', help='sales demo: runs in the browser with voorbeelddata, no accounts')
    n.add_argument('--admin-user'); n.add_argument('--admin-name'); n.add_argument('--admin-email')
    b = sub.add_parser('brand', help='change colours / logo of a practice')
    b.add_argument('--slug', required=True); b.add_argument('--brand-dir'); b.add_argument('--color'); b.add_argument('--accent')
    b.add_argument('--letters'); b.add_argument('--subtitle', default='')
    a = ap.parse_args(argv)

    if hasattr(a, 'slug') and not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,40}', a.slug):
        sys.exit('slug: a-z, 0-9 en -')
    if a.cmd == 'new-tenant':
        for d in a.domain:
            if not re.fullmatch(r'[a-z0-9.-]+\.[a-z]{2,}', d.lower()):
                sys.exit(f'ongeldig domein: {d}')
    if a.cmd == 'migrate':
        migrate()
    elif a.cmd == 'tenants':
        tenants()
    elif a.cmd == 'intake-routing':
        p = practice(a.practice)
        f = routing.path_for(p['slug'])
        if not f.is_file():
            sys.exit(f'{f} does not exist: aanmeldingen with a chosen psychologist stay open for everyone.')
        try:
            raw = json.loads(f.read_text(encoding='utf-8'))['psychologists']
        except (ValueError, KeyError) as e:
            sys.exit(f'{f} is not valid ({e}). Check the commas and quotes.')
        users = {u['username']: u for u in db.rows('SELECT username, full_name, active FROM users WHERE practice_id = :p', p=p['id'])}
        bad_n = 0
        print(f'{f}:')
        for name, un in raw.items():
            u = users.get(str(un).lower())
            if not u:
                bad_n += 1; print(f'  NOT FOUND  {name:<28} -> {un}   (no such user in {a.practice})')
            elif not u['active']:
                bad_n += 1; print(f'  INACTIVE   {name:<28} -> {un}   ({u["full_name"]} is deactivated)')
            else:
                print(f'  ok         {name:<28} -> {un}   ({u["full_name"]})')
        linked = {str(v).lower() for v in raw.values()}
        rest = [u for u in users.values() if u['active'] and u['username'] not in linked]
        if rest:
            print('  not on the website list: ' + ', '.join(f"{u['username']} ({u['full_name']})" for u in rest))
        print('all good' if not bad_n else f'{bad_n} line(s) to fix; until then those aanmeldingen stay open for everyone')
    elif a.cmd == 'new-tenant':
        new_tenant(a)
    elif a.cmd == 'brand':
        p = practice(a.slug)
        theme = _theme(a, json.loads(p['theme_json'] or '{}'))
        db.run('UPDATE practices SET theme_json = :t, color_primary = :c WHERE id = :id', t=json.dumps(theme), c=theme['--pri'], id=p['id'])
        install_brand(a.slug, a, theme, p['name'] if len(p['name']) <= 22 else p['short_name'], fresh=True)
    elif a.cmd == 'create-user':
        p = practice(a.practice)
        pw = ask_password()
        uid = db.run("""INSERT INTO users (practice_id, username, password_hash, must_change_pw, full_name, initials, color, email, role, ical_token)
                        VALUES (:p, :u, :h, :m, :n, :i, :c, :e, :r, :t)""",
                     p=p['id'], u=a.username.lower(), h=hash_pw(pw), m=0 if a.keep_password else 1, n=a.name, i=initials_of(a.name),
                     c=a.color, e=a.email, r='admin' if a.admin else 'member', t=secrets.token_hex(20))
        db.run('INSERT IGNORE INTO notification_prefs (user_id) VALUES (:u)', u=uid)
        print(f'User {a.username} created (id {uid}, {"admin" if a.admin else "member"}).')
    elif a.cmd == 'set-password':
        p = practice(a.practice)
        n = db.run('UPDATE users SET password_hash = :h, must_change_pw = 1 WHERE practice_id = :p AND username = :u',
                   h=hash_pw(ask_password()), p=p['id'], u=a.username.lower())
        db.run('DELETE s FROM sessions s JOIN users u ON u.id = s.user_id WHERE u.practice_id = :p AND u.username = :u', p=p['id'], u=a.username.lower())
        print('Password set; user must choose a new one at next login.' if n else 'User not found.')
    elif a.cmd == 'source-key':
        p = practice(a.practice)
        key = secrets.token_urlsafe(32)
        n = db.run('UPDATE request_sources SET api_key_hash = :h WHERE practice_id = :p AND code = :c', h=sha256(key), p=p['id'], c=a.code)
        if not n:
            sys.exit('Source not found.')
        print(f'API key for {a.practice}/{a.code} (shown once, store it in the website/agent config):\n{key}')
    elif a.cmd == 'add-domain':
        p = practice(a.practice)
        db.run('INSERT INTO practice_domains (domain, practice_id) VALUES (:d, :p) ON DUPLICATE KEY UPDATE practice_id = :p',
               d=a.domain.lower(), p=p['id'])
        print('ok')
    elif a.cmd == 'vapid':
        from py_vapid import Vapid01
        from cryptography.hazmat.primitives import serialization
        import base64, os
        vk = Vapid01(); vk.generate_keys(); vk.save_key(a.out); os.chmod(a.out, 0o600)
        raw = vk.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        print('Add to .env:\nVAPID_PRIVATE_KEY_FILE=' + a.out + '\nVAPID_PUBLIC_KEY=' + base64.urlsafe_b64encode(raw).decode().rstrip('='))
    elif a.cmd == 'cleanup':
        s = db.run('DELETE FROM sessions WHERE expires_at < UTC_TIMESTAMP()')
        l = db.run('DELETE FROM login_attempts WHERE created_at < UTC_TIMESTAMP() - INTERVAL 30 DAY')
        r = db.run("""DELETE r FROM intake_requests r JOIN practices p ON p.id = r.practice_id
                      WHERE r.status = 'afgesloten' AND r.closed_at < UTC_TIMESTAMP() - INTERVAL p.intake_retention_days DAY""")
        print(f'cleanup: {s} sessions, {l} login attempts, {r} closed aanmeldingen removed')


if __name__ == '__main__':
    main()
