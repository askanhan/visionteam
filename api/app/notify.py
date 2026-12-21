"""Push and e-mail notifications. They never contain client details or message text:
only that something happened, with a link to open the app."""
import json, logging, smtplib, ssl, time
from email.message import EmailMessage
from email.utils import formataddr, parseaddr

from . import db, settings

log = logging.getLogger('visionteam.notify')
_mail_throttle: dict = {}


def _push_one(sub, payload):
    from pywebpush import webpush, WebPushException
    try:
        webpush(subscription_info={'endpoint': sub['endpoint'], 'keys': {'p256dh': sub['p256dh'], 'auth': sub['auth']}},
                data=json.dumps(payload), vapid_private_key=settings.VAPID_PRIVATE_KEY_FILE,
                vapid_claims={'sub': settings.VAPID_SUBJECT}, ttl=3600)
    except WebPushException as e:
        code = getattr(e.response, 'status_code', None)
        if code in (404, 410):
            db.run('DELETE FROM push_subscriptions WHERE id = :i', i=sub['id'])
        else:
            log.warning('push failed: %s', code)
    except Exception as e:  # never break the request flow
        log.warning('push error: %s', e)


def push(user_ids, title, body, url, tag=None):
    if not (settings.VAPID_PRIVATE_KEY_FILE and user_ids):
        return
    subs = db.rows(f"""SELECT s.* FROM push_subscriptions s JOIN notification_prefs n ON n.user_id = s.user_id
                       WHERE n.push_enabled = 1 AND s.user_id IN ({','.join(str(int(u)) for u in user_ids)})""")
    for s in subs:
        _push_one(s, {'title': title, 'body': body, 'url': url, 'tag': tag})


def email(to_addrs, subject, text):
    to_addrs = [a for a in to_addrs if a and '@' in a]
    if not (settings.SMTP_HOST and settings.SMTP_FROM and to_addrs):
        return
    msg = EmailMessage()
    name, addr = parseaddr(settings.SMTP_FROM)
    msg['From'] = formataddr((name, addr))
    msg['To'] = addr                     # recipients in Bcc, nobody sees the others
    msg['Bcc'] = ', '.join(to_addrs)
    msg['Subject'] = subject
    msg.set_content(text)
    try:
        if settings.SMTP_SSL:
            s = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, context=ssl.create_default_context(), timeout=15)
        else:
            s = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15)
            s.starttls(context=ssl.create_default_context())
        if settings.SMTP_USER:
            s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        s.send_message(msg)
        s.quit()
    except Exception as e:
        log.warning('mail error: %s', e)


def mail_allowed(key, minutes=15) -> bool:
    now = time.monotonic()
    if now - _mail_throttle.get(key, -1e9) < minutes * 60:
        return False
    _mail_throttle[key] = now
    return True
