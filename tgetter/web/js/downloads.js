/* The Downloads page: the running scan or download, the finished files, and the log.
 * Part of the TGetter page; the scripts share one global scope (see index.html for the order). */
'use strict';

/* ===================================================================== downloads */
function renderRun() {
  const r = S.run;
  const listScan = !!(r && r.running && r.kind === 'picker');
  $('#scan-box').hidden = !listScan;
  if (listScan) $('#scan-text').textContent = r.scanText || 'Scanning the chats for files…';
  const has = r && r.id > 0 && (r.running || r.phase !== 'idle');
  $('#dl-empty').hidden = !!has || S.finished.length > 0;
  $('#dl-run').hidden = !has;
  $('#tab-dl-badge').hidden = !(r && r.running && r.kind === 'download');
  // Only rebuild what changed: rebuilding buttons on every poll would break clicks and hover.
  const running = !!(r && r.running);
  if (running !== S.wasRunning) { S.wasRunning = running; updateStartState(); renderSessions(); }
  if (has) {
    const scanning = r.phase === 'scan';
    $('#dl-lead').textContent = r.kind === 'picker' ? 'Scanning the chats for the file list.' : 'Download progress for your selected chats.';
    $('#dl-title').textContent = r.title || 'Download';
    $('#dl-pct').textContent = scanning ? '' : `${Math.floor(r.pct)}%`;
    $('#dl-bar').classList.toggle('indeterminate', scanning);
    $('#dl-bar .fill').style.width = scanning ? '' : `${r.pct}%`;
    if (scanning) {
      $('#dl-files').textContent = r.kind === 'picker' ? 'Building the file list' : `Already downloaded: ${r.skipped}`;
      $('#dl-speed').textContent = '';
      $('#dl-eta').textContent = '';
      $('#dl-phase').textContent = r.scanText || 'Scanning the chats for files to download…';
    } else {
      $('#dl-files').textContent = `${r.done.toLocaleString()} of ${plural(r.files, 'file')}`;
      $('#dl-speed').textContent = r.speed || r.avgSpeed && `average ${r.avgSpeed}` || '';
      $('#dl-eta').textContent = r.running ? (r.eta || '') : `Took ${r.elapsed}`;
      const parts = [`${r.bytesDone} of ${r.bytesTotal}`];
      if (r.skipped) parts.push(`${r.skipped} already downloaded`);
      if (r.errors) parts.push(`${plural(r.errors, 'error')}`);
      if (r.notStarted) parts.push(`${r.notStarted} not started`);
      const state = r.running ? (r.stopping ? 'Stopping after the current files…' : '')
        : { done: 'Finished.', stopped: 'Stopped: the current files were finished.', cancelled: 'Cancelled.' }[r.phase] || '';
      $('#dl-phase').textContent = [state, parts.join(' · ')].filter(Boolean).join('  ');
    }
    $('#btn-stop').disabled = !r.running || r.stopping;
    $('#btn-cancel').disabled = !r.running || (!scanning && !r.canCancel);
    $('#btn-stop').hidden = !r.running || scanning;     // "Finish current & stop" only makes sense while downloading
    $('#btn-cancel').hidden = !r.running;
    const cancelLabel = scanning ? 'Stop scanning' : 'Cancel';
    if ($('#btn-cancel').dataset.label !== cancelLabel) {
      $('#btn-cancel').dataset.label = cancelLabel;
      $('#btn-cancel').innerHTML = `${icon('i-stop')}${cancelLabel}`;
    }
    $('#cancel-note').textContent = r.running && r.cancelIn ? `Cancel is available again in ${r.cancelIn} s` : '';
    $('#active-list').innerHTML = r.active.map((a) => {
      const kind = /\.(mp4|mov|mkv|webm|avi|gif)$/i.test(a.file) ? 'video' : /\.(mp3|ogg|oga|m4a|flac|wav|opus)$/i.test(a.file) ? 'audio' : /\.(jpe?g|png|webp|heic)$/i.test(a.file) ? 'photo' : 'other';
      return `<div class="xfer"><div class="file-ic ${kind === 'video' ? 'video' : ''}">${icon(KIND_ICON[kind])}</div>
        <div style="min-width:0"><div class="xfer-name" title="${esc(a.file)}">${esc(a.file)}</div><div class="xfer-sub">${esc(a.chat)} · ${esc(a.size)}</div></div>
        <div class="bar"><div class="fill" style="width:${a.pct}%"></div></div><div class="xfer-pct">${a.pct}%</div></div>`;
    }).join('');
  }
  renderFinished();
}

let finishedShown = -1;
function renderFinished() {
  const n = S.finished.length;
  $('#completed-wrap').hidden = !n;
  if (n === finishedShown) return;
  finishedShown = n;
  const bad = S.finished.filter((f) => !f.ok).length;
  $('#completed-label').textContent = `Completed (${n.toLocaleString()})` + (bad ? ` · ${bad} failed` : '');
  const list = $('#completed-list');
  const rows = S.finished.slice(-500).map((f, k) => {
    const i = n > 500 ? n - 500 + k : k;
    return `<div class="done-row${f.ok ? '' : ' bad'}" data-i="${i}" title="${esc(f.ok ? 'Double-click to open its folder' : f.note)}">
      ${icon(f.ok ? 'i-check' : 'i-x', 'ic' + (f.ok ? ' sage' : ''))}<span class="name">${esc(f.file)}</span><span class="chat-n">${esc(f.chat)}</span><span class="size">${esc(f.ok ? f.size : 'failed')}</span></div>`;
  }).reverse();
  list.innerHTML = rows.join('');
}

/* ===================================================================== log */
function appendLog(lines) {
  S.log.push(...lines);
  if (S.log.length > 3000) S.log.splice(0, S.log.length - 3000);
  const el = $('#log');
  const atBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 8;
  el.textContent = S.log.join('\n');
  if (atBottom) el.scrollTop = el.scrollHeight;
  $('#log-last').textContent = lines[lines.length - 1].replace(/^\S+\s+/, '');
}
