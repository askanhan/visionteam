"""Public branding per practice (no login needed): name, colours, logo, icons and the PWA manifest.

The web app is one build for every practice. On start it asks /api/brand which practice belongs to
the domain in the address bar and paints itself in that practice's colours and logo."""
import hashlib, json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from . import db, settings
from .brandgen import DEFAULT_DIR, FILES, clean_theme
from .security import host_of

router = APIRouter(prefix='/api')

DEFAULT = {'name': 'Vision Team', 'short_name': 'Vision Team', 'slug': '', 'is_demo': False, 'known': False,
           'theme': {}, 'description': 'Agenda, aanmeldingen en teamchat voor therapiepraktijken.'}


def practice_for(request: Request):
    return db.one("""SELECT p.* FROM practice_domains d JOIN practices p ON p.id = d.practice_id
                     WHERE d.domain = :h AND p.active = 1""", h=host_of(request))


def asset_path(slug: str, name: str):
    if slug:
        p = settings.BRAND_DIR / slug / name
        if p.is_file():
            return p
    return DEFAULT_DIR / name


def asset_version(slug: str) -> str:
    """Changes whenever an asset file changes, so browsers fetch the new logo."""
    h = hashlib.sha1()
    for f in FILES:
        p = asset_path(slug, f)
        st = p.stat()
        h.update(f'{p}{st.st_mtime_ns}{st.st_size}'.encode())
    return h.hexdigest()[:10]


def brand_of(p) -> dict:
    if not p:
        b = dict(DEFAULT)
    else:
        try:
            theme = clean_theme(json.loads(p['theme_json'] or '{}'))
        except (ValueError, TypeError):
            theme = {}
        b = {'name': p['name'], 'short_name': p['short_name'], 'slug': p['slug'], 'is_demo': bool(p['is_demo']),
             'known': True, 'theme': theme, 'description': f"Agenda, aanmeldingen en teamchat van {p['name']}."}
    v = asset_version(b['slug'])
    b.update({'v': v, 'logo': f'/api/brand/logo.png?v={v}', 'mark': f'/api/brand/mark.png?v={v}',
              'theme_color': b['theme'].get('--pri', '#2f4fa2'), 'background': b['theme'].get('--bg', '#f4f6fb')})
    return b


@router.get('/brand')
def brand(request: Request):
    return brand_of(practice_for(request))


@router.get('/brand/{name}')
def brand_file(name: str, request: Request):
    if name not in FILES:
        raise HTTPException(404, 'Niet gevonden.')
    p = practice_for(request)
    return FileResponse(asset_path(p['slug'] if p else '', name), media_type='image/png',
                        headers={'Cache-Control': 'public, max-age=86400'})


@router.get('/manifest.webmanifest')
def manifest(request: Request):
    b = brand_of(practice_for(request))
    v = b['v']
    icon = lambda f, size, purpose='any': {'src': f'/api/brand/{f}?v={v}', 'sizes': size, 'type': 'image/png', 'purpose': purpose}
    m = {
        'name': b['short_name'], 'short_name': b['short_name'][:24], 'description': b['description'],
        'lang': 'nl', 'id': '/', 'start_url': '/#agenda', 'scope': '/', 'display': 'standalone', 'orientation': 'portrait',
        'background_color': b['background'], 'theme_color': b['theme_color'],
        'icons': [icon('icon-192.png', '192x192'), icon('icon-512.png', '512x512'), icon('maskable-512.png', '512x512', 'maskable')],
        'shortcuts': [{'name': 'Aanmeldingen', 'url': '/#aanmeldingen', 'icons': [icon('icon-192.png', '192x192')]},
                      {'name': 'Chat', 'url': '/#chat', 'icons': [icon('icon-192.png', '192x192')]}],
    }
    return JSONResponse(m, media_type='application/manifest+json', headers={'Cache-Control': 'no-cache'})
