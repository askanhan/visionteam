"""Brand assets per practice: colour palette, generated logo/mark and app icons.

A practice's assets live in BRAND_DIR/<slug>/ (logo.png, mark.png, icon-192.png, icon-512.png,
maskable-512.png, apple-touch-icon.png, favicon.png). Missing files fall back to the default
Vision Team set in app/brand_default/."""
import colorsys, json, shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONTS = Path(__file__).parent / 'fonts'
DEFAULT_DIR = Path(__file__).parent / 'brand_default'
FILES = ('logo.png', 'mark.png', 'icon-192.png', 'icon-512.png', 'maskable-512.png', 'apple-touch-icon.png', 'favicon.png')
THEME_KEYS = ('--pri', '--pri-d', '--mint', '--tint', '--bg', '--ink', '--mute', '--line', '--acc', '--acc-t')


def _rgb(h):
    h = h.lstrip('#')
    if len(h) != 6:
        raise ValueError(f'kleur moet #rrggbb zijn: {h}')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(c):
    return '#%02x%02x%02x' % tuple(max(0, min(255, round(v))) for v in c)


def _mix(a, b, t):
    """t=0 -> a, t=1 -> b"""
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _shade(c, lightness_factor):
    h, l, s = colorsys.rgb_to_hls(*(v / 255 for v in c))
    return tuple(round(v * 255) for v in colorsys.hls_to_rgb(h, max(0, min(1, l * lightness_factor)), s))


def palette(primary: str, accent: str | None = None) -> dict:
    """Full set of CSS variables from one brand colour (and an optional accent)."""
    p = _rgb(primary)
    a = _rgb(accent) if accent else (217, 96, 74)
    white, ink = (255, 255, 255), _shade(p, 0.42)
    return {
        '--pri': _hex(p), '--pri-d': _hex(_shade(p, 0.78)), '--mint': _hex(_mix(p, white, 0.55)),
        '--tint': _hex(_mix(p, white, 0.88)), '--bg': _hex(_mix(p, white, 0.95)), '--ink': _hex(_mix(ink, (30, 30, 30), 0.35)),
        '--mute': _hex(_mix(p, (110, 115, 120), 0.7)), '--line': _hex(_mix(p, white, 0.82)),
        '--acc': _hex(a), '--acc-t': _hex(_mix(a, white, 0.88)),
    }


def clean_theme(theme: dict) -> dict:
    out = {}
    for k, v in (theme or {}).items():
        if k in THEME_KEYS:
            _rgb(v)
            out[k] = v.lower()
        elif k in ('headings', 'mark'):
            out[k] = str(v)
    return out


def _font(size, bold=False):
    return ImageFont.truetype(str(FONTS / ('Nunito-Bold.ttf' if bold else 'Nunito-ExtraBold.ttf')), size)


def make_mark(letters: str, color: str, accent: str | None = None, size: int = 512) -> Image.Image:
    """Rounded square in the brand colour with 1-2 white letters and an accent dot."""
    s = size * 4
    im = Image.new('RGBA', (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    top, bot = _rgb(color), _shade(_rgb(color), 0.85)
    for y in range(s):  # subtle vertical gradient
        d.line([(0, y), (s, y)], fill=_mix(top, bot, y / s) + (255,))
    mask = Image.new('L', (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.22), fill=255)
    im.putalpha(mask)
    d = ImageDraw.Draw(im)
    letters = (letters or '?')[:2]
    f = _font(int(s * (0.62 if len(letters) == 1 else 0.46)))
    bb = d.textbbox((0, 0), letters, font=f, anchor='ls')
    w = bb[2] - bb[0]
    x, base = (s - w) / 2 - bb[0] - s * 0.03, s * 0.66
    d.text((x, base), letters, font=f, fill='white', anchor='ls')
    r = s * 0.075
    cx, cy = x + bb[2] + r * 0.9, s * 0.27
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=_rgb(accent or '#f5a25d') + (255,))
    return im.resize((size, size), Image.LANCZOS)


def make_logo(mark: Image.Image, title: str, subtitle: str, ink: str, mute: str) -> Image.Image:
    """Horizontal logo: mark + title + small subtitle, transparent background, 240 px high."""
    h = 240 * 2
    ft, fs = _font(int(h * 0.42)), _font(int(h * 0.17), bold=True)
    probe = ImageDraw.Draw(Image.new('RGBA', (10, 10)))
    tw = probe.textlength(title, font=ft)
    sw = probe.textlength(subtitle, font=fs) if subtitle else 0
    m = mark.resize((int(h * 0.92), int(h * 0.92)), Image.LANCZOS)
    pad = int(h * 0.04)
    gap = int(h * 0.2)
    w = int(pad + m.width + gap + max(tw, sw) + pad * 2)
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    im.alpha_composite(m, (pad, (h - m.height) // 2))
    d = ImageDraw.Draw(im)
    x = pad + m.width + gap
    d.text((x, h * (0.58 if subtitle else 0.66)), title, font=ft, fill=_rgb(ink), anchor='ls')
    if subtitle:
        d.text((x + 4, h * 0.86), subtitle, font=fs, fill=_rgb(mute), anchor='ls')
    return im.resize((w // 2, h // 2), Image.LANCZOS)


def _on_bg(mark: Image.Image, size: int, scale: float, bg) -> Image.Image:
    im = Image.new('RGBA', (size, size), bg)
    m = mark.resize((int(size * scale), int(size * scale)), Image.LANCZOS)
    im.alpha_composite(m, ((size - m.width) // 2, (size - m.height) // 2))
    return im


def icons_from_mark(mark: Image.Image, out: Path, bg: str):
    """App icons for the manifest, iOS and the browser tab."""
    b = _rgb(bg) + (255,)
    mark.resize((512, 512), Image.LANCZOS).save(out / 'icon-512.png')
    mark.resize((192, 192), Image.LANCZOS).save(out / 'icon-192.png')
    _on_bg(mark, 512, 0.72, b).save(out / 'maskable-512.png')
    _on_bg(mark, 180, 0.86, (255, 255, 255, 255)).convert('RGB').save(out / 'apple-touch-icon.png')
    mark.resize((64, 64), Image.LANCZOS).save(out / 'favicon.png')


def install(dest: Path, *, src: Path | None = None, letters: str = '', title: str = '', subtitle: str = '',
            theme: dict | None = None) -> None:
    """Fill dest/ with a complete asset set. Files in src/ win; anything missing is generated."""
    dest.mkdir(parents=True, exist_ok=True)
    theme = theme or palette('#2f4fa2')
    if src:
        for f in FILES:
            if (src / f).is_file():
                shutil.copyfile(src / f, dest / f)
    mark = Image.open(dest / 'mark.png').convert('RGBA') if (dest / 'mark.png').is_file() else None
    if mark is None:
        mark = make_mark(letters, theme['--pri'], theme.get('--acc'))
        mark.save(dest / 'mark.png')
    if not (dest / 'logo.png').is_file():
        make_logo(mark, title, subtitle, theme.get('--ink', '#1e294a'), theme.get('--mute', '#5e6a8c')).save(dest / 'logo.png')
    if not all((dest / f).is_file() for f in FILES):
        # square-ish marks make good icons; a tall mark (e.g. a bird) gets padded onto a square
        sq = mark
        if abs(mark.width - mark.height) > 4:
            side = max(mark.size)
            sq = Image.new('RGBA', (side, side), (255, 255, 255, 0))
            sq.alpha_composite(mark, ((side - mark.width) // 2, (side - mark.height) // 2))
        tmp = dest / '.icons'
        tmp.mkdir(exist_ok=True)
        icons_from_mark(sq, tmp, theme.get('--bg', '#ffffff'))
        for f in tmp.iterdir():
            if not (dest / f.name).is_file():
                f.replace(dest / f.name)
        shutil.rmtree(tmp)


def load_theme_file(path: Path) -> dict:
    return clean_theme(json.loads(path.read_text())) if path.is_file() else {}
