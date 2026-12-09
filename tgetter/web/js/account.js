/* The Account page: the signed-in account, the saved sessions and their forms.
 * Part of the TGetter page; the scripts share one global scope (see index.html for the order). */
'use strict';

/* ===================================================================== account */
function renderAccountChip() {
  const a = S.account;
  const dot = $('#acct-dot');
  dot.className = 'dot' + (a.state === 'connected' ? ' on' : a.state === 'connecting' ? ' busy' : '');
  $('#acct-label').textContent = a.state === 'connected' ? `${a.name || a.session} · Connected`
    : a.state === 'connecting' ? `${a.session} · Signing in…` : 'Not signed in';
}

function initialOf(name) { const m = String(name || '').trim().match(/[\p{L}\p{N}]/u); return m ? m[0].toUpperCase() : '?'; }

function renderAccount() {
  const a = S.account;
  const card = $('#account-card');
  if (a.state === 'connected') {
    const sub = [a.username ? '@' + a.username : '', a.phone ? '+' + String(a.phone).replace(/^\+/, '') : ''].filter(Boolean).join(' · ');
    card.innerHTML = `<div class="avatar">${avatarHtml(a.photo, esc(initialOf(a.name)))}</div>
      <div><div class="account-name">${esc(a.name)}</div>
      <div class="account-sub"><span class="dot on"></span>Connected${sub ? ` · ${esc(sub)}` : ''} · session «${esc(a.session)}»</div></div>`;
  } else if (a.state === 'connecting') {
    const steps = ['Connecting to Telegram…', 'Checking the login…', 'Signing in to Telegram…', 'Loading your profile…'];
    const now = Math.max(0, steps.indexOf(a.stage));
    const list = steps.map((t, i) => {
      if (i === 2 && now !== 2) return '';      // the sign-in step shows only when Telegram asks for it
      const cls = i < now ? 'done' : i === now ? 'now' : '';
      const mark = i < now ? icon('i-check') : i === now ? '<span class="spinner tiny"></span>' : '<span class="dot-step"></span>';
      return `<li class="${cls}">${mark}${esc(t.replace('…', ''))}</li>`;
    }).join('');
    card.innerHTML = `<div class="avatar none"><div class="spinner" style="margin:0"></div></div>
      <div><div class="account-name">Opening «${esc(a.session)}»</div><ul class="connecting-steps">${list}</ul></div>`;
  } else {
    card.innerHTML = `<div class="avatar none">${icon('i-user', 'ic lg')}</div>
      <div><div class="account-name">Not signed in</div><div class="account-sub"><span class="dot"></span>${S.sessions.length ? 'Open a saved session below.' : 'Add an account to get started.'}</div></div>`;
  }
  renderSessions();
}

async function loadSessions() {
  S.sessions = await api.sessions();
  renderAccount();
}

function renderSessions() {
  const box = $('#session-list');
  const running = !!(S.run && S.run.running);
  if (!S.sessions.length) {
    box.innerHTML = `<div class="empty-sessions">No sessions yet. <b>Add account</b> signs in to Telegram with your phone number,
      the login code and, if set, your two-step verification password. You will need an <b>API ID</b> and <b>API hash</b>
      from <button class="link" id="api-link">my.telegram.org</button>.</div>`;
    $('#api-link').addEventListener('click', () => api.open_api_page());
    return;
  }
  box.innerHTML = S.sessions.map((s, i) => {
    let badge, btn, lock = 'lock', lockIcon = 'i-lock', meta = 'Encrypted';
    switch (s.status) {
      case 'active': badge = '<span class="badge active">Active</span>'; btn = `<button class="btn outline" data-act="close" ${running ? 'disabled' : ''}>Disconnect</button>`; break;
      case 'connecting': badge = '<span class="badge busy">Connecting</span>'; btn = '<button class="btn outline" disabled>Connecting…</button>'; break;
      case 'unprotected': badge = '<span class="badge warn">Not encrypted</span>'; btn = `<button class="btn accent-outline" data-act="protect" ${running ? 'disabled' : ''}>Protect…</button>`; lock = 'lock warn'; lockIcon = 'i-unlock'; meta = 'Not encrypted: set a password to use it'; break;
      case 'damaged': badge = '<span class="badge warn">Damaged</span>'; btn = '<button class="btn outline" disabled>Unreadable</button>'; lock = 'lock warn'; lockIcon = 'i-alert'; meta = 'The file cannot be read'; break;
      default: badge = '<span class="badge locked">Locked</span>'; btn = `<button class="btn accent-outline" data-act="open" ${running ? 'disabled' : ''}>Open session</button>`; lock = 'lock idle';
    }
    return `<div class="session" data-i="${i}">
      <div class="${lock}">${icon(lockIcon)}</div>
      <div><div class="session-name">${esc(s.name)}</div><div class="session-meta">${esc(meta)} · last used ${esc(s.used)}</div></div>
      ${badge}${btn}
      <button class="btn icon ghost" data-act="more" title="More" ${running ? 'disabled' : ''}>${icon('i-more')}</button></div>`;
  }).join('');
  $$('.session', box).forEach((row) => {
    const s = S.sessions[Number(row.dataset.i)];
    row.querySelectorAll('[data-act]').forEach((b) => b.addEventListener('click', (e) => {
      e.stopPropagation();
      const act = b.dataset.act;
      if (act === 'open') openSession(s);
      else if (act === 'close') api.close_session();
      else if (act === 'protect') protectSession(s.path);
      else if (act === 'more') sessionMenu(s, b);
    }));
  });
  $('#btn-add').disabled = $('#btn-import').disabled = running;
}

function sessionMenu(s, anchor) {
  const isOpen = s.status === 'active' || s.status === 'connecting';
  showMenu(anchor, [
    { icon: 'i-key', text: 'Change API keys…', disabled: !s.encrypted, run: () => changeKeys(s) },
    { icon: 'i-lock', text: 'Change password…', disabled: !s.encrypted, run: () => changePassword(s) },
    '-',
    { icon: 'i-trash', text: 'Delete session…', danger: true, disabled: isOpen, run: () => deleteSession(s) },
  ], 'right');
}

function accountMenu() {
  const a = S.account;
  const running = !!(S.run && S.run.running);
  const items = [];
  const head = a.state === 'connected' ? `<div class="menu-head with-avatar"><div class="avatar sm">${avatarHtml(a.photo, esc(initialOf(a.name)))}</div><div><div class="t">${esc(a.name)}</div><div class="s">${a.username ? '@' + esc(a.username) + ' · ' : ''}session «${esc(a.session)}»</div></div></div>`
    : `<div class="menu-head"><div class="t">Not signed in</div><div class="s">Open or add a session on the Account tab.</div></div>`;
  items.push({ icon: 'i-user', text: 'Account and sessions', run: () => go('account') });
  if (a.state === 'connected') {
    items.push({ icon: 'i-refresh', text: 'Read the chat list again', disabled: S.chatsLoading, run: () => api.refresh_chats() });
    items.push('-');
    items.push({ icon: 'i-power', text: 'Close session', disabled: running, run: () => api.close_session() });
    items.push({ icon: 'i-logout', text: 'Log out and delete session…', danger: true, disabled: running, run: logout });
  }
  const theme = `<div class="sep"></div><div class="theme-row">${[['auto', 'i-auto', 'Auto'], ['light', 'i-sun', 'Light'], ['dark', 'i-moon', 'Dark']]
    .map(([m, ic, t]) => `<button data-theme="${m}" class="${S.theme === m ? 'on' : ''}">${icon(ic, 'ic sm')}${t}</button>`).join('')}</div>`;
  showMenu($('#acct-chip'), items, 'right', head, theme);
  $$('#menu [data-theme]').forEach((b) => b.addEventListener('click', async (e) => {
    e.stopPropagation();
    applyTheme(await api.set_theme(b.dataset.theme));
    $$('#menu [data-theme]').forEach((x) => x.classList.toggle('on', x.dataset.theme === S.theme));
  }));
}

/* --- session forms --- */
function apiFields(values = {}) {
  return [
    { name: 'api_id', label: 'API ID', value: values.api_id || '', half: true, placeholder: '1234567' },
    { name: 'api_hash', label: 'API hash', value: values.api_hash || '', type: 'password', half: true, placeholder: '32 characters' },
    { html: `<button class="link keys-link" type="button" data-keys>${icon('i-external', 'ic sm')}Get your API ID and hash on my.telegram.org</button>` },
  ];
}
function newPasswordFields(label = 'Password') {
  const min = S.info.minPassword;
  return [
    { name: 'password', label, type: 'password', half: true, placeholder: `At least ${min} characters` },
    { name: 'password2', label: 'Repeat password', type: 'password', half: true },
    { html: `<p class="hint" style="margin-left:0">It cannot be recovered. If you forget it, delete the session and sign in again with a login code.</p>` },
  ];
}

async function createSession() {
  const sug = await api.suggest_name();
  formModal({
    title: 'Add account', icon: 'i-plus',
    intro: 'A session keeps you signed in to one Telegram account. It is stored encrypted with the password you set here; you enter it each time you open the session.',
    fields: [{ name: 'name', label: 'Session name', value: sug.name }, ...apiFields(sug), ...newPasswordFields()],
    ok: 'Create and sign in',
    submit: (v) => api.create_session(v),
  });
}

async function importSession() {
  const r = await api.import_session();
  if (!r) return;
  if (r.error) { toast(r.error, 'error'); return; }
  protectForm(r);
}

async function protectSession(path) {
  const r = await api.check_plain(path);
  if (r.error) { toast(r.error, 'error'); return; }
  protectForm(r);
}

function protectForm(r) {
  formModal({
    title: 'Unencrypted session', icon: 'i-alert', warn: true, wide: true,
    intro: `This session file is <b>not encrypted</b>: anyone who copies it can use your Telegram account. To use it here, set a password; the session is then stored encrypted. If you cancel, the file is kept as it is and not used.`,
    path: r.path,
    fields: [{ name: 'name', label: 'Session name', value: r.name }, ...apiFields(r), ...newPasswordFields(),
      { name: 'delete_original', type: 'checkbox', label: 'Delete the unencrypted original afterwards (recommended)', value: !!r.deleteDefault }],
    ok: 'Encrypt and use', cancel: "Cancel (don't use it)",
    submit: (v) => api.protect_session(r.path, v),
  });
}

function openSession(s) {
  formModal({
    title: `Open «${s.name}»`, icon: 'i-lock',
    intro: 'Enter the password of this session.',
    fields: [{ name: 'password', label: 'Password', type: 'password' }],
    ok: 'Open session', busyText: 'Unlocking…',
    submit: (v) => api.open_session(s.path, v.password),
  });
}

function changeKeys(s) {
  formModal({
    title: 'Change API keys', icon: 'i-key',
    intro: `New API ID and API hash for «${esc(s.name)}». The login itself is kept.`,
    fields: [{ name: 'current', label: 'Session password', type: 'password' }, ...apiFields()],
    ok: 'Save keys',
    submit: async (v) => { const r = await api.change_api_keys(s.path, v.current, v); if (r && r.ok) toast(r.note || 'API keys saved.', 'ok'); return r; },
  });
}

function changePassword(s) {
  formModal({
    title: 'Change password', icon: 'i-lock',
    intro: `Choose a new password for «${esc(s.name)}».`,
    fields: [{ name: 'current', label: 'Current password', type: 'password' }, ...newPasswordFields('New password')],
    ok: 'Change password',
    submit: async (v) => { const r = await api.change_password(s.path, v.current, v); if (r && r.ok) toast('Password changed.', 'ok'); return r; },
  });
}

async function deleteSession(s) {
  if (!await confirmBox({ title: `Delete «${s.name}»?`, text: 'The session file is deleted permanently. The login itself stays active on Telegram until you end it in Telegram → Settings → Devices.', path: s.path, ok: 'Delete', danger: true })) return;
  const r = await api.delete_session(s.path);
  if (r && r.error) toast(r.error, 'error');
}

async function logout() {
  const a = S.account;
  if (!await confirmBox({ title: 'Log out and delete session?', text: `Logs «${a.session}» out of Telegram and deletes its file. Next time you will need a login code again.`, ok: 'Log out and delete', danger: true })) return;
  const r = await api.logout();
  if (r && r.error) toast(r.error, 'error');
}
