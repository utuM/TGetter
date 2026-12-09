/* Shared helpers, constants and the page state (S). Loaded first; every other script uses them.
 * Part of the TGetter page; the scripts share one global scope (see index.html for the order). */
'use strict';

const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => Array.from(root.querySelectorAll(s));
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const icon = (id, cls = 'ic') => `<svg class="${cls}"><use href="#${id}"/></svg>`;
const plural = (n, word, many) => `${Number(n).toLocaleString()} ${n === 1 ? word : (many || word + 's')}`;
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const fmtBytes = (n) => { n = Number(n) || 0; for (const u of ['B', 'KB', 'MB', 'GB']) { if (n < 1024 || u === 'GB') return u === 'B' ? `${n} B` : `${n.toFixed(1)} ${u}`; n /= 1024; } return ''; };
const KIND_ICON = { photo: 'i-image', video: 'i-video', audio: 'i-audio', other: 'i-file' };
const KIND_NAME = { photo: 'Photo', video: 'Video', audio: 'Audio', other: 'File' };
const CHAT_ROW = 46;   // .chat height + margin in app.css
const PICK_ROW = 36;

let api = null;
const S = {
  info: null,
  page: 'account',
  account: { state: 'none' },
  sessions: [],
  sessionsRev: -1,
  chats: [],
  chatsRev: -1,
  chatsLoading: false,
  sel: new Set(),
  shown: [],
  focus: -1,
  run: null,
  since: { log: 0, run: -1, fin: 0, toast: 0 },
  finished: [],
  pickerToken: 0,
  prompts: new Map(),      // prompt id -> modal handle
  log: [],
  theme: 'auto',
  busyModal: false,
  fastUntil: 0,
  activity: null,
  photos: new Map(),       // chat id -> data: URL ('' = the chat has no photo)
  photosRev: 0,
};
