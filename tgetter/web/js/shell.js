/* Start-up, theme, wiring of the static controls, polling Python, the tabs and the activity bar.
 * Part of the TGetter page; the scripts share one global scope (see index.html for the order). */
'use strict';

/* ===================================================================== start */
function boot() {
  applyTheme('auto');   // until Python says which theme was chosen, follow the system
  // If Python takes a moment to answer (first start, slow disk), say what is happening.
  setTimeout(() => { const t = $('#splash-text'); if (t && !S.started) t.textContent = 'Loading the app…'; }, 1500);
  if (window.pywebview && window.pywebview.api && window.pywebview.api.init) { api = window.pywebview.api; start(); return; }
  window.addEventListener('pywebviewready', () => { if (!api) { api = window.pywebview.api; start(); } });
  setTimeout(() => { if (!api) { api = demoApi(); start(); } }, 1000);
}

async function start() {
  $('#splash-text').textContent = 'Loading your sessions…';
  const info = await api.init();
  S.info = info;
  document.body.classList.toggle('framed', !info.frameless);
  setMaximized(info.maximized);
  applyTheme(info.theme);
  $('#opt-naming').innerHTML = Object.entries(info.namings).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join('');
  loadOptions(info.options);
  $('#sessions-dir').textContent = `Stored in ${info.sessionsDir}`;
  S.pickerToken = 0;
  wire();
  poll();
}

/* ===================================================================== theme */
const darkQuery = window.matchMedia('(prefers-color-scheme: dark)');
function applyTheme(mode) {
  S.theme = mode || 'auto';
  const dark = S.theme === 'dark' || (S.theme === 'auto' && darkQuery.matches);
  document.body.dataset.theme = dark ? 'dark' : 'light';
}
darkQuery.addEventListener('change', () => applyTheme(S.theme));

/* ===================================================================== wiring */
function wire() {
  $$('.tab').forEach((t) => t.addEventListener('click', () => go(t.dataset.page)));
  $$('[data-go]').forEach((b) => b.addEventListener('click', () => go(b.dataset.go)));
  $('#acct-chip').addEventListener('click', (e) => { e.stopPropagation(); accountMenu(); });

  // window: drag from the title bar, double-click to maximize, buttons, edge grips
  // Normally the title bar is a native drag area (CSS app-region) and the page never sees these
  // clicks; with an older WebView2 the window is moved from Python instead.
  $('#titlebar').addEventListener('mousedown', (e) => {
    if (S.info.appRegion || e.button !== 0 || e.target.closest('button, input, select, nav .tab')) return;
    if (e.detail === 2) { toggleMax(); return; }
    api.win_drag && api.win_drag();
  });
  $('#win-min').addEventListener('click', () => api.win_minimize());
  $('#win-max').addEventListener('click', toggleMax);
  $('#win-close').addEventListener('click', () => app.requestClose());
  $$('#grips div').forEach((g) => g.addEventListener('mousedown', (e) => { if (e.button === 0) { e.preventDefault(); api.win_resize(g.dataset.edge); } }));

  // account
  $('#btn-add').addEventListener('click', createSession);
  $('#btn-import').addEventListener('click', importSession);

  // chats
  $('#chat-search').addEventListener('input', debounce(() => { renderChats(true); }, 120));
  $('#chat-kind').addEventListener('change', () => renderChats(true));
  $('#btn-refresh').addEventListener('click', () => api.refresh_chats());
  $('#btn-clear-sel').addEventListener('click', () => { S.sel.clear(); renderChats(); });
  $('#btn-select-shown').addEventListener('click', () => {
    const all = S.shown.length && S.shown.every((c) => S.sel.has(c.id));
    S.shown.forEach((c) => (all ? S.sel.delete(c.id) : S.sel.add(c.id)));
    renderChats();
  });
  const list = $('#chat-list');
  list.addEventListener('scroll', () => renderChatRows());
  list.addEventListener('click', (e) => {
    const row = e.target.closest('.chat');
    if (!row) return;
    const idx = Number(row.dataset.i);
    if (e.shiftKey && S.focus >= 0) {
      const [a, b] = [Math.min(S.focus, idx), Math.max(S.focus, idx)];
      const on = !S.sel.has(S.shown[idx].id);
      for (let i = a; i <= b; i++) on ? S.sel.add(S.shown[i].id) : S.sel.delete(S.shown[i].id);
    } else {
      toggleChat(S.shown[idx].id);
    }
    S.focus = idx;
    renderChats();
  });
  list.addEventListener('keydown', (e) => {
    if (!S.shown.length) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      S.focus = Math.max(0, Math.min(S.shown.length - 1, S.focus + (e.key === 'ArrowDown' ? 1 : -1)));
      const top = S.focus * CHAT_ROW;
      if (top < list.scrollTop) list.scrollTop = top;
      else if (top + CHAT_ROW > list.scrollTop + list.clientHeight) list.scrollTop = top + CHAT_ROW - list.clientHeight;
      renderChatRows();
    } else if (e.key === ' ' && S.focus >= 0) {
      e.preventDefault();
      toggleChat(S.shown[S.focus].id);
      renderChats();
    }
  });
  window.addEventListener('resize', debounce(() => renderChatRows(), 60));

  // options
  $('#opt-out').addEventListener('change', saveOptions);
  $('#opt-subfolder').addEventListener('change', saveOptions);
  $$('#opt-kinds input').forEach((c) => c.addEventListener('change', () => { saveOptions(); renderChatRows(); }));
  $$('#opt-existing button').forEach((b) => b.addEventListener('click', () => { setSeg(b.dataset.v); saveOptions(); }));
  ['#opt-parallel', '#opt-parts', '#opt-naming'].forEach((s) => $(s).addEventListener('change', saveOptions));
  $('#btn-browse').addEventListener('click', async () => {
    const path = await api.choose_folder($('#opt-out').value);
    if (path) { $('#opt-out').value = path; saveOptions(); }
  });
  $('#btn-start').addEventListener('click', startDownload);
  $('#btn-pick').addEventListener('click', () => chooseFiles(false));

  // downloads
  $('#btn-stop').addEventListener('click', () => api.stop_after_current());
  $('#btn-stop-scan').addEventListener('click', () => api.cancel_download());
  $('#btn-cancel').addEventListener('click', async () => {
    if (S.run && S.run.phase === 'scan') { api.cancel_download(); return; }   // only scanning: nothing to lose
    if (await confirmBox({ title: 'Cancel the download?', text: 'Files that are downloading now are stopped. Unfinished files are downloaded again next time.', ok: 'Cancel download', danger: true, cancel: 'Keep downloading' })) api.cancel_download();
  });
  $('#btn-open-folder').addEventListener('click', () => api.open_folder($('#opt-out').value));
  $('#completed-toggle').addEventListener('click', () => {
    const open = $('#completed-list').hidden;
    $('#completed-list').hidden = !open;
    $('#completed-toggle').classList.toggle('open', open);
  });
  $('#completed-list').addEventListener('dblclick', (e) => {
    const row = e.target.closest('.done-row');
    if (row) api.show_finished(Number(row.dataset.i));
  });

  // log
  $('#log-toggle').addEventListener('click', () => {
    const open = $('#log').hidden;
    $('#log').hidden = !open;
    $('#log-toggle').classList.toggle('open', open);
    $('#log-last').hidden = open;
    if (open) { const l = $('#log'); l.scrollTop = l.scrollHeight; }
    renderChatRows();
  });

  document.addEventListener('click', () => closeMenu());
  // Anything the person does may start work in Python: ask for news quickly for a while.
  document.addEventListener('mousedown', () => { S.fastUntil = Date.now() + 6000; }, true);
  document.addEventListener('keydown', () => { S.fastUntil = Date.now() + 6000; }, true);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { if (!$('#menu').hidden) closeMenu(); else topModal()?.cancel(); }
  });
  document.addEventListener('contextmenu', (e) => { if (!e.target.closest('input, textarea, #log, .path')) e.preventDefault(); });
}

function go(page) {
  if (!canOpen(page)) return;
  S.page = page;
  $$('.tab').forEach((t) => t.classList.toggle('active', t.dataset.page === page));
  $$('.page').forEach((p) => p.classList.toggle('active', p.id === `page-${page}`));
  if (page === 'chats') renderChats();
}

async function toggleMax() {
  setMaximized(await api.win_toggle_maximize());
}
function setMaximized(maxed) {
  document.body.classList.toggle('maxed', !!maxed);
  $('#win-max-icon').setAttribute('href', maxed ? '#i-win-restore' : '#i-win-max');
  $('#win-max').title = maxed ? 'Restore' : 'Maximize';
}

/* ===================================================================== polling */
let polling = false;
async function poll() {
  if (polling) return;
  polling = true;
  try {
    const d = await api.poll(S.since);
    if (d) applyPoll(d);
  } catch (err) {
    console.error(err);
  } finally {
    polling = false;
    // Fast while something happens (a run, signing in, a prompt, or just after the person
    // clicked or typed); once a second when idle, so the idle window costs next to no CPU.
    const busy = (S.run && S.run.running) || S.account.state === 'connecting' || S.prompts.size
      || S.chatsLoading || Date.now() < S.fastUntil;
    clearTimeout(S.pollTimer);           // only ever one timer, so there is one polling loop
    S.pollTimer = setTimeout(poll, busy ? 300 : 1000);
  }
}
function pollSoon() {
  S.fastUntil = Date.now() + 6000;
  if (polling) return;                 // the running poll schedules the next one itself
  clearTimeout(S.pollTimer);
  S.pollTimer = setTimeout(poll, 60);
}

function applyPoll(d) {
  // log
  if (d.log.length) appendLog(d.log);
  S.since.log = d.logSeq;
  // toasts
  d.toasts.forEach((t) => toast(t.text, t.level));
  S.since.toast = d.toastSeq;
  // account
  const prevState = S.account.state;
  S.account = d.account;
  renderAccountChip();
  if (d.sessionsRev !== S.sessionsRev) { S.sessionsRev = d.sessionsRev; loadSessions(); }
  else if (prevState !== S.account.state) renderAccount();
  if (prevState !== 'connected' && S.account.state === 'connected' && S.page === 'account') go('chats');
  if (prevState === 'connected' && S.account.state === 'none') { S.sel.clear(); if (!(S.run && S.run.running)) { S.hadDownload = false; S.finished = []; } if (S.page !== 'account') go('account'); }
  if (prevState !== S.account.state && S.account.state !== 'connected') { S.photos.clear(); }
  if (d.photosRev !== S.photosRev) loadPhotos();
  // chats
  S.chatsLoading = d.chatsLoading;
  if (d.chatsRev !== S.chatsRev) { S.chatsRev = d.chatsRev; loadChats(); }
  // run
  if (d.finishedReset) S.finished = [];
  S.finished.push(...d.finished);
  S.since.fin = d.finSeq;
  S.since.run = d.run.id;
  S.run = d.run;
  if (d.run.kind === 'download' && d.run.id > 0) S.hadDownload = true;
  renderRun();
  const noMedia = JSON.stringify(d.noMedia || {});
  if (noMedia !== S.noMediaJson) { S.noMediaJson = noMedia; S.noMedia = d.noMedia || {}; if (S.page === 'chats') renderChats(); }
  updateTabs();
  // file picker ready
  if (d.pickerToken !== S.pickerToken) {
    const first = S.pickerToken === 0 && !S.started;
    S.pickerToken = d.pickerToken;
    if (!first) openPicker();
  }
  if (!S.started) { const sp = $('#splash'); sp.classList.add('gone'); setTimeout(() => sp.remove(), 300); }
  S.started = true;
  renderActivity(d.activity);
  // prompts from Python
  const ids = new Set(d.prompts.map((p) => p.id));
  for (const [id, handle] of S.prompts) if (!ids.has(id)) { handle.close(); S.prompts.delete(id); }
  d.prompts.forEach((p) => { if (!S.prompts.has(p.id)) S.prompts.set(p.id, showPrompt(p)); });
}

/* ===================================================================== tabs */
// Chats needs an open session; Downloads opens once something was started (a download, or a
// scan for the file list).
function canOpen(page) {
  if (page === 'chats') return S.account.state === 'connected';
  if (page === 'downloads') return !!((S.run && S.run.running && S.run.kind === 'download') || S.hadDownload || S.runStarting || S.finished.length);
  return true;
}
function openDownloads(isDownload, title) {
  if (isDownload) {
    S.hadDownload = true;
    // Show the new run right away (the next poll fills in the details), never an empty page.
    S.run = { id: (S.run ? S.run.id : 0) + 1, kind: 'download', title: title || '', phase: 'scan', running: true,
      pct: 0, files: 0, done: 0, ok: 0, errors: 0, skipped: 0, notStarted: 0, active: [], scanText: 'Preparing…' };
    S.finished = [];
    renderRun();
    pollSoon();
  }
  S.runStarting = true;                    // the run starts now; the next poll confirms it
  setTimeout(() => { S.runStarting = false; }, 3000);
  updateTabs();
  go('downloads');
}
function updateTabs() {
  const connected = canOpen('chats');
  const downloads = canOpen('downloads');
  $('.tab[data-page="chats"]').disabled = !connected;
  $('.tab[data-page="downloads"]').disabled = !downloads;
  $('.tab[data-page="chats"]').title = connected ? '' : 'Open a session first';
  $('.tab[data-page="downloads"]').title = downloads ? '' : 'Start a download on the Chats tab first';
  if ((S.page === 'chats' && !connected) || (S.page === 'downloads' && !downloads)) go(connected ? 'chats' : 'account');
}

/* ===================================================================== activity */
function renderActivity(a) {
  const prev = S.activity;
  S.activity = a || null;
  const text = a ? a.text : '';
  if (prev && a && prev.text === a.text && prev.strong === a.strong) return;
  $('#activity-text').hidden = !a;
  $('#activity-label').textContent = text;
  $('#activity-bar').hidden = !a;
  $('#activity-bar').classList.toggle('soft', !!a && !a.strong);
  if (S.account.state === 'connecting') renderAccount();
  if (S.page === 'chats' && S.chatsLoading) renderChatRows();
}
