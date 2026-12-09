"""Loads the page once in a headless Edge or Chrome (whichever is installed) on its demo data, and
reports script errors, files that fail to load, and CSS declarations the browser rejects
(checked with CSS.supports). Skipped, with a note, when no such browser is found."""

import html
import json
import os
import re
import shutil
import subprocess
import tempfile

from lint.common import Report, path

WEB = 'tgetter/web'
CANDIDATES = [
    r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
    r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
    r'C:\Program Files\Google\Chrome\Application\chrome.exe',
    r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
    'microsoft-edge', 'google-chrome', 'chromium', 'chromium-browser',
]
# Recorded before any page script runs.
CAPTURE = """<script>
window.__lint = [];
window.addEventListener('error', (e) => {
  const t = e.target;
  const src = t && t !== window && (t.src || t.href);
  if (src) __lint.push('failed to load: ' + src.split('/').slice(-2).join('/'));
  else __lint.push('error: ' + e.message + ' (' + String(e.filename || '').split('/').pop() + ':' + e.lineno + ')');
}, true);
window.addEventListener('unhandledrejection',
  (e) => __lint.push('unhandled promise rejection: ' + (e.reason && e.reason.stack || e.reason)));
const __err = console.error;
console.error = (...a) => { __lint.push('console.error: ' + a.join(' ')); __err(...a); };
</script>"""
# After every script: lets the demo start, then reports.
PROBE = """<script>
setTimeout(() => {
  const decls = %s;
  const rejected = decls.filter(([p, v]) => !CSS.supports(p, v)).map(([p, v, where]) => where + ' ' + p + ': ' + v);
  const out = document.createElement('pre');
  out.id = '__lint_out';
  out.textContent = JSON.stringify({ errors: __lint, rejected, started: typeof S !== 'undefined' && !!S.started });
  document.body.appendChild(out);
}, 4000);
</script>"""


def find_browser():
    for c in CANDIDATES:
        p = c if os.path.isabs(c) and os.path.isfile(c) else shutil.which(c)
        if p:
            return p
    return None


def run(css_declarations):
    report = Report('Page in a headless browser')
    browser = find_browser()
    if not browser:
        report.note('No Edge or Chrome found: the page was not loaded in a browser.')
        return report
    tmp = tempfile.mkdtemp(prefix='tgetter_lint_')
    try:
        site = os.path.join(tmp, 'web')
        shutil.copytree(path(WEB), site)
        index = os.path.join(site, 'index.html')
        with open(index, encoding='utf-8') as f:
            page = f.read()
        decls = [[p, v, f'{rel}:{line}'] for rel, p, v, line in css_declarations]
        page = page.replace('<head>', '<head>\n' + CAPTURE, 1)
        page = page.replace('</body>', (PROBE % json.dumps(decls)) + '\n</body>', 1)
        with open(index, 'w', encoding='utf-8') as f:
            f.write(page)
        url = 'file:///' + index.replace(os.sep, '/').lstrip('/')
        cmd = [browser, '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
               '--disable-extensions', f'--user-data-dir={os.path.join(tmp, "profile")}',
               '--allow-file-access-from-files', '--virtual-time-budget=8000', '--dump-dom', url]
        # Edge on Windows writes the page only to a real file, not to a pipe.
        dom_path, err_path = os.path.join(tmp, 'dom.html'), os.path.join(tmp, 'stderr.txt')
        try:
            with open(dom_path, 'wb') as dom, open(err_path, 'wb') as err:
                subprocess.run(cmd, stdout=dom, stderr=err, timeout=90)
        except subprocess.TimeoutExpired:
            report.error(WEB + '/index.html', 0, 'the headless browser did not finish within 90 s')
            return report
        with open(dom_path, encoding='utf-8', errors='replace') as f:
            dom_text = f.read()
        if not dom_text.strip():
            # Nothing at all: the browser did not run here (some sandboxed shells stop it at once).
            report.note(f'{os.path.basename(browser)} produced no page here, so the browser check was skipped. '
                        'Run the tests from PowerShell or cmd to include it.')
            return report
        m = re.search(r'<pre id="__lint_out">(.*?)</pre>', dom_text, re.S)
        if not m:
            with open(err_path, encoding='utf-8', errors='replace') as f:
                detail = f.read().strip()[:200]
            report.error(WEB + '/index.html', 0, f'the page did not finish loading in the headless browser ({detail})')
            return report
        result = json.loads(html.unescape(m.group(1)))
        for e in result['errors']:
            report.error(WEB + '/index.html', 0, e)
        for r in result['rejected']:
            where, decl = r.split(' ', 1)
            rel, line = where.rsplit(':', 1)
            report.error(rel, int(line), f'the browser does not accept "{decl}"')
        if not result['started']:
            report.error(WEB + '/js/shell.js', 0, 'the page did not start (S.started is false after 4 s)')
        report.note(f'Loaded with {os.path.basename(browser)}; {len(decls)} CSS declarations checked.')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return report
