/* Menus, modals, form dialogs, the prompts Python waits for, and toasts.
 * Part of the TGetter page; the scripts share one global scope (see index.html for the order). */
'use strict';

/* ===================================================================== menus */
function showMenu(anchor, items, align = 'left', head = '', foot = '') {
  const m = $('#menu');
  m.innerHTML = head + items.map((it, i) => it === '-' ? '<div class="sep"></div>'
    : `<button data-i="${i}" class="${it.danger ? 'danger' : ''}" ${it.disabled ? 'disabled' : ''}>${icon(it.icon)}${esc(it.text)}</button>`).join('') + foot;
  m.hidden = false;
  const r = anchor.getBoundingClientRect();
  const w = m.offsetWidth;
  m.style.top = `${r.bottom + 6}px`;
  m.style.left = `${Math.max(8, Math.min(window.innerWidth - w - 8, align === 'right' ? r.right - w : r.left))}px`;
  $$('button[data-i]', m).forEach((b) => b.addEventListener('click', (e) => { e.stopPropagation(); closeMenu(); items[Number(b.dataset.i)].run(); }));
  m.addEventListener('click', (e) => e.stopPropagation());
}
function closeMenu() { $('#menu').hidden = true; }

/* ===================================================================== modals */
const modals = [];
function topModal() { return modals[modals.length - 1]; }

function modal(html, { wide = false, cls = 'modal', onCancel } = {}) {
  const back = document.createElement('div');
  back.className = 'backdrop';
  back.innerHTML = `<div class="${cls}${wide ? ' wide' : ''}" role="dialog" aria-modal="true">${html}</div>`;
  $('#modal-root').appendChild(back);
  const handle = {
    el: back.firstElementChild,
    close() { back.remove(); const i = modals.indexOf(handle); if (i >= 0) modals.splice(i, 1); },
    cancel() { if (onCancel) onCancel(); else handle.close(); },
  };
  modals.push(handle);
  back.addEventListener('mousedown', (e) => { if (e.target === back) back.dataset.down = '1'; });
  return handle;
}

function confirmBox({ title, text, path, ok = 'OK', cancel = 'Cancel', danger = false, iconId }) {
  return new Promise((resolve) => {
    const h = modal(`<h3 class="${danger ? 'warn' : ''}">${icon(iconId || (danger ? 'i-alert' : 'i-info'))}${esc(title)}</h3>
      <p>${esc(text)}</p>${path ? `<div class="path">${esc(path)}</div>` : ''}
      <div class="modal-actions"><button class="btn outline" data-no>${esc(cancel)}</button><button class="btn ${danger ? 'outline danger' : 'primary'}" data-yes>${esc(ok)}</button></div>`,
    { onCancel: () => { h.close(); resolve(false); } });
    $('[data-no]', h.el).addEventListener('click', () => { h.close(); resolve(false); });
    $('[data-yes]', h.el).addEventListener('click', () => { h.close(); resolve(true); });
    setTimeout(() => $(danger ? '[data-no]' : '[data-yes]', h.el).focus(), 30);
  });
}

function fieldHtml(f) {
  if (f.html) return f.html;
  if (f.type === 'checkbox') return `<label class="check" style="margin-top:12px"><input type="checkbox" name="${f.name}" ${f.value ? 'checked' : ''}><span class="box"></span>${esc(f.label)}</label>`;
  const input = `<input name="${f.name}" type="${f.type === 'password' ? 'password' : 'text'}" value="${esc(f.value ?? '')}" placeholder="${esc(f.placeholder || '')}" spellcheck="false" autocomplete="off">`;
  // Password fields use the web view's own "show password" eye (it appears once you type).
  return `<label class="field-label">${esc(f.label)}${input}</label>`;
}

/** A form in a modal. submit(values) returns {error} to show, or anything else to close. */
function formModal({ title, icon: iconId, intro, path, fields, ok = 'OK', cancel = 'Cancel', submit, warn = false, wide = false, busyText = 'Working…', onCancel }) {
  // pair up "half" fields into two columns
  let html = '';
  for (let i = 0; i < fields.length; i++) {
    const f = fields[i];
    if (f.half && fields[i + 1] && fields[i + 1].half) { html += `<div class="two">${fieldHtml(f)}${fieldHtml(fields[i + 1])}</div>`; i++; } else html += fieldHtml(f);
  }
  let h;
  const cancelFn = () => { h.close(); if (onCancel) onCancel(); };
  h = modal(`<h3 class="${warn ? 'warn' : ''}">${iconId ? icon(iconId) : ''}${esc(title)}</h3>
    ${intro ? `<p>${intro}</p>` : ''}${path ? `<div class="path">${esc(path)}</div>` : ''}
    <form autocomplete="off">${html}<div class="form-error"></div>
    <div class="busy-note" hidden><div class="spinner"></div><span>${esc(busyText)}</span></div>
    <div class="modal-actions"><button type="button" class="btn outline" data-cancel>${esc(cancel)}</button><button type="submit" class="btn primary" data-ok>${esc(ok)}</button></div></form>`,
  { wide, onCancel: cancelFn });
  const form = $('form', h.el);
  $('[data-cancel]', h.el).addEventListener('click', cancelFn);
  const keys = $('[data-keys]', h.el);
  if (keys) keys.addEventListener('click', () => api.open_api_page());
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const values = {};
    $$('input', form).forEach((inp) => { values[inp.name] = inp.type === 'checkbox' ? inp.checked : inp.value; });
    const err = $('.form-error', h.el);
    const busy = $('.busy-note', h.el);
    err.textContent = '';
    $$('button', h.el).forEach((b) => { b.disabled = true; });
    const timer = setTimeout(() => { busy.hidden = false; }, 250);
    let r;
    try { r = await submit(values); pollSoon(); } finally { clearTimeout(timer); busy.hidden = true; $$('button', h.el).forEach((b) => { b.disabled = false; }); }
    if (r && r.error) { err.textContent = r.error; const first = $('input[type="password"]', form); if (first && /password/i.test(r.error)) first.select(); return; }
    h.close();
  });
  setTimeout(() => { const first = $$('input', form).find((i) => i.type !== 'checkbox' && !i.value) || $('input', form); first && first.focus(); }, 40);
  return h;
}

/* --- prompts that Python waits for --- */
function showPrompt(p) {
  const answer = (v) => { api.answer(p.id, v); pollSoon(); };
  if (p.kind === 'exists') {
    const h = modal(`<h3>${icon('i-file')}This file already exists</h3>
      <p>It is already in the download folder:</p><div class="path">${esc(p.path)}</div>
      <div class="meta"><span>On disk: <b>${esc(p.existing)}</b></span><span>In Telegram: <b>${esc(p.size)}</b></span></div>
      <p>Download it again and replace it?</p>
      <label class="check"><input type="checkbox" data-all><span class="box"></span>Do the same for all remaining files</label>
      <div class="modal-actions"><button class="btn outline" data-skip>Skip</button><button class="btn primary" data-re>Download again</button></div>`,
    { onCancel: () => { h.close(); answer({ redownload: false, all: false }); } });
    const all = () => $('[data-all]', h.el).checked;
    $('[data-skip]', h.el).addEventListener('click', () => { h.close(); answer({ redownload: false, all: all() }); });
    $('[data-re]', h.el).addEventListener('click', () => { h.close(); answer({ redownload: true, all: all() }); });
    setTimeout(() => $('[data-skip]', h.el).focus(), 30);
    return h;
  }
  const specs = {
    phone: { title: 'Sign in to Telegram', icon: 'i-user', intro: 'Your phone number in international format, for example +12025550123. Telegram sends a login code to it.', field: { name: 'v', label: 'Phone number', value: p.value || '', placeholder: '+1 202 555 0123' }, ok: 'Send code' },
    code: { title: 'Login code', icon: 'i-key', intro: `Enter the code Telegram sent to your Telegram app${p.phone ? ` (${esc(p.phone)})` : ''}, or by SMS.`, field: { name: 'v', label: 'Code', placeholder: '12345' }, ok: 'Sign in' },
    password2fa: { title: 'Two-step verification', icon: 'i-lock', intro: 'This account has a cloud password. Enter it to finish signing in.', field: { name: 'v', label: 'Cloud password', type: 'password' }, ok: 'Sign in' },
  }[p.kind];
  if (!specs) { answer(null); return { close() {} }; }
  let answered = false;
  const h = formModal({
    title: specs.title, icon: specs.icon, intro: specs.intro, fields: [specs.field], ok: specs.ok,
    submit: (v) => { if (!String(v.v).trim()) return { error: 'This field is required.' }; answered = true; answer(v.v); return {}; },
    onCancel: () => { if (!answered) { answered = true; answer(null); } },
  });
  if (p.error) $('.form-error', h.el).textContent = p.error;
  return h;
}

/* --- toasts --- */
function toast(text, level = 'info') {
  const el = document.createElement('div');
  el.className = `toast ${level}`;
  el.innerHTML = `${icon(level === 'ok' ? 'i-check' : level === 'error' ? 'i-alert' : 'i-info')}<span>${esc(text)}</span>`;
  $('#toasts').appendChild(el);
  setTimeout(() => { el.classList.add('leave'); setTimeout(() => el.remove(), 300); }, level === 'error' ? 7000 : 4200);
}
