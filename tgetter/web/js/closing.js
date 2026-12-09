/* Closing the window (asked by Python): the "Ready to close?" and session questions. window.app is what Python calls.
 * Part of the TGetter page; the scripts share one global scope (see index.html for the order). */
'use strict';

/* ===================================================================== closing */
const app = {
  setMaximized,
  async requestClose() {
    if (modals.some((m) => m.closing)) return;
    const r = S.run;
    if (r && r.running) {
      const ok = await confirmBox({
        title: 'Ready to close?', danger: true, ok: 'Close anyway', cancel: 'Keep downloading',
        text: `A download is in progress (${r.phase === 'download' ? `${r.done} of ${r.files} files done` : 'still scanning the chats'}). Closing stops it; unfinished files are downloaded again next time.`,
      });
      if (!ok) return;
    }
    if (S.account.state === 'connected' || S.account.state === 'connecting') {
      const action = await new Promise((resolve) => {
        const h = modal(`<h3>${icon('i-lock')}Session «${esc(S.account.session)}» is open</h3>
          <p>Keep its file for next time, or delete the session file completely? Deleting cannot be undone: next time you will need a login code.</p>
          <label class="check"><input type="checkbox" data-lo><span class="box"></span>When deleting, also log out of Telegram (ends this login in Settings → Devices)</label>
          <div class="modal-actions"><button class="btn outline left" data-cancel>Don't close</button>
          <button class="btn outline danger" data-del>Delete session and close</button><button class="btn primary" data-keep>Keep session and close</button></div>`,
        { wide: true, onCancel: () => { h.close(); resolve(null); } });
        h.closing = true;
        $('[data-cancel]', h.el).addEventListener('click', () => { h.close(); resolve(null); });
        $('[data-keep]', h.el).addEventListener('click', () => { h.close(); resolve('keep'); });
        $('[data-del]', h.el).addEventListener('click', () => { h.close(); resolve($('[data-lo]', h.el).checked ? 'delete_logout' : 'delete'); });
        setTimeout(() => $('[data-keep]', h.el).focus(), 30);
      });
      if (!action) return;
      api.quit(action);
      return;
    }
    api.quit('keep');
  },
};
window.app = app;
