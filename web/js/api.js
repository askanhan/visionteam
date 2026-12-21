/* Vision Team: data layer.
   Branding: one build serves every practice; /api/brand tells which practice owns this domain.
   HttpAPI talks to the FastAPI backend (see API.md).
   DemoAPI keeps voorbeelddata in memory (used when the practice is a sales demo). */
(function () {
  const C = window.PLANNER_CONFIG || {};
  const pad = n => String(n).padStart(2, '0');
  const ymd = d => d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
  const parse = s => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };

  class ApiError extends Error { constructor(status, msg) { super(msg); this.status = status; } }

  /* ------------------------------------------------------------------ */
  /* Real backend                                                        */
  /* ------------------------------------------------------------------ */
  const base = (C.API_BASE || '/api').replace(/\/$/, '');
  async function req(method, path, body, isForm) {
    const opt = { method, credentials: 'same-origin', headers: { 'X-Requested-With': 'planner' } };
    if (body !== undefined) {
      if (isForm) opt.body = body;
      else { opt.body = JSON.stringify(body); opt.headers['Content-Type'] = 'application/json'; }
    }
    let r;
    try { r = await fetch(base + path, opt); }
    catch (e) { throw new ApiError(0, 'Geen verbinding met de server.'); }
    if (r.status === 401) { window.dispatchEvent(new Event('planner:unauthorized')); throw new ApiError(401, 'Je bent afgemeld.'); }
    const txt = await r.text();
    let data = null;
    if (txt) { try { data = JSON.parse(txt); } catch (e) { data = undefined; } }
    // no JSON back (e.g. the web server answered with index.html): the API is not running yet
    if (data === undefined) throw new ApiError(503, 'De server is nog niet bereikbaar. Probeer het later opnieuw.');
    if (!r.ok) throw new ApiError(r.status, (data && (data.detail || data.message)) || 'Er ging iets mis.');
    return data;
  }

  const HttpAPI = {
    demo: false,
    session: () => req('GET', '/session'),
    login: (username, password) => req('POST', '/auth/login', { username, password }),
    logout: () => req('POST', '/auth/logout', {}),
    changePassword: (old_password, new_password) => req('POST', '/me/password', { old_password, new_password }),
    bookings: (from, to) => req('GET', `/bookings?from=${from}&to=${to}`),
    createBooking: b => req('POST', '/bookings', b),
    deleteBooking: (id, series) => req('DELETE', `/bookings/${id}?series=${series ? 1 : 0}`),
    requests: scope => req('GET', `/requests?scope=${scope}`),
    updateRequest: (id, patch) => req('PATCH', `/requests/${id}`, patch),
    counts: () => req('GET', '/counts'),
    threads: () => req('GET', '/threads'),
    createThread: t => req('POST', '/threads', t),
    messages: (tid, after) => req('GET', `/threads/${tid}/messages${after ? '?after_id=' + after : ''}`),
    sendMessage: (tid, body, file) => { const f = new FormData(); f.append('body', body || ''); if (file) f.append('image', file, 'foto.jpg'); return req('POST', `/threads/${tid}/messages`, f, true); },
    markRead: (tid, last_id) => req('POST', `/threads/${tid}/read`, { last_id }),
    prefs: () => req('GET', '/me/prefs'),
    savePrefs: p => req('PUT', '/me/prefs', p),
    setColor: color => req('PUT', '/me/color', { color }),
    pushSubscribe: sub => req('POST', '/push/subscribe', sub),
    ical: () => req('GET', '/me/ical'),
    adminUsers: () => req('GET', '/admin/users'),
    createUser: u => req('POST', '/admin/users', u),
    updateUser: (id, patch) => req('PATCH', `/admin/users/${id}`, patch),
    docs: (folder, tag) => req('GET', '/docs' + (tag ? '?tag=' + tag : folder ? '?folder=' + folder : '')),
    uploadDoc: (file, m) => {
      const f = new FormData(); f.append('file', file, file.name); f.append('title', m.title || '');
      f.append('folder_id', m.folder_id || ''); f.append('tags', (m.tags || []).join(','));
      return req('POST', '/docs', f, true);
    },
    updateDoc: (id, patch) => req('PATCH', `/docs/${id}`, patch),
    deleteDoc: id => req('DELETE', `/docs/${id}`),
    createFolder: (name, parent_id) => req('POST', '/docs/folders', { name, parent_id }),
    deleteFolder: id => req('DELETE', `/docs/folders/${id}`),
    createTag: (name, color) => req('POST', '/docs/tags', { name, color }),
    deleteTag: id => req('DELETE', `/docs/tags/${id}`)
  };

  /* ------------------------------------------------------------------ */
  /* Demo (voorbeelddata, in memory)                                     */
  /* ------------------------------------------------------------------ */
  const wait = (v, ms = 120) => new Promise(r => setTimeout(() => r(JSON.parse(JSON.stringify(v))), ms));
  const now = Date.now(), H = 36e5;
  const iso = t => new Date(t).toISOString();
  const D = {
    practice: { name: 'Demo Groepspraktijk', short_name: 'Demo Praktijk', is_demo: true },
    users: [
      { id: 1, username: 'demo-admin', full_name: 'Lies Peeters', initials: 'LP', color: '#1d6b66', role: 'admin', email: 'lies@demo.invalid', active: true },
      { id: 2, username: 'demo-psy', full_name: 'Yusuf Demir', initials: 'YD', color: '#c4553d', role: 'member', email: 'yusuf@demo.invalid', active: true },
      { id: 3, username: 'camille', full_name: 'Camille Dubois', initials: 'CD', color: '#6c4f96', role: 'member', email: 'camille@demo.invalid', active: true },
      { id: 4, username: 'anna', full_name: 'Anna De Smet', initials: 'AD', color: '#b07d1f', role: 'member', email: 'anna@demo.invalid', active: true }
    ],
    rooms: [{ id: 1, name: 'Kamer 1' }, { id: 2, name: 'Kamer 2' }, { id: 3, name: 'Kamer 3' }],
    blocks: [
      { slot: 0, label: 'Ochtend', weekdays: [1, 2, 3, 4, 5, 6, 7], options: [{ start: '08:00', end: '12:00', default: true }] },
      { slot: 1, label: 'Namiddag', weekdays: [1, 2, 3, 4, 5, 6, 7], options: [{ start: '12:00', end: '16:00', default: true }] },
      { slot: 2, label: 'Avond', weekdays: [1, 2, 3, 4, 5, 6, 7], options: [{ start: '16:00', end: '20:00', default: true }, { start: '17:00', end: '21:00' }] }
    ],
    bookings: [], requests: [], threads: [], messages: {}, reads: {},
    // documents: sample data only, the demo can never add or change anything
    folders: [{ id: 1, name: 'Protocollen', parent_id: null }, { id: 2, name: 'Formulieren', parent_id: null },
      { id: 3, name: 'Teamoverleg', parent_id: null }, { id: 4, name: 'Intake', parent_id: 1 }],
    tags: [{ id: 1, name: 'Privacy', color: '#8a3b5a' }, { id: 2, name: 'Intake', color: '#1d6b66' },
      { id: 3, name: 'Administratie', color: '#9a5a1f' }, { id: 4, name: 'Supervisie', color: '#6c4f96' }],
    docs: [
      { id: 1, title: 'Privacyverklaring van de praktijk', file_name: 'privacyverklaring.pdf', ext: 'pdf', size: 184320, folder_id: null, uploaded_by: 1, days: 40, tags: [1] },
      { id: 2, title: 'Kamerrooster en sleutels', file_name: 'kamerrooster.xlsx', ext: 'xlsx', size: 23552, folder_id: null, uploaded_by: 1, days: 3, tags: [3] },
      { id: 3, title: 'Crisisprotocol en doorverwijzing', file_name: 'crisisprotocol.pdf', ext: 'pdf', size: 312320, folder_id: 1, uploaded_by: 1, days: 60, tags: [] },
      { id: 4, title: 'Intakeprotocol volwassenen', file_name: 'intakeprotocol.docx', ext: 'docx', size: 48128, folder_id: 4, uploaded_by: 3, days: 21, tags: [2] },
      { id: 5, title: 'Intakeformulier NL en FR', file_name: 'intakeformulier.pdf', ext: 'pdf', size: 96256, folder_id: 2, uploaded_by: 4, days: 14, tags: [2, 3] },
      { id: 6, title: 'Toestemming behandeling minderjarigen', file_name: 'toestemming-minderjarigen.pdf', ext: 'pdf', size: 88064, folder_id: 2, uploaded_by: 1, days: 30, tags: [1, 3] },
      { id: 7, title: 'Verslag teamoverleg december', file_name: 'teamoverleg-december.docx', ext: 'docx', size: 30720, folder_id: 3, uploaded_by: 2, days: 6, tags: [4] },
      { id: 8, title: 'Supervisieafspraken 2027', file_name: 'supervisie-2027.pdf', ext: 'pdf', size: 65536, folder_id: 3, uploaded_by: 1, days: 1, tags: [4] }
    ],
    prefs: { push_enabled: true, email_chat: true, email_request: true },
    me: null, seq: 1000
  };
  (function seed() {
    const d0 = new Date(); const mon = addDays(d0, -((d0.getDay() + 6) % 7));
    const S = [[0, 1, 0, 1, '08:00', '12:00', 'Intakes'], [0, 2, 1, 2, '12:00', '16:00', ''], [0, 1, 2, 3, '17:00', '21:00', 'FR groep'], [1, 1, 0, 4, '08:00', '12:00', ''], [1, 3, 1, 1, '12:00', '16:00', 'Supervisie'], [2, 2, 0, 2, '08:00', '12:00', ''], [2, 1, 1, 1, '12:00', '16:00', ''], [2, 3, 2, 2, '16:00', '20:00', 'Avondconsult'], [3, 1, 0, 3, '08:00', '12:00', ''], [3, 2, 0, 4, '08:00', '12:00', ''], [3, 1, 2, 1, '17:00', '21:00', ''], [4, 3, 0, 2, '08:00', '12:00', ''], [4, 1, 1, 3, '12:00', '16:00', ''], [5, 1, 0, 1, '08:00', '12:00', 'Zaterdag']];
    for (const w of [0, 7]) for (const [d, room, slot, u, st, en, note] of S)
      D.bookings.push({ id: D.seq++, date: ymd(addDays(mon, d + w)), room_id: room, slot, start: st, end: en, user_id: u, note, series_id: null });
    D.requests = [
      { id: 1, full_name: 'Selin A.', email: 'selin@example.com', phone: '+32 470 00 00 01', language: 'tr', source: 'Gids', preferred_user_id: 2, message: 'Ik zoek begeleiding rond stress op het werk en slaapproblemen, liefst in het Turks.', status: 'nieuw', assigned_to: null, created_at: iso(now - 2 * H) },
      { id: 2, full_name: 'Marc D.', email: 'marc@example.com', phone: '+32 470 00 00 02', language: 'fr', source: 'demopraktijk.be', preferred_user_id: null, message: "Mon fils de 16 ans a des crises d'angoisse avant les examens.", status: 'nieuw', assigned_to: null, created_at: iso(now - 5 * H) },
      { id: 3, full_name: 'Ahmet K.', email: null, phone: '+32 470 00 00 03', language: 'tr', source: 'Telefoon', preferred_user_id: null, message: 'Via telefoonlijn: wil graag een eerste gesprek rond relatieproblemen. Terugbellen na 17u.', status: 'nieuw', assigned_to: null, created_at: iso(now - 9 * H) },
      { id: 4, full_name: 'Lotte V.', email: 'lotte@example.com', phone: '+32 470 00 00 04', language: 'nl', source: 'demopraktijk.be', preferred_user_id: 4, message: 'Na een burn-out wil ik opnieuw structuur vinden. Voorkeur voor avondconsultaties.', status: 'toegewezen', assigned_to: 4, created_at: iso(now - 26 * H) },
      { id: 5, full_name: 'Emma R.', email: 'emma@example.com', phone: '+32 470 00 00 05', language: 'en', source: 'demopraktijk.be', preferred_user_id: null, message: 'Expat, feeling isolated since moving to Brussels, looking for therapy in English.', status: 'toegewezen', assigned_to: 1, created_at: iso(now - 72 * H) },
      { id: 6, full_name: 'Murat Y.', email: 'murat@example.com', phone: '+32 470 00 00 06', language: 'tr', source: 'Gids', preferred_user_id: 2, message: 'Rouwverwerking na het overlijden van mijn vader.', status: 'gecontacteerd', assigned_to: 2, created_at: iso(now - 96 * H) },
      { id: 7, full_name: 'Julie M.', email: 'julie@example.com', phone: '+32 470 00 00 07', language: 'fr', source: 'demopraktijk.be', preferred_user_id: 3, message: "Je cherche un suivi pour de l'anxiété sociale.", status: 'ingepland', assigned_to: 3, created_at: iso(now - 144 * H) }
    ];
    D.threads = [{ id: 1, title: 'Algemeen', email_notify: true }, { id: 2, title: 'Planning januari', email_notify: true }, { id: 3, title: 'Nieuwe locatie', email_notify: false }];
    D.messages = {
      1: [{ id: 1, user_id: 1, body: 'Goedemorgen allemaal! Vergeet niet de kamers voor januari te reserveren.', created_at: iso(now - 3 * H) }, { id: 2, user_id: 3, body: 'Merci, ik neem kamer 1 op maandagavond.', created_at: iso(now - 2 * H) }, { id: 3, user_id: 4, body: 'De printer in kamer 2 is weer leeg.', created_at: iso(now - H) }],
      2: [{ id: 4, user_id: 2, body: 'Kan iemand donderdagnamiddag met mij ruilen?', created_at: iso(now - 24 * H) }],
      3: [{ id: 5, user_id: 1, body: 'De sleutels van de nieuwe locatie zijn er vanaf 2 januari.', created_at: iso(now - 72 * H) }]
    };
    D.reads = { 1: 2, 2: 4, 3: 5 };
  })();
  const sessionPayload = () => ({ user: D.me, practice: D.practice, users: D.users.filter(u => u.active), rooms: D.rooms, blocks: D.blocks, palette: ['#1d6b66', '#2e6b3f', '#4f6b2a', '#7d6414', '#9a5a1f', '#b0482f', '#a8445f', '#8a3b5a', '#6c4f96', '#4b5aa0', '#2f5f9e', '#4a5d70'] });
  const readOnly = () => Promise.reject(new ApiError(403, 'In de demo kan je geen documenten toevoegen of wijzigen.'));
  const need = () => { if (!D.me) { window.dispatchEvent(new Event('planner:unauthorized')); throw new ApiError(401, 'Je bent afgemeld.'); } };
  const unreadOf = t => (D.messages[t.id] || []).filter(m => m.id > (D.reads[t.id] || 0) && m.user_id !== D.me.id).length;

  const DemoAPI = {
    demo: true,
    async session() { let id = null; try { id = +sessionStorage.getItem('planner-demo-user'); } catch (e) {} D.me = D.users.find(u => u.id === id) || null; need(); return wait(sessionPayload(), 0); },
    async login(username, password) {
      const u = D.users.find(x => x.username === String(username).trim().toLowerCase());
      if (!u || password !== 'demo') throw new ApiError(400, 'Gebruikersnaam of wachtwoord klopt niet.');
      D.me = u; try { sessionStorage.setItem('planner-demo-user', u.id); } catch (e) {}
      return wait(sessionPayload());
    },
    async logout() { D.me = null; try { sessionStorage.removeItem('planner-demo-user'); } catch (e) {} return wait({ ok: true }, 0); },
    async changePassword() { need(); return wait({ ok: true }); },
    async bookings(from, to) { need(); return wait(D.bookings.filter(b => b.date >= from && b.date <= to)); },
    async createBooking(b) {
      need(); const created = [], skipped = []; const series = b.repeat_weeks > 1 ? 's' + Date.now() : null;
      for (let i = 0; i < (b.repeat_weeks || 1); i++) {
        const date = ymd(addDays(parse(b.date), i * 7));
        if (D.bookings.some(x => x.date === date && x.room_id === b.room_id && x.slot === b.slot)) { skipped.push(date); continue; }
        const nb = { id: D.seq++, date, room_id: b.room_id, slot: b.slot, start: b.start, end: b.end, user_id: D.me.role === 'admin' ? b.user_id : D.me.id, note: b.note || '', series_id: series };
        D.bookings.push(nb); created.push(nb);
      }
      if (!created.length) throw new ApiError(409, 'Dit blok is al bezet.');
      return wait({ created, skipped });
    },
    async deleteBooking(id, series) {
      need(); const b = D.bookings.find(x => x.id === id); if (!b) throw new ApiError(404, 'Niet gevonden.');
      if (b.user_id !== D.me.id && D.me.role !== 'admin') throw new ApiError(403, 'Je kan enkel je eigen reservaties annuleren.');
      D.bookings = D.bookings.filter(x => series && b.series_id ? !(x.series_id === b.series_id && x.date >= b.date) : x.id !== id);
      return wait({ ok: true });
    },
    async requests(scope) {
      need(); const r = D.requests.filter(q => q.status !== 'afgesloten' && (scope === 'mine' ? q.assigned_to === D.me.id : q.assigned_to === null));
      return wait(r.sort((a, b) => b.created_at.localeCompare(a.created_at)));
    },
    async updateRequest(id, patch) {
      need(); const q = D.requests.find(x => x.id === id); if (!q) throw new ApiError(404, 'Niet gevonden.');
      if (q.assigned_to && q.assigned_to !== D.me.id) throw new ApiError(403, 'Deze aanmelding is aan iemand anders toegewezen.');
      if ('assigned_to' in patch) {
        if (patch.assigned_to && patch.assigned_to !== D.me.id && D.me.role !== 'admin') throw new ApiError(403, 'Enkel beheerders kunnen aan anderen toewijzen.');
        q.assigned_to = patch.assigned_to || null; q.status = q.assigned_to ? 'toegewezen' : 'nieuw';
      }
      if (patch.status) q.status = patch.status;
      return wait(q);
    },
    async counts() {
      need(); return wait({
        open: D.requests.filter(q => !q.assigned_to && q.status !== 'afgesloten').length,
        mine_new: D.requests.filter(q => q.assigned_to === D.me.id && q.status === 'toegewezen').length,
        unread: D.threads.reduce((s, t) => s + unreadOf(t), 0)
      }, 0);
    },
    async threads() {
      need(); return wait(D.threads.map(t => { const l = (D.messages[t.id] || []).at(-1); return { ...t, unread: unreadOf(t), last: l ? { user_id: l.user_id, body: l.body, has_image: !!l.image_url, created_at: l.created_at } : null }; })
        .sort((a, b) => ((b.last && b.last.created_at) || '').localeCompare((a.last && a.last.created_at) || '')));
    },
    async createThread(t) { need(); const n = { id: D.seq++, title: t.title, email_notify: !!t.email_notify }; D.threads.unshift(n); D.messages[n.id] = []; return wait(n); },
    async messages(tid, after) { need(); return wait((D.messages[tid] || []).filter(m => !after || m.id > after)); },
    async sendMessage(tid, body, file) {
      need(); const m = { id: D.seq++, user_id: D.me.id, body, image_url: file ? URL.createObjectURL(file) : null, created_at: new Date().toISOString() };
      D.messages[tid].push(m); D.reads[tid] = m.id; return wait(m);
    },
    async markRead(tid, last) { need(); D.reads[tid] = Math.max(D.reads[tid] || 0, last || 0); return wait({ ok: true }, 0); },
    async prefs() { need(); return wait(D.prefs, 0); },
    async docs(folder, tag) {
      need();
      const out = d => ({ ...d, uploaded_by: D.me.id, url: null, folder_name: (D.folders.find(f => f.id === d.folder_id) || {}).name || null, created_at: iso(now - d.days * 24 * H) });
      const tags = D.tags.map(t => ({ ...t, count: D.docs.filter(d => d.tags.includes(t.id)).length }));
      if (tag) return wait({ folder: null, path: [], folders: [], tags, docs: D.docs.filter(d => d.tags.includes(tag)).map(out) });
      const f = D.folders.find(x => x.id === folder) || null, path = [];
      for (let x = f; x; x = D.folders.find(y => y.id === x.parent_id)) path.unshift({ id: x.id, name: x.name });
      const id = f ? f.id : null;
      return wait({ folder: f, path, tags, docs: D.docs.filter(d => d.folder_id === id).map(out),
        folders: D.folders.filter(x => x.parent_id === id).map(x => ({ ...x, count: D.docs.filter(d => d.folder_id === x.id).length + D.folders.filter(y => y.parent_id === x.id).length })) });
    },
    uploadDoc() { return readOnly(); }, updateDoc() { return readOnly(); }, deleteDoc() { return readOnly(); },
    createFolder() { return readOnly(); }, deleteFolder() { return readOnly(); }, createTag() { return readOnly(); }, deleteTag() { return readOnly(); },
    async savePrefs(p) { need(); Object.assign(D.prefs, p); return wait(D.prefs); },
    async setColor(color) { need(); D.me.color = color; return wait({ color }); },
    async pushSubscribe() { need(); return wait({ ok: true }); },
    async ical() { need(); return wait({ url: 'webcal://' + location.host + '/api/ical/' + D.me.username + '-voorbeeld.ics' }); },
    async adminUsers() { need(); return wait(D.users); },
    async createUser(u) {
      need(); if (D.users.some(x => x.username === u.username)) throw new ApiError(409, 'Deze gebruikersnaam bestaat al.');
      const n = { id: D.seq++, username: u.username, full_name: u.full_name, initials: u.full_name.split(/\s+/).map(s => s[0]).join('').slice(0, 2).toUpperCase(), color: u.color || '#1d6b66', role: u.role, email: u.email, active: true };
      D.users.push(n); return wait(n);
    },
    async updateUser(id, patch) { need(); const u = D.users.find(x => x.id === id); const { password, ...rest } = patch; Object.assign(u, rest); return wait(u); }
  };

  /* ------------------------------------------------------------------ */
  /* Branding                                                            */
  /* ------------------------------------------------------------------ */
  const BRAND_KEY = 'vt-brand';
  const FALLBACK = { name: 'Vision Team', short_name: 'Vision Team', is_demo: false, known: false, theme: {},
    logo: '/api/brand/logo.png', mark: '/api/brand/mark.png' };
  let impl = C.DEMO ? DemoAPI : HttpAPI;

  function applyBrand(b) {
    const root = document.documentElement;
    for (const [k, v] of Object.entries(b.theme || {})) {
      if (/^--[a-z-]+$/.test(k) && /^#[0-9a-f]{6}$/i.test(v)) root.style.setProperty(k, v);
    }
    root.classList.toggle('head-sans', (b.theme || {}).headings === 'sans');
    root.classList.toggle('mark-sq', (b.theme || {}).mark === 'square');
    document.title = b.short_name;
    const meta = (n, v) => { const m = document.querySelector('meta[name="' + n + '"]'); if (m) m.setAttribute('content', v); };
    meta('theme-color', (b.theme || {})['--pri'] || '#2f4fa2');
    meta('apple-mobile-web-app-title', b.short_name);
    if (b.is_demo || C.DEMO) {
      impl = DemoAPI;
      D.practice = { name: b.name, short_name: b.short_name, is_demo: true };
    }
  }

  async function loadBrand() {
    let b = null;
    try {
      const r = await fetch(base + '/brand', { credentials: 'same-origin' });
      if (r.ok) b = await r.json();
    } catch (e) { /* offline: use the last known brand */ }
    if (b) { try { localStorage.setItem(BRAND_KEY, JSON.stringify(b)); } catch (e) {} }
    else { try { b = JSON.parse(localStorage.getItem(BRAND_KEY)); } catch (e) {} }
    b = Object.assign({}, FALLBACK, b || {});
    applyBrand(b);
    return b;
  }
  // paint the last known colours immediately, before the network answers
  try { const cached = JSON.parse(localStorage.getItem(BRAND_KEY)); if (cached) applyBrand(cached); } catch (e) {}

  // every call goes to whichever implementation the brand selected (real backend or in-browser demo)
  window.PlannerAPI = new Proxy({}, { get: (_, k) => impl[k] });
  window.PlannerBrand = loadBrand;
  window.PlannerUtil = { ymd, addDays, parse, pad };
})();
