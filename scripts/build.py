#!/usr/bin/env python3
"""Build the static files into build/ (one build for every practice).

    python3 scripts/build.py      -> build/web/      (the app, copied to every practice's web root)
                                     build/landing/  (visionteam.be home page)

Every build gets a new version string so phones pick up the update (service worker + ?v=)."""
import shutil, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def build():
    v = time.strftime('v%Y%m%d%H%M%S')
    out = ROOT / 'build'
    if out.exists():
        shutil.rmtree(out)
    web = out / 'web'
    shutil.copytree(ROOT / 'web', web)
    for f in ('index.html', 'sw.js'):
        p = web / f
        t = p.read_text().replace('{{V}}', v)
        assert '{{' not in t, f'unreplaced placeholder in {f}'
        p.write_text(t)
    land = out / 'landing'
    shutil.copytree(ROOT / 'landing', land)
    (land / 'img').mkdir(exist_ok=True)
    (land / 'fonts').mkdir(exist_ok=True)
    for f in ('logo.png', 'favicon.png'):
        shutil.copyfile(ROOT / 'brands/visionteam' / f, land / 'img' / f)
    for w in ('400', '700', '800'):
        shutil.copyfile(ROOT / f'web/fonts/nunito-latin-{w}-normal.woff2', land / f'fonts/nunito-latin-{w}-normal.woff2')
    (out / 'VERSION').write_text(v + '\n')
    print(f'built build/web and build/landing ({v})')


if __name__ == '__main__':
    build()
