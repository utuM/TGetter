/* The "Choose files…" window: a virtualised list of found files, grouped by chat.
 * Part of the TGetter page; the scripts share one global scope (see index.html for the order). */
'use strict';

/* ===================================================================== file picker */
async function openPicker() {
  const data = await api.picker_items();
  if (!data) return;
  // Files are grouped by chat. Search, filters and sorting apply to every group at once; each
  // group can be collapsed and has its own tick box for the files it shows.
  const P = {
    items: data.items.map(([i, chat, file, kind, size, date, disk]) => ({ i, chat, file, kind, size, date, disk })),
    checked: new Set(data.checked), groups: [], rows: [], sort: null, rev: false, closed: new Set(),
  };
  const chats = [...new Set(P.items.map((x) => x.chat))];
  const kinds = [...new Set(P.items.map((x) => x.kind))];
  let done = false;
  const finish = async (action) => {
    if (done) return;
    done = true;
    h.close();
    const r = await api.picker_done([...P.checked], action);
    if (r && r.error) { toast(r.error, 'error'); go('chats'); }
    else if (action === 'download') openDownloads(true, data.title);
    else go('chats');                       // closed (or rescanning): back to the chat list
  };
  const h = modal(`<div class="picker-head"><h3>Choose files</h3><p class="muted small" style="margin:0">${esc(data.title)} · scanned at ${esc(data.stamp)} · ${plural(P.items.length, 'file')} in ${plural(chats.length, 'chat')}</p></div>
    <div class="picker-tools">
      <label class="search"><svg class="ic"><use href="#i-search"/></svg><input data-q placeholder="Search file names…" spellcheck="false"></label>
      <div class="select-wrap"><select data-kind><option value="">All types</option>${kinds.map((k) => `<option value="${k}">${KIND_NAME[k] || k}</option>`).join('')}</select>${icon('i-chevron-down', 'ic sm')}</div>
      <label class="check"><input type="checkbox" data-hide><span class="box"></span>Hide files already on disk</label>
      <span style="flex:1"></span>
      ${chats.length > 1 ? '<button class="btn outline small" data-fold>Collapse all</button>' : ''}
      <button class="btn outline small" data-selall>Select shown</button><button class="btn outline small" data-selnone>Unselect shown</button>
    </div>
    <div class="picker-table" data-table>
      <div class="pth"><span></span><button data-sort="file">File</button><button data-sort="kind">Type</button><button class="num" data-sort="size">Size</button><button data-sort="date">Date</button><button data-sort="disk">On disk</button></div>
      <div data-body style="position:relative"></div>
    </div>
    <div class="picker-foot"><span class="summary" data-summary></span>
      <button class="btn outline" data-rescan>${icon('i-refresh')}Rescan</button><button class="btn outline" data-close>Close</button>
      <button class="btn primary" data-go>${icon('i-download')}Download selected</button></div>`,
  { cls: 'picker', onCancel: () => finish('close') });
  h.el.parentElement.style.padding = '18px';
  const table = $('[data-table]', h.el);
  const body = $('[data-body]', h.el);

  const filter = () => {
    const q = $('[data-q]', h.el).value.trim().toLowerCase();
    const kind = $('[data-kind]', h.el).value;
    const hide = $('[data-hide]', h.el).checked;
    const shown = P.items.filter((x) => (!kind || x.kind === kind) && (!hide || !x.disk) && (!q || x.file.toLowerCase().includes(q)));
    if (P.sort) {
      const k = P.sort;
      shown.sort((a, b) => (a[k] > b[k] ? 1 : a[k] < b[k] ? -1 : 0) * (P.rev ? -1 : 1));
    }
    // groups keep the order of the chats; files inside follow the sort
    P.groups = chats.map((name) => ({ name, items: shown.filter((x) => x.chat === name), all: P.items.filter((x) => x.chat === name) }))
      .filter((g) => g.items.length);
    table.scrollTop = 0;
    layout();
  };
  const layout = () => {
    P.rows = [];
    P.groups.forEach((g, gi) => {
      P.rows.push({ group: gi });
      if (!P.closed.has(g.name)) g.items.forEach((x) => P.rows.push({ item: x }));
    });
    draw();
  };
  const groupState = (g) => {
    const on = g.items.filter((x) => P.checked.has(x.i)).length;
    return on === 0 ? 0 : on === g.items.length ? 1 : -1;
  };
  const draw = () => {
    body.style.height = `${P.rows.length * PICK_ROW}px`;
    const first = Math.max(0, Math.floor(table.scrollTop / PICK_ROW) - 6);
    const last = Math.min(P.rows.length, Math.ceil((table.scrollTop + table.clientHeight) / PICK_ROW) + 6);
    let html = '';
    for (let n = first; n < last; n++) {
      const row = P.rows[n];
      if (row.group !== undefined) {
        const g = P.groups[row.group];
        const st = groupState(g);
        const sel = g.items.filter((x) => P.checked.has(x.i));
        const size = sel.reduce((s, x) => s + x.size, 0);
        const open = !P.closed.has(g.name);
        html += `<div class="ptr pgroup" data-n="${n}" style="top:${n * PICK_ROW}px">
          <label class="check"><input type="checkbox" tabindex="-1" ${st === 1 ? 'checked' : ''}><span class="box${st === -1 ? ' mixed' : ''}"></span></label>
          <span class="gname"><button class="fold" data-fold-n="${n}" title="${open ? 'Collapse' : 'Expand'}">${icon('i-chevron-right', 'ic sm chev' + (open ? ' open' : ''))}</button>${esc(g.name)}</span>
          <span class="gmeta">${sel.length.toLocaleString()} of ${plural(g.items.length, 'file')} selected${g.items.length !== g.all.length ? ` (${g.all.length.toLocaleString()} in the chat)` : ''} · ${fmtBytes(size)}</span></div>`;
      } else {
        const x = row.item;
        const on = P.checked.has(x.i);
        const date = x.date ? new Date(x.date * 1000).toLocaleString([], { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }) : '';
        html += `<div class="ptr pfile${on ? ' sel' : ''}${x.disk ? ' disk' : ''}" data-n="${n}" style="top:${n * PICK_ROW}px">
          <label class="check"><input type="checkbox" tabindex="-1" ${on ? 'checked' : ''}><span class="box"></span></label>
          <span class="cell" title="${esc(x.file)}">${esc(x.file)}</span>
          <span class="kind">${icon(KIND_ICON[x.kind] || 'i-file')}${esc(KIND_NAME[x.kind] || x.kind)}</span>
          <span class="cell num">${x.size ? fmtBytes(x.size) : '—'}</span><span class="cell">${esc(date)}</span><span class="cell">${x.disk ? 'yes' : ''}</span></div>`;
      }
    }
    body.innerHTML = html;
    const size = P.items.filter((x) => P.checked.has(x.i)).reduce((s, x) => s + x.size, 0);
    const shownCount = P.groups.reduce((s, g) => s + g.items.length, 0);
    $('[data-summary]', h.el).textContent = `Selected ${P.checked.size.toLocaleString()} of ${plural(P.items.length, 'file')} · ${fmtBytes(size)}`
      + (shownCount !== P.items.length ? ` · ${shownCount.toLocaleString()} shown` : '');
    $('[data-go]', h.el).disabled = !P.checked.size;
    const fold = $('[data-fold]', h.el);
    if (fold) fold.textContent = P.groups.length && P.groups.every((g) => P.closed.has(g.name)) ? 'Expand all' : 'Collapse all';
  };
  table.addEventListener('scroll', draw);
  body.addEventListener('click', (e) => {
    const rowEl = e.target.closest('.ptr');
    if (!rowEl) return;
    const row = P.rows[Number(rowEl.dataset.n)];
    if (row.group !== undefined) {
      const g = P.groups[row.group];
      // the tick box (left) selects the group's files; anywhere else folds or unfolds the group
      const box = rowEl.querySelector('.check').getBoundingClientRect();
      if (e.clientX > box.right + 4) {
        P.closed.has(g.name) ? P.closed.delete(g.name) : P.closed.add(g.name);
        layout();
        return;
      }
      const all = groupState(g) === 1;
      g.items.forEach((x) => (all ? P.checked.delete(x.i) : P.checked.add(x.i)));
    } else {
      const x = row.item;
      P.checked.has(x.i) ? P.checked.delete(x.i) : P.checked.add(x.i);
    }
    draw();
  });
  $('[data-q]', h.el).addEventListener('input', debounce(filter, 150));
  $$('[data-kind], [data-hide]', h.el).forEach((el) => el.addEventListener('change', filter));
  $('[data-selall]', h.el).addEventListener('click', () => { P.groups.forEach((g) => g.items.forEach((x) => P.checked.add(x.i))); draw(); });
  $('[data-selnone]', h.el).addEventListener('click', () => { P.groups.forEach((g) => g.items.forEach((x) => P.checked.delete(x.i))); draw(); });
  const foldBtn = $('[data-fold]', h.el);
  if (foldBtn) foldBtn.addEventListener('click', () => {
    const allClosed = P.groups.every((g) => P.closed.has(g.name));
    P.groups.forEach((g) => (allClosed ? P.closed.delete(g.name) : P.closed.add(g.name)));
    layout();
  });
  $$('[data-sort]', h.el).forEach((b) => b.addEventListener('click', () => {
    const k = b.dataset.sort;
    P.rev = P.sort === k ? !P.rev : false;
    P.sort = k;
    $$('[data-sort]', h.el).forEach((x) => { x.textContent = x.textContent.replace(/ [▲▼]$/, ''); });
    b.textContent += P.rev ? ' ▼' : ' ▲';
    filter();
  }));
  $('[data-rescan]', h.el).addEventListener('click', () => finish('rescan'));
  $('[data-close]', h.el).addEventListener('click', () => finish('close'));
  $('[data-go]', h.el).addEventListener('click', () => finish('download'));
  filter();
  setTimeout(() => $('[data-q]', h.el).focus(), 40);
}
