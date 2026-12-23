// The tools of a PDF viewer, for a page whose sections each hold one page of a paper: select, copy, highlight, notes, search,
// links, contents, page pictures, rotate, print, and saving the highlights into the PDF itself.
// It only needs the places in D.pages, in PDF points from the top left, so it does not matter what draws the pages.
// D.pages[i] = { w, h, text: [[top, height, "the line", [left, right of each word...]]...], links: [[l, t, r, b, address or [page, top]]...] }
function viewer({ D, paper, store, seek, play, setFollow }) {
  const COLORS = { yellow: '#ffe16b', green: '#97e8ae', blue: '#a3cdff', pink: '#ffb8d4' };
  const make = (tag, props = {}, ...kids) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) if (k in e) e[k] = v; else e.setAttribute(k, v);
    e.append(...kids); return e;
  };
  const icon = d => { const s = svg('svg', { viewBox: '0 0 24 24' }); s.append(svg('path', { d })); return s; };
  const svg = (tag, props) => { const e = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const k in props) e.setAttribute(k, props[k]); return e; };
  const sections = [...paper.querySelectorAll('section')], leaf = sections.map(s => s.firstElementChild), pages = D.pages;
  const smooth = () => matchMedia('(prefers-reduced-motion:reduce)').matches ? 'auto' : 'smooth';
  const claude = window.claude?.use ? n => window.claude.use(n).catch(() => null) : null;      // on claude.ai: sync and downloads
  const inside = e => e.target.closest?.('.ui');

  // --- Layers: marks and search hits under the letters, links on top.
  const layer = name => leaf.map((l, i) => { const s = svg('svg', { class: name, viewBox: `0 0 ${pages[i].w} ${pages[i].h}`, preserveAspectRatio: 'none' }); l.append(s); return s; });
  const markLayer = layer('marks'), hitLayer = layer('hits');
  const box = ([l, t, r, b], more = {}) => { const e = svg('rect', { x: l, y: t, width: r - l, height: b - t, rx: 1.5 }); if (more.fill) e.style.fill = more.fill; return e; };
  // Where a box is on the screen now, whatever the zoom and rotation.
  const onScreen = (i, b) => { const e = box(b, { fill: 'none' }); markLayer[i].append(e); const r = e.getBoundingClientRect(); e.remove(); return r; };
  function go(i, b, setBack = true) {
    if (setBack) setFollow(false);
    const r = onScreen(i, b), room = paper.getBoundingClientRect();
    scrollBy({ top: r.top - innerHeight * .28, behavior: smooth() });
    if (r.left < room.left || r.right > room.right) paper.scrollBy({ left: r.left - room.left - Math.max(12, (room.width - r.width) / 2), behavior: smooth() });
  }

  // --- The letters: invisible, exactly over the picture, so that the browser can select them. Made when a page comes near.
  const ruler = document.createElement('canvas').getContext('2d'); ruler.font = '100px sans-serif';
  function letters(i) {
    const { w, text, links } = pages[i], u = n => (100 * n / w).toFixed(3) + 'cqw', all = make('div', { className: 'text' });
    text.forEach(([top, high, line, xs], n) => {
      const words = line.split(' '), size = high * .85;
      const next = text[n + 1], gap = next && next[0] > top && next[3][0] < xs.at(-1) && next[3].at(-1) > xs[0] ? next[0] - top : high;
      const row = make('div', { className: 'l' }); row.dataset.n = n;
      row.style = `left:${u(xs[0])};top:${u(top)};font-size:${u(size)};line-height:${u(high)};height:${u(Math.min(2 * high, Math.max(high, gap)))}`;
      words.forEach((word, k) => {
        const last = k === words.length - 1, shown = last ? word : word + ' ';
        const wide = (last ? xs[2 * k + 1] : xs[2 * k + 2]) - xs[2 * k], natural = ruler.measureText(shown).width / 100 * size;
        const s = make('span', { textContent: shown }); s.style.letterSpacing = ((wide - natural) / [...shown].length / size).toFixed(4) + 'em';
        row.append(s);
      });
      all.append(row);
    });
    for (const [l, t, r, b, to] of links) {
      const a = make('a', typeof to === 'string' ? { href: to, target: '_blank', rel: 'noopener noreferrer', title: to } : { href: '#', ariaLabel: `Go to page ${to[0] + 1}` });
      a.style = `left:${u(l)};top:${u(t)};width:${u(r - l)};height:${u(b - t)}`; a.tabIndex = -1;
      if (typeof to !== 'string') a.onclick = e => { e.preventDefault(); go(to[0], [0, to[1], pages[to[0]].w, to[1] + 10]); };
      all.append(a);
    }
    leaf[i].append(all);
  }
  const near = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { near.unobserve(e.target); letters(sections.indexOf(e.target)); } }), { rootMargin: '1200px' });
  sections.forEach(s => near.observe(s));

  // --- What is selected: [{ page, line, words: [first, last], text }...], always whole words for the box, and the exact letters for the text.
  const joined = parts => parts.reduce((a, b) => !a ? b : a.endsWith('\u00ad') ? a.slice(0, -1) + b : /\p{L}-$/u.test(a) && /^\p{L}/u.test(b) ? a + b : a + ' ' + b, '').replace(/\u00ad/g, '');
  function picked() {
    const s = getSelection();
    if (!s.rangeCount || s.isCollapsed || !paper.contains(s.anchorNode) && !paper.contains(s.focusNode)) return [];
    const r = s.getRangeAt(0), out = [];
    for (const row of paper.querySelectorAll('.l')) {
      if (!r.intersectsNode(row)) continue;
      const i = sections.indexOf(row.closest('section')), n = +row.dataset.n;
      [...row.children].forEach((e, k) => {
        if (!r.intersectsNode(e)) return;
        const t = e.firstChild, full = t.data, from = r.startContainer === t ? r.startOffset : 0, to = r.endContainer === t ? r.endOffset : full.length;
        const text = full.slice(from, to);
        if (!text.trim() || r.startContainer !== t && r.comparePoint(t, 0) < 0 && r.comparePoint(t, full.length) < 0 || r.endContainer !== t && r.comparePoint(t, 0) > 0) return;
        const last = out.at(-1);
        if (last && last.page === i && last.line === n) { last.words[1] = k; last.text += text; } else out.push({ page: i, line: n, words: [k, k], text });
      });
    }
    return out;
  }
  const boxOf = (i, n, a, b) => { const [top, high, , xs] = pages[i].text[n]; return [xs[2 * a], top, xs[2 * b + 1], top + high]; };
  const words = parts => joined(parts.map(p => p.text.trim()));
  document.addEventListener('copy', e => { const p = e.target.closest?.('.ui') ? [] : picked(); if (p.length) { e.clipboardData.setData('text/plain', words(p)); e.preventDefault(); } });
  const copy = text => navigator.clipboard.writeText(text).then(() => toast('Copied'), () => toast('This browser did not allow copying'));

  // --- Highlights and notes. Kept in this browser, and on claude.ai also with the page, so that they follow you to another device.
  const key = 'listen:marks:' + D.source, marks = new Map();
  try { for (const m of JSON.parse(store.get(key) || '[]')) if (sound(m)) marks.set(m.id, m); } catch {}
  function sound(m) {                                          // what comes out of storage is not trusted to be whole
    return m && typeof m.id === 'string' && (m.gone || pages[m.page] && m.color in COLORS && typeof m.note === 'string' && typeof m.text === 'string' &&
      Array.isArray(m.boxes) && m.boxes.length && m.boxes.every(b => Array.isArray(b) && b.length === 4 && b.every(Number.isFinite)));
  }
  const live = () => [...marks.values()].filter(m => !m.gone).sort((a, b) => a.page - b.page || a.order - b.order);
  let remote = null;
  const keep = () => { try { localStorage.setItem(key, JSON.stringify([...marks.values()])); return true; } catch { return false; } };
  function put(...changed) {
    for (const m of changed) { m.at = Math.max(Date.now(), (marks.get(m.id)?.at || 0) + 1); marks.set(m.id, m); }
    const kept = keep(); drawMarks(); if (remote) changed.forEach(send);
    if (!kept && !remote) toast('This browser cannot store highlights. Save the PDF before you close the page.');
  }
  const drop = m => { put({ ...m, gone: true }); toast('Highlight removed', 'Undo', () => put({ ...m })); };
  function drawMarks() {
    markLayer.forEach(l => l.replaceChildren());
    for (const m of live()) {
      const g = svg('g', { 'data-id': m.id }); m.boxes.forEach(b => g.append(box(b, { fill: COLORS[m.color] })));
      if (m.note) { const [, t, r] = m.boxes[0]; g.append(svg('circle', { cx: r + 2, cy: t, r: 3.6, class: 'dot' })); }
      markLayer[m.page].append(g);
    }
    if (!panel.hidden && tab === 'Highlights') fill();
  }
  function addMarks(color, note = '') {
    const by = new Map();
    for (const p of picked()) (by.get(p.page) || by.set(p.page, []).get(p.page)).push(p);
    const made = [...by].map(([page, ps]) => ({ id: Date.now().toString(36) + Math.random().toString(36).slice(2, 8), page, order: ps[0].line, color, note, text: joined(ps.map(p => pages[page].text[p.line][2].split(' ').slice(p.words[0], p.words[1] + 1).join(' '))), boxes: ps.map(p => boxOf(page, p.line, ...p.words)) }));
    put(...made); getSelection().removeAllRanges(); return made;
  }
  const markAt = (i, x, y) => live().findLast(m => m.page === i && m.boxes.some(([l, t, r, b]) => x >= l - 1 && x <= r + 1 && y >= t - 1 && y <= b + 1));
  // Newest wins, on both sides. A removed highlight stays as a small "gone" record, so that another device removes it too.
  let sending = Promise.resolve();
  const send = m => sending = sending.then(() => remote.doc(m.id).set(m.gone ? { id: m.id, gone: true, at: m.at } : { ...m })).catch(() => {});
  (async () => {
    const [db, user] = claude ? await Promise.all([claude('db'), claude('user')]) : [];
    const me = db && user && await user.id().catch(() => null);
    if (!me) return;
    const list = db.collection(`data/users/${me}/lists/marks`);
    list.onSnapshot(snap => {
      const theirs = new Map(snap.docs.map(d => [d.id, d.data()]));
      for (const [id, m] of theirs) if (sound(m) && !(marks.get(id)?.at >= m.at)) marks.set(id, { ...m });
      keep(); drawMarks();
      if (snap.metadata?.fromCache) return;
      const first = !remote; remote = list;
      if (first) for (const m of marks.values()) if (!(theirs.get(m.id)?.at >= m.at)) send(m);
    }, () => {});
  })().catch(() => {});

  // --- The small bar beside a selection or a highlight.
  const pick = make('div', { className: 'ui', id: 'pick', hidden: true }); pick.setAttribute('role', 'toolbar'); pick.ariaLabel = 'Highlight';
  pick.onpointerdown = e => { if (!e.target.closest('textarea')) e.preventDefault(); };            // the selection stays
  let where = null, current = null;
  const place = () => {
    if (pick.hidden || !where) return;
    const r = where(), bottom = footTop(); if (!r) return closePick();
    pick.style.left = Math.max(8, Math.min(innerWidth - pick.offsetWidth - 8, (r.left + r.right - pick.offsetWidth) / 2)) + 'px';
    const under = r.bottom + 12;
    pick.style.top = Math.max(8, Math.min(bottom - pick.offsetHeight - 8, under + pick.offsetHeight < bottom ? under : r.top - pick.offsetHeight - 12)) + 'px';
  };
  const footTop = () => document.querySelector('footer').getBoundingClientRect().top;
  const closePick = () => { saveNote(); pick.hidden = true; where = current = null; };
  let saveNote = () => {};
  const tool = (label, d, onclick) => make('button', { title: label, ariaLabel: label, onclick }, icon(d));
  const swatches = (on, use) => Object.keys(COLORS).map(c => { const b = make('button', { className: 'dye', title: c, ariaLabel: 'Highlight ' + c, onclick: () => use(c) }); b.style.setProperty('--c', COLORS[c]); b.setAttribute('aria-pressed', c === on); return b; });
  const LISTEN = 'M7 4v16l13-8z', NOTE = 'M4 4h16v12H9l-5 4zM6 6v9.500L8.300 14H18V6zM8 8h8v1.600H8zM8 11h5v1.600H8z', COPY = 'M8 3h12v14H8zM10 5v10h8V5zM4 7h2v12h10v2H4z', BIN = 'M9 3h6l1 2h4v2H4V5h4zM6 8h12l-1 13H7zM8.200 10l.7 9h6.200l.7-9z';
  function openForSelection() {
    const p = picked(); if (!p.length) return pick.hidden || current ? undefined : closePick();
    current = null; saveNote = () => {};
    where = () => { const s = getSelection(); return s.rangeCount && !s.isCollapsed ? s.getRangeAt(0).getBoundingClientRect() : null; };
    const first = p[0], b = boxOf(first.page, first.line, ...first.words);
    pick.replaceChildren(make('div', { className: 'bar' }, ...swatches(null, c => { addMarks(c); closePick(); }),
      tool('Highlight and add a note', NOTE, () => { const [m] = addMarks('yellow'); if (m) openMark(m, true); }),
      tool('Copy', COPY, () => { copy(words(picked())); }),
      tool('Listen from here', LISTEN, () => { getSelection().removeAllRanges(); closePick(); listen(first.page, b); })));
    pick.hidden = false; place();
  }
  function openMark(m, write = false) {
    saveNote(); current = m.id;
    where = () => marks.get(m.id)?.gone ? null : onScreen(m.page, m.boxes.at(-1));
    const area = make('textarea', { value: m.note, placeholder: 'Write a note', ariaLabel: 'Note', rows: 3, maxLength: 5000 });
    saveNote = () => { const now = marks.get(m.id); if (now && !now.gone && area.value.trim() !== now.note) put({ ...now, note: area.value.trim() }); };
    area.onkeydown = e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); closePick(); } };
    area.hidden = !write && !m.note;
    pick.replaceChildren(make('div', { className: 'bar' }, ...swatches(m.color, c => { saveNote(); put({ ...marks.get(m.id), color: c }); openMark(marks.get(m.id), !area.hidden); }),
      tool('Note', NOTE, () => { area.hidden = false; place(); area.focus(); }), tool('Copy', COPY, () => copy(m.text)),
      tool('Listen from here', LISTEN, () => { closePick(); listen(m.page, m.boxes[0]); }),
      tool('Remove highlight', BIN, () => { saveNote(); const now = marks.get(m.id); saveNote = () => {}; closePick(); drop(now); })), area);
    pick.hidden = false; place(); if (write) area.focus();
  }
  // The first phrase that the voice reads at or after this place on the page.
  function listen(i, [l, t, r, b]) {
    const x = (l + Math.min(r, l + 20)) / 2, y = (t + b) / 2;
    let best = null;
    for (const g of sections[i].querySelectorAll('.w,.area')) for (const q of g.querySelectorAll('rect')) {
      const [X, Y, W, H] = ['x', 'y', 'width', 'height'].map(k => +q.getAttribute(k)), dx = Math.max(X - x, 0, x - X - W), dy = Math.max(Y - y, 0, y - Y - H), d = dx + 3 * dy;
      if (!best || d < best.d) best = { d, g };
    }
    if (!best) return toast('Nothing is read aloud on this page');
    seek(best.g); play();
  }
  let down = false, late, was = false;
  addEventListener('pointerdown', e => { down = true; if (inside(e)) return; was = !getSelection().isCollapsed && picked().length > 0 || !pick.hidden; if (current) closePick(); }, true);
  for (const ev of ['pointerup', 'pointercancel']) addEventListener(ev, () => { down = false; later(); }, true);
  const later = () => { clearTimeout(late); late = setTimeout(() => { if (!down && !pick.contains(document.activeElement)) openForSelection(); }, 180); };
  document.addEventListener('selectionchange', later);
  addEventListener('scroll', place, { passive: true }); paper.addEventListener('scroll', place, { passive: true }); addEventListener('resize', place);
  // The player asks this first. True: the click was for the viewer, so nothing is played.
  function click(e) {
    if (inside(e) || e.target.closest('a')) return true;
    if (was) { was = false; if (!picked().length && !current) closePick(); return true; }
    const s = e.target.closest('section'); if (!s) return false;
    const g = document.elementsFromPoint(e.clientX, e.clientY).map(x => x.closest('.marks g')).find(Boolean);
    const m = g && marks.get(g.dataset.id); if (!m) return false;
    openMark(m); return true;
  }

  // --- Search. Words split over two lines are found too.
  const plain = s => s.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase();
  let index = null, hits = [], at = -1;
  const indexed = () => index ??= pages.map(({ text }) => {
    let all = ''; const from = [];
    text.forEach(([, , line], n) => line.split(' ').forEach((word, k, ws) => {
      const t = plain(word), end = k === ws.length - 1, soft = t.endsWith('\u00ad'), piece = soft ? t.slice(0, -1) : end && /\p{L}-$/u.test(t) ? t : t + ' ';
      all += piece; for (let c = 0; c < piece.length; c++) from.push([n, k]);
    }));
    return { all, from };
  });
  const input = make('input', { type: 'search', placeholder: 'Search the paper', ariaLabel: 'Search the paper', enterKeyHint: 'search', autocomplete: 'off' });
  const count = make('span', { role: 'status' });
  const find = make('div', { className: 'ui', id: 'find', hidden: true }, input, count,
    tool('Previous result', 'M12 8l7 7-1.400 1.400L12 10.800l-5.600 5.600L5 15z', () => step(-1)), tool('Next result', 'M12 16l7-7-1.400-1.400L12 13.200 6.400 7.600 5 9z', () => step(1)), tool('Close search', 'M6.400 5L5 6.400 10.600 12 5 17.600 6.400 19 12 13.400 17.600 19 19 17.600 13.400 12 19 6.400 17.600 5 12 10.600z', () => closeFind()));
  function search() {
    const q = plain(input.value).replace(/\s+/g, ' ').trim(); hits = []; at = -1;
    if (q.length > 1) indexed().forEach(({ all, from }, page) => {
      for (let i = all.indexOf(q); i >= 0 && hits.length < 2000; i = all.indexOf(q, i + q.length)) {
        const lines = new Map(); for (let c = i; c < i + q.length; c++) { const [n, k] = from[c], w = lines.get(n); if (w) w[1] = k; else lines.set(n, [k, k]); }
        hits.push({ page, boxes: [...lines].map(([n, w]) => boxOf(page, n, ...w)) });
      }
    });
    hitLayer.forEach(l => l.replaceChildren());
    hits.forEach((h, i) => { const g = svg('g', { 'data-i': i }); h.boxes.forEach(b => g.append(box(b))); hitLayer[h.page].append(g); });
    const seen = sections.findIndex(s => s.getBoundingClientRect().bottom > 60);
    if (hits.length) { at = Math.max(0, hits.findIndex(h => h.page >= seen)) - 1; step(1); } else count.textContent = q.length > 1 ? 'None' : '';
  }
  function step(d) {
    if (!hits.length) return;
    paper.querySelector('.hits .now')?.classList.remove('now'); at = (at + d + hits.length) % hits.length;
    paper.querySelector(`.hits [data-i="${at}"]`).classList.add('now'); count.textContent = `${at + 1} of ${hits.length}`; go(hits[at].page, hits[at].boxes[0]);
  }
  const openFind = () => { if (innerWidth < 700) closePanel(); find.hidden = false; input.focus(); input.select(); };
  const closeFind = () => { find.hidden = true; hits = []; hitLayer.forEach(l => l.replaceChildren()); input.blur(); };
  let typing; input.oninput = () => { clearTimeout(typing); typing = setTimeout(search, 200); };
  input.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); if (typing) { clearTimeout(typing); typing = null; } if (!hits.length) search(); else step(e.shiftKey ? -1 : 1); } };

  // --- The panel: contents, pages, highlights, and what can be done with the whole paper.
  let tab = 'Contents';
  const body = make('div', { className: 'list' }), tabs = make('div', { className: 'tabs' }), acts = make('div', { className: 'acts' });
  const panel = make('aside', { className: 'ui', id: 'panel', hidden: true, ariaLabel: 'Paper tools' }, tabs, acts, body);
  for (const t of ['Contents', 'Pages', 'Highlights']) tabs.append(make('button', { textContent: t, onclick: () => { tab = t; fill(); } }));
  tabs.append(make('button', { className: 'x', ariaLabel: 'Close', onclick: () => closePanel() }, icon('M6.400 5L5 6.400 10.600 12 5 17.600 6.400 19 12 13.400 17.600 19 19 17.600 13.400 12 19 6.400 17.600 5 12 10.600z')));
  const act = (label, onclick) => { const b = make('button', { textContent: label, onclick }); acts.append(b); return b; };
  act('Search', () => openFind()); act('Rotate', () => rotate(turn + 90));
  if (!claude) act('Print', () => print());                    // claude.ai does not let a page print
  act('Save PDF', () => savePdf());
  const nowPage = () => { const mid = innerHeight * .4; return Math.max(0, sections.findLastIndex(s => s.getBoundingClientRect().top < mid)); };
  const toPage = i => { if (innerWidth < 700) closePanel(); setFollow(false); scrollBy({ top: sections[i].getBoundingClientRect().top - 8, behavior: smooth() }); };
  function fill() {
    [...tabs.children].forEach(b => b.setAttribute('aria-pressed', b.textContent === tab));
    body.className = 'list ' + tab.toLowerCase();
    if (tab === 'Contents') body.replaceChildren(...D.sections.map(([name, t]) => make('button', { textContent: name, onclick: () => { if (innerWidth < 700) closePanel(); seek(t); } })));
    if (tab === 'Pages') {
      const box = make('input', { type: 'number', min: 1, max: pages.length, placeholder: `Page, 1 to ${pages.length}`, ariaLabel: 'Go to page', inputMode: 'numeric' });
      const now = nowPage();
      body.replaceChildren(make('form', { onsubmit: e => { e.preventDefault(); const n = Math.round(+box.value); if (n >= 1 && n <= pages.length) toPage(n - 1); } }, box, make('button', { textContent: 'Go' })),
        ...sections.map((s, i) => { const b = make('button', { ariaLabel: `Page ${i + 1}`, onclick: () => toPage(i) }, make('img', { src: s.querySelector('img').src, alt: '', loading: 'lazy', style: `aspect-ratio:${pages[i].w}/${pages[i].h}` }), String(i + 1)); if (i === now) b.setAttribute('aria-current', 'page'); return b; }));
    }
    if (tab === 'Highlights') {
      const all = live();
      body.replaceChildren(...(all.length ? [make('button', { className: 'all', textContent: 'Copy all as text', onclick: () => copy(all.map(m => `p. ${m.page + 1}: ${m.text}${m.note ? '\n  Note: ' + m.note : ''}`).join('\n\n')) }),
        ...all.map(m => { const b = make('button', { onclick: () => { if (innerWidth < 700) closePanel(); go(m.page, m.boxes[0]); openMark(m); } }, make('small', { textContent: `Page ${m.page + 1}` }), make('span', { textContent: m.text.length > 180 ? m.text.slice(0, 180) + '…' : m.text }), ...(m.note ? [make('em', { textContent: m.note })] : [])); b.style.setProperty('--c', COLORS[m.color]); return b; })]
        : [make('p', { textContent: 'No highlights yet. Select some text on a page (on a phone, press and hold a word), then choose a colour or add a note.' })]));
    }
  }
  const button = document.getElementById('tools');
  const closePanel = () => { panel.hidden = true; button.setAttribute('aria-expanded', false); document.body.classList.remove('paneled'); };
  button.hidden = false; button.onclick = () => { if (!panel.hidden) return closePanel(); panel.hidden = false; button.setAttribute('aria-expanded', true); document.body.classList.add('paneled'); fill(); };

  let turn = +store.get('listen:turn:' + D.source) || 0;
  function rotate(to) {
    turn = to % 360; store.set('listen:turn:' + D.source, turn); const i = nowPage();
    paper.style.setProperty('--turn', turn + 'deg'); paper.classList.toggle('side', turn % 180 !== 0); paper.classList.toggle('turned', turn !== 0);
    sections[i].scrollIntoView({ block: 'start' });
  }
  if (turn) rotate(turn);
  async function print() {
    const imgs = sections.map(s => s.querySelector('img')); imgs.forEach(i => i.loading = 'eager');
    await Promise.all(imgs.map(i => i.decode().catch(() => {}))); window.print();
  }

  // --- Save: the highlights and notes are added to the original file, as real PDF annotations. PDF.js does the writing.
  const bytes = id => { const t = document.getElementById(id)?.textContent; return t ? Uint8Array.from(atob(t), c => c.charCodeAt(0)) : null; };
  let lib;
  const pdfjs = () => lib ??= (async () => {
    const from = (id, file) => { const b = bytes(id); return b ? URL.createObjectURL(new Blob([b], { type: 'text/javascript' })) : new URL(file, document.baseURI).href; };
    globalThis.pdfjsWorker = await import(from('pdfjs-worker', 'pdf.worker.min.mjs'));
    return import(from('pdfjs', 'pdf.min.mjs'));
  })().catch(e => { lib = null; throw e; });
  async function savePdf(data = bytes('pdf')) {
    if (!data) return toast('This page does not hold the original PDF. Choose it, and your highlights are added to a copy.', 'Choose PDF', () => {
      const f = make('input', { type: 'file', accept: '.pdf,application/pdf' }); f.onchange = async () => { if (f.files[0]) savePdf(new Uint8Array(await f.files[0].arrayBuffer())); }; f.click();
    }, 30000);
    let task;
    try {
      toast('Preparing the PDF', null, null, 60000);
      const digest = globalThis.crypto?.subtle ? [...new Uint8Array(await crypto.subtle.digest('SHA-256', data))].map(b => b.toString(16).padStart(2, '0')).join('').slice(0, 16) : D.source;
      const L = await pdfjs(); task = L.getDocument({ data, isEvalSupported: false, verbosity: 0 });
      const doc = await task.promise;
      const same = doc.numPages === pages.length;
      let n = 0;
      for (const m of same ? live() : []) {
        const page = await doc.getPage(m.page + 1), [x0, y0, x1, y1] = page.view;
        if (Math.abs(x1 - x0 - pages[m.page].w) > 1 || Math.abs(y1 - y0 - pages[m.page].h) > 1) throw 'other';
        const quads = m.boxes.map(([l, t, r, b]) => [x0 + l, y1 - t, x0 + r, y1 - b]), xs = quads.flatMap(q => [q[0], q[2]]), ys = quads.flatMap(q => [q[1], q[3]]), rect = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
        doc.annotationStorage.setValue('pdfjs_internal_editor_' + n++, { annotationType: L.AnnotationEditorType.HIGHLIGHT, color: [1, 3, 5].map(i => parseInt(COLORS[m.color].slice(i, i + 2), 16)), opacity: 1, pageIndex: m.page, rect, rotation: 0,
          quadPoints: quads.flatMap(([l, t, r, b]) => [l, t, r, t, l, b, r, b]), outlines: quads.map(([l, t, r, b]) => [l, b, l, t, r, t, r, b]), structTreeParentId: null, user: '',
          ...(m.note ? { popup: { contents: m.note, deleted: false, rect: [rect[2], rect[3] - 90, rect[2] + 180, rect[3]] } } : {}) });
      }
      if (!same) throw 'other';
      const file = new Blob([n ? await doc.saveDocument() : await doc.getData()], { type: 'application/pdf' }), filename = D.name + (n ? ' (highlighted)' : '') + '.pdf';
      if (claude) {
        const d = await claude('downloads'); if (!d) throw 'here';
        await d.save({ filename, data: file });
      } else { const a = make('a', { href: URL.createObjectURL(file), download: filename }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); }
      toast(digest === D.source ? `Saved with ${n} highlight${n === 1 ? '' : 's'}` : 'Saved. This was not the exact same file, so check that the highlights are in the right place.', null, null, digest === D.source ? 4000 : 12000);
    } catch (e) {
      toast(e === 'other' ? 'That is a different PDF. Choose the one this page was made from.' : e?.code === 'declined' ? 'Not saved' : e === 'here' || e?.code ? 'This app cannot save files. Open the page in a browser on a computer.' : 'The PDF could not be saved: ' + (e?.message || e), null, null, 10000);
    } finally { task?.destroy(); }
  }

  const note = make('div', { className: 'ui', id: 'toast', hidden: true, role: 'status' }); let fading;
  function toast(text, label, onclick, ms = 5000) {
    clearTimeout(fading); note.replaceChildren(make('span', { textContent: text }), ...(label ? [make('button', { textContent: label, onclick: () => { note.hidden = true; onclick(); } })] : []));
    note.hidden = false; fading = setTimeout(() => note.hidden = true, ms);
  }
  document.body.append(panel, find, pick, note);
  addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === 'f') { e.preventDefault(); openFind(); }
    if (e.key === 'Escape') { if (!pick.hidden) { closePick(); getSelection().removeAllRanges(); } else if (!find.hidden) closeFind(); else if (!panel.hidden) closePanel(); }
  });
  addEventListener('pagehide', () => saveNote());
  drawMarks();
  return { click };
}
