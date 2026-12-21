/* Vision Team home page: stage that follows the chapters, the live board, entrances. */
(function () {
  const doc = document.documentElement;
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  doc.classList.add('js');
  const yr = document.getElementById('yr'); if (yr) yr.textContent = new Date().getFullYear();

  /* the half that stays: swap the screen when its chapter is read */
  const stage = document.querySelector('.stage');
  const shots = stage ? [...stage.querySelector('.stage-in').children] : [];
  const show = i => {
    if (!stage || stage.dataset.at === String(i)) return;
    stage.dataset.at = i;
    shots.forEach((el, k) => {
      el.classList.toggle('on', k === i);
      if (el.tagName === 'VIDEO') { if (k === i && !reduce) el.play().catch(() => {}); else el.pause(); }
    });
  };
  document.addEventListener('visibilitychange', () => { shots.forEach(el => { if (el.tagName === 'VIDEO' && document.hidden) el.pause(); }); });
  if (reduce) document.querySelectorAll('video[autoplay]').forEach(v => { v.removeAttribute('autoplay'); v.pause(); });
  if (stage && 'IntersectionObserver' in window) {
    const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) show(+e.target.dataset.stage); }),
      { rootMargin: '-45% 0px -45% 0px' });
    document.querySelectorAll('[data-stage]').forEach(s => io.observe(s));
    new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) show(0); }), { threshold: .6 })
      .observe(document.querySelector('.card'));
  }

  /* entrances: heading, then text, then picture */
  const groups = ['.card', '.chap', '.board-read .blk', '.board-read h2', '.slip-txt', '.slip', '.names', '.letter', '.close-txt', '.close-pic'];
  if (!reduce && 'IntersectionObserver' in window) {
    const io = new IntersectionObserver(es => es.forEach(e => {
      if (!e.isIntersecting) return;
      e.target.querySelectorAll(':scope > *').forEach((el, i) => {
        el.classList.add('rv'); el.style.transitionDelay = (i * 80) + 'ms';
        requestAnimationFrame(() => requestAnimationFrame(() => el.classList.add('in')));
      });
      io.unobserve(e.target);
    }), { threshold: .12 });
    document.querySelectorAll(groups.join(',')).forEach(g => io.observe(g));
  }

  /* the live board */
  const $ = id => document.getElementById(id);
  const app = $('b-app'), grid = $('b-grid');
  if (!app || !grid) return;
  const BOOK = [[[0, 'LP'], [2, 'AD'], [4, 'EM']], [[1, 'YD'], [3, 'SK']], [[0, 'CD'], [3, 'NV']]];  // [room, initials] per block
  let rooms = 3;
  const slug = s => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .replace(/\b(groeps)?praktijk\b|\bcabinet\b/g, '').replace(/[^a-z0-9]+/g, '').slice(0, 24) || 'jouwpraktijk';
  function draw() {
    grid.style.setProperty('--cols', rooms);
    const eve = $('b-eve') ? $('b-eve').textContent : '16:00 – 20:00 of 17:00 – 21:00';
    const rows = [['Ochtend', '08:00 – 12:00'], ['Namiddag', '12:00 – 16:00'], ['Avond', eve]];
    let h = '<span></span>';
    for (let r = 0; r < rooms; r++) h += '<span class="h">Kamer ' + (r + 1) + '</span>';
    rows.forEach((row, b) => {
      h += '<span class="r">' + row[0] + '<small' + (b === 2 ? ' id="b-eve"' : '') + '>' + row[1] + '</small></span>';
      for (let r = 0; r < rooms; r++) {
        const hit = BOOK[b].find(x => x[0] === r);
        h += hit ? '<span class="c x' + (b === 2 ? ' alt' : '') + '">' + hit[1] + '</span>' : '<span class="c"></span>';
      }
    });
    grid.innerHTML = h;
  }
  $('c-name').addEventListener('input', e => {
    const v = e.target.value.trim();
    $('b-name').textContent = v || 'Jouw Praktijk';
    $('b-url').textContent = slug(v);
  });
  function radios(id, fn) {
    const g = $(id), bs = [...g.querySelectorAll('[role=radio]')];
    const pick = b => { bs.forEach(x => { x.setAttribute('aria-checked', x === b); x.tabIndex = x === b ? 0 : -1; }); fn(b.dataset.v); };
    bs.forEach((b, i) => {
      b.tabIndex = b.getAttribute('aria-checked') === 'true' ? 0 : -1;
      b.addEventListener('click', () => pick(b));
      b.addEventListener('keydown', e => {
        const d = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
        if (!d) return; e.preventDefault();
        const n = bs[(i + d + bs.length) % bs.length]; n.focus(); pick(n);
      });
    });
  }
  radios('c-rooms', v => { rooms = +v; draw(); });
  radios('c-eve', v => { const el = $('b-eve'); if (el) el.textContent = v; });
  radios('c-col', v => app.style.setProperty('--b', v));
})();
