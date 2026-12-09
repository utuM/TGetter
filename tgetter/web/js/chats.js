/* The Chats page: chat photos, the chat list, the download options and starting a run.
 * Part of the TGetter page; the scripts share one global scope (see index.html for the order). */
'use strict';

/* ===================================================================== photos */
let loadingPhotos = false;
async function loadPhotos() {
  if (loadingPhotos) return;
  loadingPhotos = true;
  try {
    const r = await api.photos(S.photosRev);
    if (r.rev < S.photosRev) S.photos.clear();   // a new session started over
    S.photosRev = r.rev;
    const fresh = Object.entries(r.photos);
    fresh.forEach(([id, url]) => S.photos.set(Number(id), url));
    if (fresh.length && S.page === 'chats') renderChatRows();
  } finally {
    loadingPhotos = false;
  }
}

/** A round picture: the photo when there is one, otherwise the initial or an icon. */
function avatarHtml(photo, fallback) {
  return photo ? `<img src="${photo}" alt="" draggable="false">` : fallback;
}

// Visible chats get their photos first.
const askPhotos = debounce((ids) => { if (ids.length) api.photo_priority(ids); }, 250);

/* ===================================================================== chats */
async function loadChats() {
  const d = await api.chats();
  S.chats = d.chats;
  S.chatsLoading = d.loading;
  const ids = new Set(S.chats.map((c) => c.id));
  for (const id of [...S.sel]) if (!ids.has(id)) S.sel.delete(id);
  renderChats(true);
}

function toggleChat(id) { S.sel.has(id) ? S.sel.delete(id) : S.sel.add(id); }

function chatKindText(c) {
  if (S.account.id && c.id === S.account.id) return 'Personal';
  return { user: 'Chat', group: 'Group', channel: 'Channel' }[c.kind] || c.kind;
}

function renderChats(reset = false) {
  const q = $('#chat-search').value.trim().toLowerCase();
  const kind = $('#chat-kind').value;
  S.shown = S.chats.filter((c) => {
    if (q && !c.name.toLowerCase().includes(q) && !String(c.id).includes(q)) return false;
    if (kind === 'selected') return S.sel.has(c.id);
    return kind === 'all' || c.kind === kind;
  });
  if (reset) { S.focus = -1; $('#chat-list').scrollTop = 0; }
  const n = S.sel.size;
  $('#chat-count').textContent = n ? `${plural(n, 'chat')} selected` : 'No chats selected';
  $('#chat-count').classList.toggle('accent-text', n > 0);
  const allShown = S.shown.length && S.shown.every((c) => S.sel.has(c.id));
  $('#btn-select-shown').textContent = allShown ? 'Unselect all shown' : 'Select all shown';
  $('#btn-clear-sel').disabled = !n;
  renderChatRows();
  updateStartState();
}

function renderChatRows() {
  const list = $('#chat-list');
  if (S.account.state !== 'connected') {
    list.innerHTML = `<div class="list-empty">${S.account.state === 'connecting' ? `<div class="spinner"></div>${esc(S.account.stage || 'Signing in…')}` : 'Open a session on the <b>Account</b> tab to see your chats.'}</div>`;
    return;
  }
  if (!S.chats.length) {
    const what = S.activity && S.chatsLoading ? S.activity.text : 'Loading your chats…';
    list.innerHTML = `<div class="list-empty">${S.chatsLoading ? `<div class="spinner"></div>${esc(what)}` : 'No chats found.'}</div>`;
    return;
  }
  if (!S.shown.length) { list.innerHTML = '<div class="list-empty">No chats match.</div>'; return; }
  const h = list.clientHeight || 400;
  const first = Math.max(0, Math.floor(list.scrollTop / CHAT_ROW) - 4);
  const last = Math.min(S.shown.length, Math.ceil((list.scrollTop + h) / CHAT_ROW) + 4);
  let html = `<div style="height:${S.shown.length * CHAT_ROW}px;position:relative">`;
  const missing = [];
  for (let i = first; i < last; i++) {
    const c = S.shown[i];
    const sel = S.sel.has(c.id);
    const saved = S.account.id && c.id === S.account.id;
    const av = saved ? icon('i-bookmark') : c.kind === 'group' ? icon('i-group') : c.kind === 'channel' ? icon('i-channel') : esc(initialOf(c.name));
    const color = saved ? 1 : Math.abs(Number(c.id)) % 4;
    const photo = S.photos.get(c.id);
    if (photo === undefined) missing.push(c.id);
    const empty = noMediaFor(c.id);
    html += `<div class="chat${sel ? ' sel' : ''}${i === S.focus ? ' focus' : ''}${empty ? ' empty-media' : ''}" data-i="${i}" style="position:absolute;left:0;right:0;top:${i * CHAT_ROW}px" ${empty ? `title="No ${kindsText(collectOptions().kinds)} found in this chat"` : ''}>
      <label class="check"><input type="checkbox" tabindex="-1" ${sel ? 'checked' : ''}><span class="box"></span></label>
      <div class="chat-avatar c${color}${photo ? ' has-photo' : ''}">${avatarHtml(photo, av)}</div>
      <div style="min-width:0"><div class="chat-name">${esc(saved ? 'Saved Messages' : c.name)}</div><div class="chat-kind">${esc(chatKindText(c))}</div></div>
      ${empty ? '<span class="chat-tag">No media</span>' : `<span class="chat-id">${esc(c.id)}</span>`}</div>`;
  }
  list.innerHTML = html + '</div>';
  askPhotos(missing);
}

/* ===================================================================== options */
function loadOptions(o) {
  $('#opt-out').value = o.out_dir || '';
  $('#opt-subfolder').checked = !!o.subfolder_per_chat;
  $$('#opt-kinds input').forEach((c) => { c.checked = o.kinds.includes(c.dataset.kind); });
  setSeg(o.existing);
  $('#opt-parallel').value = o.parallel;
  $('#opt-parts').value = o.parts;
  $('#opt-naming').value = o.naming;
}
function setSeg(v) { $$('#opt-existing button').forEach((b) => b.classList.toggle('on', b.dataset.v === v)); }
function collectOptions() {
  return {
    out_dir: $('#opt-out').value.trim(),
    subfolder_per_chat: $('#opt-subfolder').checked,
    kinds: $$('#opt-kinds input').filter((c) => c.checked).map((c) => c.dataset.kind),
    existing: ($('#opt-existing button.on') || {}).dataset?.v || 'skip',
    naming: $('#opt-naming').value,
    parallel: Number($('#opt-parallel').value) || 2,
    parts: Number($('#opt-parts').value) || 4,
  };
}
async function saveOptions() {
  const stored = await api.save_options(collectOptions());
  if (stored) { $('#opt-parallel').value = stored.parallel; $('#opt-parts').value = stored.parts; }
  updateStartState();
}

function kindsKey() { return collectOptions().kinds.slice().sort().join(','); }
function noMediaFor(id) { return ((S.noMedia || {})[id] || []).includes(kindsKey()); }
const KIND_WORDS = { photo: 'photos', video: 'videos', audio: 'audio', other: 'files' };
function kindsText(kinds) {
  const w = ['photo', 'video', 'audio', 'other'].filter((k) => kinds.includes(k)).map((k) => KIND_WORDS[k]);
  return w.length > 1 ? `${w.slice(0, -1).join(', ')} or ${w[w.length - 1]}` : (w[0] || 'files');
}

function updateStartState() {
  const running = !!(S.run && S.run.running);
  const ready = S.account.state === 'connected';
  const o = collectOptions();
  let hint = '';
  if (!ready) hint = 'Open a session first.';
  else if (!S.sel.size) hint = 'Select at least one chat.';
  else if (!o.kinds.length) hint = 'Select at least one media type.';
  else if ([...S.sel].every((id) => noMediaFor(id))) hint = `No ${kindsText(o.kinds)} were found in the selected ${S.sel.size === 1 ? 'chat' : 'chats'}. Choose other media types or chats.`;
  else if (!o.out_dir) hint = 'Choose a destination folder.';
  else if (running) hint = S.run.kind === 'picker' ? '' : 'A download is running; see the Downloads tab.';
  $('#start-hint').textContent = hint;
  $('#btn-start').disabled = $('#btn-pick').disabled = !!hint || running;
  $$('#options input, #options select, #options .seg button, #btn-browse').forEach((el) => { el.disabled = running; });
}

async function startDownload() {
  const r = await api.start_download([...S.sel], collectOptions());
  if (r && r.error) { toast(r.error, 'error'); return; }
  const names = S.chats.filter((c) => S.sel.has(c.id)).map((c) => c.name);
  openDownloads(true, names.slice(0, 3).join(' + ') + (names.length > 3 ? ` and ${names.length - 3} more` : ''));
}

async function chooseFiles(rescan) {
  const r = await api.choose_files([...S.sel], collectOptions(), !!rescan);
  if (r && r.error) { toast(r.error, 'error'); return; }
  // When a scan is needed it runs here, shown in the options panel; the list opens when it is ready.
}
