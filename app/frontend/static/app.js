'use strict';

// ------------------------------------------------------------ helpers
const $ = (s, r = document) => r.querySelector(s);
const pad = n => String(n).padStart(2, '0');
const hms = s => `${pad(Math.floor(s / 3600))}:${pad(Math.floor(s % 3600 / 60))}:${pad(s % 60)}`;
const hm = mins => { mins = Math.round(mins); return `${Math.floor(mins / 60)}h ${pad(mins % 60)}m`; };
const money = n => n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const todayISO = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
const lsGet = k => { try { return localStorage.getItem(k); } catch { return null; } };
const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch { /* storage unavailable */ } };

// Inline icons (Feather-style, drawn in currentColor). Static markup only.
const ICONS = {
  edit: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/></svg>',
  trash: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/></svg>',
  play: '<svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><polygon points="7 4 20 12 7 20"/></svg>',
  gear: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>',
};
function iconEl(name) {
  const ico = document.createElement('span');
  ico.className = 'ico';
  ico.innerHTML = ICONS[name];
  return ico;
}
function iconBtn(name, label, cls, onclick) {
  return h('button', { class: ('icon-btn ' + cls).trim(), title: label, 'aria-label': label, onclick }, iconEl(name));
}

// Times travel as "HH:MM" (24h) between page and server; `settings.time_format` only changes how they are shown and typed.
function fmtTime(t) {
  if (!t) return '';
  const [hh, mm] = t.split(':');
  if (settings.time_format === '12h') return `${(+hh) % 12 || 12}:${mm} ${+hh < 12 ? 'AM' : 'PM'}`;
  return `${pad(+hh)}:${mm}`;
}
function parseTimeInput(str) {  // "14:30", "2:30 pm", "2:30PM" -> "14:30"; null when invalid
  const m = /^\s*(\d{1,2}):(\d{2})\s*([AaPp][Mm])?\s*$/.exec(str);
  if (!m) return null;
  let hh = +m[1]; const mm = +m[2], ap = m[3] && m[3].toLowerCase();
  if (mm > 59) return null;
  if (ap) { if (hh < 1 || hh > 12) return null; hh = hh % 12 + (ap === 'pm' ? 12 : 0); }
  else if (hh > 23) return null;
  return `${pad(hh)}:${pad(mm)}`;
}

// Phone: only digits are kept (letters, commas, dashes... are ignored) and shown as (123) 456-7890.
function phoneDigits(str) {
  let d = String(str ?? '').replace(/\D/g, '');
  if (d.length > 10 && d[0] === '1') d = d.slice(1);  // pasted with the country code
  return d.slice(0, 10);
}
function formatPhone(d) {
  if (!d) return '';
  if (d.length <= 3) return `(${d}`;
  if (d.length <= 6) return `(${d.slice(0, 3)}) ${d.slice(3)}`;
  return `(${d.slice(0, 3)}) ${d.slice(3, 6)}-${d.slice(6)}`;
}
function attachPhoneMask(inp) {  // reformats while typing and keeps the caret next to the same digit
  inp.addEventListener('input', () => {
    const caret = inp.selectionStart ?? inp.value.length;
    const before = (inp.value.slice(0, caret).match(/\d/g) || []).length;
    const digits = phoneDigits(inp.value);
    inp.value = formatPhone(digits);
    let pos = 0, seen = 0;
    if (before > 0) for (pos = 0; pos < inp.value.length && seen < Math.min(before, digits.length); pos++) if (/\d/.test(inp.value[pos])) seen++;
    try { inp.setSelectionRange(pos, pos); } catch { /* not supported */ }
  });
}
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v === true) e.setAttribute(k, '');
    else e.setAttribute(k, v);
  }
  for (const kid of kids.flat()) {
    if (kid == null || kid === false) continue;
    e.append(kid.nodeType ? kid : document.createTextNode(kid));
  }
  return e;
}

function setOffline(off) { const b = $('#offlineBar'); if (b) b.hidden = !off; }

async function api(path, opts = {}) {
  let r;
  try {
    r = await fetch('/api' + path, {
      method: opts.method || 'GET',
      headers: { 'Content-Type': 'application/json' },
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    });
  } catch {  // the server stopped, restarted or the network is gone
    setOffline(true);
    throw new Error('Cannot reach the Time Tracker server. Nothing was saved by this action. Is the app still running?');
  }
  setOffline(false);
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail); } catch { /* keep statusText */ }
    throw new Error(msg);
  }
  return r.json();
}

async function act(fn) {
  try { await fn(); } catch (e) { alert(e.message); }
}

let toastTimer = null;
function toast(msg) {
  const t = $('#toast');
  t.textContent = msg; t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, 5000);
}

// Generic modal: form fields, or just a confirmation. Resolves to values object or null.
function formDialog({ title, message, fields = [], ok = 'Save', cancel = 'Cancel', danger = false, wide = false, panels = false, info = false, validate = null, setup = null }) {
  return new Promise(resolve => {
    const dlg = $('#dlg');
    let settled = false;
    const finish = v => { if (settled) return; settled = true; if (dlg.open) dlg.close(); resolve(v); };
    const inputs = {}, previews = [], perTab = [];
    let tabState = null;
    const syncTab = () => perTab.forEach(([pf, el]) => { pf.perTab[tabState.current] = el.value; });
    const rows = fields.map(f => {
      let inp;
      if (f.type === 'tabs') {  // language tabs: the fields marked `perTab` show the text of the active tab
        tabState = { current: f.value || f.tabs[0].value };
        const btns = f.tabs.map(t => h('button', { type: 'button', class: 'tab' + (t.value === tabState.current ? ' active' : ''),
          onclick: () => switchTab(t.value) }, t.label));
        const switchTab = v => {
          if (v === tabState.current) return;
          syncTab();
          tabState.current = v;
          f.tabs.forEach((t, i) => btns[i].classList.toggle('active', t.value === v));
          perTab.forEach(([pf, el]) => { el.value = pf.perTab[v] || ''; });
        };
        return h('div', { class: 'tabs' }, ...btns);
      }
      if (f.type === 'heading') return h('h4', { class: 'dlg-heading' }, f.label);
      if (f.type === 'note') return h('p', { class: 'muted hint lock-note' }, f.label);
      if (f.type === 'preview') { const el = h('div', { class: 'preview' }); previews.push([f, el]); return el; }
      if (f.type === 'checkbox') {
        inp = h('input', { type: 'checkbox', checked: !!f.value });
        inputs[f.name] = inp;
        if (f.onchange) inp.addEventListener('change', () => f.onchange(inp));
        return h('label', { class: 'check' }, inp, f.label);
      }
      if (f.type === 'select') {
        const opt = o => h('option', { value: o.value }, o.label);
        inp = h('select', {}, f.groups
          ? f.groups.map(g => h('optgroup', { label: g.label }, g.options.map(opt)))
          : (f.options || []).map(opt));
        inp.value = f.value ?? '';
      } else if (f.type === 'time') {  // text field so the 24h / AM-PM preference is respected (native time inputs follow the OS locale)
        const is12 = settings.time_format === '12h';
        inp = h('input', { type: 'text', value: fmtTime(f.value), required: f.required, autocomplete: 'off',
          placeholder: is12 ? 'h:mm AM' : 'HH:MM', title: is12 ? 'h:mm AM/PM' : 'HH:MM (24-hour)',
          pattern: is12 ? null : '([01]?\\d|2[0-3]):[0-5]\\d' });
        inp.addEventListener('input', () => inp.setCustomValidity(''));
      } else if (f.type === 'textarea') {
        inp = h('textarea', { rows: f.rows || 3 }, f.value || '');
      } else {
        inp = h('input', { type: f.type || 'text', value: f.value ?? '', step: f.step, required: f.required });
        if (f.mask === 'phone') {
          inp.setAttribute('inputmode', 'tel'); inp.setAttribute('autocomplete', 'tel');
          inp.setAttribute('placeholder', '(123) 456-7890');
          attachPhoneMask(inp);
        }
      }
      if (f.disabled) inp.disabled = true;
      inputs[f.name] = inp;
      if (f.perTab) { f.perTab = { ...f.perTab }; inp.value = f.perTab[tabState.current] || ''; perTab.push([f, inp]); }
      return h('label', { class: 'field' }, h('span', {}, f.label), inp);
    });
    // With `panels`, each heading starts a darker rounded panel holding the fields that follow it.
    const body = [];
    let panel = null;
    fields.forEach((f, i) => {
      if (panels && f.type === 'heading') {  // title sits above its panel
        rows[i].className = 'panel-title'; body.push(rows[i]);
        panel = h('div', { class: 'panel' }); body.push(panel);
        return;
      }
      (panel || { append: x => body.push(x) }).append(rows[i]);
    });
    const errBox = h('p', { class: 'dlg-error', hidden: true });
    const form = h('form', {
      oninput: () => { errBox.hidden = true; },
      onsubmit: ev => {
        ev.preventDefault();
        const out = {};
        for (const f of fields) {
          if (f.type === 'heading' || f.type === 'preview' || f.type === 'tabs' || f.type === 'note') continue;
          const i = inputs[f.name];
          if (f.type === 'checkbox') { out[f.name] = i.checked; continue; }
          if (f.perTab) { syncTab(); for (const lg of Object.keys(f.perTab)) out[`${lg}_${f.name}`] = f.perTab[lg]; continue; }
          if (f.type !== 'time') { out[f.name] = i.value; continue; }
          const t = parseTimeInput(i.value);
          if (!t) { i.setCustomValidity('Invalid time'); i.reportValidity(); return; }
          out[f.name] = t;
        }
        const problem = validate && validate(out);
        if (problem) { errBox.textContent = problem; errBox.hidden = false; return; }
        finish(out);
      },
    },
      h('h3', {}, title),
      message ? h('p', { class: 'muted' }, message) : null,
      body,
      errBox,
      h('div', { class: 'dlg-actions' },
        info ? null : h('button', { type: 'button', class: 'btn', onclick: () => finish(null) }, cancel),
        h('button', { type: 'submit', class: 'btn ' + (danger ? 'danger-solid' : 'primary') }, ok)));
    const raw = () => Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.type === 'checkbox' ? i.checked : i.value]));
    const upd = () => previews.forEach(([f, el]) => { el.textContent = f.compute(raw()); });
    form.addEventListener('input', upd); form.addEventListener('change', upd); upd();
    dlg.className = wide ? 'wide' : '';
    dlg.replaceChildren(form);
    dlg.onclose = () => finish(null);
    dlg.showModal();
    if (setup) setup({ inputs, form });
    const first = form.querySelector('input:not(:disabled),select:not(:disabled),textarea:not(:disabled)');
    if (first) first.focus();
  });
}

// Information popup with a single OK button.
const infoDialog = (title, message) => formDialog({ title, message, ok: 'OK', info: true });

// ------------------------------------------------------------ state
let tree = [];            // companies with projects (including archived)
let running = null;       // running entry or null
let autoStopped = null;   // {message} when the server stopped the timer by itself (sleep / idle)
let entries = [];          // what the table shows (rawEntries narrowed by the quick search)
let rawEntries = [];
let settings = { rounding: 'up', stop_on_sleep: false, time_format: '24h', multi_project_invoice: false, onboarding_done: false, version: '' };
let resumable = null;    // {id, until} the last entry can be resumed until `until` (performance.now() scale)
let invoices = [];        // exported invoices (Invoices tab)
let invNumbering = null;  // {configured, prefix, pad, next, next_number}
let invProfile = null;    // issuer details + per-language texts
let updateInfo = null;    // GitHub update check result
let tickBase = 0, tickAt = 0;

const activeTree = () => tree.filter(c => !c.archived)
  .map(c => ({ ...c, projects: c.projects.filter(p => !p.archived) }))
  .filter(c => c.projects.length);

function projectGroups(includeId) {
  const groups = activeTree().map(c => ({
    label: c.name, options: c.projects.map(p => ({ value: String(p.id), label: p.name })),
  }));
  // Keep the entry's current project selectable even if archived.
  if (includeId && !groups.some(g => g.options.some(o => o.value === String(includeId)))) {
    for (const c of tree) for (const p of c.projects) {
      if (String(p.id) === String(includeId)) groups.push({ label: c.name + ' (archived)', options: [{ value: String(p.id), label: p.name }] });
    }
  }
  return groups;
}

function fillProjectSelect(sel, selected) {
  sel.replaceChildren();
  const groups = projectGroups();
  if (!groups.length) { sel.append(h('option', { value: '' }, 'No projects yet')); return; }
  for (const g of groups) {
    sel.append(h('optgroup', { label: g.label }, g.options.map(o => h('option', { value: o.value }, o.label))));
  }
  if (selected) sel.value = selected;
}

// ------------------------------------------------------------ loading
async function loadTree() { tree = await api('/tree?include_archived=true'); }
async function loadState() {
  const s = await api('/state');
  running = s.running;
  autoStopped = s.auto_stopped;
  resumable = s.resumable ? { id: s.resumable.entry_id, until: performance.now() + s.resumable.seconds_left * 1000 } : null;
  tickBase = running ? running.elapsed_seconds : 0;
  tickAt = performance.now();
}

// ------------------------------------------------------------ timer
const MOD_KEY = /Mac|iPhone|iPad/.test(navigator.platform || '') ? '\u2318' : 'Ctrl';

function renderTimer() {
  const sel = $('#timerProject'), btn = $('#timerBtn'), info = $('#timerInfo');
  btn.title = `${running ? 'Stop' : 'Start'} the timer (${MOD_KEY}+Enter)`;
  if (running) {
    sel.replaceChildren(h('option', {}, `${running.company_name} — ${running.project_name}`));
    sel.disabled = true;
    $('#timerComment').value = running.comment;
    btn.textContent = 'Stop'; btn.classList.add('stop'); btn.classList.remove('primary');
    info.textContent = `Started ${running.date} at ${fmtTime(running.start_time)}`;
    $('#clock').classList.add('running');
  } else {
    fillProjectSelect(sel, lsGet('tt.lastProject'));
    sel.disabled = false;
    $('#timerComment').value = '';
    btn.textContent = 'Start'; btn.classList.remove('stop'); btn.classList.add('primary');
    info.textContent = autoStopped ? autoStopped.message.replace(/\b\d{2}:\d{2}\b/, fmtTime) : '';
    $('#clock').classList.remove('running');
    $('#clock').textContent = '00:00:00';
    document.title = 'Time Tracker';
  }
}

function tick() {
  if (resumable && performance.now() >= resumable.until) { resumable = null; renderEntries(); }
  if (!running) return;
  const s = tickBase + Math.floor((performance.now() - tickAt) / 1000);
  $('#clock').textContent = hms(s);
  document.title = `${hms(s)} · ${running.project_name}`;
}

async function toggleTimer() {
  await act(async () => {
    if (running) {
      await api('/timer/stop', { method: 'POST', body: { comment: $('#timerComment').value } });
    } else {
      const pid = Number($('#timerProject').value);
      if (!pid) { alert('Create a company and a project first (Companies & Projects tab).'); return; }
      lsSet('tt.lastProject', String(pid));
      await api('/timer/start', { method: 'POST', body: { project_id: pid, comment: $('#timerComment').value } });
    }
    await loadState(); renderTimer(); tick(); await loadEntries();
  });
}

// The server stopped the timer by itself (no keyboard/mouse activity, or the computer slept): ask once what to do
// with the time away. "Resume" keeps it (the timer simply continues on the same entry); "Keep stopped" leaves it out.
async function promptAutoStop() {
  const a = autoStopped;
  if (running || !a || $('#dlg').open) return;  // a dialog is open: try again on the next refresh
  const key = `${a.entry_id}@${a.end_time}`;
  if (lsGet('tt.promptedStop') === key) return;
  lsSet('tt.promptedStop', key);
  const away = Math.max(1, Math.round((a.away_seconds || 0) / 60));
  const msg = a.message.replace(/\b\d{2}:\d{2}\b/, fmtTime);
  if (!a.can_resume) { await infoDialog('Timer stopped automatically', `${msg} You have been away for about ${away} min.`); return; }
  const keep = await formDialog({ title: 'Welcome back: the timer was stopped',
    message: `${msg} You have been away for about ${away} min. Keep that time on this entry, or leave it out?`,
    ok: `Keep ${away} min and resume`, cancel: 'Leave it out (stay stopped)' });
  if (keep) await resumeEntry({ id: a.entry_id });
}

async function resumeEntry(e) {
  await act(async () => {
    await api(`/entries/${e.id}/resume`, { method: 'POST' });
    await loadState(); renderTimer(); tick(); await loadEntries();
  });
}

async function resync() {
  const before = running ? running.id : null, resBefore = resumable ? resumable.id : null;
  try { await loadState(); } catch { return; }
  if ((running ? running.id : null) !== before) { renderTimer(); loadEntries(); }
  else if ((resumable ? resumable.id : null) !== resBefore) renderEntries();
  promptAutoStop();
}

// ------------------------------------------------------------ entries
function filterParams() {
  const p = new URLSearchParams();
  const v = id => $('#' + id).value;
  if (v('fCompany')) p.set('company_id', v('fCompany'));
  if (v('fProject')) p.set('project_id', v('fProject'));
  if (v('fFrom')) p.set('date_from', v('fFrom'));
  if (v('fTo')) p.set('date_to', v('fTo'));
  if (v('fInvoiced') === 'yes') p.set('invoiced', 'true');
  if (v('fInvoiced') === 'no') p.set('invoiced', 'false');
  return p;
}

function renderFilterSelects() {
  const cs = $('#fCompany'), ps = $('#fProject');
  const cv = cs.value, pv = ps.value;
  cs.replaceChildren(h('option', { value: '' }, 'All companies'), ...tree.map(c => h('option', { value: c.id }, c.name + (c.archived ? ' (archived)' : ''))));
  cs.value = tree.some(c => String(c.id) === cv) ? cv : '';
  const comp = tree.find(c => String(c.id) === cs.value);
  const projs = comp ? comp.projects : tree.flatMap(c => c.projects.map(p => ({ ...p, name: `${c.name} — ${p.name}` })));
  ps.replaceChildren(h('option', { value: '' }, 'All projects'), ...projs.map(p => h('option', { value: p.id }, p.name)));
  ps.value = projs.some(p => String(p.id) === pv) ? pv : '';
}

const FILTER_IDS = ['fSearch', 'fCompany', 'fProject', 'fFrom', 'fTo', 'fInvoiced'];
const filtersActive = () => FILTER_IDS.some(id => $('#' + id).value !== '');

const invoiceable = () => entries.filter(e => e.end_time && !e.invoiced);

function renderFilterUi() {
  $('#resetFilters').hidden = !filtersActive();
  const n = invoiceable().length;
  $('#invoiceBtn').textContent = `Export as invoice (${n})`;
  $('#invoiceBtn').title = 'Invoice the visible entries that are not invoiced yet (one company; one project unless Settings allows several)';
  // Warn when a project is selected and some of its visible entries are already on an invoice.
  const already = entries.filter(e => e.end_time && e.invoiced).length;
  const warn = $('#invoicedWarn');
  warn.hidden = !($('#fProject').value !== '' && $('#fInvoiced').value === '' && already > 0);
  if (!warn.hidden) {
    warn.textContent = `\u26A0 ${already} of the entries shown ${already === 1 ? 'was' : 'were'} already invoiced and will not be included in a new invoice.`
      + (n ? ` Only the ${n} not yet invoiced ${n === 1 ? 'entry' : 'entries'} will be exported.` : '');
  }
}

async function resetFilters() {
  FILTER_IDS.forEach(id => { $('#' + id).value = ''; });
  renderFilterSelects();
  await loadEntries();
}

async function loadEntries() {
  rawEntries = await api('/entries?' + filterParams());
  applySearch();
}
function applySearch() {  // quick text search over what is already loaded; totals and invoice export follow what is visible
  const words = $('#fSearch').value.toLowerCase().split(/\s+/).filter(Boolean);
  entries = words.length ? rawEntries.filter(e => {
    const hay = [e.date, e.company_name, e.project_name, e.comment, e.start_time, e.end_time].join(' ').toLowerCase();
    return words.every(w => hay.includes(w));
  }) : rawEntries;
  renderEntries();
}

function renderEntries() {
  const done = entries.filter(e => e.end_time);
  const actual = done.reduce((s, e) => s + e.duration_seconds, 0) / 60;
  const rounded = done.reduce((s, e) => s + e.rounded_minutes, 0);
  const amount = done.reduce((s, e) => s + (e.hourly_rate != null ? e.rounded_minutes / 60 * e.hourly_rate : 0), 0);
  const hasRate = done.some(e => e.hourly_rate != null);
  $('#totals').replaceChildren(
    h('span', {}, 'Actual: ', h('b', {}, hm(actual))),
    h('span', {}, 'Rounded: ', h('b', {}, `${hm(rounded)} (${(rounded / 60).toFixed(2)} h)`)),
    hasRate ? h('span', {}, 'Amount: ', h('b', {}, money(amount))) : null);

  $('#emptyMsg').hidden = entries.length > 0;
  $('#entriesBody').replaceChildren(...($('#groupByDate').checked ? groupRows(entries) : entries.map(entryRow)));
  renderFilterUi();
}

function entryRow(e) {
  return h('tr', { class: e.end_time ? '' : 'running' },
    h('td', {}, e.date),
    h('td', {}, e.company_name),
    h('td', {}, e.project_name),
    h('td', {}, fmtTime(e.start_time)),
    h('td', {}, e.end_time ? fmtTime(e.end_time) : 'running…'),
    h('td', { class: 'num' }, e.end_time ? hm(e.duration_seconds / 60) : ''),
    h('td', { class: 'num strong' }, e.end_time ? hm(e.rounded_minutes) : ''),
    h('td', { class: 'comment' }, e.comment),
    h('td', {}, e.end_time ? h('input', { type: 'checkbox', checked: !!e.invoiced, disabled: !!e.invoice_id,
      title: e.invoice_id ? `On invoice ${e.invoice_number}${e.invoiced_on ? ' (' + e.invoiced_on + ')' : ''}` : (e.invoiced_on ? 'Invoiced on ' + e.invoiced_on : ''),
      onchange: ev => act(async () => { await api('/entries/' + e.id, { method: 'PATCH', body: { invoiced: ev.target.checked } }); await loadEntries(); }) }) : null),
    h('td', {}, e.end_time ? h('input', { type: 'checkbox', checked: !!e.paid, title: e.paid_on ? 'Paid on ' + e.paid_on : '',
      onchange: ev => act(async () => { await api('/entries/' + e.id, { method: 'PATCH', body: { paid: ev.target.checked } }); await loadEntries(); }) }) : null),
    h('td', { class: 'actions' },
      resumable && resumable.id === e.id ? iconBtn('play', 'Resume this entry', 'resume', () => resumeEntry(e)) : null,
      iconBtn('edit', 'Edit', '', () => entryDialog(e)),
      e.invoice_id ? null : iconBtn('trash', 'Delete', 'danger', () => deleteEntry(e))));
}

// Visual grouping only: per day, entries of the same project are kept together and, when there are
// two or more, preceded by a greyed summary row. The data, totals and CSV export are not affected.
function groupRows(list) {
  const days = new Map();  // list is already ordered newest first, so Map order = date desc, then latest project first
  for (const e of list) {
    if (!days.has(e.date)) days.set(e.date, new Map());
    const projects = days.get(e.date);
    if (!projects.has(e.project_id)) projects.set(e.project_id, []);
    projects.get(e.project_id).push(e);
  }
  const rows = [];
  for (const projects of days.values()) {
    for (const g of projects.values()) {
      if (g.length > 1) rows.push(summaryRow(g));
      rows.push(...g.map(entryRow));
    }
  }
  return rows;
}

function summaryRow(g) {  // g: entries of one day and project, newest first
  const done = g.filter(e => e.end_time);
  const actual = done.reduce((s, e) => s + e.duration_seconds, 0) / 60;
  const rounded = done.reduce((s, e) => s + e.rounded_minutes, 0);
  const what = [...new Set([...g].reverse().map(e => e.comment.trim()).filter(Boolean))].join(' · ');
  return h('tr', { class: 'group' },
    h('td', {}, g[0].date),
    h('td', {}, g[0].company_name),
    h('td', {}, g[0].project_name),
    h('td', { colspan: 2 }, `${g.length} entries`),
    h('td', { class: 'num' }, done.length ? hm(actual) : ''),
    h('td', { class: 'num strong' }, done.length ? hm(rounded) : ''),
    h('td', { class: 'comment' }, what),
    h('td', {}), h('td', {}), h('td', {}));
}

async function entryDialog(e) {
  const init = {
    project_id: String(e ? e.project_id : (running ? '' : $('#timerProject').value)),
    date: e ? e.date : todayISO(),
    start_time: e ? e.start_time.slice(0, 5) : '09:00',
    end_time: e && e.end_time ? e.end_time.slice(0, 5) : '10:00',
    comment: e ? e.comment : '',
  };
  const locked = !!(e && e.invoice_id);  // on an exported invoice: only the comment can change
  const fields = [];
  if (locked) fields.push({ type: 'note', label: `This entry is on invoice ${e.invoice_number}, so its project, date and times are locked. Delete the invoice (Invoices tab) to release it.` });
  else {
    fields.push(
      { name: 'project_id', label: 'Project', type: 'select', groups: projectGroups(init.project_id), value: init.project_id },
      { name: 'date', label: 'Date', type: 'date', value: init.date, required: true },
      { name: 'start_time', label: 'Start', type: 'time', value: init.start_time, required: true });
    if (!e || e.end_time) fields.push({ name: 'end_time', label: 'End', type: 'time', value: init.end_time, required: true });
  }
  fields.push({ name: 'comment', label: 'What was done', type: 'textarea', value: init.comment });

  const validate = e ? null : v => v.end_time <= v.start_time ? 'The end time must be later than the start time.' : null;
  const res = await formDialog({ title: e ? 'Edit entry' : 'Add entry', fields, validate });
  if (!res) return;
  await act(async () => {
    if (e) {
      const body = {};
      for (const k of Object.keys(res)) if (res[k] !== init[k]) body[k] = k === 'project_id' ? Number(res[k]) : res[k];
      if (Object.keys(body).length) await api('/entries/' + e.id, { method: 'PATCH', body });
    } else {
      await api('/entries', { method: 'POST', body: { ...res, project_id: Number(res.project_id) } });
    }
    await loadEntries(); await resync();
  });
}

async function deleteEntry(e) {
  const ok = await formDialog({ title: 'Delete entry?', message: `${e.date} · ${e.company_name} — ${e.project_name}`, ok: 'Delete', danger: true });
  if (!ok) return;
  await act(async () => { await api('/entries/' + e.id, { method: 'DELETE' }); await loadEntries(); await resync(); });
}

async function exportCsv() {
  await act(async () => {
    const r = await api('/export?' + filterParams(), { method: 'POST' });
    alert(`Exported ${r.rows} entries to:\n${r.path}`);
  });
}

// ------------------------------------------------------------ companies & projects
function renderSetup() {
  const showArchived = $('#showArchived').checked;
  const box = $('#companies');
  const list = tree.filter(c => showArchived || !c.archived);
  if (!list.length) { box.replaceChildren(h('div', { class: 'muted empty' }, 'No companies yet. Add one above.')); guidePlace(); return; }
  box.replaceChildren(...list.map(c => {
    const nameIn = h('input', { placeholder: 'New project name' });
    const rateIn = h('input', { type: 'number', step: '0.01', min: '0', placeholder: 'Rate / h' });
    const projs = c.projects.filter(p => showArchived || !p.archived);
    return h('div', { class: 'card' },
      h('div', { class: 'company-head' },
        h('h3', {}, c.name), c.archived ? h('span', { class: 'badge' }, 'archived') : null,
        h('span', { class: 'spacer' }),
        iconBtn('edit', 'Edit company and invoice details', '', () => editCompany(c)),
        h('button', { class: 'link', onclick: () => patch('/companies/' + c.id, { archived: !c.archived }) }, c.archived ? 'Restore' : 'Archive'),
        iconBtn('trash', 'Delete company', 'danger', () => remove('/companies/' + c.id, `company "${c.name}"`))),
      (c.invoice_person || c.invoice_address || c.language) ? h('div', { class: 'company-bill muted' },
        'Bill to: ' + [c.invoice_person, c.invoice_address].filter(Boolean).join(' · ').replace(/\n/g, ', ') +
        (c.language ? ` (invoice in ${LANG_NAMES[c.language]})` : '')) : null,
      projs.map(p => h('div', { class: 'proj-row' + (p.archived ? ' archived' : '') },
        h('span', { class: 'name' }, p.name),
        h('span', { class: 'muted' }, p.hourly_rate != null ? `${money(p.hourly_rate)} / h` : 'no rate'),
        iconBtn('edit', 'Edit project', '', () => editProject(p)),
        h('button', { class: 'link', onclick: () => patch('/projects/' + p.id, { archived: !p.archived }) }, p.archived ? 'Restore' : 'Archive'),
        iconBtn('trash', 'Delete project', 'danger', () => remove('/projects/' + p.id, `project "${p.name}"`)))),
      c.archived ? null : h('form', { class: 'add-proj', onsubmit: ev => {
        ev.preventDefault();
        if (!nameIn.value.trim()) return;
        act(async () => {
          await api('/projects', { method: 'POST', body: { company_id: c.id, name: nameIn.value, hourly_rate: rateIn.value === '' ? null : parseFloat(rateIn.value) } });
          await refreshTree();
          guideNext('project');
        });
      } }, nameIn, rateIn, h('button', { class: 'btn', type: 'submit' }, 'Add project')));
  }));
}

async function refreshTree() {
  await loadTree(); renderSetup(); renderFilterSelects();
  if (!running) renderTimer();
  await loadEntries();
}
const patch = (path, body) => act(async () => { await api(path, { method: 'PATCH', body }); await refreshTree(); });

async function remove(path, label) {
  const ok = await formDialog({ title: `Delete ${label}?`, message: 'This cannot be undone. If it has tracked time, archive it instead.', ok: 'Delete', danger: true });
  if (ok) act(async () => { await api(path, { method: 'DELETE' }); await refreshTree(); });
}

const LANG_NAMES = { en: 'English', fr: 'Français' };
const GITHUB_URL = 'https://github.com/artiomist/Time-Tracker';

async function editCompany(c) {
  const r = await formDialog({ title: 'Edit company', wide: true, fields: [
    { name: 'name', label: 'Name', value: c.name, required: true },
    { type: 'heading', label: 'Invoice: "Bill to"' },
    { name: 'invoice_person', label: 'Contact person', value: c.invoice_person || '' },
    { name: 'invoice_address', label: 'Address (printed under the company name)', type: 'textarea', value: c.invoice_address || '' },
    { name: 'language', label: 'Invoice language', type: 'select', value: c.language || '',
      options: [{ value: '', label: 'Default (Invoice settings)' }, { value: 'en', label: 'English' }, { value: 'fr', label: 'Français' }] },
  ] });
  if (r) patch('/companies/' + c.id, r);
}

async function editProject(p) {
  const r = await formDialog({ title: 'Edit project', wide: true, fields: [
    { name: 'name', label: 'Name', value: p.name, required: true },
    { name: 'rate', label: 'Hourly rate (needed to invoice)', type: 'number', step: '0.01', value: p.hourly_rate ?? '' },
    { type: 'heading', label: 'Invoice: only if different from the company' },
    { name: 'invoice_person', label: 'Contact person', value: p.invoice_person || '' },
    { name: 'invoice_address', label: 'Address', type: 'textarea', value: p.invoice_address || '' },
  ] });
  if (r) patch('/projects/' + p.id, { name: r.name, hourly_rate: r.rate === '' ? null : parseFloat(r.rate),
    invoice_person: r.invoice_person, invoice_address: r.invoice_address });
}

// ------------------------------------------------------------ invoices
async function loadInvoiceConfig() {
  [invNumbering, invProfile] = await Promise.all([api('/invoices/numbering'), api('/invoices/profile')]);
}

async function loadInvoices() {
  await loadInvoiceConfig();
  invoices = await api('/invoices');
  renderInvoices();
}

function renderInvoices() {
  const status = $('#invStatus').value;
  $('#invReset').hidden = status === '';
  const list = invoices.filter(i => !status || (status === 'paid') === !!i.paid_on);
  const sum = l => l.reduce((s, i) => s + i.total_amount, 0);
  const unpaid = invoices.filter(i => !i.paid_on), paid = invoices.filter(i => i.paid_on);
  $('#invTotals').replaceChildren(
    h('span', {}, 'Unpaid: ', h('b', {}, `${unpaid.length} · ${money(sum(unpaid))}`)),
    h('span', {}, 'Paid: ', h('b', {}, `${paid.length} · ${money(sum(paid))}`)));

  const msg = $('#invSetupMsg'), missing = [];
  if (invNumbering && !invNumbering.configured) missing.push('the numbering (format and first number)');
  if (invProfile && !invProfile.from_name) missing.push('your invoice details (name, address, texts)');
  msg.hidden = !missing.length;
  msg.textContent = missing.length ? `Before the first invoice, set up ${missing.join(' and ')} with the buttons above.` : '';

  $('#invEmpty').hidden = list.length > 0;
  $('#invBody').replaceChildren(...list.map(i => {
    const paidDate = h('input', { type: 'date', value: i.paid_on || '', title: 'Date paid',
      onchange: ev => patchInvoice(i, ev.target.value ? { paid_on: ev.target.value } : { paid: false }) });
    return h('tr', {},
      h('td', { class: 'strong' }, i.number),
      h('td', {}, `${i.company_name} — ${i.project_name}`),
      h('td', {}, i.invoice_date),
      h('td', {}, i.invoiced_on),
      h('td', { class: 'num' }, (i.total_minutes / 60).toFixed(2)),
      h('td', { class: 'num strong' }, money(i.total_amount) + (i.currency ? ' ' + i.currency : '')),
      h('td', {}, h('div', { class: 'inv-paid' },
        h('input', { type: 'checkbox', checked: !!i.paid_on, title: 'Paid',
          onchange: ev => patchInvoice(i, { paid: ev.target.checked }) }),
        i.paid_on ? paidDate : null)),
      h('td', { class: 'files' },
        h('button', { class: 'link', title: 'Show the Excel file in the file browser (created if it does not exist, never replaced)',
          onclick: () => openInvoiceFile(i, 'xlsx') }, 'Excel'),
        h('button', { class: 'link', title: 'Show the PDF in the file browser (created if it does not exist, never replaced)',
          onclick: () => openInvoiceFile(i, 'pdf') }, 'PDF')),
      h('td', { class: 'actions' }, iconBtn('trash', 'Delete invoice (releases its entries)', 'danger', () => deleteInvoice(i))));
  }));
}

// Opens the folder with the file. A missing file is created first; an existing one (it may have been edited) is never replaced.
const openInvoiceFile = (i, fmt) => act(async () => {
  const r = await api(`/invoices/${i.id}/file/${fmt}/open`, { method: 'POST' });
  toast(r.created ? `${r.name} did not exist: it was created and its folder opened.` : `Opened the folder of ${r.name} (the file was not changed).`);
});

const patchInvoice = (i, body) => act(async () => { await api('/invoices/' + i.id, { method: 'PATCH', body }); await loadInvoices(); await loadEntries(); });

async function deleteInvoice(i) {
  const ok = await formDialog({ title: `Delete invoice ${i.number}?`, danger: true, ok: 'Delete',
    message: `Its ${i.entry_count} entries go back to "not invoiced" and "not paid", and the files are removed. The number ${i.number} is not reused.` });
  if (!ok) return;
  await act(async () => { await api('/invoices/' + i.id, { method: 'DELETE' }); await loadInvoices(); await loadEntries(); });
}

const fmtInvNumber = (prefix, pad, n) => `${prefix}${pad > 0 ? String(n).padStart(pad, '0') : n}`;

async function numberingDialog(first) {
  const n = invNumbering || await api('/invoices/numbering');
  const locked = !first && n.locked;
  const names = ['prefix', 'pad', 'next'];
  const fields = [
    { name: 'prefix', label: 'Prefix (optional, e.g. INV-)', value: n.prefix, disabled: locked },
    { name: 'pad', label: 'Minimum digits (0 = no zero padding, 4 turns 7 into 0007)', type: 'number', value: n.pad, step: '1', disabled: locked },
    { name: 'next', label: 'Next invoice number', type: 'number', step: '1', required: true, value: n.next ?? 1, disabled: locked },
    { type: 'preview', compute: v => `Next invoice: ${fmtInvNumber(v.prefix.trim(), Math.max(0, parseInt(v.pad) || 0), parseInt(v.next) || 1)}` },
  ];
  if (!first) {
    fields.push({ type: 'note', label: 'The numbering is locked after the first setup to keep invoice numbers consistent. Unlock it only if you really need to change it.' });
    fields.push({ name: 'locked', label: 'Locked', type: 'checkbox', value: locked,
      onchange: cb => {
        const lock = cb.checked;
        if (!lock && !confirm('Are you sure you want to unlock the numbering?\n\nChanging it can break the sequence of your invoice numbers.')) { cb.checked = true; return; }
        cb.dispatchEvent(new CustomEvent('lockchange', { bubbles: true, detail: lock }));
      } });
  }
  const r = await formDialog({
    title: 'Invoice Numbering',
    message: first
      ? 'Choose how invoice numbers look. They count up by one from the number you give, and a number is never reused.'
      : 'Changes apply to the next invoice. Numbers already issued are not touched.',
    ok: first ? 'Continue' : 'Save',
    fields,
    setup: ({ inputs, form }) => form.addEventListener('lockchange', ev => names.forEach(k => { inputs[k].disabled = ev.detail; })),
  });
  if (!r) return false;
  if (!first && r.locked) return true;  // still locked: nothing to save
  try {
    invNumbering = await api('/invoices/numbering', { method: 'PUT', body: {
      prefix: r.prefix, pad: parseInt(r.pad) || 0, next: parseInt(r.next), unlock: !first } });
  } catch (e) { alert(e.message); return false; }
  renderInvoices();
  return true;
}

async function profileDialog() {
  const p = invProfile || await api('/invoices/profile');
  const t = (lg, k) => (p.texts[lg] || {})[k] || '';
  const per = k => ({ en: t('en', k), fr: t('fr', k) });
  const textFields = [
    { name: 'comments', label: 'Comments (under \"Bill to\")', type: 'textarea', rows: 2, perTab: per('comments') },
    { name: 'payment', label: 'Payment instructions', type: 'textarea', rows: 2, perTab: per('payment') },
    { name: 'contact', label: 'Questions / contact line', type: 'textarea', rows: 2, perTab: per('contact') },
    { name: 'thanks', label: 'Closing line', type: 'textarea', rows: 2, perTab: per('thanks') },
  ];
  const r = await formDialog({ title: 'Invoice settings', wide: true, panels: true, fields: [
    { type: 'heading', label: 'From (printed top left)' },
    { name: 'from_name', label: 'Your name or business', value: p.from_name, required: true },
    { name: 'from_tagline', label: 'Title / tagline (optional)', value: p.from_tagline },
    { name: 'from_address', label: 'Address', type: 'textarea', value: p.from_address },
    { name: 'from_website', label: 'Website', value: p.from_website },
    { name: 'from_email', label: 'Email', type: 'email', value: p.from_email },
    { name: 'from_phone', label: 'Phone (numbers only, shown as (123) 456-7890)', mask: 'phone',
      value: phoneDigits(p.from_phone).length === 10 ? formatPhone(phoneDigits(p.from_phone)) : p.from_phone },
    { type: 'heading', label: 'General' },
    { name: 'currency', label: 'Currency shown in the amount column (e.g. CAD)', value: p.currency || 'CAD' },
    { name: 'default_language', label: 'Default invoice language', type: 'select', value: p.default_language,
      options: [{ value: 'en', label: 'English' }, { value: 'fr', label: 'Français' }] },
    { type: 'heading', label: 'TPS / TVQ (Quebec taxes)' },
    { name: 'quebec_tax', label: 'Add TPS/TVQ for Quebec', type: 'checkbox', value: !!p.quebec_tax },
    { type: 'note', label: 'Adds a TPS (5%) line and a TVQ (9.975%) line under the total of new invoices, and a total below them (the line above them is then called Sub-total / Sous-total). A tax number is printed next to its line, e.g. TPS 5% (123456789123456).' },
    { name: 'tps_number', label: 'TPS number', value: p.tps_number || '' },
    { name: 'tvq_number', label: 'TVQ number', value: p.tvq_number || '' },
    { type: 'heading', label: 'Texts (one set per invoice language)' },
    { type: 'tabs', value: p.default_language === 'fr' ? 'fr' : 'en', tabs: [{ value: 'en', label: 'English' }, { value: 'fr', label: 'Français' }] },
    ...textFields,
  ], setup: ({ inputs }) => {
    const sync = () => { inputs.tps_number.disabled = inputs.tvq_number.disabled = !inputs.quebec_tax.checked; };
    inputs.quebec_tax.addEventListener('change', sync); sync();
  }, validate: v => {
    const email = v.from_email.trim(), phone = v.from_phone.trim();
    if (email && !EMAIL_RE.test(email)) return 'The email address is not valid (example: name@example.com).';
    if (phone && (phone.match(/\d/g) || []).length !== 10) return 'The phone number needs 10 digits, e.g. (123) 456-7890.';
    return null;
  } });
  if (!r) return false;
  const texts = {};
  for (const lg of ['en', 'fr']) texts[lg] = Object.fromEntries(['comments', 'payment', 'contact', 'thanks'].map(k => [k, r[`${lg}_${k}`]]));
  try {
    invProfile = await api('/invoices/profile', { method: 'PUT', body: { ...Object.fromEntries(
      ['from_name', 'from_tagline', 'from_address', 'from_website', 'from_email', 'from_phone', 'currency', 'default_language', 'tps_number', 'tvq_number'].map(k => [k, r[k]])), quebec_tax: r.quebec_tax, texts } });
  } catch (e) { alert(e.message); return false; }
  renderInvoices();
  return true;
}

// First use: ask for the numbering and the issuer details, then continue with the export.
async function ensureInvoiceSetup() {
  await loadInvoiceConfig();
  if (!invNumbering.configured && !(await numberingDialog(true))) return false;
  if (!invProfile.from_name) {
    toast('Fill in your invoice details first.');
    if (!(await profileDialog())) return false;
  }
  return true;
}

const round2 = x => Math.round((x + Number.EPSILON) * 100) / 100;

async function exportInvoice() {
  const list = invoiceable();
  if (!list.length) {
    await infoDialog('Nothing to invoice', 'No visible entry is waiting to be invoiced. Select one company and one project (filters above) that have finished entries which are not invoiced yet.');
    return;
  }
  const companyIds = [...new Set(list.map(e => e.company_id))];
  const projectIds = [...new Set(list.map(e => e.project_id))];
  const multi = !!settings.multi_project_invoice;
  if (companyIds.length > 1 || (projectIds.length > 1 && !multi)) {
    await infoDialog('Select one company and one project',
      multi
        ? 'An invoice covers one company. Use the Company filter to select a single company, then press Export as invoice again.'
        : 'Select only one company and one project with the filters above, then press Export as invoice again.\n\nTo invoice several projects of one company at once, turn on \"Invoice several projects at once\" in Settings.');
    return;
  }
  const company = tree.find(c => c.id === companyIds[0]);
  const projects = projectIds.map(id => company.projects.find(p => p.id === id)).filter(Boolean);
  const noRate = projects.filter(p => p.hourly_rate == null);
  if (noRate.length) { await infoDialog('Missing hourly rate', `No hourly rate for ${noRate.map(p => `\"${p.name}\"`).join(', ')}. Set it in Companies & Projects first.`); return; }
  if (!(await ensureInvoiceSetup())) return;

  const byKey = new Map();  // one line per date (and per project when several projects are invoiced)
  for (const e of list) { const k = e.date + '|' + e.project_id; byKey.set(k, (byKey.get(k) || 0) + e.rounded_minutes); }
  const rateOf = id => projects.find(p => p.id === id).hourly_rate;
  let totalHours = 0, totalAmount = 0;
  for (const [k, m] of byKey) { const x = round2(m / 60); totalHours += x; totalAmount += round2(x * rateOf(Number(k.split('|')[1]))); }
  const lang = company.language || invProfile.default_language;
  const one = projects.length === 1 ? projects[0] : null;
  const to = [(one && one.invoice_person) || company.invoice_person, company.name, (one && one.invoice_address) || company.invoice_address].filter(Boolean).join('\n');
  const what = one ? `${company.name} — ${one.name}` : `${company.name} — ${projects.map(p => p.name).join(', ')}`;
  const rateTxt = one ? ` × ${money(one.hourly_rate)}` : '';

  const cur = invProfile.currency ? ' ' + invProfile.currency : '';
  const tps = round2(totalAmount * 0.05), tvq = round2(totalAmount * 0.09975);
  const taxNo = n => (n || '').trim() ? ` (${n.trim()})` : '';
  const taxTxt = invProfile.quebec_tax ? `\nTPS 5%${taxNo(invProfile.tps_number)}: ${money(tps)}\nTVQ 9.975%${taxNo(invProfile.tvq_number)}: ${money(tvq)}\nTotal: ${money(round2(totalAmount + tps + tvq))}${cur}` : '';
  const r = await formDialog({ title: 'Export as invoice', ok: 'Create invoice', wide: true, fields: [
    { type: 'preview', compute: () => `Invoice ${invNumbering.next_number}\n${what}\n${byKey.size} lines · ${list.length} entries · ${totalHours.toFixed(2)} h${rateTxt} = ${money(totalAmount)}${cur}${invProfile.quebec_tax ? ' (sub-total)' : ''}${taxTxt}\n\nBill to:\n${to}` },
    { name: 'invoice_date', label: 'Invoice date', type: 'date', value: todayISO(), required: true },
    { name: 'language', label: 'Language', type: 'select', value: lang,
      options: [{ value: 'en', label: 'English' }, { value: 'fr', label: 'Français' }] },
    { name: 'xlsx', label: 'Excel (.xlsx)', type: 'checkbox', value: true },
    { name: 'pdf', label: 'PDF', type: 'checkbox', value: true },
  ] });
  if (!r) return;
  await act(async () => {
    const formats = ['xlsx', 'pdf'].filter(f => r[f]);
    const inv = await api('/invoices', { method: 'POST', body: {
      entry_ids: list.map(e => e.id), invoice_date: r.invoice_date, language: r.language, formats } });
    await loadEntries();
    showTab('invoices');
    toast(`Invoice ${inv.number} created (${inv.entry_count} entries, ${money(inv.total_amount)}). Files: ${inv.files.map(f => f.split(/[\\/]/).pop()).join(', ')}`);
  });
}

// ------------------------------------------------------------ updates
async function checkUpdate(refresh = false) {
  try { updateInfo = await api('/update' + (refresh ? '?refresh=true' : '')); } catch { return null; }
  const b = $('#updBadge');
  b.hidden = !updateInfo.update_available;
  if (updateInfo.update_available) { b.textContent = `Update v${updateInfo.remote} available`; }
  return updateInfo;
}

function updateText(u) {
  if (!u) return 'Could not check for updates.';
  if (!u.repo) return 'No GitHub repository found. Enter it below (owner/repo).';
  const head = `Repository ${u.repo} (from ${u.source}). Installed v${u.local}`;
  if (u.error) return `${head}. Check failed: ${u.error}`;
  return u.update_available ? `${head}, latest v${u.remote}: an update is available.` : `${head}: up to date.`;
}

async function installUpdate(statusEl, btn) {
  btn.disabled = true;
  statusEl.textContent = 'Downloading the update...';
  try {
    const r = await api('/update/apply', { method: 'POST' });
    statusEl.textContent = `${r.message}. Restarting...`;
  } catch (e) { statusEl.textContent = e.message; btn.disabled = false; return; }
  const t0 = Date.now();
  await new Promise(r => setTimeout(r, 2500));
  const wait = async () => {
    try { await api('/settings'); location.reload(); }
    catch { if (Date.now() - t0 < 90000) setTimeout(wait, 1500); else statusEl.textContent = 'The app did not come back. Start it again with start.sh / start.bat.'; }
  };
  wait();
}

// ------------------------------------------------------------ settings
function settingsDialog() {
  const dlg = $('#dlg');
  const revert = () => { rounding.value = settings.rounding; sleep.checked = settings.stop_on_sleep; multi.checked = !!settings.multi_project_invoice; fmt.value = settings.time_format; repoIn.value = settings.github_repo || ''; };
  const apply = (patch, after) => async () => {
    try {
      Object.assign(settings, await api('/settings', { method: 'PUT', body: patch() }));
      if (after) await after();
    } catch (e) { revert(); alert(e.message); }
  };
  const rounding = h('select', { onchange: apply(() => ({ rounding: rounding.value }), loadEntries) },
    h('option', { value: 'up' }, 'Up to next 15 min'), h('option', { value: 'nearest' }, 'Nearest 15 min'));
  const fmt = h('select', { onchange: apply(() => ({ time_format: fmt.value }), async () => renderEntries()) },
    h('option', { value: '24h' }, '24-hour (14:30)'), h('option', { value: '12h' }, 'AM/PM (2:30 PM)'));
  const sleep = h('input', { type: 'checkbox', onchange: apply(() => ({ stop_on_sleep: sleep.checked })) });
  const multi = h('input', { type: 'checkbox', onchange: apply(() => ({ multi_project_invoice: multi.checked }), async () => renderFilterUi()) });
  const updStatus = h('span', {});
  const repoIn = h('input', { placeholder: 'owner/repo', value: settings.github_repo || '',
    onchange: apply(() => ({ github_repo: repoIn.value }), () => runCheck(true)) });
  const installBtn = h('button', { type: 'button', class: 'btn primary', hidden: true, onclick: () => installUpdate(updStatus, installBtn) }, 'Update and restart');
  const checkBtn = h('button', { type: 'button', class: 'btn', onclick: () => runCheck(true) }, 'Check now');
  const showUpd = u => { updStatus.textContent = updateText(u); installBtn.hidden = !(u && u.update_available); };
  const runCheck = async refresh => { updStatus.textContent = 'Checking...'; showUpd(await checkUpdate(refresh)); };
  revert();
  dlg.onclose = null;
  dlg.replaceChildren(h('div', {},
    h('h3', {}, 'Settings'),
    h('h4', { class: 'panel-title' }, 'General'),
    h('div', { class: 'panel' },
      h('label', { class: 'field' }, h('span', {}, 'Rounding (re-rounds entries not yet invoiced)'), rounding),
      h('label', { class: 'field' }, h('span', {}, 'Time format'), fmt),
      h('label', { class: 'check' }, sleep, 'Stop on sleep'),
      h('p', { class: 'muted hint' }, 'End the running timer at the moment the computer goes to sleep. Off by default.'),
      h('p', { class: 'muted hint' }, `Keyboard: ${MOD_KEY}+Enter starts or stops the timer. ` + (!settings.idle_minutes ? 'Idle detection is off (TT_IDLE_MINUTES=0).' : !settings.idle_supported ? 'Idle detection is not available on this computer (Linux needs the xprintidle tool).' : `Idle detection stops the timer after ${settings.idle_minutes} min without keyboard or mouse; when you come back you are asked whether to keep or leave out that time.`)),
      h('label', { class: 'check' }, multi, 'Invoice several projects at once'),
      h('p', { class: 'muted hint' }, 'Lets one invoice cover several projects of the same company (one line per date and project, each at its own rate). Off by default: an invoice covers one project.')),
    h('hr', { class: 'divider' }),
    h('h4', { class: 'panel-title' }, `GitHub (this is v${settings.version})`),
    h('div', { class: 'panel' },
      h('p', { class: 'gh-link' }, 'Updates come from ', h('a', { class: 'link', href: GITHUB_URL, target: '_blank', rel: 'noopener' }, GITHUB_URL)),
      h('label', { class: 'field' }, h('span', {}, 'GitHub repository (owner/repo). Leave empty to use the one above; a git clone or TT_GITHUB_REPO takes precedence.'), repoIn),
      h('div', { class: 'muted hint upd-status' }, updStatus),
      h('div', { class: 'panel-actions' }, checkBtn, installBtn)),
    h('div', { class: 'dlg-actions' },
      h('button', { type: 'button', class: 'btn primary', onclick: () => dlg.close() }, 'Close'))));
  dlg.className = '';
  dlg.showModal();
  showUpd(updateInfo);
  if (!updateInfo) runCheck(false);
}

// ------------------------------------------------------------ first-run setup guide
// A floating orange popup that walks a new user through the setup, one step at a time. `target` gives the element it points at.
const GUIDE_STEPS = {
  profile: { tab: 'invoices', target: () => $('#invSettingsBtn'),
    text: 'Please configure your company. Click \u201cInvoice settings\u201d.' },
  numbering: { tab: 'invoices', target: () => $('#invNumberingBtn'),
    text: 'Now configure a unique invoice numbering. Click \u201cInvoice Numbering\u201d.' },
  company: { tab: 'setup', target: () => $('#newCompany'),
    text: 'Next, configure a company and a project. Enter the new company name and click \u201cAdd company\u201d.' },
  project: { tab: 'setup', target: () => guideProjectForm(),
    text: 'Please configure the project name and rate, then click \u201cAdd project\u201d.' },
  start: { tab: 'tracker', target: () => $('#timerBtn'),
    text: 'All set! Press \u201cStart\u201d to use the app.' },
};
const GUIDE_ORDER = Object.keys(GUIDE_STEPS);
let guideStep = null;
let guideEl = null;

// The \u201cAdd project\u201d form of the company that has no project yet (the one just created), else the first one.
function guideProjectForm() {
  const forms = [...document.querySelectorAll('#companies .add-proj')];
  return (forms.find(f => !f.parentElement.querySelector('.proj-row')) || forms[0] || null)?.querySelector('input') || null;
}

function guidePlace() {
  if (!guideStep || !guideEl) return;
  const step = GUIDE_STEPS[guideStep], tabEl = $('#tab-' + step.tab);
  const target = step.target();
  // Hidden while a dialog covers the page, or while the target is not on screen.
  if (!target || tabEl.hidden || $('#dlg').open || !target.offsetParent) { guideEl.hidden = true; return; }
  guideEl.hidden = false;
  const r = target.getBoundingClientRect(), w = guideEl.offsetWidth, ph = guideEl.offsetHeight, pad = 8;
  const left = Math.max(pad, Math.min(r.left + r.width / 2 - w / 2, window.innerWidth - w - pad));
  const below = r.bottom + ph + 14 < window.innerHeight || r.top - ph - 14 < 0;
  guideEl.classList.toggle('below', below); guideEl.classList.toggle('above', !below);
  guideEl.style.left = left + 'px';
  guideEl.style.top = (below ? r.bottom + 12 : r.top - ph - 12) + 'px';
  guideEl.style.setProperty('--arrow-x', Math.max(16, Math.min(r.left + r.width / 2 - left, w - 16)) + 'px');
}

function guideShow(name) {
  guideStep = name;
  const step = GUIDE_STEPS[name];
  if (!guideEl) {
    guideEl = h('div', { class: 'guide', role: 'status', hidden: true });
    document.body.append(guideEl);
    window.addEventListener('resize', guidePlace);
    window.addEventListener('scroll', guidePlace, true);
    setInterval(guidePlace, 300);  // follows layout changes, and returns after a dialog closes
  }
  guideEl.replaceChildren(
    h('div', { class: 'guide-step' }, `Setup ${GUIDE_ORDER.indexOf(name) + 1} of ${GUIDE_ORDER.length}`),
    h('div', { class: 'guide-text' }, step.text),
    h('button', { type: 'button', class: 'guide-skip', onclick: guideFinish }, 'Skip the setup guide'));
  if ($('#tab-' + step.tab).hidden) showTab(step.tab);
  requestAnimationFrame(guidePlace);
}

// Move on only when `done` is the step we are waiting for.
function guideNext(done) {
  if (guideStep !== done) return;
  const i = GUIDE_ORDER.indexOf(done);
  if (i + 1 >= GUIDE_ORDER.length) guideFinish(); else guideShow(GUIDE_ORDER[i + 1]);
}

function guideFinish() {
  guideStep = null;
  if (guideEl) guideEl.hidden = true;
  settings.onboarding_done = true;
  api('/settings', { method: 'PUT', body: { onboarding_done: true } }).catch(() => {});
}

// Start on the first launch only. Databases that already hold entries or invoices count as set up.
async function guideInit() {
  if (settings.onboarding_done) return;
  const [inv] = await Promise.all([api('/invoices'), loadInvoiceConfig()]);
  if (inv.length || rawEntries.length || running) { guideFinish(); return; }
  const hasProject = tree.some(c => !c.archived && c.projects.some(p => !p.archived));
  guideShow(!invProfile.from_name ? 'profile'
    : !invNumbering.configured ? 'numbering'
    : !tree.some(c => !c.archived) ? 'company'
    : !hasProject ? 'project' : 'start');
}

// ------------------------------------------------------------ wiring
function showTab(name) {
  document.querySelectorAll('nav button').forEach(x => x.classList.toggle('active', x.dataset.tab === name));
  for (const t of ['tracker', 'invoices', 'setup']) $('#tab-' + t).hidden = t !== name;
  if (name === 'invoices') act(loadInvoices);
}
document.querySelectorAll('nav button').forEach(b => b.addEventListener('click', () => showTab(b.dataset.tab)));

$('#timerBtn').addEventListener('click', async () => { await toggleTimer(); if (running) guideNext('start'); });
// Ctrl+Enter (Cmd+Enter on a Mac) starts / stops the timer from anywhere in the page, also while typing the comment.
document.addEventListener('keydown', ev => {
  if (ev.key !== 'Enter' || !(ev.ctrlKey || ev.metaKey) || ev.altKey || ev.shiftKey || ev.repeat) return;
  if ($('#dlg').open) return;
  ev.preventDefault();
  $('#timerBtn').click();
});
$('#timerComment').addEventListener('change', () => {
  if (running) act(() => api('/entries/' + running.id, { method: 'PATCH', body: { comment: $('#timerComment').value } }));
});
$('#addEntryBtn').addEventListener('click', () => entryDialog(null));
$('#exportBtn').addEventListener('click', exportCsv);
$('#invoiceBtn').addEventListener('click', exportInvoice);
$('#resetFilters').addEventListener('click', resetFilters);
$('#fSearch').addEventListener('input', applySearch);
try { $('#groupByDate').checked = localStorage.getItem('tt_group_by_date') === '1'; } catch { /* storage unavailable */ }
$('#groupByDate').addEventListener('change', () => {
  try { localStorage.setItem('tt_group_by_date', $('#groupByDate').checked ? '1' : '0'); } catch { /* ignore */ }
  renderEntries();
});
$('#invStatus').addEventListener('change', renderInvoices);
$('#invReset').addEventListener('click', () => { $('#invStatus').value = ''; renderInvoices(); });
$('#invNumberingBtn').addEventListener('click', () => act(async () => { await loadInvoiceConfig(); await numberingDialog(!invNumbering.configured); guideNext('numbering'); }));
$('#invSettingsBtn').addEventListener('click', () => act(async () => { await loadInvoiceConfig(); await profileDialog(); guideNext('profile'); }));
$('#updBadge').addEventListener('click', settingsDialog);
$('#fCompany').addEventListener('change', () => { $('#fProject').value = ''; renderFilterSelects(); loadEntries(); });
['fProject', 'fFrom', 'fTo', 'fInvoiced'].forEach(id => $('#' + id).addEventListener('change', loadEntries));
$('#showArchived').addEventListener('change', renderSetup);
$('#settingsBtn').replaceChildren(iconEl('gear'));
$('#settingsBtn').addEventListener('click', settingsDialog);
$('#addCompanyForm').addEventListener('submit', ev => {
  ev.preventDefault();
  const name = $('#newCompany').value.trim();
  if (!name) return;
  act(async () => { await api('/companies', { method: 'POST', body: { name } }); $('#newCompany').value = ''; await refreshTree(); guideNext('company'); });
});

(async function init() {
  await act(async () => {
    const [, , s] = await Promise.all([loadTree(), loadState(), api('/settings')]);
    settings = s;
    $('#appVersion').textContent = 'v' + s.version;
    renderFilterSelects(); renderTimer(); renderSetup(); tick();
    await loadEntries();
    promptAutoStop();
    await guideInit();
  });
  setInterval(tick, 1000);
  setInterval(resync, 30000);
  checkUpdate(false);
  setInterval(() => checkUpdate(false), 30 * 60 * 1000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) resync(); });
})();
