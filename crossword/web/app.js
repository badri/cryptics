'use strict';
const $ = id => document.getElementById(id);
const BLOCK = '#';
const KEY = 'cryptic-crossword-v1';

// ink[i]: undefined = typed by the person; a number = pencilled in by the solver or autofill (0..1 sure)
let S = { width: 15, height: 15, cells: [], ink: {}, clues: {}, title: '', author: '', solution: null, mode: 'solve', id: null, log: {}, ms: 0, touched: 0, base: null };
let slots = [], byCell = [], at = 0, dir = 'A', editing = false, busy = false, flagged = new Set(), wrong = new Set();
let panel = {};            // results shown in the helper, keyed to one slot

const el = (tag, props = {}, ...kids) => {
  const n = Object.assign(document.createElement(tag), props);
  n.append(...kids.filter(k => k != null));
  return n;
};
const say = (text, error = false) => { $('status').textContent = text; $('status').classList.toggle('error', error); };

async function api(name, body) {
  const r = await fetch('/api/' + name, { method: 'POST', body: JSON.stringify(body) }).catch(() => null);
  if (!r) throw new Error('The solver is not responding. Check that it is still running');
  const d = await r.json();
  if (!r.ok) throw new Error(d.error);
  return d;
}

// -- model ------------------------------------------------------------------
function layout() {
  const { width: w, height: h, cells: c } = S;
  const open = (r, q) => r >= 0 && r < h && q >= 0 && q < w && c[r * w + q] !== BLOCK;
  slots = []; byCell = c.map(() => ({}));
  let n = 0;
  for (let r = 0; r < h; r++) for (let q = 0; q < w; q++) {
    if (!open(r, q)) continue;
    const a = !open(r, q - 1) && open(r, q + 1), d = !open(r - 1, q) && open(r + 1, q);
    if (a || d) n++;
    const add = (dir, dr, dq) => {
      const cells = [];
      for (let y = r, x = q; open(y, x); y += dr, x += dq) cells.push(y * w + x);
      const s = { id: n + dir, number: n, dir, cells };
      slots.push(s);
      cells.forEach(k => byCell[k][dir] = s);
    };
    if (a) add('A', 0, 1);
    if (d) add('D', 1, 0);
  }
  slots.sort((a, b) => a.dir < b.dir ? -1 : a.dir > b.dir ? 1 : a.number - b.number);
}
const slot = () => byCell[at]?.[dir] || byCell[at]?.[dir === 'A' ? 'D' : 'A'];
const pattern = s => s.cells.map(k => S.cells[k] || '.').join('');
const inked = s => s.cells.map(k => S.cells[k] && S.ink[k] === undefined ? S.cells[k] : '.').join('');
const enumOf = s => {
  const e = S.clues[s.id]?.enum || '';
  const sum = (e.match(/\d+/g) || []).reduce((t, x) => t + +x, 0);
  return sum === s.cells.length ? e : String(s.cells.length);
};
// The puzzle as the server wants it; pencilled letters are left out unless asked for
const payload = pencil => ({ ...S, cells: S.cells.map((c, i) => c === BLOCK || pencil || S.ink[i] === undefined ? c : '') });

// -- progress ---------------------------------------------------------------
// S.log[slot id]: { hints: how many were shown, seen: the answer was given away, at: S.ms when first filled }
// S.ms: time spent. S.touched: last change here. S.base: the last version known to be stored by the server.
const TAB = Math.random().toString(36).slice(2, 12), IDLE = 5 * 60e3;
let linked = false, signature = '', saveTimer, saving = null, blocked = false, lastSeen = Date.now(), lastTick = Date.now(), unsavedMs = 0;
const logOf = s => S.log[s.id] ||= {};
const sign = () => JSON.stringify([S.cells, S.ink, S.log, S.clues]);
const isFull = s => s.cells.every(k => S.cells[k]);
const isDone = () => !!S.solution && S.cells.every((c, i) => c === BLOCK || (c && c === S.solution[i]));

function summary() {
  const full = slots.filter(isFull);
  const given = full.filter(s => S.log[s.id]?.seen || s.cells.some(k => S.ink[k] !== undefined));
  const hinted = full.filter(s => !given.includes(s) && S.log[s.id]?.hints);
  return { filled: full.length, total: slots.length, given: given.length, hinted: hinted.length, alone: full.length - given.length - hinted.length, ms: Math.round(S.ms), done: isDone() };
}
const duration = ms => { const m = Math.round(ms / 60e3); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`; };
const describe = p => [p.done ? 'Solved' : `${p.filled} of ${p.total} filled`, p.filled && `${p.alone} on your own`, p.hinted && `${p.hinted} with hints`, p.given && `${p.given} given`, duration(p.ms)].filter(Boolean).join(' · ');

function save() {
  if (blocked) return;
  slots.forEach(s => { if (S.mode === 'solve' && isFull(s) && logOf(s).at === undefined) logOf(s).at = Math.round(S.ms); });
  const now = sign();
  if (now !== signature) { signature = now; touch(); }
  localStorage.setItem(KEY, JSON.stringify(S));
}
function touch() {
  S.touched = Date.now(); unsavedMs = 0;
  clearTimeout(saveTimer); saveTimer = setTimeout(store, 700);
}
// Send the puzzle to the server, which keeps one file per puzzle in data/progress/
async function store() {
  clearTimeout(saveTimer);
  if (saving) await saving;
  if (blocked || !S.id || S.mode !== 'solve' || !S.touched || S.touched === S.base) return;
  const mine = S, touched = S.touched;
  const body = JSON.stringify({ state: { ...S, summary: summary() }, tab: TAB, base: S.base });
  saving = fetch('/api/save', { method: 'POST', body, keepalive: body.length < 60000 }).then(async r => {
    const d = await r.json();
    if (!r.ok) throw new Error(d.error);
    if (d.conflict) { if (S === mine) { blocked = true; say('This puzzle has newer progress from another tab. Reload this page to continue from there.', true); } return; }
    mine.base = touched;
    if (S === mine) localStorage.setItem(KEY, JSON.stringify(S));
  }).catch(() => say('Progress is saved in this browser only, because the app is not responding.', true)).finally(() => { saving = null; });
  return saving;
}
for (const e of ['pointermove', 'pointerdown', 'keydown', 'wheel', 'touchstart']) addEventListener(e, () => { lastSeen = Date.now(); }, { passive: true });
setInterval(() => {
  const now = Date.now(), passed = Math.min(now - lastTick, 2000); lastTick = now;
  if (blocked || S.mode !== 'solve' || !S.id || document.hidden || now - lastSeen > IDLE || isDone()) return;
  S.ms += passed; unsavedMs += passed;
  showProgress();
  if (unsavedMs > 30e3) { touch(); localStorage.setItem(KEY, JSON.stringify(S)); }
}, 1000);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) { if (unsavedMs) touch(); store(); } else lastSeen = lastTick = Date.now();
});
const showProgress = () => { $('progress').textContent = S.id ? describe(summary()) : ''; };

function load(p, mode) {
  S = { id: p.id || null, log: p.log || {}, ms: p.ms || 0, touched: p.touched || 0, base: p.base ?? null, width: p.width, height: p.height, cells: p.cells, ink: p.ink || {}, clues: p.clues || {}, title: p.title || '', author: p.author || '', solution: p.solution || null, mode: mode || S.mode };
  if (S.mode === 'set' && S.solution && !S.cells.some(c => c && c !== BLOCK)) S.cells = [...S.solution];
  layout();
  at = slots[0]?.cells[0] ?? 0; dir = slots[0]?.dir || 'A';
  wrong.clear(); flagged.clear(); panel = {}; hintCache.clear(); blocked = false; unsavedMs = 0;
  signature = sign();
  document.title = S.title || 'Cryptic crossword';
  // Each puzzle has its own address, such as /#hindu-14982
  if (location.hash.slice(1) !== (S.id || '')) history[linked ? 'pushState' : 'replaceState'](null, '', S.id ? '#' + S.id : location.pathname);
  linked = true;
  $('helper').replaceChildren();                           // its clue box belongs to the previous puzzle
  $('title').value = S.title;
  setMode(S.mode);
}

// -- drawing ----------------------------------------------------------------
function draw() {
  const g = $('grid'), cur = slot(), inWord = new Set(cur?.cells);
  g.style.gridTemplateColumns = `repeat(${S.width}, 1fr)`;
  g.style.setProperty('--w', S.width);
  g.classList.toggle('editing', editing);
  const numbers = {};
  slots.forEach(s => numbers[s.cells[0]] = s.number);
  if (g.children.length !== S.cells.length) {
    g.replaceChildren(...S.cells.map((_, i) => { const c = el('div'); c.dataset.i = i; return c; }));
  }
  S.cells.forEach((c, i) => {
    const n = g.children[i];
    if (c === BLOCK) { n.className = 'cell block' + (flagged.has(i) ? ' flag' : ''); n.replaceChildren(); return; }
    const sure = S.ink[i];
    n.className = 'cell' + (inWord.has(i) ? ' word' : '') + (i === at && !editing ? ' cursor' : '')
      + (c && sure !== undefined ? (sure >= .6 ? ' pencil' : ' doubt') : '')
      + (wrong.has(i) ? ' wrong' : '') + (flagged.has(i) ? ' flag' : '');
    n.replaceChildren(...(numbers[i] ? [el('i', { textContent: numbers[i] })] : []), el('span', { textContent: c }));
  });
  $('current').replaceChildren(...(cur ? [
    el('b', { textContent: `${cur.number} ${cur.dir === 'A' ? 'across' : 'down'}` }),
    el('span', { textContent: S.clues[cur.id]?.text ? `${S.clues[cur.id].text} (${enumOf(cur)})` : `No clue yet (${enumOf(cur)})`, className: S.clues[cur.id]?.text ? '' : 'empty' }),
  ] : []));
  for (const [d, id] of [['A', 'across'], ['D', 'down']]) {
    $(id).replaceChildren(...slots.filter(s => s.dir === d).map(s => {
      const text = S.clues[s.id]?.text, full = !pattern(s).includes('.');
      const li = el('li', { className: (s === cur ? 'active ' : '') + (full ? 'full' : '') },
        el('b', { textContent: s.number }),
        el('span', { className: text ? '' : 'empty', textContent: `${text || (full && S.mode === 'set' ? pattern(s).toUpperCase() : 'No clue yet')} (${enumOf(s)})` }));
      li.onclick = () => { go(s); focusKeys(); };
      return li;
    }));
  }
  const list = $('across').parentElement, active = list.querySelector('.active');
  if (active && list.scrollHeight > list.clientHeight) {
    const top = active.offsetTop - list.offsetTop;
    if (top < list.scrollTop || top + active.offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = top - list.clientHeight / 3;
  }
}

function render() { draw(); helper(); save(); showProgress(); }

function setMode(mode) {
  S.mode = mode;
  document.body.className = mode === 'set' ? 'setting' : 'solving';
  $('mode-solve').setAttribute('aria-pressed', mode === 'solve');
  $('mode-set').setAttribute('aria-pressed', mode === 'set');
  if (mode === 'solve') setEditing(false);
  render();
  if (mode === 'set') checkGrid();
}

function setEditing(on) {
  editing = on;
  $('blocks').setAttribute('aria-pressed', on);
  $('blocks').textContent = on ? 'Finish blocks' : 'Edit blocks';
}

// -- moving and typing ------------------------------------------------------
const focusKeys = () => $('keys').focus({ preventScroll: true });
function go(s, k) {
  dir = s.dir;
  at = k ?? s.cells.find(x => !S.cells[x]) ?? s.cells[0];
  render();
}
function step(by) {
  const s = slot(); if (!s) return;
  const k = s.cells[s.cells.indexOf(at) + by];
  if (k !== undefined) at = k;
}
function put(ch) {
  S.cells[at] = ch; delete S.ink[at]; wrong.delete(at);
  panel = {};
}
function arrow(dr, dq) {
  const want = dq ? 'A' : 'D';
  if (dir !== want && byCell[at]?.[want]) { dir = want; return; }
  let r = Math.floor(at / S.width), q = at % S.width;
  for (;;) {
    r += dr; q += dq;
    if (r < 0 || q < 0 || r >= S.height || q >= S.width) return;
    if (S.cells[r * S.width + q] !== BLOCK) { at = r * S.width + q; dir = byCell[at][want] ? want : dir; return; }
  }
}
$('keys').addEventListener('keydown', e => {
  if (e.ctrlKey || e.metaKey || e.altKey || busy) return;
  const moves = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] };
  if (moves[e.key]) arrow(...moves[e.key]);
  else if (e.key === 'Backspace') { if (!S.cells[at]) step(-1); put(''); changed(); }
  else if (e.key === 'Delete') { put(''); changed(); }
  else if (e.key === ' ') { if (byCell[at]?.[dir === 'A' ? 'D' : 'A']) dir = dir === 'A' ? 'D' : 'A'; }
  else if (e.key === 'Enter') { const i = slots.indexOf(slot()); return e.preventDefault(), go(slots[(i + (e.shiftKey ? slots.length - 1 : 1)) % slots.length]); }
  else if (/^[a-z]$/i.test(e.key)) { put(e.key.toLowerCase()); step(1); changed(); }
  else return;
  e.preventDefault(); render();
});
// Phone keyboards send input events without usable key names
$('keys').addEventListener('input', e => {
  const ch = (e.target.value.match(/[a-z]/i) || [])[0]; e.target.value = '';
  if (ch && !busy) { put(ch.toLowerCase()); step(1); changed(); render(); }
});
$('grid').addEventListener('click', e => {
  const c = e.target.closest('.cell'); if (!c || busy) return;
  const i = +c.dataset.i;
  if (editing) return toggleBlock(i);
  if (S.cells[i] === BLOCK) return;
  if (i === at) { if (byCell[i][dir === 'A' ? 'D' : 'A']) dir = dir === 'A' ? 'D' : 'A'; }
  else { at = i; if (!byCell[i][dir]) dir = dir === 'A' ? 'D' : 'A'; }
  render(); focusKeys();
});
function toggleBlock(i) {
  const to = S.cells[i] === BLOCK ? '' : BLOCK;
  // Clue numbers shift when blocks move, so carry clues by where their answers start
  const kept = {};
  slots.forEach(s => { if (S.clues[s.id]) kept[s.cells[0] + s.dir] = S.clues[s.id]; });
  for (const k of new Set([i, $('symmetry').checked ? S.cells.length - 1 - i : i])) { S.cells[k] = to; delete S.ink[k]; }
  S.solution = null; S.id = null;                         // a different puzzle from here on
  layout();
  S.clues = {};
  slots.forEach(s => { const c = kept[s.cells[0] + s.dir]; if (c) S.clues[s.id] = c; });
  if (S.cells[at] === BLOCK || !slot()) { at = slots[0]?.cells[0] ?? 0; dir = slots[0]?.dir || 'A'; }
  panel = {};
  render(); changed();
}

let timer;
function changed() { if (S.mode === 'set') { clearTimeout(timer); timer = setTimeout(checkGrid, 350); } }
async function checkGrid() {
  const { issues } = await api('check', { puzzle: payload(true) }).catch(() => ({ issues: [] }));
  $('issues').replaceChildren(...issues.slice(0, 8).map(x => {
    const b = el('button', { type: 'button', textContent: x.text });
    b.onmouseenter = b.onfocus = () => { flagged = new Set(x.cells); draw(); };
    b.onmouseleave = b.onblur = () => { flagged.clear(); draw(); };
    return el('li', {}, b);
  }), ...(issues.length > 8 ? [el('li', { textContent: `and ${issues.length - 8} more` })] : []));
}

function enter(s, word, sure) {
  s.cells.forEach((k, j) => {
    if (S.cells[k] === word[j] && S.ink[k] === undefined) return;
    S.cells[k] = word[j]; wrong.delete(k);
    if (sure === undefined) delete S.ink[k]; else S.ink[k] = sure;
  });
  panel = {}; render(); changed();
}

// -- helper panel -----------------------------------------------------------
function reading(sol) {
  const box = el('div', { className: 'reading' });
  const dl = el('dl');
  const row = (a, b, note) => dl.append(el('dt', { textContent: a }), el('dd', {}, b, note ? el('small', { textContent: ' ' + note }) : null));
  const strength = sol.definitionStrength;
  if (sol.kind === 'cryptic definition') row('Whole clue', 'reads as a cryptic definition');
  else if (sol.kind === 'fits the pattern only') box.append(el('p', { textContent: 'It fits the letters, but I found no link to the clue.' }));
  else row(sol.definition, 'definition', strength < .05 ? 'not in my reference lists' : strength < .5 ? 'loose match' : '');
  if (sol.secondDefinition) row(sol.secondDefinition, 'second definition');
  sol.steps.forEach(s => row(s.clue, el('b', { textContent: s.out }), s.how + (s.note ? ` (${s.note})` : '')));
  if (dl.children.length) box.append(dl);
  if (sol.unexplained.length) box.append(el('p', { className: 'empty', textContent: `Not explained: ${sol.unexplained.join(', ')}` }));
  return box;
}
const percent = c => c >= .995 ? '99%' : c < .01 ? 'under 1%' : Math.round(c * 100) + '%';

function answerRow(sol, s, open) {
  const use = el('button', { type: 'button', textContent: 'Enter', ariaLabel: `Enter ${sol.display}` });
  use.onclick = e => { e.preventDefault(); enter(s, sol.answer); };
  return el('details', { className: 'answer', open },
    el('summary', {}, el('strong', { textContent: sol.display.toUpperCase() }), el('span', { textContent: percent(sol.confidence) }), use),
    reading(sol));
}

// Run a request for the current slot; results are dropped if the person has moved on
async function ask(kind, name, body) {
  const s = slot();
  if (kind === 'suggest' && inked(s).includes('.')) { logOf(s).seen = true; save(); }
  panel = { id: s.id, kind, loading: true }; const mine = panel; helper();
  try { mine.data = await api(name, body); } catch (e) { mine.error = e.message; }
  mine.loading = false;
  if (panel === mine) helper();
}

// Hints come from the server as a list of steps, each giving away a little more
const hintCache = new Map();
const answerOf = s => { const a = S.solution ? s.cells.map(k => S.solution[k]) : []; return a.every(Boolean) ? a.join('') : ''; };
function hintsFor(s) {
  const body = { text: S.clues[s.id]?.text || '', enum: enumOf(s), answer: answerOf(s) }, key = JSON.stringify(body);
  if (!hintCache.has(key)) {
    const entry = { loading: true };
    hintCache.set(key, entry);
    entry.ready = api('hints', body).then(d => Object.assign(entry, d), e => { entry.error = e.message; hintCache.delete(key); }).finally(() => { entry.loading = false; });
  }
  return hintCache.get(key);
}
async function nextHint(s) {
  const mine = S, h = hintsFor(s);
  if (h.loading) { panel = { id: s.id, loading: true }; helper(); await h.ready; }
  if (S !== mine) return;
  if (slot() === s) panel = h.error ? { id: s.id, error: h.error } : {};
  if (!h.error) {
    const log = logOf(s);
    log.hints = Math.min((log.hints || 0) + 1, h.steps.length);
    if (log.hints === h.steps.length) log.seen = true;
  }
  render();
}
function hintList(s, h, shown) {
  const list = el('ol', { className: 'hints', ariaLabel: 'Hints' }, ...h.steps.slice(0, shown).map((x, i) => {
    if (i < h.steps.length - 1) return el('li', {}, el('h3', { textContent: x.title }), el('p', { textContent: x.text }));
    const use = el('button', { type: 'button', textContent: 'Enter' });
    use.onclick = () => enter(s, x.text.toLowerCase());
    return el('li', {}, el('h3', { textContent: x.title }), el('div', { className: 'reveal' }, el('strong', { textContent: x.text }), use),
      ...(x.note ? [el('p', { textContent: x.note }), el('small', { textContent: 'The note is from the blog: * anagram, <= reversed, {A{B}C} one piece inside another, ~ sounds like, [T] hidden, [DD] double definition, [CD] cryptic definition. Small letters are left out.' })] : []));
  }));
  if (h.source !== 'blog') list.append(el('li', {}, el('small', { textContent: h.source === 'guess'
    ? 'This puzzle has no stored solution. These hints follow the solver’s best guess, so they may be wrong.'
    : 'There are no blog notes for this clue. These hints are the solver’s own reading, so they may be wrong.' })));
  return list;
}

function helper() {
  const h = $('helper'), s = slot();
  if (!s) return h.replaceChildren(el('p', { textContent: 'Open some squares to make room for answers.' }));
  if (panel.id && panel.id !== s.id) panel = {};
  const text = S.clues[s.id]?.text || '', word = pattern(s), full = !word.includes('.');
  // Keep the text box (and its cursor) if only the results changed
  let form = h.querySelector('.form');
  if (!form || form.dataset.id !== s.id) {
    const input = el('textarea', { rows: 2, value: text }), num = el('input', { value: S.clues[s.id]?.enum || '', placeholder: String(s.cells.length) });
    const write = () => { S.clues[s.id] = { text: input.value.trim(), enum: num.value.trim() }; draw(); save(); };
    input.oninput = () => {
      const m = input.value.match(/^(.*\S)\s*\(([\d,\- ]+)\)\s*$/s);      // a pasted "(3,4)" moves to its own box
      if (m) { input.value = m[1]; num.value = m[2].replace(/ /g, ''); }
      write();
    };
    num.oninput = write;
    form = el('div', { className: 'form' },
      el('label', { className: 'field' }, `Clue for ${s.number} ${s.dir === 'A' ? 'across' : 'down'}`, input),
      el('label', { className: 'field' }, 'Word lengths', num));
    form.dataset.id = s.id;
  }
  const body = el('div'), row = el('div', { className: 'row' });
  const button = (label, fn, primary, disabled) => { const b = el('button', { type: 'button', textContent: label, className: primary ? 'primary' : '', disabled: disabled || panel.loading }); b.onclick = fn; row.append(b); };
  const clue = () => ({ text: S.clues[s.id]?.text || '', enum: enumOf(s) });
  if (S.mode === 'solve') {
    const shown = S.log[s.id]?.hints || 0, h = shown ? hintsFor(s) : null;
    if (h?.loading && !panel.loading) h.ready.then(() => { if (slot() === s) helper(); });
    const steps = h?.steps;
    if (!steps || shown < steps.length) button(!shown ? 'Hint' : steps && shown === steps.length - 1 ? 'Show the answer' : 'Next hint', () => nextHint(s), true, !text);
    button('Suggest answers', () => ask('suggest', 'clue', { ...clue(), pattern: inked(s) }), false, !text);
    if (steps) form.hints = hintList(s, h, shown); else form.hints = null;
    if (full) button(`Explain ${word.toUpperCase()}`, () => ask('explain', 'explain', { ...clue(), answer: word }));
  } else if (full) {
    button('Test this clue', () => ask('test', 'test', { ...clue(), answer: word }), true);
    button('Wordplay ideas', () => ask('ideas', 'ideas', { answer: word }));
  } else button('Find words that fit', () => ask('options', 'options', { puzzle: payload(true), slot: s.id }), true);
  body.append(row);
  if (S.mode === 'solve' && form.hints) body.append(form.hints);

  if (panel.loading) body.append(el('p', { className: 'empty', textContent: 'Working on it…' }));
  else if (panel.error) body.append(el('p', { textContent: panel.error }));
  else if (panel.data) body.append(...results[panel.kind](panel.data, s, word));
  h.replaceChildren(form, body);
}

const results = {
  suggest: (d, s) => d.solutions.length ? d.solutions.map((x, i) => answerRow(x, s, i === 0)) : [el('p', { textContent: 'No word I know fits these letters. One of the crossing letters may be wrong.' })],
  explain: d => [reading(d.solution)],
  test: (d, s, word) => {
    const verdict = d.rank === 1 ? 'The solver gets this first time, with no crossing letters.'
      : d.rank <= 10 ? `The solver ranks your answer number ${d.rank}, with no crossing letters.`
      : 'The solver would need crossing letters for this one.';
    return [el('p', { textContent: verdict }), el('h2', { textContent: `How it reads ${word.toUpperCase()}` }), reading(d.solution),
      ...(d.rivals.length ? [el('h2', { textContent: 'Other answers it considered' }), ...d.rivals.map(r => el('details', { className: 'answer' }, el('summary', {}, el('strong', { textContent: r.display.toUpperCase() }), el('span', { textContent: percent(r.confidence) })), reading(r)))] : [])];
  },
  options: (d, s) => d.options.length ? [
    el('p', { className: 'empty', textContent: 'Orange words leave a crossing answer with few or no choices.' }),
    el('div', { className: 'chips' }, ...d.options.map(o => {
      const b = el('button', { type: 'button', textContent: o.display.toUpperCase(), className: o.crossings < 5 ? 'tight' : '' });
      b.onclick = () => {
        const parts = o.display.split(' ');
        S.clues[s.id] = { text: S.clues[s.id]?.text || '', enum: parts.length > 1 ? parts.map(x => x.length).join() : '' };
        $('helper').replaceChildren(); enter(s, o.answer);
      }; return b;
    }))] : [el('p', { textContent: 'No word fits these letters.' })],
  ideas: d => [
    ...(d.definitions.length ? [el('h2', { textContent: 'Definitions' }), el('div', { className: 'chips' }, ...d.definitions.map(t => {
      const b = el('button', { type: 'button', textContent: t });
      b.onclick = () => { const box = $('helper').querySelector('textarea'); box.value = (box.value.trim() + ' ' + t).trim(); box.oninput(); box.focus(); };
      return b;
    }))] : []),
    ...d.devices.map(v => el('div', { className: 'device' }, el('h3', { textContent: v.name }), el('p', { textContent: v.hint }),
      el('ul', {}, ...v.items.map(i => el('li', {}, i.text, ...i.clues.filter(c => c.words.length).map(c => el('small', { textContent: `${c.piece}: ${c.words.join(', ')}` })))))))],
};

// -- whole-grid actions -----------------------------------------------------
async function working(button, label, fn) {
  if (busy) return;
  busy = true; const was = button.textContent; button.textContent = label; button.disabled = true;
  try { await fn(); } catch (e) { say(e.message, true); }
  busy = false; button.textContent = was; button.disabled = false;
}
$('solve-grid').onclick = e => working(e.target, 'Solving…', async () => {
  say('Reading clues');
  const r = await fetch('/api/solve-grid', { method: 'POST', body: JSON.stringify({ puzzle: payload(false) }) }).catch(() => null);
  if (!r) throw new Error('The solver is not responding. Check that it is still running');
  if (!r.ok) throw new Error((await r.json()).error);
  const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
  let buf = '', finished = false;
  for (;;) {
    const { value, done } = await reader.read();
    buf += value || '';
    const lines = buf.split('\n'); buf = lines.pop();
    for (const line of lines.filter(Boolean)) {
      const u = JSON.parse(line);
      if (u.type === 'error') throw new Error(u.error);
      if (u.type === 'progress') { say(`${u.stage}: ${u.done} of ${u.total}`); continue; }
      u.cells.forEach((c, i) => {
        if (S.cells[i] === BLOCK || (S.cells[i] && S.ink[i] === undefined)) return;
        S.cells[i] = c || ''; if (c) S.ink[i] = u.sure[i]; else delete S.ink[i];
      });
      panel = {}; render(); say(u.stage);
      if (u.type === 'result') {
        finished = true;
        slots.forEach(s => { if (inked(s).includes('.')) logOf(s).seen = true; }); save();
        const all = Object.values(u.answers), sure = all.filter(a => a.confidence >= .6).length;
        say(`${sure} answers look right. ${slots.length - sure} are guesses, shown in orange italics where no confident answer crosses them.`);
      }
    }
    if (done) break;
  }
  if (!finished) throw new Error('Solving stopped before it finished. Try again');
});
$('check-letters').onclick = () => {
  if (!S.solution) return say('This puzzle has no stored solution to check against.');
  wrong = new Set(S.cells.flatMap((c, i) => c && c !== BLOCK && S.solution[i] && c !== S.solution[i] ? [i] : []));
  const left = S.cells.filter(c => !c).length;
  if (isDone()) { store(); showProgress(); }
  say(wrong.size ? `${wrong.size} letter${wrong.size > 1 ? 's are' : ' is'} wrong.` : left ? `No mistakes so far. ${left} squares to go.` : 'All correct.');
  draw();
};
const clearPencil = () => { Object.keys(S.ink).forEach(i => { S.cells[i] = ''; }); S.ink = {}; wrong.clear(); panel = {}; render(); changed(); say(''); };
$('clear-pencil').onclick = $('clear-fill').onclick = clearPencil;
$('clear-all').onclick = () => { if (!confirm('Clear every letter in the grid?')) return; S.cells = S.cells.map(c => c === BLOCK ? c : ''); S.ink = {}; wrong.clear(); panel = {}; render(); say(''); };
$('autofill').onclick = e => working(e.target, 'Filling…', async () => {
  say('Looking for words that fit together. Letters you typed are kept.');
  const d = await api('fill', { puzzle: payload(false), level: +$('level').value });
  if (!d.cells) throw new Error(d.message);
  d.cells.forEach((c, i) => { if (c !== BLOCK && !(S.cells[i] && S.ink[i] === undefined)) { S.cells[i] = c; S.ink[i] = 1; } });
  for (const [id, e] of Object.entries(d.enums)) if (e || S.clues[id]) S.clues[id] = { text: S.clues[id]?.text || '', enum: e };
  $('helper').replaceChildren();
  S.solution = null; panel = {}; render(); checkGrid(); say('Filled. Autofill again for a different set of words.');
});
$('blocks').onclick = () => { setEditing(!editing); say(editing ? 'Click squares to add or remove blocks.' : ''); draw(); };
$('mode-solve').onclick = () => setMode('solve');
$('mode-set').onclick = () => setMode('set');
$('title').oninput = e => { S.title = e.target.value; save(); };

// -- files ------------------------------------------------------------------
$('new').onclick = () => { $('new-dialog').returnValue = ''; $('new-dialog').showModal(); };
$('new-dialog').onclose = async e => {
  if (e.target.returnValue !== 'ok') return;
  const size = +$('new-size').value, kind = document.querySelector('[name=kind]:checked').value;
  if (kind === 'blank') { load({ width: size, height: size, cells: Array(size * size).fill('') }, 'set'); setEditing(true); draw(); return say('Click squares to add blocks, then use Paste clues.'); }
  try { load((await api('template', { size })).puzzle, 'set'); say('Type any words you want to include, then Autofill the rest.'); } catch (x) { say(x.message, true); }
};
$('open').onclick = () => $('file').click();
$('file').onchange = async e => {
  const f = e.target.files[0]; e.target.value = ''; if (!f) return;
  const r = await fetch('/api/import', { method: 'POST', body: f }).catch(() => null), d = r && await r.json();
  if (!r?.ok) return say(d?.error || 'The solver is not responding. Check that it is still running', true);
  await store();
  const { state } = await api('progress', { id: d.puzzle.id }).catch(() => ({}));
  if (state) load({ ...state, base: state.touched }, 'solve'); else load(d.puzzle);
  say(state ? 'Picked up where you left off.' : `Opened ${f.name}`);
};
// The library: every rebuilt puzzle, and anything else with saved progress
let library = [];
function showLibrary() {
  const words = $('library-find').value.toLowerCase().split(/\s+/).filter(Boolean);
  const found = library.filter(p => words.every(w => `${p.title} ${p.date} ${p.author}`.toLowerCase().includes(w)));
  $('library-list').replaceChildren(...found.slice(0, 200).map(p => {
    const b = el('button', { type: 'button' }, el('span', { textContent: p.title }), el('small', { textContent: p.date }),
      el('small', { textContent: p.author }), el('small', { textContent: p.summary ? describe(p.summary) : '' }));
    b.onclick = () => { $('library-dialog').close(); openPuzzle(p.id); };
    return el('li', {}, b);
  }), ...(found.length > 200 ? [el('li', { className: 'empty', textContent: `and ${found.length - 200} more. Type above to find one.` })] : []),
    ...(found.length ? [] : [el('li', { className: 'empty', textContent: library.length ? 'No puzzle matches.' : 'No puzzles yet. Run tools/harvest_hindu.py and tools/rebuild_grids.py first.' })]));
}
async function openPuzzle(id) {
  try {
    await store();
    const { puzzle } = await api('open', { id });
    load({ ...puzzle, base: puzzle.touched ?? null }, 'solve');
    say(puzzle.touched ? 'Picked up where you left off.' : ''); focusKeys();
  } catch (e) {
    say(e.message, true);
    history.replaceState(null, '', S.id ? '#' + S.id : location.pathname);
  }
}
$('library').onclick = async () => {
  try { await store(); library = (await api('library', {})).puzzles; } catch (e) { return say(e.message, true); }
  $('library-find').value = ''; showLibrary(); $('library-dialog').showModal();
};
$('library-find').oninput = showLibrary;
$('library-find').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); $('library-list').querySelector('button')?.click(); } };

$('sample').onclick = async () => {
  if (S.cells.some(c => c && c !== BLOCK) && !confirm('Replace the puzzle on screen with the sample?')) return;
  try { await store(); load((await api('sample', {})).puzzle, 'solve'); say(''); } catch (e) { say(e.message, true); }
};
async function download(kind) {
  const puzzle = payload(true);
  if (S.mode === 'set') puzzle.solution = puzzle.cells;      // a setter's letters are the answers
  const r = await fetch('/api/export-' + kind, { method: 'POST', body: JSON.stringify({ puzzle }) }).catch(() => null);
  if (!r?.ok) return say(r ? (await r.json()).error : 'The solver is not responding. Check that it is still running', true);
  const a = el('a', { href: URL.createObjectURL(await r.blob()), download: (S.title.replace(/[^\w -]/g, '').trim() || 'crossword') + '.' + kind });
  a.click(); URL.revokeObjectURL(a.href);
}
$('save-ipuz').onclick = () => download('ipuz');
$('save-puz').onclick = () => download('puz');

$('paste').onclick = () => { $('paste-dialog').returnValue = ''; $('paste-dialog').showModal(); };
$('paste-dialog').onclose = e => {
  if (e.target.returnValue !== 'ok') return;
  let d = 'A', added = 0; const unknown = [];
  let last = null;
  for (const raw of $('paste-text').value.split('\n')) {
    const line = raw.trim(); if (!line) continue;
    if (/^across\b[:.]?$/i.test(line)) { d = 'A'; last = null; continue; }
    if (/^down\b[:.]?$/i.test(line)) { d = 'D'; last = null; continue; }
    const m = line.match(/^(\d+)\s*(a|d|across|down)?[.):]?\s+(.*)$/i);
    if (!m) { if (last) last.text += ' ' + line; continue; }              // a wrapped line
    const id = m[1] + (m[2] ? m[2][0].toUpperCase() : d);
    if (!slots.some(s => s.id === id)) { unknown.push(id); last = null; continue; }
    last = S.clues[id] = { text: m[3], enum: '' }; added++;
  }
  Object.values(S.clues).forEach(c => { const m = c.text.match(/^(.*\S)\s*\(([\d,\- ]+)\)$/s); if (m) { c.text = m[1]; c.enum = m[2].replace(/ /g, ''); } });
  $('helper').replaceChildren(); panel = {}; render();
  say(`Added ${added} clues.` + (unknown.length ? ` The grid has no ${unknown.map(u => u.slice(0, -1) + (u.endsWith('A') ? ' across' : ' down')).join(', ')}; check the blocks.` : ''), unknown.length > 0);
};

// -- light and dark ---------------------------------------------------------
// Follows the computer's setting until the button is used
const system = matchMedia('(prefers-color-scheme: dark)');
const isDark = () => { const t = document.documentElement.dataset.theme; return t ? t === 'dark' : system.matches; };
const labelTheme = () => { $('theme').textContent = isDark() ? 'Light' : 'Dark'; $('theme').ariaLabel = `Switch to ${isDark() ? 'light' : 'dark'} colours`; };
$('theme').onclick = () => {
  const to = isDark() ? 'light' : 'dark';
  document.documentElement.dataset.theme = to; localStorage.setItem('cryptic-theme', to); labelTheme();
};
system.onchange = labelTheme;
labelTheme();

addEventListener('hashchange', () => { const id = location.hash.slice(1); if (id && id !== S.id) openPuzzle(id); });

// -- start ------------------------------------------------------------------
(async () => {
  const wanted = location.hash.slice(1);
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(KEY)); } catch { /* unreadable save: start fresh */ }
  if (saved?.cells?.length) {
    // The server's copy wins if something else has saved since this browser last did
    const { state } = saved.id ? await api('progress', { id: saved.id }).catch(() => ({})) : {};
    if (state && state.touched > (saved.base || 0) && state.touched !== saved.touched) load({ ...state, base: state.touched }, 'solve');
    else load(state ? { ...saved, base: state.touched, solution: saved.solution || state.solution } : saved, saved.mode);
    if (S.touched !== S.base) store();
  }
  else if (!wanted) try { load((await api('sample', {})).puzzle, 'solve'); } catch (e) { say(e.message, true); }
  if (wanted && wanted !== S.id) { linked = false; await openPuzzle(wanted); }
})();
