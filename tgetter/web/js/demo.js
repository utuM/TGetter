/* Demo data: opened in an ordinary browser (no pywebview), the page runs on this fake API so the design can be previewed.
 * Part of the TGetter page; the scripts share one global scope (see index.html for the order). */
'use strict';

/* ===================================================================== demo data (browser preview only) */
function demoApi() {
  const names = ['Design Archive', 'Weekend plans', 'News Desk', 'Saved', 'Alex', 'Photo club', 'Family', 'Music drops', 'Dev updates', 'Travel 2026', 'Recipes', 'Book club', 'Old school friends', 'Release notes', 'Cinema night'];
  const kinds = ['channel', 'group', 'channel', 'user', 'user', 'group', 'group', 'channel', 'channel', 'group', 'channel', 'group', 'group', 'channel', 'group'];
  const chats = names.map((name, i) => ({ id: i === 3 ? 42 : 1000 + i * 37, name, kind: kinds[i] }));
  for (let i = 0; i < 40; i++) chats.push({ id: 5000 + i, name: `Chat ${i + 1}`, kind: ['user', 'group', 'channel'][i % 3] });
  let account = { state: 'none' };
  let sessionsRev = 1, chatsRev = 1, logSeq = 0, toastSeq = 0, pickerToken = 0;
  const log = [], toasts = [], prompts = [];
  let run = { id: 0, kind: '', title: '', phase: 'idle', running: false, active: [] };
  let finished = [], runStart = 0, runTotal = 0;
  let opened = null;
  let demoChatsUntil = 0;
  const noMedia = {};
  const sessions = [
    { name: 'Main account', path: 'C:\\TGetter\\data\\sessions\\Main account.tgs', encrypted: true, status: 'locked', created: '2026-11-02 10:12', used: '2026-12-06 21:40' },
    { name: 'Work account', path: 'C:\\TGetter\\data\\sessions\\Work account.tgs', encrypted: true, status: 'locked', created: '2026-11-20 09:00', used: '2026-11-29 18:05' },
    { name: 'old', path: 'C:\\TGetter\\data\\sessions\\old.session', encrypted: false, status: 'unprotected', created: '2026-10-01 12:00', used: '—' },
  ];
  const addLog = (t) => { logSeq++; log.push([logSeq, `${new Date().toTimeString().slice(0, 8)}  ${t}`]); };
  const addToast = (text, level = 'info') => { toastSeq++; toasts.push({ id: toastSeq, text, level }); };
  addLog('Data folder: C:\\TGetter\\data  (demo)');
  let pid = 0;
  const ask = (spec) => new Promise((resolve) => { pid++; prompts.push({ id: pid, ...spec, resolve }); });
  const connect = async (s) => {
    opened = s; account = { state: 'connecting', session: s.name, stage: 'Connecting to Telegram…' }; s.status = 'connecting'; sessionsRev++;
    await new Promise((r) => setTimeout(r, 1200));
    account = { ...account, stage: 'Checking the login…' };
    await new Promise((r) => setTimeout(r, 900));
    account = { ...account, stage: 'Signing in to Telegram…' };
    const phone = await ask({ kind: 'phone', value: '' });
    if (!phone) { account = { state: 'none' }; s.status = 'locked'; sessionsRev++; addLog('Sign-in cancelled.'); return; }
    const code = await ask({ kind: 'code', phone });
    if (!code) { account = { state: 'none' }; s.status = 'locked'; sessionsRev++; return; }
    account = { ...account, stage: 'Loading your profile…' };
    await new Promise((r) => setTimeout(r, 900));
    demoChatsUntil = Date.now() + 2500;
    account = { state: 'connected', session: s.name, name: 'Alex', username: 'alex_demo', phone: '12025550123', id: 42, photo: pic('#8a68d6', '#e0c3ff', 'A') };
    s.status = 'active'; sessionsRev++; chatsRev++;
    addLog(`Session «${s.name}» opened, signed in as Alex (@alex_demo)`); addToast('Signed in as Alex', 'ok');
  };
  // sample "photos" for the preview: soft gradients with a letter
  const pic = (a, b, t) => 'data:image/svg+xml;utf8,' + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 80"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs><rect width="80" height="80" fill="url(#g)"/><text x="40" y="52" font-family="Segoe UI,sans-serif" font-size="34" font-weight="600" fill="#fff" text-anchor="middle">${t}</text></svg>`);
  const demoPhotos = { 1000: pic('#7f5bd6', '#c7a4ff', 'D'), 1037: pic('#5f9a4b', '#b9e09f', 'W'), 1185: pic('#d9824b', '#f6c48d', 'P'), 1259: pic('#3d7bd6', '#98c4ff', 'M') };
  const demoFiles = ['IMG_4827.jpg', 'studio_notes.mp4', 'reference_08.png', 'mixdown_final.mp3', 'brief.pdf', 'IMG_4828.jpg', 'teaser.mp4', 'cover.png'];
  return {
    init: async () => ({ app: 'TGetter', version: 'demo', platform: 'browser', frameless: true, theme: 'auto',
      options: { out_dir: 'C:\\Users\\you\\Downloads\\Telegram', subfolder_per_chat: true, kinds: ['photo', 'video'], existing: 'skip', naming: 'id', parallel: 2, parts: 4 },
      kinds: { photo: 'Photos', video: 'Videos', audio: 'Audio', other: 'Files' }, namings: { id: 'Message ID', original: 'ID + file name' },
      sessionsDir: 'C:\\TGetter\\data\\sessions', dataDir: 'C:\\TGetter\\data', minPassword: 8, hasCryptg: true }),
    poll: async (since) => {
      if (run.running && run.kind === 'download') {
        const t = (Date.now() - runStart) / 1000;
        const doneFiles = Math.min(runTotal, Math.floor(t * 1.6));
        while (finished.length < doneFiles) { const f = demoFiles[finished.length % demoFiles.length]; finished.push({ chat: names[finished.length % 2], file: f.replace('.', `_${finished.length}.`), kind: 'photo', ok: finished.length % 23 !== 7, size: '2.4 MB', note: 'error FloodWait' }); }
        const pct = Math.min(100, doneFiles / runTotal * 100);
        run = { ...run, pct, done: doneFiles, ok: doneFiles, phase: 'download', speed: `${(18 + Math.sin(t) * 4).toFixed(1)} MB/s`, eta: `About ${Math.max(1, Math.round((runTotal - doneFiles) / 1.6 / 60))} min left`,
          bytesDone: `${(pct * 4.3).toFixed(1)} MB`, bytesTotal: '430.0 MB', elapsed: `0:${String(Math.floor(t)).padStart(2, '0')}`,
          canCancel: !run.stopAt || Date.now() - run.stopAt > 30000, cancelIn: run.stopAt ? Math.max(0, 30 - Math.floor((Date.now() - run.stopAt) / 1000)) : 0,
          active: [0, 1, 2].map((k) => ({ chat: names[k % 2], file: demoFiles[(doneFiles + k) % demoFiles.length], pct: Math.floor((t * 37 + k * 31) % 100), size: `${(Math.random() * 8).toFixed(1)} MB / 9.6 MB` })) };
        if (doneFiles >= runTotal || (run.stopping && t - run.stopT > 2)) { run = { ...run, running: false, stopping: false, phase: run.stopping ? 'stopped' : 'done', active: [], avgSpeed: '17.9 MB/s', speed: '' }; addLog('Finished (demo).'); addToast('Download finished.', 'ok'); }
      }
      const start = since && since.run === run.id ? since.fin : 0;
      const loadingChats = Date.now() < demoChatsUntil;
      const activity = account.state === 'connecting' ? { text: account.stage, strong: true }
        : loadingChats ? { text: `Loading your chats… ${Math.floor((2500 - (demoChatsUntil - Date.now())) / 50)} found`, strong: true } : null;
      if (!loadingChats && demoChatsUntil && account.state === 'connected') { demoChatsUntil = 0; chatsRev++; }
      const out = { account, sessionsRev, chatsRev, chatsLoading: loadingChats, activity, noMedia, photosRev: account.state === 'connected' && !loadingChats ? 1 : 0, run, prompts: prompts.map(({ resolve, ...p }) => p), pickerToken,
        log: log.filter(([s]) => s > (since?.log || 0)).map(([, t]) => t), logSeq, toasts: toasts.filter((t) => t.id > (since?.toast || 0)), toastSeq,
        finished: finished.slice(start), finishedReset: start === 0, finSeq: finished.length };
      return out;
    },
    answer: async (id, value) => { const i = prompts.findIndex((p) => p.id === id); if (i >= 0) { const [p] = prompts.splice(i, 1); p.resolve(value); } },
    sessions: async () => sessions,
    suggest_name: async () => ({ name: 'main', api_id: '', api_hash: '' }),
    create_session: async (v) => (v.password !== v.password2 ? { error: 'The passwords do not match.' } : (sessions.push({ name: v.name, path: `C:\\TGetter\\data\\sessions\\${v.name}.tgs`, encrypted: true, status: 'locked', created: 'now', used: '—' }), connect(sessions[sessions.length - 1]), { ok: true })),
    open_session: async (path, pw) => { if (pw !== 'password') return { error: 'Wrong password. (In the demo the password is "password".)' }; connect(sessions.find((s) => s.path === path)); return { ok: true }; },
    check_plain: async (path) => ({ path, name: 'old', deleteDefault: true, api_id: '', api_hash: '' }),
    protect_session: async () => ({ error: 'Not available in the demo.' }),
    import_session: async () => null,
    change_api_keys: async () => ({ ok: true }),
    change_password: async () => ({ ok: true }),
    delete_session: async (path) => { const i = sessions.findIndex((s) => s.path === path); sessions.splice(i, 1); sessionsRev++; return { ok: true }; },
    close_session: async () => { if (opened) opened.status = 'locked'; account = { state: 'none' }; sessionsRev++; chatsRev++; addToast('Session closed.'); return { ok: true }; },
    logout: async () => ({ ok: true }),
    chats: async () => ({ rev: chatsRev, loading: Date.now() < demoChatsUntil, chats: account.state === 'connected' && Date.now() >= demoChatsUntil ? chats : [] }),
    refresh_chats: async () => { chatsRev++; return { ok: true }; },
    photos: async (since) => ({ rev: account.state === 'connected' ? 1 : 0, photos: account.state === 'connected' && since < 1 ? Object.fromEntries(chats.map((c) => [c.id, demoPhotos[c.id] || ''])) : {} }),
    photo_priority: async () => ({ ok: true }),
    save_options: async (v) => v,
    set_theme: async (m) => m,
    choose_folder: async () => null,
    open_folder: async () => {}, show_finished: async () => {}, open_api_page: async () => window.open('https://my.telegram.org/apps'),
    start_download: async (ids) => { if (!ids.length) return { error: 'Select at least one chat.' }; finished = []; runTotal = 194; runStart = Date.now(); run = { id: run.id + 1, kind: 'download', title: chats.filter((c) => ids.includes(c.id)).map((c) => c.name).slice(0, 3).join(' + '), phase: 'scan', running: true, files: 194, done: 0, pct: 0, skipped: 0, errors: 0, notStarted: 0, active: [], scanText: 'Scanning «Design Archive»: 1,200 messages, 96 files found' }; addLog('Scanning (demo)…'); return { ok: true }; },
    choose_files: async (ids, opts) => {
      const key = opts.kinds.slice().sort().join(',');
      if (ids.every((id) => (noMedia[id] || []).includes(key))) return { error: 'No media were found in the selected chats. Choose other media types, or read the chat list again ("Rescan chats") to check anew.' };
      run = { id: run.id + 1, kind: 'picker', title: '', phase: 'scan', running: true, files: 0, done: 0, pct: 0, skipped: 0, errors: 0, notStarted: 0, active: [], scanText: 'Scanning «' + chats.find((c) => c.id === ids[0]).name + '»: 300 messages, 0 files found' };
      setTimeout(() => {
        run = { ...run, running: false, phase: 'idle' };
        if (ids.includes(1074)) { noMedia[1074] = [key]; addToast('No photos or videos were found in «News Desk».'); } else pickerToken++;
      }, 2500);
      return { ok: true, ready: false };
    },
    picker_items: async () => ({ title: 'Design Archive + Weekend plans', stamp: '21:40', items: Array.from({ length: 2400 }, (_, i) => [i, names[i % 2], `${10000 + i}${['.jpg', '.mp4', '.png', '.mp3', '.pdf'][i % 5]}`, ['photo', 'video', 'photo', 'audio', 'other'][i % 5], (i * 7919) % 30000000, 1764000000 + i * 3600, i % 9 === 0]), checked: Array.from({ length: 2400 }, (_, i) => i).filter((i) => i % 9 !== 0) }),
    picker_done: async (checked, action) => (action === 'download' ? (finished = [], runTotal = checked.length, runStart = Date.now(), run = { id: run.id + 1, kind: 'download', title: 'Design Archive + Weekend plans', phase: 'download', running: true, files: checked.length, done: 0, pct: 0, skipped: 0, errors: 0, notStarted: 0, active: [] }, { ok: true }) : { ok: true }),
    stop_after_current: async () => { run = { ...run, stopping: true, stopAt: Date.now(), stopT: (Date.now() - runStart) / 1000 }; return { ok: true }; },
    cancel_download: async () => { run = { ...run, running: false, phase: run.kind === 'picker' ? 'idle' : 'cancelled', active: [] }; return { ok: true }; },
    quit: async () => { addToast('The window would close now.'); },
    win_minimize: async () => {}, win_toggle_maximize: async () => false, win_drag: async () => {}, win_resize: async () => {},
  };
}
