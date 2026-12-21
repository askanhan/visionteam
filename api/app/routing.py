"""Which colleague gets an aanmelding, per practice, from one small file the team can edit.

The file is INTAKE_ROUTING_DIR/<practice slug>.json (default /etc/visionteam/intake/anka.json):

    {
      "psychologists": {
        "Gokce Kumral": "gokce",
        "Esra Yildirim": "esra"
      }
    }

Left: the name exactly as the website's form sends it (accents, capitals and spaces do not matter).
Right: the username in Vision Team. The file is read again whenever it changes: no restart needed.
A name that is not in the file, or "no preference", leaves the aanmelding open for everyone."""
import json, logging, re, unicodedata
from pathlib import Path

from . import settings

log = logging.getLogger('visionteam.routing')
_cache: dict[str, tuple[float, dict]] = {}
NO_PREFERENCE = {'', 'geenvoorkeur', 'maaktnietuit', 'nopreference', 'pasdepreference', 'tercihyok', 'selecteerpsycholoog',
                 'selecteereenpsycholoog', 'iedereen', 'om het even'}


def norm(name: str) -> str:
    s = unicodedata.normalize('NFKD', name or '').encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '', s)


def path_for(slug: str) -> Path:
    return Path(settings.INTAKE_ROUTING_DIR) / f'{slug}.json'


def table(slug: str) -> dict[str, str]:
    """{normalised website name: username}; empty when the practice has no file."""
    p = path_for(slug)
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return {}
    hit = _cache.get(slug)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        raw = json.loads(p.read_text(encoding='utf-8'))
        t = {norm(k): str(v).strip().lower() for k, v in (raw.get('psychologists') or {}).items() if norm(k) and str(v).strip()}
    except (OSError, ValueError, AttributeError) as e:
        log.error('routing file %s cannot be read: %s', p, e)
        t = hit[1] if hit else {}
    _cache[slug] = (mtime, t)
    return t


def username_for(slug: str, website_name: str | None) -> tuple[str | None, bool]:
    """(username or None, chosen) where chosen says the visitor picked someone."""
    n = norm(website_name or '')
    if n in {norm(x) for x in NO_PREFERENCE}:
        return None, False
    u = table(slug).get(n)
    if not u:
        log.warning('aanmelding for "%s" (%s): name not in %s', website_name, slug, path_for(slug))
    return u, True
