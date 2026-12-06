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
};
function iconBtn(name, label, cls, onclick) {
  const ico = document.createElement('span');
  ico.className = 'ico';
  ico.innerHTML = ICONS[name];
  return h('button', { class: ('icon-btn ' + cls).trim(), title: label, 'aria-label': label, onclick }, ico);
}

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

async function api(path, opts = {}) {
  const r = await fetch('/api' + path, {
    method: opts.method || 'GET',
    headers: { 'Content-Type': 'application/json' },
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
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

// Generic modal: form fields, or just a confirmation. Resolves to values object or null.
function formDialog({ title, message, fields = [], ok = 'Save', danger = false }) {
  return new Promise(resolve => {
    const dlg = $('#dlg');
    let settled = false;
    const finish = v => { if (settled) return; settled = true; if (dlg.open) dlg.close(); resolve(v); };
    const inputs = {};
    const rows = fields.map(f => {
      let inp;
      if (f.type === 'select') {
        const opt = o => h('option', { value: o.value }, o.label);
        inp = h('select', {}, f.groups
          ? f.groups.map(g => h('optgroup', { label: g.label }, g.options.map(opt)))
          : (f.options || []).map(opt));
        inp.value = f.value ?? '';
      } else if (f.type === 'textarea') {
        inp = h('textarea', { rows: 3 }, f.value || '');
      } else {
        inp = h('input', { type: f.type || 'text', value: f.value ?? '', step: f.step, required: f.required });
      }
      inputs[f.name] = inp;
      return h('label', { class: 'field' }, h('span', {}, f.label), inp);
    });
    const form = h('form', {
      onsubmit: ev => { ev.preventDefault(); const out = {}; for (const f of fields) out[f.name] = inputs[f.name].value; finish(out); },
    },
      h('h3', {}, title),
      message ? h('p', { class: 'muted' }, message) : null,
      rows,
      h('div', { class: 'dlg-actions' },
        h('button', { type: 'button', class: 'btn', onclick: () => finish(null) }, 'Cancel'),
        h('button', { type: 'submit', class: 'btn ' + (danger ? 'danger-solid' : 'primary') }, ok)));
    dlg.replaceChildren(form);
    dlg.onclose = () => finish(null);
    dlg.showModal();
    const first = form.querySelector('input,select,textarea');
    if (first) first.focus();
  });
}

// ------------------------------------------------------------ state
let tree = [];            // companies with projects (including archived)
let running = null;       // running entry or null
let autoStopped = null;   // {message} when the server stopped the timer by itself (sleep / idle)
let entries = [];
let resumable = null;    // {id, until} the last entry can be resumed until `until` (performance.now() scale)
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
function renderTimer() {
  const sel = $('#timerProject'), btn = $('#timerBtn'), info = $('#timerInfo');
  if (running) {
    sel.replaceChildren(h('option', {}, `${running.company_name} — ${running.project_name}`));
    sel.disabled = true;
    $('#timerComment').value = running.comment;
    btn.textContent = 'Stop'; btn.classList.add('stop'); btn.classList.remove('primary');
    info.textContent = `Started ${running.date} at ${running.start_time.slice(0, 5)}`;
    $('#clock').classList.add('running');
  } else {
    fillProjectSelect(sel, lsGet('tt.lastProject'));
    sel.disabled = false;
    $('#timerComment').value = '';
    btn.textContent = 'Start'; btn.classList.remove('stop'); btn.classList.add('primary');
    info.textContent = autoStopped ? autoStopped.message : '';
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
  cs.replaceChildren(h('option', { value: '' }, 'All companies'), tree.map(c => h('option', { value: c.id }, c.name + (c.archived ? ' (archived)' : ''))));
  cs.value = tree.some(c => String(c.id) === cv) ? cv : '';
  const comp = tree.find(c => String(c.id) === cs.value);
  const projs = comp ? comp.projects : tree.flatMap(c => c.projects.map(p => ({ ...p, name: `${c.name} — ${p.name}` })));
  ps.replaceChildren(h('option', { value: '' }, 'All projects'), projs.map(p => h('option', { value: p.id }, p.name)));
  ps.value = projs.some(p => String(p.id) === pv) ? pv : '';
}

async function loadEntries() {
  entries = await api('/entries?' + filterParams());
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
  $('#entriesBody').replaceChildren(...entries.map(e => h('tr', { class: e.end_time ? '' : 'running' },
    h('td', {}, e.date),
    h('td', {}, e.company_name),
    h('td', {}, e.project_name),
    h('td', {}, e.start_time.slice(0, 5)),
    h('td', {}, e.end_time ? e.end_time.slice(0, 5) : 'running…'),
    h('td', { class: 'num' }, e.end_time ? hm(e.duration_seconds / 60) : ''),
    h('td', { class: 'num strong' }, e.end_time ? hm(e.rounded_minutes) : ''),
    h('td', { class: 'comment' }, e.comment),
    h('td', {}, e.end_time ? h('input', { type: 'checkbox', checked: !!e.invoiced,
      onchange: ev => act(async () => { await api('/entries/' + e.id, { method: 'PATCH', body: { invoiced: ev.target.checked } }); await loadEntries(); }) }) : null),
    h('td', { class: 'actions' },
      resumable && resumable.id === e.id ? iconBtn('play', 'Resume this entry', 'resume', () => resumeEntry(e)) : null,
      iconBtn('edit', 'Edit', '', () => entryDialog(e)),
      iconBtn('trash', 'Delete', 'danger', () => deleteEntry(e))))));
}

async function entryDialog(e) {
  const init = {
    project_id: String(e ? e.project_id : (running ? '' : $('#timerProject').value)),
    date: e ? e.date : todayISO(),
    start_time: e ? e.start_time.slice(0, 5) : '09:00',
    end_time: e && e.end_time ? e.end_time.slice(0, 5) : '10:00',
    comment: e ? e.comment : '',
  };
  const fields = [
    { name: 'project_id', label: 'Project', type: 'select', groups: projectGroups(init.project_id), value: init.project_id },
    { name: 'date', label: 'Date', type: 'date', value: init.date, required: true },
    { name: 'start_time', label: 'Start', type: 'time', value: init.start_time, required: true },
  ];
  if (!e || e.end_time) fields.push({ name: 'end_time', label: 'End', type: 'time', value: init.end_time, required: true });
  fields.push({ name: 'comment', label: 'What was done', type: 'textarea', value: init.comment });

  const res = await formDialog({ title: e ? 'Edit entry' : 'Add entry', fields });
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
  if (!list.length) { box.replaceChildren(h('div', { class: 'muted empty' }, 'No companies yet. Add one above.')); return; }
  box.replaceChildren(...list.map(c => {
    const nameIn = h('input', { placeholder: 'New project name' });
    const rateIn = h('input', { type: 'number', step: '0.01', min: '0', placeholder: 'Rate / h' });
    const projs = c.projects.filter(p => showArchived || !p.archived);
    return h('div', { class: 'card' },
      h('div', { class: 'company-head' },
        h('h3', {}, c.name), c.archived ? h('span', { class: 'badge' }, 'archived') : null,
        h('span', { class: 'spacer' }),
        h('button', { class: 'link', onclick: () => renameCompany(c) }, 'Rename'),
        h('button', { class: 'link', onclick: () => patch('/companies/' + c.id, { archived: !c.archived }) }, c.archived ? 'Restore' : 'Archive'),
        iconBtn('trash', 'Delete company', 'danger', () => remove('/companies/' + c.id, `company "${c.name}"`))),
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

async function renameCompany(c) {
  const r = await formDialog({ title: 'Rename company', fields: [{ name: 'name', label: 'Name', value: c.name, required: true }] });
  if (r && r.name.trim() !== c.name) patch('/companies/' + c.id, { name: r.name });
}

async function editProject(p) {
  const r = await formDialog({ title: 'Edit project', fields: [
    { name: 'name', label: 'Name', value: p.name, required: true },
    { name: 'rate', label: 'Hourly rate (optional)', type: 'number', step: '0.01', value: p.hourly_rate ?? '' },
  ] });
  if (r) patch('/projects/' + p.id, { name: r.name, hourly_rate: r.rate === '' ? null : parseFloat(r.rate) });
}

// ------------------------------------------------------------ wiring
document.querySelectorAll('nav button').forEach(b => b.addEventListener('click', () => {
  document.querySelectorAll('nav button').forEach(x => x.classList.toggle('active', x === b));
  $('#tab-tracker').hidden = b.dataset.tab !== 'tracker';
  $('#tab-setup').hidden = b.dataset.tab !== 'setup';
}));

$('#timerBtn').addEventListener('click', toggleTimer);
$('#timerComment').addEventListener('change', () => {
  if (running) act(() => api('/entries/' + running.id, { method: 'PATCH', body: { comment: $('#timerComment').value } }));
});
$('#addEntryBtn').addEventListener('click', () => entryDialog(null));
$('#exportBtn').addEventListener('click', exportCsv);
$('#fCompany').addEventListener('change', () => { $('#fProject').value = ''; renderFilterSelects(); loadEntries(); });
['fProject', 'fFrom', 'fTo', 'fInvoiced'].forEach(id => $('#' + id).addEventListener('change', loadEntries));
$('#showArchived').addEventListener('change', renderSetup);
$('#rounding').addEventListener('change', () => act(async () => {
  await api('/settings', { method: 'PUT', body: { rounding: $('#rounding').value } });
  await loadEntries();
}));
$('#stopOnSleep').addEventListener('change', async ev => {
  const box = ev.target;
  try { await api('/settings', { method: 'PUT', body: { stop_on_sleep: box.checked } }); }
  catch (e) { box.checked = !box.checked; alert(e.message); }
});
$('#addCompanyForm').addEventListener('submit', ev => {
  ev.preventDefault();
  const name = $('#newCompany').value.trim();
  if (!name) return;
  act(async () => { await api('/companies', { method: 'POST', body: { name } }); $('#newCompany').value = ''; await refreshTree(); });
});

(async function init() {
  await act(async () => {
    const [, , s] = await Promise.all([loadTree(), loadState(), api('/settings')]);
    $('#rounding').value = s.rounding;
    $('#stopOnSleep').checked = !!s.stop_on_sleep;
    $('#appVersion').textContent = 'v' + s.version;
    renderFilterSelects(); renderTimer(); renderSetup(); tick();
    await loadEntries();
  });
  setInterval(tick, 1000);
  setInterval(resync, 30000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) resync(); });
})();
