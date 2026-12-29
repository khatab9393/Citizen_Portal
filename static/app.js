/* Citizen Portal frontend. No build step, no external requests. */
const $root = document.getElementById('root');
const S = {
  token: sessionStorage.getItem('tok') || '', role: null, name: '', byDev: false,
  tab: 'home', dtab: 'overview', home: null, homeSig: '', chat: [], dlog: [], dctx: {c: null, p: null}, devSig: '',
  dfilter: {status: 'needs_renewal', doc_type: '', text: ''}, citizenFilter: '',
};

/* ---------- helpers ---------- */
function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (v === true) e.setAttribute(k, '');
    else e.setAttribute(k, v);
  }
  for (const k of kids.flat(Infinity)) if (k != null && k !== false) e.append(k.nodeType ? k : document.createTextNode(k));
  return e;
}
const ICONS = {
  home: '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>',
  doc: '<path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5"/><path d="M9 13h6M9 17h6"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
  chat: '<path d="M4 5h16v11H9l-5 4z"/>',
  check: '<path d="M5 12l5 5 9-10"/>',
  bell: '<path d="M6 16V11a6 6 0 0112 0v5l2 2H4z"/><path d="M10 21h4"/>',
  mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.5-4 3-6 6.5-6s6 2 6.5 6"/><path d="M16 5a3.5 3.5 0 010 6M18 14c2 .5 3.3 2.5 3.5 6"/>',
  spark: '<path d="M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2z"/>',
  shield: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
  list: '<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
};
function icon(name) {
  const s = document.createElement('span'); s.style.display = 'inline-flex';
  s.innerHTML = `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ''}</svg>`;
  return s;
}
async function api(path, o = {}) {
  const opt = {method: o.method || 'GET', headers: {'X-Token': S.token}};
  if (o.json) { opt.method = o.method || 'POST'; opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(o.json); }
  if (o.form) { opt.method = 'POST'; opt.body = o.form; }
  let r;
  try { r = await fetch('/api' + path, opt); } catch (e) { throw new Error('Could not reach the server'); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    if (r.status === 401 && S.token) logout();
    throw new Error(typeof data.detail === 'string' ? data.detail : 'Something went wrong');
  }
  return data;
}
function toast(msg) {
  const t = h('div', {class: 'toast', role: 'status'}, msg);
  document.body.append(t); setTimeout(() => t.remove(), 3200);
}
function logout() {
  Object.assign(S, {token: '', role: null, home: null, homeSig: '', chat: [], dlog: [], dctx: {c: null, p: null}, tab: 'home', dtab: 'overview'});
  sessionStorage.removeItem('tok'); sessionStorage.removeItem('devTok'); renderLogin();
}
const L = 'en-GB';
const fmtDay = iso => new Date(iso + 'T00:00').toLocaleDateString(L, {weekday: 'long', day: 'numeric', month: 'long'});
const dayNum = iso => new Date(iso + 'T00:00').getDate();
const monShort = iso => new Date(iso + 'T00:00').toLocaleDateString(L, {month: 'short'});
const wdShort = iso => new Date(iso + 'T00:00').toLocaleDateString(L, {weekday: 'short'});
const fmtStamp = iso => new Date(iso).toLocaleString(L, {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});
const countPhrase = n => n === 1 ? '1 document needs your attention' : `${n} documents need your attention`;
const brand = () => h('div', {class: 'brand'}, h('span', {class: 'mark'}, icon('shield')), 'Citizen Portal');
const homeSigOf = d => JSON.stringify([d.documents.map(x => [x.status, x.expiry_date, x.number]), d.appointments.map(a => [a.id, a.starts_at]), d.messages.map(m => [m.id, m.read])]);

/* ---------- login ---------- */
function renderLogin() {
  let mode = 'citizen';
  const form = h('div', {class: 'formcard'});
  const draw = () => {
    const dev = mode === 'dev';
    const a = h('input', {id: 'a', autocomplete: 'off', inputmode: dev ? 'text' : 'numeric', placeholder: dev ? 'Username' : 'e.g. 1001'});
    const b = h('input', {id: 'b', type: 'password', autocomplete: 'off'});
    const err = h('p', {class: 'err', role: 'alert'});
    const go = async () => {
      try {
        const r = dev ? await api('/dev/login', {json: {username: a.value.trim(), password: b.value}})
                      : await api('/login', {json: {national_no: a.value.trim(), pin: b.value}});
        S.token = r.token; sessionStorage.setItem('tok', S.token); S.tab = 'home'; S.dtab = 'overview'; boot();
      } catch (e) { err.textContent = e.message; }
    };
    [a, b].forEach(i => i.addEventListener('keydown', e => e.key === 'Enter' && go()));
    form.replaceChildren(
      h('h2', {}, dev ? 'Developer sign in' : 'Sign in'),
      h('p', {class: 'muted'}, dev ? 'Console and AI tools' : 'Use your citizen number and PIN'),
      h('label', {for: 'a'}, dev ? 'Username' : 'Citizen number'), a,
      h('label', {for: 'b'}, dev ? 'Password' : 'PIN'), b, err,
      h('button', {class: 'btn', onclick: go}, 'Sign in'),
      h('button', {class: 'linkbtn', onclick: () => { mode = dev ? 'citizen' : 'dev'; draw(); }}, dev ? 'Back to citizen sign in' : 'Developer sign in'));
    a.focus();
  };
  draw();
  $root.replaceChildren(h('div', {class: 'login'},
    h('section', {class: 'brandpane'}, brand(),
      h('div', {}, h('h1', {}, 'Your documents and appointments in one place'),
        h('p', {}, 'Track the validity of your ID, passport and license, and book a renewal appointment in a few taps.'),
        h('ul', {}, [['doc', 'All your essential documents at a glance'], ['bell', 'Reminders before anything expires'], ['calendar', 'Simple appointment booking']]
          .map(([i, t]) => h('li', {}, icon(i), t)))),
      h('span')),
    h('section', {class: 'formpane'}, form)));
}

/* ---------- boot / polling ---------- */
async function boot() {
  if (!S.token) return renderLogin();
  try { const s = await api('/session'); S.role = s.role; S.name = s.name; S.byDev = !!s.by_dev; } catch (e) { return; }
  if (S.role === 'dev') return renderDev();
  try { S.home = await api('/home'); S.homeSig = homeSigOf(S.home); } catch (e) { return; }
  renderCitizen();
}
async function reloadHome() { S.home = await api('/home'); S.homeSig = homeSigOf(S.home); renderCitizen(); }
function backToDev() {
  S.token = sessionStorage.getItem('devTok'); sessionStorage.setItem('tok', S.token); sessionStorage.removeItem('devTok');
  S.home = null; S.chat = []; boot();
}
// "Live" updates: check for changes every few seconds
async function poll() {
  if (!S.token || document.hidden || document.querySelector('dialog[open]')) return;
  try {
    if (S.role === 'citizen') {
      const nh = await api('/home'), sig = homeSigOf(nh);
      if (sig === S.homeSig) return;
      const before = S.home ? S.home.unread : 0;
      S.home = nh; S.homeSig = sig;
      if (nh.unread > before) toast('New message: ' + nh.messages[0].message.slice(0, 80));
      if (!['chat', 'docs'].includes(S.tab)) renderCitizen();
    } else if (S.role === 'dev' && ['overview', 'appts', 'activity'].includes(S.dtab)) {
      const sig = JSON.stringify(await api('/dev/overview')) + JSON.stringify((await api('/dev/activity')).slice(0, 3));
      if (S.devSig && sig !== S.devSig) renderDev();
      S.devSig = sig;
    }
  } catch (e) { /* ignore network hiccups */ }
}
setInterval(poll, 6000);

/* =====================================================================
   CITIZEN APP
   ===================================================================== */
const CTABS = [['home', 'Home', 'home'], ['docs', 'Documents', 'doc'], ['appts', 'Appointments', 'calendar'], ['messages', 'Messages', 'mail'], ['chat', 'Assistant', 'chat']];
function navBtns() {
  const badge = k => k === 'home' ? (S.home ? S.home.attention.length : 0) : k === 'messages' ? (S.home ? S.home.unread : 0) : 0;
  return CTABS.map(([k, l, i]) => h('button', {class: 'tab', 'aria-current': S.tab === k ? 'page' : null,
    onclick: () => { S.tab = k; renderCitizen(); window.scrollTo(0, 0); }},
    icon(i), l, badge(k) ? h('span', {class: 'badge', 'aria-label': badge(k) + ' new'}, badge(k)) : null));
}
function renderCitizen() {
  const views = {home: homeView, docs: docsView, appts: apptsView, messages: messagesView, chat: chatView};
  $root.replaceChildren(h('div', {},
    S.byDev ? h('div', {class: 'impersonate'}, `Viewing ${S.name}'s account as a developer`,
      h('button', {class: 'btn sm light', onclick: backToDev}, 'Back to developer console')) : null,
    h('header', {class: 'topbar'}, h('div', {class: 'in'}, brand(), h('nav', {class: 'tabs'}, navBtns()),
      h('div', {class: 'who'}, h('span', {}, S.name), h('button', {class: 'btn sm ghost', onclick: logout}, 'Sign out')))),
    h('main', {class: 'page'}, views[S.tab]()),
    h('nav', {class: 'bottom', 'aria-label': 'Navigation'}, navBtns())));
}

/* --- home --- */
function strip(docs) {
  return h('div', {class: 'strip'}, docs.map(d => h('div', {class: 'seg ' + d.status},
    h('span', {class: 'bar'}), h('span', {class: 'nm'}, d.label),
    h('span', {class: 'st'}, d.status === 'missing' ? 'Not on file' : d.status_text))));
}
function attTitle(d) {
  if (d.status === 'expired') return `Your ${d.label} has expired`;
  if (d.status === 'expiring_soon') return `Your ${d.label} expires in ${d.days_left} days`;
  return `You don't have a ${d.label}`;
}
function attSub(d) {
  if (d.status === 'expired') return `It expired ${-d.days_left} days ago. Renew it as soon as you can.`;
  if (d.status === 'expiring_soon') return `Valid until ${fmtDay(d.expiry_date)}. Renew now to avoid delays.`;
  return 'You can book an appointment to get one.';
}
function apptPill(a) {
  return h('span', {class: 'pill-appt'}, icon('calendar'), `Your appointment: ${fmtDay(a.starts_at.slice(0, 10))} at `, h('span', {class: 'mono'}, a.starts_at.slice(11)));
}
function attCard(d) {
  return h('article', {class: 'card att ' + d.status},
    h('div', {class: 'row'}, h('div', {}, h('h3', {}, attTitle(d)), h('p', {class: 'muted small'}, attSub(d))),
      h('span', {class: 'chip ' + d.status}, d.status_text)),
    d.appointment ? apptPill(d.appointment)
      : d.action ? h('div', {}, h('button', {class: 'btn', onclick: () => openBooking(d.action)}, icon('calendar'), 'Book: ' + d.action.label)) : null);
}
function apptCard(a, withCancel) {
  const day = a.starts_at.slice(0, 10);
  return h('article', {class: 'card appt'},
    h('div', {class: 'when'},
      h('div', {class: 'datebox'}, h('b', {}, dayNum(day)), h('span', {}, monShort(day))),
      h('div', {style: 'flex:1'}, h('h3', {}, a.service_name),
        h('p', {class: 'muted small'}, `${wdShort(day)} · `, h('span', {class: 'mono'}, a.starts_at.slice(11)), ` · ${a.name}, ${a.city}`)),
      withCancel ? h('button', {class: 'btn sm ghost', onclick: async () => {
        if (!confirm('Cancel this appointment?')) return;
        await api('/appointments/' + a.id, {method: 'DELETE'}); toast('Appointment cancelled'); reloadHome();
      }}, 'Cancel') : null),
    h('details', {class: 'more'}, h('summary', {}, 'What should I bring?'), h('p', {style: 'margin-top:6px'}, a.needs)));
}
function homeView() {
  const d = S.home, att = d.attention, first = d.citizen.name.split(' ')[0];
  const fresh = d.messages.filter(m => !m.read);
  const notes = fresh.length ? h('section', {class: 'notice', 'aria-label': 'New messages'},
    fresh.slice(0, 2).map(n => h('p', {}, icon('bell'), n.message)),
    h('div', {}, h('button', {class: 'btn sm ghost', onclick: () => { S.tab = 'messages'; renderCitizen(); }},
      fresh.length > 2 ? `View all ${fresh.length} new messages` : 'Open messages'))) : null;
  return h('div', {class: 'stack'},
    h('section', {class: 'hero'}, h('p', {class: 'eyebrow'}, 'Hello,'), h('h1', {}, first),
      h('p', {class: 'lead'}, att.length ? countPhrase(att.length) : 'All your essential documents are valid'), strip(d.documents)),
    notes,
    att.length ? h('div', {class: 'stack'}, h('h2', {class: 'sec-title', style: 'margin-bottom:0'}, 'Needs your attention'), att.map(attCard)) : null,
    d.appointments.length ? h('div', {class: 'stack'}, h('h2', {class: 'sec-title', style: 'margin-bottom:0'}, 'Your next appointment'), apptCard(d.appointments[0], false)) : null,
    !att.length && !d.appointments.length ? h('div', {class: 'card empty'}, h('div', {class: 'ring'}, icon('check')),
      h('b', {}, 'Everything looks good'), "We'll let you know here when a document is close to expiring.") : null);
}

/* --- messages (kept in the database, so they are still here after you sign out and back in) --- */
function messagesView() {
  const list = S.home.messages, unread = S.home.unread;
  return h('div', {class: 'stack'},
    h('div', {class: 'row-between'}, h('h2', {class: 'sec-title', style: 'margin:0'}, 'Messages'),
      unread ? h('button', {class: 'btn sm ghost', onclick: async () => { await api('/messages/read', {method: 'POST'}); reloadHome(); }}, 'Mark all as read') : null),
    list.length ? list.map(m => h('article', {class: 'card msgitem' + (m.read ? '' : ' unread')},
      h('span', {class: 'ic'}, icon('mail')),
      h('div', {style: 'flex:1'}, h('p', {}, m.message), h('time', {}, fmtStamp(m.created_at))),
      m.read ? null : h('span', {class: 'chip tag'}, 'New')))
      : h('div', {class: 'card empty'}, h('div', {class: 'ring', style: 'background:var(--brand-l);color:var(--brand)'}, icon('mail')),
        h('b', {}, 'No messages yet'), 'Reminders and updates about your documents will appear here.'));
}

/* --- documents --- */
function docRow(d) {
  return h('article', {class: 'card doc ' + d.status},
    h('div', {class: 'row'}, h('h3', {}, d.label), h('span', {class: 'chip ' + d.status}, d.status_text)),
    d.status === 'missing' ? h('p', {class: 'muted small'}, "You don't have this document on file.") : h('div', {class: 'kv'},
      h('span', {}, 'Number: ', h('b', {class: 'mono'}, d.number)),
      h('span', {}, 'Issued: ', h('b', {class: 'mono'}, d.issue_date || '-')),
      h('span', {}, 'Expires: ', h('b', {class: 'mono'}, d.expiry_date || 'Never'))),
    d.appointment ? apptPill(d.appointment)
      : d.action ? h('div', {}, h('button', {class: 'btn sm', onclick: () => openBooking(d.action)}, 'Book: ' + d.action.label)) : null);
}
function docsView() {
  return h('div', {class: 'stack'}, h('h2', {class: 'sec-title', style: 'margin:0'}, 'My documents'), S.home.documents.map(docRow), scanPanel());
}
function scanPanel() {
  const out = h('div'), file = h('input', {type: 'file', accept: 'image/*', id: 'file'});
  const btn = h('button', {class: 'btn', style: 'margin-top:14px', onclick: async () => {
    if (!file.files[0]) return toast('Choose a photo first');
    btn.disabled = true; out.replaceChildren(h('p', {class: 'muted', style: 'margin-top:12px'}, 'The local model is reading the document. This can take up to a minute.'));
    const fd = new FormData(); fd.append('file', file.files[0]);
    try { showExtracted(out, await api('/scan', {form: fd})); }
    catch (e) { out.replaceChildren(h('p', {class: 'err'}, e.message)); }
    btn.disabled = false;
  }}, 'Read document');
  return h('details', {class: 'card panel'}, h('summary', {}, icon('doc'), 'Add or update a document from a photo'),
    h('div', {class: 'inner'}, h('p', {class: 'muted small', style: 'margin-top:12px'}, 'Upload a photo of the document. The model reads it and you review the details before saving.'),
      h('label', {for: 'file'}, 'Document photo'), file, btn, out));
}
function showExtracted(out, r) {
  const labels = {national_id: 'National ID', passport: 'Passport', birth_certificate: 'Birth Certificate', driver_license: "Driver's License"};
  const type = h('select', {}, Object.entries(labels).map(([k, v]) => h('option', {value: k, selected: k === r.document_type}, v)));
  const num = h('input', {value: r.document_number || ''});
  const iss = h('input', {placeholder: 'YYYY-MM-DD', value: r.issue_date || ''});
  const exp = h('input', {placeholder: 'YYYY-MM-DD (leave empty if it never expires)', value: r.expiry_date || ''});
  const warn = r.name_match === false ? h('p', {class: 'err'}, `Warning: the name on the document (${r.full_name}) does not match this account.`)
    : r.name_match === true ? h('p', {style: 'color:var(--ok);margin-top:10px'}, 'The name matches this account.') : h('p', {class: 'muted small', style: 'margin-top:10px'}, 'The name could not be read.');
  out.replaceChildren(h('div', {style: 'margin-top:10px'}, h('h3', {style: 'margin-top:14px'}, 'Check the details'), warn,
    h('label', {}, 'Document type'), type, h('label', {}, 'Number'), num, h('label', {}, 'Issue date'), iss, h('label', {}, 'Expiry date'), exp,
    h('button', {class: 'btn', style: 'margin-top:16px', onclick: async () => {
      try {
        await api('/documents', {json: {type: type.value, number: num.value, issue_date: iss.value || null, expiry_date: exp.value || null}});
        toast('Document saved'); await reloadHome();
      } catch (e) { toast(e.message); }
    }}, 'Save to my documents')));
}

/* --- appointments --- */
function apptsView() {
  const list = S.home.appointments;
  return h('div', {class: 'stack'}, h('h2', {class: 'sec-title', style: 'margin:0'}, 'My appointments'),
    list.length ? list.map(a => apptCard(a, true)) : h('div', {class: 'card empty'}, h('div', {class: 'ring', style: 'background:var(--brand-l);color:var(--brand)'}, icon('calendar')),
      h('b', {}, 'No appointments'), 'When you book a renewal appointment it will show up here.',
      h('div', {style: 'margin-top:14px'}, h('button', {class: 'btn ghost', onclick: () => { S.tab = 'home'; renderCitizen(); }}, 'Back to Home'))));
}

/* --- booking sheet --- */
async function openBooking(action) {
  const dlg = h('dialog', {class: 'sheet', 'aria-label': action.label});
  const body = h('div', {class: 'sheet-body'}, 'Loading available times…');
  const foot = h('div', {class: 'sheet-foot'});
  dlg.append(h('div', {class: 'sheet-head'}, h('h2', {}, 'Book: ' + action.label),
    h('button', {class: 'x', 'aria-label': 'Close', onclick: () => dlg.close()}, '✕')), body, foot);
  dlg.addEventListener('close', () => dlg.remove());
  document.body.append(dlg); dlg.showModal();
  let slots;
  try { slots = await api('/slots?service=' + action.service); } catch (e) { body.replaceChildren(h('p', {class: 'err'}, e.message)); return; }
  if (!slots.length) { body.replaceChildren(h('p', {}, 'No times are available right now.')); return; }
  const byDay = {}; slots.forEach(s => (byDay[s.starts_at.slice(0, 10)] ||= []).push(s));
  const days = Object.keys(byDay).slice(0, 14);
  let day = days[0], pick = null;
  const draw = () => {
    const offices = {};
    byDay[day].forEach(s => (offices[s.office_id] ||= {name: s.name, city: s.city, list: []}).list.push(s));
    body.replaceChildren(
      h('div', {class: 'days', role: 'group', 'aria-label': 'Choose a day'}, days.map(dd => h('button', {class: 'dchip', 'aria-pressed': dd === day,
        onclick: () => { day = dd; pick = null; draw(); }}, h('span', {}, wdShort(dd)), h('b', {}, dayNum(dd)), h('span', {}, monShort(dd))))),
      ...Object.values(offices).map(o => h('div', {}, h('div', {class: 'office'}, o.name, ' ', h('small', {}, '· ' + o.city)),
        h('div', {class: 'times'}, o.list.map(s => h('button', {class: 'time', 'aria-pressed': pick && pick.id === s.id,
          onclick: () => { pick = s; draw(); }}, s.starts_at.slice(11)))))));
    const ok = h('button', {class: 'btn', disabled: !pick, onclick: async () => {
      try {
        await api('/appointments', {json: {slot_id: pick.id, service: action.service}});
        dlg.close(); toast('Appointment booked'); await reloadHome();
      } catch (e) { toast(e.message); }
    }}, 'Confirm booking');
    foot.replaceChildren(h('span', {class: 'small muted'}, pick ? `${fmtDay(day)} · ${pick.starts_at.slice(11)} · ${pick.name}, ${pick.city}` : 'Pick a day, then a time'), ok);
  };
  draw();
}

/* --- assistant --- */
function chatView() {
  const box = h('div', {class: 'chat', 'aria-live': 'polite'});
  const add = (role, text) => { box.append(h('div', {class: 'msg ' + (role === 'user' ? 'user' : 'bot')}, text)); box.scrollTop = box.scrollHeight; };
  add('bot', 'Hi! Ask me what to bring, or how to renew or get a document.');
  S.chat.forEach(m => add(m.role, m.content));
  const input = h('input', {placeholder: 'Type your question…', 'aria-label': 'Your question'});
  const send = async text => {
    text = (text || input.value).trim(); if (!text) return;
    input.value = ''; add('user', text);
    const wait = h('div', {class: 'msg bot muted'}, '…'); box.append(wait); box.scrollTop = box.scrollHeight;
    try {
      const r = await api('/chat', {json: {message: text, history: S.chat}});
      S.chat.push({role: 'user', content: text}, {role: 'assistant', content: r.reply}); wait.remove(); add('assistant', r.reply);
    } catch (e) { wait.remove(); add('assistant', e.message); }
  };
  input.addEventListener('keydown', e => e.key === 'Enter' && send());
  const sugg = ['What do I need to renew my passport?', 'How do I get a birth certificate?', 'When should I renew my license?'];
  return h('div', {class: 'stack'}, h('h2', {class: 'sec-title', style: 'margin:0'}, 'Assistant'),
    h('div', {class: 'card'}, box, h('div', {class: 'sugg'}, sugg.map(s => h('button', {onclick: () => send(s)}, s))),
      h('div', {class: 'chat-in'}, input, h('button', {class: 'btn', onclick: () => send()}, 'Send')),
      h('p', {class: 'muted small', style: 'margin-top:10px'}, 'Runs on a local model on this computer. Answers are guidance only.')));
}

/* =====================================================================
   DEVELOPER CONSOLE
   ===================================================================== */
const DTABS = [['overview', 'Overview', 'grid'], ['docs', 'Documents', 'doc'], ['citizens', 'Citizens', 'users'], ['appts', 'Appointments', 'calendar'],
  ['activity', 'Activity', 'list'], ['ai', 'AI Assistant', 'spark']];
const STATUS_OPTS = [['needs_renewal', 'Needs renewal'], ['expired', 'Expired'], ['expiring_soon', 'Expiring soon'], ['missing', 'Missing'], ['valid', 'Valid'], ['all', 'All']];
const TYPE_OPTS = [['', 'All types'], ['national_id', 'National ID'], ['passport', 'Passport'], ['birth_certificate', 'Birth Certificate'], ['driver_license', "Driver's License"]];

function goDev(tab) { S.dtab = tab; S.devSig = ''; renderDev(); }
async function renderDev() {
  const content = h('div');
  $root.replaceChildren(h('div', {class: 'dev'},
    h('aside', {class: 'side'}, brand(), h('span', {class: 'tag'}, 'DEVELOPER'),
      DTABS.map(([k, l, i]) => h('button', {class: 'dnav', 'aria-current': S.dtab === k ? 'page' : null, onclick: () => goDev(k)}, icon(i), l)),
      h('div', {class: 'grow'}), h('button', {class: 'dnav', onclick: logout}, 'Sign out')),
    h('main', {class: 'dmain'}, content)));
  const loaders = {overview: devOverview, docs: devDocs, citizens: devCitizens, appts: devAppts, activity: devActivity, ai: devAI};
  try { await loaders[S.dtab](content); } catch (e) { content.replaceChildren(h('p', {class: 'err'}, e.message)); }
}
const head = (t, sub, extra) => h('div', {class: 'dhead'}, h('div', {}, h('h1', {}, t), sub ? h('p', {}, sub) : null), extra);

const MONO = ['national_no', 'number', 'expiry_date', 'starts_at'];
function cell(k, r) {
  if (k === 'status_text' && r.status) return h('td', {}, h('span', {class: 'chip ' + r.status}, r.status_text));
  if (MONO.includes(k)) return h('td', {}, h('span', {class: 'mono'}, r[k] ?? '-'));
  return h('td', {class: k === 'message' || k === 'detail' ? 'msgcell' : ''}, r[k] ?? '-');
}
function table(cols, rows, actions) {
  if (!rows.length) return h('div', {class: 'tbl-wrap'}, h('p', {class: 'muted', style: 'padding:18px'}, 'No results.'));
  return h('div', {class: 'tbl-wrap'}, h('table', {}, h('thead', {}, h('tr', {}, cols.map(([, l]) => h('th', {}, l)), actions ? h('th', {}, '') : null)),
    h('tbody', {}, rows.map(r => h('tr', {}, cols.map(([k]) => cell(k, r)), actions ? h('td', {}, actions(r)) : null)))));
}
const citizenBtn = r => h('button', {class: 'btn sm ghost', onclick: () => openCitizen(r.national_no)}, 'Details');

async function devOverview(el) {
  const o = await api('/dev/overview'), t = o.totals;
  const tile = (n, label, cls, go) => h(go ? 'button' : 'div', {class: 'tile ' + (cls || ''), onclick: go}, h('b', {}, n), h('span', {}, label));
  const toDocs = status => { S.dfilter = {status, doc_type: '', text: ''}; goDev('docs'); };
  S.devSig = JSON.stringify(o) + JSON.stringify((await api('/dev/activity')).slice(0, 3));
  el.replaceChildren(head('Overview', 'Documents and appointments across all citizens (updates live)'),
    h('div', {class: 'tiles'}, tile(t.citizens, 'Citizens', '', () => goDev('citizens')), tile(t.expired, 'Expired documents', 'expired', () => toDocs('expired')),
      tile(t.expiring_soon, 'Expiring soon', 'soon', () => toDocs('expiring_soon')), tile(t.missing, 'Essential documents missing', '', () => toDocs('missing')),
      tile(t.appointments, 'Booked appointments', '', () => goDev('appts')), tile(t.free_slots, 'Free time slots'), tile(t.messages, 'Messages sent', '', () => goDev('activity'))),
    h('h2', {class: 'sec-title'}, 'Status by document type'),
    h('div', {class: 'card bars'}, o.by_type.map(r => {
      const tot = r.valid + r.expiring_soon + r.expired + r.missing || 1, w = n => `width:${(n / tot * 100).toFixed(1)}%`;
      return h('div', {class: 'brow'}, h('b', {}, r.label), h('div', {}, h('div', {class: 'stack-bar'},
        h('i', {class: 'v', style: w(r.valid)}), h('i', {class: 's', style: w(r.expiring_soon)}), h('i', {class: 'e', style: w(r.expired)}), h('i', {class: 'm', style: w(r.missing)})),
        h('div', {class: 'legend'}, `Valid ${r.valid} · Expiring ${r.expiring_soon} · Expired ${r.expired} · Missing ${r.missing}`)));
    })),
    h('h2', {class: 'sec-title'}, 'Tools'),
    h('div', {class: 'card'}, h('p', {class: 'muted small', style: 'margin-bottom:10px'}, 'Reset the data to the starting set of 30 citizens. This deletes all appointments, messages, activity and edits.'),
      h('button', {class: 'btn danger sm', onclick: async () => {
        if (!confirm('Reset all data?')) return;
        const r = await api('/dev/action', {json: {name: 'reset_data'}}); toast(r.message); renderDev();
      }}, 'Reset data')));
}

async function devDocs(el) {
  const f = S.dfilter, holder = h('div');
  const status = h('select', {'aria-label': 'Status'}, STATUS_OPTS.map(([v, l]) => h('option', {value: v, selected: v === f.status}, l)));
  const type = h('select', {'aria-label': 'Document type'}, TYPE_OPTS.map(([v, l]) => h('option', {value: v, selected: v === f.doc_type}, l)));
  const text = h('input', {placeholder: 'Search by name or number', value: f.text, 'aria-label': 'Search'});
  let timer;
  const load = async () => {
    f.status = status.value; f.doc_type = type.value; f.text = text.value.trim();
    try {
      const r = await api('/dev/documents?' + new URLSearchParams({status: f.status, doc_type: f.doc_type, text: f.text}));
      holder.replaceChildren(h('p', {class: 'muted small', style: 'margin-bottom:8px'}, `${r.rows.length} results`), table(r.columns, r.rows, citizenBtn));
    } catch (e) { holder.replaceChildren(h('p', {class: 'err'}, e.message)); }
  };
  status.onchange = type.onchange = load; text.oninput = () => { clearTimeout(timer); timer = setTimeout(load, 250); };
  el.replaceChildren(head('Documents', 'Every citizen document with its status and time left'), h('div', {class: 'filters'}, status, type, text), holder);
  load();
}

async function devCitizens(el) {
  const rows = await api('/dev/citizens'), holder = h('div');
  const cols = [['national_no', 'Citizen no.'], ['name', 'Name'], ['expired', 'Expired'], ['expiring', 'Expiring'], ['missing', 'Missing'], ['appointments', 'Appts']];
  const show = () => { const t = S.citizenFilter.toLowerCase(); holder.replaceChildren(table(cols, rows.filter(r => !t || r.name.toLowerCase().includes(t) || r.national_no.includes(t)), citizenBtn)); };
  const input = h('input', {placeholder: 'Search by name or number', value: S.citizenFilter, 'aria-label': 'Search citizens', style: 'max-width:280px'});
  input.oninput = () => { S.citizenFilter = input.value; show(); };
  el.replaceChildren(head('Citizens', `${rows.length} citizens · all PINs are 1234`), h('div', {class: 'filters'}, input), holder); show();
}
async function devAppts(el) {
  const rows = await api('/dev/appointments');
  el.replaceChildren(head('Appointments', `${rows.length} booked, soonest first`),
    table([['national_no', 'Citizen no.'], ['name', 'Name'], ['service_name', 'Service'], ['office', 'Office'], ['starts_at', 'When'], ['in_text', 'In']], rows, citizenBtn));
}
async function devActivity(el) {
  const rows = await api('/dev/activity');
  el.replaceChildren(head('Activity', 'Everything the developer console changed'),
    table([['at', 'Time'], ['actor', 'By'], ['action', 'Action'], ['detail', 'Result']], rows.map(r => ({...r, at: r.at.replace('T', ' ')}))));
}

async function openCitizen(no) {
  const r = await api('/dev/citizens/' + encodeURIComponent(no)), c = r.citizen;
  const dlg = h('dialog', {class: 'sheet'});
  dlg.append(h('div', {class: 'sheet-head'}, h('h2', {}, c.name), h('button', {class: 'x', 'aria-label': 'Close', onclick: () => dlg.close()}, '✕')),
    h('div', {class: 'sheet-body'},
      h('p', {class: 'muted'}, 'Citizen ', h('span', {class: 'mono'}, c.national_no), ' · born ', h('span', {class: 'mono'}, c.birth_date)),
      h('h3', {style: 'margin:16px 0 8px'}, 'Documents'),
      table([['label', 'Document'], ['status_text', 'Status'], ['expiry_date', 'Expires']], r.documents.map(d => ({...d, expiry_date: d.expiry_date || '-'}))),
      h('h3', {style: 'margin:16px 0 8px'}, 'Appointments'),
      r.appointments.length ? table([['service_name', 'Service'], ['starts_at', 'When']], r.appointments) : h('p', {class: 'muted small'}, 'None.'),
      r.messages.length ? [h('h3', {style: 'margin:16px 0 8px'}, 'Recent messages'), r.messages.map(n => h('p', {class: 'small'}, '• ' + n.message))] : null),
    h('div', {class: 'sheet-foot'}, h('span', {class: 'small muted'}, 'Opens the app exactly as this citizen sees it'),
      h('button', {class: 'btn', onclick: async () => {
        const x = await api('/dev/impersonate', {json: {national_no: c.national_no}});
        sessionStorage.setItem('devTok', S.token); S.token = x.token; sessionStorage.setItem('tok', S.token);
        S.tab = 'home'; S.chat = []; dlg.close(); boot();
      }}, 'View as citizen')));
  dlg.addEventListener('close', () => dlg.remove()); document.body.append(dlg); dlg.showModal();
}

/* --- developer AI console: plans steps, previews changes, runs them when confirmed --- */
async function devAI(el) {
  const log = h('div', {class: 'res'});
  const input = h('input', {placeholder: 'Ask or tell the assistant what to do…', 'aria-label': 'Your request'});
  const ctxbar = h('div', {class: 'ctxbar'});
  const drawCtx = () => ctxbar.replaceChildren(...(S.dctx.c ? [h('span', {class: 'chip tag'}, 'Talking about citizen ' + S.dctx.c),
    h('button', {class: 'btn sm ghost', onclick: () => { S.dctx = {c: null, p: null}; drawCtx(); }}, 'Clear context')] : []));

  const stepCard = (s, first, source) => {
    const card = h('div', {class: 'rescard'},
      h('div', {class: 'meta'}, h('span', {class: 'chip tag'}, s.title),
        first ? h('span', {class: 'chip ' + (source === 'ai' ? 'valid' : 'missing')}, source === 'ai' ? 'Understood by the model' : 'Understood by rules') : null,
        s.pending ? h('span', {class: 'chip expiring_soon'}, 'Needs your confirmation') : null),
      h('p', {class: 'sum' + (s.error ? ' step-err' : '')}, s.summary),
      s.columns.length && s.rows.length ? table(s.columns, s.rows.slice(0, 80)) : null,
      h('details', {class: 'more'}, h('summary', {}, 'What the system understood'), h('code', {}, `${s.tool}(${JSON.stringify(s.params)})`)));
    if (s.pending) {
      const btn = h('button', {class: 'btn'}, s.pending.label);
      btn.addEventListener('click', async () => {
        btn.disabled = true;
        try { const r = await api('/dev/action', {json: s.pending}); toast(r.message); btn.replaceWith(h('span', {class: 'chip valid'}, r.message)); card.dataset.done = '1'; }
        catch (e) { toast(e.message); btn.disabled = false; }
      });
      card.append(h('div', {}, btn)); card._btn = btn;
    }
    return card;
  };
  const resBlock = (q, res) => {
    const box = h('div', {class: 'res'}, h('div', {class: 'qbub'}, q));
    const cards = res.steps.map((s, i) => stepCard(s, i === 0, res.source));
    box.append(...cards);
    const pend = cards.filter(c => c._btn);
    if (pend.length > 1) box.append(h('div', {}, h('button', {class: 'btn', onclick: async ev => {
      ev.target.disabled = true; for (const c of pend) if (!c.dataset.done && !c._btn.disabled) c._btn.click();
    }}, `Confirm all ${pend.length} actions`)));
    return box;
  };
  const run = async text => {
    text = (text || input.value).trim(); if (!text) return;
    input.value = '';
    const bub = h('div', {class: 'qbub'}, text), wait = h('div', {class: 'rescard muted'}, 'Working on it…'); log.append(bub, wait);
    try {
      const res = await api('/dev/ask', {json: {message: text, context_citizen: S.dctx.c, context_plan: S.dctx.p}});
      S.dctx = {c: res.context_citizen, p: res.context_plan}; drawCtx();
      bub.remove(); wait.replaceWith(resBlock(text, res)); S.dlog.push({text, res});
    } catch (e) { wait.replaceWith(h('p', {class: 'err'}, e.message)); }
    window.scrollTo({top: document.body.scrollHeight, behavior: 'smooth'});
  };
  input.addEventListener('keydown', e => e.key === 'Enter' && run());
  S.dlog.forEach(x => log.append(resBlock(x.text, x.res)));
  const sugg = ['Show documents that need renewal', 'Who has the nearest appointment?', 'Remind everyone whose passport expires within a month to renew it',
    'Do the same for the rest of the documents', 'Show expired licenses', 'Give me recommendations'];
  drawCtx();
  el.replaceChildren(head('AI Assistant', 'Ask questions or give instructions. Anything that changes data shows a preview and waits for your confirmation.'),
    h('div', {class: 'sugg'}, sugg.map(s => h('button', {onclick: () => run(s)}, s))), ctxbar, log,
    h('div', {class: 'aibox'}, h('div', {class: 'row'}, input, h('button', {class: 'btn', onclick: () => run()}, 'Send'))));
  input.focus();
}

boot();
