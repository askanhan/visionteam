/* Vision Team: UI logic (Alpine.js component) */
(function () {
  const C = window.PLANNER_CONFIG || {};
  const API = window.PlannerAPI;
  const { ymd, addDays, parse, pad } = window.PlannerUtil;
  const monday = d => addDays(d, -((d.getDay() + 6) % 7));
  const isoDow = d => ((d.getDay() + 6) % 7) + 1;
  const LANG = { nl: 'Nederlands', fr: 'Frans', en: 'Engels', tr: 'Turks', de: 'Duits', ar: 'Arabisch' };
  const STATUS = { nieuw: 'Nieuw', toegewezen: 'Toegewezen', gecontacteerd: 'Gecontacteerd', ingepland: 'Ingepland', afgesloten: 'Afgesloten' };
  const TABS = { agenda: 'Agenda', aanmeldingen: 'Aanmeldingen', chat: 'Chat', documenten: 'Documenten' };
  const DOC_MAX = 15 * 1024 * 1024;
  const DOC_ACCEPT = '.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.odt,.ods,.odp,.rtf,.txt,.csv,.png,.jpg,.jpeg,.heic';
  const TAG_COLORS = ['#1d6b66', '#2f4fa2', '#8a3b5a', '#9a5a1f', '#5d716f', '#c4553d', '#6c4f96', '#3b4a2b'];

  /* downscale photos before upload: max 1600px, JPEG, strips EXIF/location */
  async function shrink(file) {
    try {
      const bmp = await createImageBitmap(file);
      const s = Math.min(1, 1600 / Math.max(bmp.width, bmp.height));
      const c = document.createElement('canvas'); c.width = Math.round(bmp.width * s); c.height = Math.round(bmp.height * s);
      c.getContext('2d').drawImage(bmp, 0, 0, c.width, c.height);
      return await new Promise(r => c.toBlob(b => r(b || file), 'image/jpeg', 0.85));
    } catch (e) { return file; }
  }
  function urlB64ToUint8(b64) {
    const p = '='.repeat((4 - b64.length % 4) % 4); const raw = atob((b64 + p).replace(/-/g, '+').replace(/_/g, '/'));
    return Uint8Array.from([...raw].map(ch => ch.charCodeAt(0)));
  }

  document.addEventListener('alpine:init', () => {
    Alpine.data('planner', () => ({
      cfg: C, demo: false, palette: [], booting: true, vapid: '',
      brand: { name: '', short_name: '', logo: '/api/brand/logo.png', mark: '/api/brand/mark.png', known: true },
      STATUS, LANG, TABS, DOC_ACCEPT, TAG_COLORS,
      // documents
      dfolder: null, dtag: null, dsort: 'nieuw', dview: { folder: null, path: [], folders: [], docs: [], tags: [] }, dbusy: false, up: null, nf: null, ntag: null, cd: null,
      // session
      authed: false, me: null, practice: null, users: [], rooms: [], blocks: [],
      lu: '', lp: '', lerr: '', busy: false,
      // ui
      tab: 'agenda', sheet: null, toast: '', online: navigator.onLine,
      // agenda
      view: 'dag', date: new Date(), room: 0, bookings: [], loadedRange: '',
      bf: null, cb: null,
      // requests
      rscope: 'mine', reqList: [], counts: { open: 0, mine_new: 0, unread: 0 }, cur: null, assignTo: '',
      // chat
      threads: [], thread: null, msgs: [], draft: '', img: null, imgUrl: null, nt: null, sending: false,
      // settings
      prefs: { push_enabled: false, email_chat: true, email_request: true }, icalUrl: '', adminList: [], nu: null, pw: null, rp: null,
      installEvt: null, isStandalone: matchMedia('(display-mode: standalone)').matches || navigator.standalone === true,
      isIOS: /iphone|ipad|ipod/i.test(navigator.userAgent),

      /* ---------------- boot ---------------- */
      async init() {
        const h = location.hash.slice(1); if (TABS[h]) this.tab = h;
        window.addEventListener('hashchange', () => { const t = location.hash.slice(1); if (TABS[t]) this.go(t); });
        window.addEventListener('planner:unauthorized', () => { this.sheet = null; this.thread = null; this.authed = false; });
        window.addEventListener('online', () => this.online = true);
        window.addEventListener('offline', () => this.online = false);
        window.addEventListener('beforeinstallprompt', e => { e.preventDefault(); this.installEvt = e; });
        document.addEventListener('visibilitychange', () => { if (!document.hidden && this.authed) this.refresh(); });
        this.brand = await window.PlannerBrand();
        this.demo = API.demo;
        try { this.apply(await API.session()); } catch (e) { /* not logged in */ }
        this.booting = false;
        setInterval(() => { if (this.authed && !document.hidden) this.pollCounts(); }, 60000);
        setInterval(() => { if (this.authed && !document.hidden && this.tab === 'chat') this.pollChat(); }, 8000);
      },
      apply(s) {
        this.vapid = s.vapid_public_key || ''; this.palette = s.palette || []; this.me = s.user; this.authed = true; this.practice = s.practice; this.users = s.users; this.rooms = s.rooms; this.blocks = s.blocks;
        this.loadedRange = ''; this.loadTab();
        this.pollCounts();
        API.prefs().then(p => this.prefs = p).catch(() => {});
        if (s.user && s.user.must_change_pw) { this.pw = { old: '', n1: '', n2: '', forced: true }; this.sheet = 'password'; }
      },
      async login() {
        this.lerr = ''; this.busy = true;
        try { this.apply(await API.login(this.lu, this.lp)); this.lp = ''; }
        catch (e) { this.lerr = e.status === 429 ? 'Te veel pogingen. Probeer het over enkele minuten opnieuw.' : e.message; }
        this.busy = false;
      },
      async logout() {
        try { await API.logout(); } catch (e) {}
        this.sheet = null; this.thread = null; this.tab = 'agenda'; this.authed = false;
        this.bookings = []; this.reqList = []; this.threads = []; this.msgs = []; this.adminList = [];
        if (navigator.clearAppBadge) navigator.clearAppBadge().catch(() => {});
      },
      refresh() { this.loadedRange = ''; this.loadTab(); this.pollCounts(); },
      go(t) { this.tab = t; if (location.hash.slice(1) !== t) history.replaceState(null, '', '#' + t); if (t !== 'chat') this.thread = null; this.loadTab(); window.scrollTo(0, 0); },
      loadTab() { if (!this.authed) return; if (this.tab === 'agenda') this.loadBookings(); if (this.tab === 'aanmeldingen') this.loadRequests(); if (this.tab === 'chat') this.loadThreads(); if (this.tab === 'documenten') this.loadDocs(); },
      say(t) { this.toast = t; clearTimeout(this._t); this._t = setTimeout(() => this.toast = '', 2800); },
      fail(e) { this.say(e && e.message ? e.message : 'Er ging iets mis.'); },
      async pollCounts() {
        try { this.counts = await API.counts(); const n = this.counts.open + this.counts.mine_new + this.counts.unread; if (navigator.setAppBadge) n ? navigator.setAppBadge(n) : navigator.clearAppBadge(); } catch (e) {}
      },

      /* ---------------- helpers ---------------- */
      ymd,
      blk(s) { return this.blocks.find(x => x.slot === s) || { label: '', options: [] }; },
      user(id) { return this.users.find(u => u.id === id) || { full_name: 'Onbekend', initials: '?', color: '#8a9a99' }; },
      first(id) { return this.user(id).full_name.split(' ')[0]; },
      fmt(d, o) { return d.toLocaleDateString('nl-BE', o); },
      dlong(s) { return this.fmt(parse(s), { weekday: 'long', day: 'numeric', month: 'long' }); },
      isToday(d) { return ymd(d) === ymd(new Date()); },
      onToday() { return this.view === 'dag' ? this.isToday(this.date) : ymd(monday(this.date)) === ymd(monday(new Date())); },
      ago(t) { const m = Math.max(1, Math.round((Date.now() - new Date(t)) / 6e4)); return m < 60 ? m + ' min' : m < 1440 ? Math.round(m / 60) + ' u' : Math.round(m / 1440) + ' d'; },
      time(t) { const d = new Date(t); return this.isToday(d) ? pad(d.getHours()) + ':' + pad(d.getMinutes()) : this.fmt(d, { day: 'numeric', month: 'short' }) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes()); },
      weekNo(d) { const t = new Date(d.getFullYear(), d.getMonth(), d.getDate()); t.setDate(t.getDate() + 3 - (t.getDay() + 6) % 7); const w1 = new Date(t.getFullYear(), 0, 4); return 1 + Math.round(((t - w1) / 864e5 - 3 + (w1.getDay() + 6) % 7) / 7); },

      /* ---------------- agenda ---------------- */
      openDays() { const s = new Set(); this.blocks.forEach(b => (b.weekdays || [1, 2, 3, 4, 5, 6, 7]).forEach(d => s.add(d))); return s; },
      weekDays() { const m = monday(this.date), open = this.openDays(); return [0, 1, 2, 3, 4, 5, 6].map(i => addDays(m, i)).filter(d => open.has(isoDow(d))); },
      blocksOn(d) { return this.blocks.filter(b => !b.weekdays || b.weekdays.includes(isoDow(d))); },
      shownRooms() { return this.room ? this.rooms.filter(r => r.id === this.room) : this.rooms; },
      slotTimes(b) { const o = b.options; return o.length === 1 ? o[0].start + ' – ' + o[0].end : o.map(x => x.start.slice(0, 2)).join('/') + ' – ' + o.map(x => x.end.slice(0, 2)).join('/'); },
      shift(n) { this.date = addDays(this.date, n * (this.view === 'dag' ? 1 : 7)); this.loadBookings(); },
      today() { this.date = new Date(); this.loadBookings(); },
      setView(v) { this.view = v; this.loadBookings(); },
      async loadBookings(force) {
        const m = monday(this.date), from = ymd(m), to = ymd(addDays(m, 6)), key = from + to;
        if (!force && key === this.loadedRange) return;
        try { this.bookings = await API.bookings(from, to); this.loadedRange = key; } catch (e) { if (e.status !== 401) this.fail(e); }
      },
      at(date, room, slot) { return this.bookings.find(b => b.date === date && b.room_id === room && b.slot === slot); },
      tapSlot(date, room, slot) {
        const b = this.at(date, room, slot);
        if (b) { this.cb = b; this.sheet = 'booking'; return; }
        const blk = this.blocks.find(x => x.slot === slot); const def = blk.options.find(o => o.default) || blk.options[0];
        this.bf = { date, room_id: room, slot, opt: blk.options.indexOf(def), user_id: this.me.id, note: '', repeat_weeks: 1 };
        this.sheet = 'book';
      },
      async saveBooking() {
        const f = this.bf, blk = this.blocks.find(x => x.slot === f.slot), o = blk.options[f.opt];
        this.busy = true;
        try {
          const r = await API.createBooking({ date: f.date, room_id: +f.room_id, slot: f.slot, start: o.start, end: o.end, user_id: +f.user_id, note: f.note.trim(), repeat_weeks: +f.repeat_weeks });
          this.sheet = null; await this.loadBookings(true);
          this.say(r.created.length > 1 ? r.created.length + ' weken gereserveerd' + (r.skipped.length ? ' (' + r.skipped.length + ' al bezet)' : '') : 'Gereserveerd');
        } catch (e) { this.fail(e); }
        this.busy = false;
      },
      canCancel(b) { return b && (b.user_id === this.me.id || this.me.role === 'admin'); },
      async cancelBooking(series) {
        this.busy = true;
        try { await API.deleteBooking(this.cb.id, series); this.sheet = null; await this.loadBookings(true); this.say(series ? 'Reeks geannuleerd' : 'Reservatie geannuleerd'); }
        catch (e) { this.fail(e); }
        this.busy = false;
      },

      /* ---------------- aanmeldingen ---------------- */
      async loadRequests() { try { this.reqList = await API.requests(this.rscope); } catch (e) { if (e.status !== 401) this.fail(e); } },
      setScope(s) { this.rscope = s; this.reqList = []; this.loadRequests(); },
      openReq(q) { this.cur = q; this.assignTo = ''; this.sheet = 'req'; },
      async patchReq(patch, msg) {
        this.busy = true;
        try { await API.updateRequest(this.cur.id, patch); this.say(msg); this.sheet = null; this.loadRequests(); this.pollCounts(); }
        catch (e) { this.fail(e); }
        this.busy = false;
      },
      take() { this.patchReq({ assigned_to: this.me.id }, 'Toegewezen aan jou'); },
      assign() { if (!this.assignTo) return; const id = +this.assignTo; this.patchReq({ assigned_to: id }, 'Toegewezen aan ' + this.first(id) + '. ' + this.first(id) + ' krijgt een melding.'); },
      release() { this.patchReq({ assigned_to: null }, 'Teruggezet naar Alle'); },
      setStatus(s) { this.patchReq({ status: s }, 'Status: ' + STATUS[s]); },

      /* ---------------- chat ---------------- */
      async loadThreads() { try { this.threads = await API.threads(); } catch (e) { if (e.status !== 401) this.fail(e); } },
      lastLine(t) { return t.last ? this.first(t.last.user_id) + ': ' + (t.last.body || (t.last.has_image ? 'Foto' : '')) : 'Nog geen berichten'; },
      async openThread(t) {
        this.thread = t; this.msgs = [];
        try { this.msgs = await API.messages(t.id); this.markRead(); } catch (e) { this.fail(e); }
        this.$nextTick(() => window.scrollTo(0, document.body.scrollHeight));
      },
      closeThread() { this.thread = null; this.loadThreads(); },
      markRead() { const l = this.msgs.at(-1); if (l) API.markRead(this.thread.id, l.id).then(() => this.pollCounts()).catch(() => {}); },
      async pollChat() {
        if (this.thread) {
          const last = this.msgs.at(-1);
          try {
            const n = await API.messages(this.thread.id, last ? last.id : 0);
            const fresh = n.filter(m => !this.msgs.some(x => x.id === m.id));
            if (fresh.length) { const atBottom = innerHeight + scrollY >= document.body.scrollHeight - 80; this.msgs.push(...fresh); this.markRead(); if (atBottom) this.$nextTick(() => window.scrollTo(0, document.body.scrollHeight)); }
          } catch (e) {}
        } else this.loadThreads();
      },
      async pick(e) {
        const f = e.target.files[0]; e.target.value = ''; if (!f) return;
        if (!/^image\//.test(f.type)) { this.say('Enkel afbeeldingen.'); return; }
        this.img = await shrink(f); this.imgUrl = URL.createObjectURL(this.img);
      },
      clearImg() { this.img = null; this.imgUrl = null; },
      async send() {
        if (this.sending || (!this.draft.trim() && !this.img)) return;
        this.sending = true;
        try {
          const m = await API.sendMessage(this.thread.id, this.draft.trim(), this.img);
          this.msgs.push(m); this.draft = ''; this.clearImg();
          this.$nextTick(() => { window.scrollTo(0, document.body.scrollHeight); const ta = document.getElementById('draft'); if (ta) ta.style.height = ''; });
        } catch (e) { this.fail(e); }
        this.sending = false;
      },
      grow(el) { el.style.height = ''; el.style.height = Math.min(el.scrollHeight, 140) + 'px'; },
      async createThread() {
        if (!this.nt.title.trim()) return;
        try { const t = await API.createThread({ title: this.nt.title.trim(), email_notify: this.nt.email_notify }); this.sheet = null; this.openThread({ ...t, unread: 0 }); }
        catch (e) { this.fail(e); }
      },

      /* ---------------- documents ---------------- */
      async loadDocs() { try { this.dview = await API.docs(this.dfolder, this.dtag); } catch (e) { this.fail(e); } },
      openFolder(id) { this.dtag = null; this.dfolder = id; this.loadDocs(); },
      setTag(id) { this.dtag = id && this.dtag !== id ? id : null; this.loadDocs(); },
      tagOf(id) { return this.dview.tags.find(t => t.id === id) || { name: '', color: '#8a9a99' }; },
      sortedDocs() {
        const d = [...this.dview.docs], byName = (a, b) => a.title.localeCompare(b.title, 'nl');
        if (this.dsort === 'naam') d.sort(byName);
        else if (this.dsort === 'type') d.sort((a, b) => a.ext.localeCompare(b.ext) || byName(a, b));
        else d.sort((a, b) => b.created_at.localeCompare(a.created_at));
        return d;
      },
      size(n) { return n < 1048576 ? Math.max(1, Math.round(n / 1024)) + ' kB' : (n / 1048576).toFixed(1).replace('.', ',') + ' MB'; },
      day(t) { return this.fmt(new Date(t), { day: 'numeric', month: 'short', year: 'numeric' }); },
      here() { return this.dtag ? 'Documenten' : ['Documenten', ...this.dview.path.map(c => c.name)].join(' / '); },
      toggleIn(arr, id) { const i = arr.indexOf(id); if (i < 0) arr.push(id); else arr.splice(i, 1); },
      startUpload() { this.up = { file: null, title: '', tags: this.dtag ? [this.dtag] : [] }; this.sheet = 'docup'; },
      pickDoc(e) {
        const f = e.target.files[0]; if (!f) return;
        if (f.size > DOC_MAX) { e.target.value = ''; this.say('Maximaal 15 MB per bestand.'); return; }
        this.up.file = f; if (!this.up.title) this.up.title = f.name.replace(/\.[^.]+$/, '');
      },
      async uploadDoc() {
        if (!this.up.file || this.dbusy) return;
        this.dbusy = true;
        try {
          await API.uploadDoc(this.up.file, { title: this.up.title.trim(), folder_id: this.dtag ? '' : this.dfolder, tags: this.up.tags });
          this.sheet = null; this.say('Document toegevoegd'); this.loadDocs();
        } catch (e) { this.fail(e); }
        this.dbusy = false;
      },
      async createFolder() {
        if (!this.nf.name.trim()) return;
        try { await API.createFolder(this.nf.name.trim(), this.dtag ? null : this.dfolder); this.sheet = null; this.dtag = null; this.loadDocs(); }
        catch (e) { this.fail(e); }
      },
      async deleteFolder() {
        const f = this.dview.folder; if (!f) return;
        try { await API.deleteFolder(f.id); this.say('Map verwijderd'); this.openFolder(f.parent_id); } catch (e) { this.fail(e); }
      },
      async createTag() {
        if (!this.ntag.name.trim()) return;
        try { await API.createTag(this.ntag.name.trim(), this.ntag.color); this.sheet = null; this.loadDocs(); } catch (e) { this.fail(e); }
      },
      openDoc(d) { this.cd = { ...d, tags: [...d.tags], edTitle: d.title, sure: false }; this.sheet = 'doc'; },
      canDel() { return !this.demo; },          // documents are private: whoever sees one owns it
      async saveDoc() {
        try { await API.updateDoc(this.cd.id, { title: this.cd.edTitle.trim() || this.cd.title, tags: this.cd.tags }); this.sheet = null; this.say('Opgeslagen'); this.loadDocs(); }
        catch (e) { this.fail(e); }
      },
      async deleteDoc() {
        if (!this.cd.sure) { this.cd.sure = true; return; }
        try { await API.deleteDoc(this.cd.id); this.sheet = null; this.say('Document verwijderd'); this.loadDocs(); } catch (e) { this.fail(e); }
      },

      /* ---------------- settings ---------------- */
      async openSettings() {
        this.sheet = 'settings';
        API.ical().then(r => this.icalUrl = r.url).catch(() => {});
        if (this.me.role === 'admin') API.adminUsers().then(r => this.adminList = r).catch(() => {});
      },
      async setColor(c) {
        if (c === this.me.color) return;
        try {
          await API.setColor(c); this.me.color = c;
          const u = this.users.find(x => x.id === this.me.id); if (u) u.color = c;
          this.say('Je kleur is aangepast');
        } catch (e) { this.fail(e); }
      },
      async savePrefs() { try { this.prefs = await API.savePrefs(this.prefs); this.say('Opgeslagen'); } catch (e) { this.fail(e); } },
      async togglePush() {
        if (!this.prefs.push_enabled) { this.savePrefs(); return; }
        try {
          if (!('Notification' in window) || !('serviceWorker' in navigator)) throw new Error(this.isIOS && !this.isStandalone ? 'Zet de app eerst op je beginscherm, dan kan je meldingen aanzetten.' : 'Dit toestel ondersteunt geen pushmeldingen.');
          const perm = await Notification.requestPermission();
          if (perm !== 'granted') throw new Error('Meldingen zijn geweigerd in de instellingen van je toestel.');
          const reg = await navigator.serviceWorker.ready;
          const vapid = C.VAPID_PUBLIC_KEY || this.vapid;
          if (vapid) {
            const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlB64ToUint8(vapid) });
            await API.pushSubscribe(sub.toJSON());
          } else reg.showNotification('Meldingen staan aan', { body: 'Zo ziet een melding van de planner eruit.', icon: '/api/brand/icon-192.png', badge: '/api/brand/favicon.png' });
          await this.savePrefs();
        } catch (e) { this.prefs.push_enabled = false; this.fail(e); }
      },
      async copy(t) { try { await navigator.clipboard.writeText(t); this.say('Gekopieerd'); } catch (e) { this.say('Kopiëren lukte niet. Houd de link ingedrukt om te kopiëren.'); } },
      async install() { if (!this.installEvt) return; this.installEvt.prompt(); await this.installEvt.userChoice; this.installEvt = null; },
      async changePw() {
        const p = this.pw;
        if (p.n1.length < 10) { this.say('Kies minstens 10 tekens.'); return; }
        if (p.n1 !== p.n2) { this.say('De nieuwe wachtwoorden zijn niet gelijk.'); return; }
        try { await API.changePassword(p.old, p.n1); this.me.must_change_pw = false; this.sheet = null; this.say('Wachtwoord gewijzigd'); } catch (e) { this.fail(e); }
      },
      async resetPw() {
        if (this.rp.password.length < 10) { this.say('Minstens 10 tekens.'); return; }
        try { await API.updateUser(this.rp.user.id, { password: this.rp.password }); this.say('Tijdelijk wachtwoord ingesteld'); this.openSettings(); } catch (e) { this.fail(e); }
      },
      newUser() { this.nu = { username: '', full_name: '', email: '', password: '', role: 'member', color: '#1d6b66' }; this.sheet = 'newuser'; },
      async createUser() {
        const u = this.nu;
        if (!/^[a-z0-9._-]{3,30}$/.test(u.username)) { this.say('Gebruikersnaam: 3 tot 30 tekens, kleine letters en cijfers.'); return; }
        if (u.password.length < 10) { this.say('Tijdelijk wachtwoord: minstens 10 tekens.'); return; }
        try { await API.createUser(u); this.say(u.full_name + ' toegevoegd'); this.openSettings(); this.reloadUsers(); } catch (e) { this.fail(e); }
      },
      async patchUser(u, patch) { try { await API.updateUser(u.id, patch); Object.assign(u, patch); this.reloadUsers(); this.say('Opgeslagen'); } catch (e) { this.fail(e); } },
      async reloadUsers() { try { const s = await API.session(); this.users = s.users; } catch (e) {} }
    }));
  });

  if ('serviceWorker' in navigator && location.protocol === 'https:') {
    window.addEventListener('load', () => navigator.serviceWorker.register('sw.js', { updateViaCache: 'none' }).catch(() => {}));
  }
})();
