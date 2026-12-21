"""Personal documents: nested folders, tags, files up to DOC_MAX_MB.

Everything here is private to the user who made it: folders, tags and files are only listed for,
served to and changed by their owner (not by colleagues, not by admins of the practice).
Files are stored outside the web root in UPLOAD_DIR/<practice id>/docs/<random key>. Only office, PDF, text and image formats are
accepted, checked by extension and by the first bytes of the file. A demo practice can never write."""
import os, re, secrets
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from . import db, settings
from .security import audit, client_ip, current_user, get_practice
from .routes import HEX, bad

router = APIRouter(prefix='/api/docs')
KEY = re.compile(r'^[a-f0-9]{32}$')

# extension -> (mime type, check on the first bytes, shown inline in the browser)
OLE = b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'
ZIP = b'PK\x03\x04'
TYPES = {
    'pdf': ('application/pdf', lambda h: h.startswith(b'%PDF-'), True),
    'docx': ('application/vnd.openxmlformats-officedocument.wordprocessingml.document', lambda h: h.startswith(ZIP), False),
    'xlsx': ('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', lambda h: h.startswith(ZIP), False),
    'pptx': ('application/vnd.openxmlformats-officedocument.presentationml.presentation', lambda h: h.startswith(ZIP), False),
    'odt': ('application/vnd.oasis.opendocument.text', lambda h: h.startswith(ZIP), False),
    'ods': ('application/vnd.oasis.opendocument.spreadsheet', lambda h: h.startswith(ZIP), False),
    'odp': ('application/vnd.oasis.opendocument.presentation', lambda h: h.startswith(ZIP), False),
    'doc': ('application/msword', lambda h: h.startswith(OLE), False),
    'xls': ('application/vnd.ms-excel', lambda h: h.startswith(OLE), False),
    'ppt': ('application/vnd.ms-powerpoint', lambda h: h.startswith(OLE), False),
    'rtf': ('application/rtf', lambda h: h.startswith(b'{\\rtf'), False),
    'txt': ('text/plain; charset=utf-8', lambda h: b'\x00' not in h, False),
    'csv': ('text/csv; charset=utf-8', lambda h: b'\x00' not in h, False),
    'png': ('image/png', lambda h: h.startswith(b'\x89PNG\r\n\x1a\n'), True),
    'jpg': ('image/jpeg', lambda h: h.startswith(b'\xff\xd8\xff'), True),
    'jpeg': ('image/jpeg', lambda h: h.startswith(b'\xff\xd8\xff'), True),
    'heic': ('image/heic', lambda h: h[4:8] == b'ftyp', False),
}
COLORS = ('#1d6b66', '#2f4fa2', '#8a3b5a', '#9a5a1f', '#5d716f', '#c4553d', '#6c4f96', '#3b4a2b')


def writable(p):
    if p['is_demo']:
        bad('In de demo kan je geen documenten toevoegen of wijzigen.', 403)


def folder_of(fid, p, u):
    if fid is None:
        return None
    f = db.one('SELECT * FROM doc_folders WHERE id = :i AND practice_id = :p AND created_by = :u', i=fid, p=p['id'], u=u['id'])
    if not f:
        bad('Map niet gevonden.', 404)
    return f


def path_of(f, p):
    out, seen = [], set()
    while f and f['id'] not in seen:
        seen.add(f['id'])
        out.insert(0, {'id': f['id'], 'name': f['name']})
        f = db.one('SELECT * FROM doc_folders WHERE id = :i AND practice_id = :p', i=f['parent_id'], p=p['id']) if f['parent_id'] else None
    return out


def tag_ids(raw, p, u):
    ids = {int(x) for x in re.findall(r'\d+', raw or '')}
    if not ids:
        return []
    ok = {r['id'] for r in db.rows(f"SELECT id FROM doc_tags WHERE practice_id = :p AND created_by = :u AND id IN ({','.join(map(str, ids))})",
                                   p=p['id'], u=u['id'])}
    return sorted(ok)


def doc_out(d, tags):
    return {'id': d['id'], 'title': d['title'], 'file_name': d['file_name'], 'ext': d['ext'], 'size': d['size_bytes'],
            'folder_id': d['folder_id'], 'folder_name': d.get('folder_name'), 'uploaded_by': d['uploaded_by'],
            'created_at': db.iso(d['created_at']), 'tags': tags.get(d['id'], []), 'url': f"/api/docs/{d['id']}/file"}


def tags_of(doc_ids):
    out = {}
    if doc_ids:
        for r in db.rows(f"SELECT document_id, tag_id FROM document_tags WHERE document_id IN ({','.join(map(str, doc_ids))})"):
            out.setdefault(r['document_id'], []).append(r['tag_id'])
    return out


def doc_path(p, key):
    return settings.UPLOAD_DIR / str(p['id']) / 'docs' / key


# ---------------------------------------------------------------- listing
@router.get('')
def list_docs(folder: int | None = None, tag: int | None = None, p=Depends(get_practice), u=Depends(current_user)):
    tags = db.rows("""SELECT t.id, t.name, t.color, COUNT(dt.document_id) AS count FROM doc_tags t
                      LEFT JOIN document_tags dt ON dt.tag_id = t.id
                      WHERE t.practice_id = :p AND t.created_by = :u GROUP BY t.id ORDER BY t.name""", p=p['id'], u=u['id'])
    base = """SELECT d.*, f.name AS folder_name FROM documents d LEFT JOIN doc_folders f ON f.id = d.folder_id
              WHERE d.practice_id = :p AND d.uploaded_by = :u"""
    if tag:
        # a tag shows its documents from every folder
        docs = db.rows(base + ' AND d.id IN (SELECT document_id FROM document_tags WHERE tag_id = :t) ORDER BY d.created_at DESC',
                       p=p['id'], u=u['id'], t=tag)
        return {'folder': None, 'path': [], 'folders': [], 'tags': tags,
                'docs': [doc_out(d, tags_of([x['id'] for x in docs])) for d in docs]}
    f = folder_of(folder, p, u)
    docs = db.rows(base + (' AND d.folder_id = :f' if f else ' AND d.folder_id IS NULL') + ' ORDER BY d.created_at DESC',
                   p=p['id'], u=u['id'], f=f['id'] if f else None)
    folders = db.rows(f"""SELECT f.id, f.name, f.created_by,
                                 (SELECT COUNT(*) FROM documents d WHERE d.folder_id = f.id) +
                                 (SELECT COUNT(*) FROM doc_folders c WHERE c.parent_id = f.id) AS count
                          FROM doc_folders f WHERE f.practice_id = :p AND f.created_by = :u AND f.parent_id {'= :f' if f else 'IS NULL'}
                          ORDER BY f.name""",
                      p=p['id'], u=u['id'], f=f['id'] if f else None)
    t = tags_of([d['id'] for d in docs])
    return {'folder': {'id': f['id'], 'name': f['name'], 'parent_id': f['parent_id']} if f else None,
            'path': path_of(f, p) if f else [], 'folders': folders, 'tags': tags, 'docs': [doc_out(d, t) for d in docs]}


# ---------------------------------------------------------------- folders
class NewFolder(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    parent_id: int | None = None


@router.post('/folders')
def create_folder(body: NewFolder, request: Request, p=Depends(get_practice), u=Depends(current_user)):
    writable(p)
    parent = folder_of(body.parent_id, p, u)
    if parent and len(path_of(parent, p)) >= 6:
        bad('Maximaal zes mappen diep.')
    name = body.name.strip()
    if not name:
        bad('Geef de map een naam.')
    fid = db.run('INSERT INTO doc_folders (practice_id, parent_id, name, created_by) VALUES (:p, :pa, :n, :u)',
                 p=p['id'], pa=parent['id'] if parent else None, n=name, u=u['id'])
    audit(p['id'], u['id'], 'folder.create', 'doc_folder', fid, name, client_ip(request))
    return {'id': fid, 'name': name, 'parent_id': parent['id'] if parent else None, 'count': 0, 'created_by': u['id']}


class FolderPatch(BaseModel):
    name: str = Field(min_length=1, max_length=80)


@router.patch('/folders/{fid}')
def rename_folder(fid: int, body: FolderPatch, p=Depends(get_practice), u=Depends(current_user)):
    writable(p)
    folder_of(fid, p, u)
    db.run('UPDATE doc_folders SET name = :n WHERE id = :i', n=body.name.strip(), i=fid)
    return {'ok': True}


@router.delete('/folders/{fid}')
def delete_folder(fid: int, request: Request, p=Depends(get_practice), u=Depends(current_user)):
    writable(p)
    f = folder_of(fid, p, u)
    if db.one('SELECT 1 AS x FROM documents WHERE folder_id = :i UNION SELECT 1 FROM doc_folders WHERE parent_id = :i', i=fid):
        bad('De map is niet leeg.', 409)
    db.run('DELETE FROM doc_folders WHERE id = :i', i=fid)
    audit(p['id'], u['id'], 'folder.delete', 'doc_folder', fid, f['name'], client_ip(request))
    return {'ok': True}


# ---------------------------------------------------------------- tags
class NewTag(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    color: str | None = None


@router.post('/tags')
def create_tag(body: NewTag, p=Depends(get_practice), u=Depends(current_user)):
    writable(p)
    name = body.name.strip()
    color = body.color if body.color and HEX.match(body.color) else COLORS[secrets.randbelow(len(COLORS))]
    if db.one('SELECT id FROM doc_tags WHERE practice_id = :p AND created_by = :u AND name = :n', p=p['id'], u=u['id'], n=name):
        bad('Deze tag bestaat al.', 409)
    tid = db.run('INSERT INTO doc_tags (practice_id, name, color, created_by) VALUES (:p, :n, :c, :u)', p=p['id'], n=name, c=color, u=u['id'])
    return {'id': tid, 'name': name, 'color': color, 'count': 0}


@router.delete('/tags/{tid}')
def delete_tag(tid: int, p=Depends(get_practice), u=Depends(current_user)):
    writable(p)
    t = db.one('SELECT * FROM doc_tags WHERE id = :i AND practice_id = :p AND created_by = :u', i=tid, p=p['id'], u=u['id'])
    if not t:
        bad('Niet gevonden.', 404)
    db.run('DELETE FROM doc_tags WHERE id = :i', i=tid)
    return {'ok': True}


# ---------------------------------------------------------------- documents
@router.post('')
async def upload(request: Request, file: UploadFile = File(...), title: str = Form(''), folder_id: str = Form(''),
                 tags: str = Form(''), p=Depends(get_practice), u=Depends(current_user)):
    writable(p)
    folder = folder_of(int(folder_id), p, u) if folder_id.strip().isdigit() else None
    name = os.path.basename((file.filename or '').replace('\\', '/')).strip()[:200] or 'document'
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    if ext not in TYPES:
        bad('Dit bestandstype kan niet. Toegelaten: PDF, Word, Excel, PowerPoint, OpenDocument, tekst, CSV en foto\'s.', 415)
    limit = settings.DOC_MAX_MB * 1024 * 1024
    raw = await file.read(limit + 1)
    if len(raw) > limit:
        bad(f'Het bestand is groter dan {settings.DOC_MAX_MB} MB.', 413)
    if not raw:
        bad('Het bestand is leeg.')
    if not TYPES[ext][1](raw[:4096]):
        bad('Het bestand komt niet overeen met de extensie .' + ext + '.', 415)
    key = secrets.token_hex(16)
    path = doc_path(p, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.part')
    tmp.write_bytes(raw)
    os.replace(tmp, path)
    title = (title or '').strip()[:160] or name.rsplit('.', 1)[0][:160]
    try:
        with db.tx() as c:
            did = c.execute(text("""INSERT INTO documents (practice_id, folder_id, title, file_name, file_key, ext, size_bytes, uploaded_by)
                                    VALUES (:p, :f, :t, :n, :k, :e, :s, :u)"""),
                            {'p': p['id'], 'f': folder['id'] if folder else None, 't': title, 'n': name, 'k': key, 'e': ext,
                             's': len(raw), 'u': u['id']}).lastrowid
            for t in tag_ids(tags, p, u):
                c.execute(text('INSERT INTO document_tags (document_id, tag_id) VALUES (:d, :t)'), {'d': did, 't': t})
    except Exception:
        path.unlink(missing_ok=True)
        raise
    audit(p['id'], u['id'], 'doc.upload', 'document', did, f'{name} ({len(raw)} B)', client_ip(request))
    d = db.one('SELECT d.*, f.name AS folder_name FROM documents d LEFT JOIN doc_folders f ON f.id = d.folder_id WHERE d.id = :i', i=did)
    return doc_out(d, tags_of([did]))


def doc_of(did, p, u):
    """Only the owner gets the document; for anyone else it does not exist (404, not 403)."""
    d = db.one("""SELECT d.*, f.name AS folder_name FROM documents d LEFT JOIN doc_folders f ON f.id = d.folder_id
                  WHERE d.id = :i AND d.practice_id = :p AND d.uploaded_by = :u""", i=did, p=p['id'], u=u['id'])
    if not d:
        bad('Niet gevonden.', 404)
    return d


class DocPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=160)
    folder_id: int | None = None
    move: bool = False                      # true: folder_id (also null = top level) is the new folder
    tags: list[int] | None = None


@router.patch('/{did}')
def patch_doc(did: int, body: DocPatch, request: Request, p=Depends(get_practice), u=Depends(current_user)):
    writable(p)
    d = doc_of(did, p, u)
    with db.tx() as c:
        if body.title is not None:
            c.execute(text('UPDATE documents SET title = :t WHERE id = :i'), {'t': body.title.strip(), 'i': did})
        if body.move:
            f = folder_of(body.folder_id, p, u)
            c.execute(text('UPDATE documents SET folder_id = :f WHERE id = :i'), {'f': f['id'] if f else None, 'i': did})
        if body.tags is not None:
            c.execute(text('DELETE FROM document_tags WHERE document_id = :i'), {'i': did})
            for t in tag_ids(','.join(map(str, body.tags)), p, u):
                c.execute(text('INSERT INTO document_tags (document_id, tag_id) VALUES (:d, :t)'), {'d': did, 't': t})
    audit(p['id'], u['id'], 'doc.update', 'document', did, d['file_name'], client_ip(request))
    return doc_out(doc_of(did, p, u), tags_of([did]))


@router.delete('/{did}')
def delete_doc(did: int, request: Request, p=Depends(get_practice), u=Depends(current_user)):
    writable(p)
    d = doc_of(did, p, u)
    db.run('DELETE FROM documents WHERE id = :i', i=did)
    doc_path(p, d['file_key']).unlink(missing_ok=True)
    audit(p['id'], u['id'], 'doc.delete', 'document', did, d['file_name'], client_ip(request))
    return {'ok': True}


@router.get('/{did}/file')
def get_doc(did: int, request: Request, download: int = 0, p=Depends(get_practice), u=Depends(current_user)):
    d = doc_of(did, p, u)
    path = doc_path(p, d['file_key'])
    if not KEY.match(d['file_key']) or not path.is_file():
        bad('Niet gevonden.', 404)
    mime, _, inline = TYPES.get(d['ext'], ('application/octet-stream', None, False))
    how = 'inline' if inline and not download else 'attachment'
    safe = re.sub(r'[^A-Za-z0-9._ -]', '_', d['file_name'])
    headers = {'Content-Disposition': f"{how}; filename=\"{safe}\"; filename*=UTF-8''{quote(d['file_name'])}",
               'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'}
    if d['ext'] != 'pdf':   # browsers refuse to show a PDF in a sandbox; everything else gets one
        headers['Content-Security-Policy'] = "sandbox; default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"
    return FileResponse(path, media_type=mime, headers=headers)
