"""The page (tgetter/web): HTML structure, CSS syntax, and the links between HTML, CSS, the page's
scripts and Python: element ids, icons, CSS classes and variables, files, and the calls the page
makes to Python (Api) and Python makes to the page (window.app)."""

import ast
import re
from html.parser import HTMLParser

from lint.common import Report, files, line_of, path, read, text_hygiene

WEB = 'tgetter/web'
API_FILE = 'tgetter/webapp/api.py'
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}


# ---------------------------------------------------------------- HTML
class _Page(HTMLParser):
    def __init__(self, report, rel):
        super().__init__(convert_charrefs=True)
        self.report, self.rel = report, rel
        self.stack, self.ids, self.refs, self.uses, self.labels = [], {}, [], [], []

    def _attrs(self, tag, attrs):
        line = self.getpos()[0]
        a = dict(attrs)
        if 'id' in a:
            if a['id'] in self.ids:
                self.report.error(self.rel, line, f'duplicate id "{a["id"]}" (first on line {self.ids[a["id"]]})')
            self.ids.setdefault(a['id'], line)
        for key in ('src', 'href'):
            value = a.get(key) or ''
            if tag == 'use' or value.startswith('#'):
                if value.startswith('#'):
                    self.uses.append((value[1:], line))
            elif value and not re.match(r'^[a-z]+:|^//', value):
                self.refs.append((value.split('?')[0].split('#')[0], line))
        if tag == 'img' and 'alt' not in a:
            self.report.warn(self.rel, line, '<img> without an alt attribute')
        if tag == 'label' and a.get('for'):
            self.labels.append((a['for'], line))

    def handle_starttag(self, tag, attrs):
        self._attrs(tag, attrs)
        if tag not in VOID:
            self.stack.append((tag, self.getpos()[0]))

    def handle_startendtag(self, tag, attrs):
        self._attrs(tag, attrs)

    def handle_endtag(self, tag):
        line = self.getpos()[0]
        if tag in VOID:
            return
        if not self.stack:
            self.report.error(self.rel, line, f'</{tag}> without an opening tag')
        elif self.stack[-1][0] == tag:
            self.stack.pop()
        elif any(t == tag for t, _ in self.stack):
            while self.stack and self.stack[-1][0] != tag:
                t, at = self.stack.pop()
                self.report.error(self.rel, at, f'<{t}> is not closed before </{tag}> on line {line}')
            self.stack.pop()
        else:
            self.report.error(self.rel, line, f'</{tag}> does not match the open <{self.stack[-1][0]}>')


def check_html(report, rel, text):
    page = _Page(report, rel)
    page.feed(text)
    page.close()
    for tag, line in page.stack:
        if tag not in ('html', 'body', 'head', 'p', 'li'):
            report.error(rel, line, f'<{tag}> is never closed')
    base = rel.rsplit('/', 1)[0]
    for ref, line in page.refs:
        import os
        if not os.path.exists(path(f'{base}/{ref}')):
            report.error(rel, line, f'"{ref}" does not exist')
    for target, line in page.labels:
        if target not in page.ids:
            report.error(rel, line, f'<label for="{target}">: no element has that id')
    return page


# ---------------------------------------------------------------- CSS
def parse_css(report, rel, text):
    """Returns (rules, declarations): rules are (selector, line); declarations are
    (property, value, line) for the browser check. Reports broken syntax."""
    rules, decls = [], []
    if text.count('/*') != text.count('*/'):
        report.error(rel, 0, 'a /* comment */ is not closed')
    clean = re.sub(r'/\*.*?\*/', lambda m: re.sub(r'[^\n]', ' ', m.group()), text, flags=re.S)
    stack, start, i = [], 0, 0
    while i < len(clean):
        ch = clean[i]
        if ch in '"\'':
            end = clean.find(ch, i + 1)
            if end < 0:
                report.error(rel, line_of(text, i), 'string is not closed')
                break
            i = end + 1
            continue
        if ch == '{':
            prelude = clean[start:i].strip()
            stack.append((prelude, line_of(text, i)))
            if not prelude.startswith('@'):
                rules.append((prelude, line_of(text, i)))
            start = i + 1
        elif ch == '}':
            if not stack:
                report.error(rel, line_of(text, i), 'unexpected "}"')
            else:
                prelude, at = stack.pop()
                _declarations(report, rel, text, clean[start:i], start, prelude, at, decls)
            start = i + 1
        elif ch == ';' and not stack:
            start = i + 1      # @import / @charset
        i += 1
    for prelude, at in stack:
        report.error(rel, at, f'"{prelude[:40]}" block is not closed')
    return rules, decls


def _declarations(report, rel, text, body, offset, prelude, at, decls):
    if prelude.startswith(('@media', '@supports', '@layer', '@container')) or '{' in body:
        return
    seen = {}
    parts = body.split(';')
    pos = offset
    found = False
    for part in parts:
        stripped = part.strip()
        line = line_of(text, pos + len(part) - len(part.lstrip()))
        pos += len(part) + 1
        if not stripped:
            continue
        found = True
        if ':' not in stripped:
            report.error(rel, line, f'"{stripped[:40]}" is not a "property: value" declaration (missing ":" or ";"?)')
            continue
        prop, value = (x.strip() for x in stripped.split(':', 1))
        if not re.fullmatch(r'-?-?[a-zA-Z][\w-]*', prop):
            report.error(rel, line, f'"{prop}" is not a property name')
            continue
        if not value:
            report.error(rel, line, f'"{prop}" has no value')
            continue
        if prop in seen and not prop.startswith('--'):
            report.warn(rel, line, f'"{prop}" is set twice in this rule (first on line {seen[prop]})')
        seen.setdefault(prop, line)
        decls.append((prop, value.replace('!important', '').strip(), line))
    if not found and not prelude.startswith('@'):
        report.warn(rel, at, f'empty rule "{prelude[:40]}"')


# ---------------------------------------------------------------- scripts and cross-links
JS_ID_REFS = re.compile(r'''(?:\$\$?\(|querySelector(?:All)?\(|getElementById\()\s*(['"`])([^'"`]*)\1''')
JS_ID_DEFS = re.compile(r'''\bid=\\?["']([\w-]+)\\?["']|\.id\s*=\s*['"]([\w-]+)['"]''')
JS_DECL = re.compile(r'^(?:async\s+)?(?:function\s*\*?\s*([A-Za-z_$][\w$]*)'
                     r'|(?:const|let|var|class)\s+([A-Za-z_$][\w$]*))', re.M)


def _api_methods():
    tree = ast.parse(read(API_FILE))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'Api')
    return {n.name for n in cls.body if isinstance(n, ast.FunctionDef) and not n.name.startswith('_')}


def check_links(report, html_rel, page, css_rules, css_text, scripts):
    js_all = '\n'.join(t for _, t in scripts)
    html_text = read(html_rel)
    ids = set(page.ids) | {a or b for a, b in JS_ID_DEFS.findall(js_all)}
    symbols = {i for i in page.ids if i.startswith('i-')}
    # Ids the scripts look up must exist.
    for rel, text in scripts:
        for m in JS_ID_REFS.finditer(text):
            sel = m.group(2)
            if m.group(0).startswith('getElementById'):
                wanted = [sel]
            else:
                wanted = re.findall(r'#([\w-]+)', sel)
            for name in wanted:
                if '${' not in sel and name not in ids:
                    report.error(rel, line_of(text, m.start()), f'no element has id "{name}"')
        # Icons: icon('i-x'), iconId 'i-x', and <use href="#i-x"> must name an <symbol> of the page.
        for m in re.finditer(r'''['"`#](i-[a-z0-9-]+)['"`]''', text):
            if m.group(1) not in symbols:
                report.error(rel, line_of(text, m.start()), f'icon "{m.group(1)}" is not in the page\'s icon set')
        for m in re.finditer(r'^\s*(console\.(log|debug)|debugger)\b', text, re.M):
            report.warn(rel, line_of(text, m.start()), f'{m.group(1)} left in the code')
        if not re.search(r"^'use strict';", text, re.M):
            report.warn(rel, 1, "no 'use strict'")
    for name, line in page.uses:
        if name not in page.ids:
            report.error(html_rel, line, f'<use href="#{name}">: no element has that id')
    # Top-level names: the scripts share one scope, so a name declared twice breaks the page.
    declared = {}
    for rel, text in scripts:
        for m in JS_DECL.finditer(text):
            name = m.group(1) or m.group(2)
            if name in declared:
                report.error(rel, line_of(text, m.start()), f'"{name}" is declared again (first in {declared[name]}); '
                                                           'the page scripts share one scope')
            declared.setdefault(name, rel)
    # The page's calls into Python, and Python's calls into the page.
    methods = _api_methods()
    called = set()
    for rel, text in scripts:
        for m in re.finditer(r'\bapi\.(\w+)\s*\(', text):
            called.add(m.group(1))
            if m.group(1) not in methods:
                report.error(rel, line_of(text, m.start()), f'api.{m.group(1)}() is not a method of Api ({API_FILE})')
    demo = next((t for r, t in scripts if r.endswith('/demo.js')), '')
    for name in sorted(called):
        if demo and not re.search(r'\b' + name + r'\s*:', demo):
            report.warn(f'{WEB}/js/demo.js', 0, f'the demo API has no {name}(), so the browser preview breaks there')
    for name in sorted(methods - called):
        report.warn(API_FILE, 0, f'Api.{name}() is never called by the page')
    app_obj = next((t for r, t in scripts if 'const app = {' in t), '')
    for rel in files('.py'):
        text = read(rel) or ''
        for m in re.finditer(r'evaluate_js\(\s*f?[\'"][^\'"]*\bapp\.(\w+)\(', text):
            if not re.search(r'\b' + m.group(1) + r'\b', app_obj):
                report.error(rel, line_of(text, m.start()), f'window.app.{m.group(1)}() does not exist in the page')
    # CSS: variables, classes and ids it uses must exist somewhere.
    defined_vars = set(re.findall(r'(--[\w-]+)\s*:', css_text)) | set(re.findall(r'''['"](--[\w-]+)['"]''', js_all))
    for m in re.finditer(r'var\(\s*(--[\w-]+)', css_text):
        if m.group(1) not in defined_vars:
            report.error(f'{WEB}/app.css', line_of(css_text, m.start()), f'{m.group(1)} is used but never defined')
    used_vars = set(re.findall(r'var\(\s*(--[\w-]+)', css_text + js_all))
    for name in sorted(set(re.findall(r'(--[\w-]+)\s*:', css_text)) - used_vars):
        report.warn(f'{WEB}/app.css', line_of(css_text, css_text.find(name + ':')), f'{name} is defined but never used')
    markup = html_text + js_all
    seen = set()
    for selector, line in css_rules:
        for cls in re.findall(r'\.(-?[A-Za-z_][\w-]*)', re.sub(r'\[[^\]]*\]', '', selector)):
            # c0…c3 may be written as c${n} in a template string.
            dynamic = re.fullmatch(r'(.*?)\d+', cls)
            if dynamic and re.search(r'(?<![\w-])' + re.escape(dynamic.group(1)) + r'\$\{', markup):
                continue
            if cls not in seen and not re.search(r'(?<![\w-])' + re.escape(cls) + r'(?![\w-])', markup):
                report.warn(f'{WEB}/app.css', line, f'class "{cls}" is not used by the page or its scripts')
            seen.add(cls)
        for name in re.findall(r'#([A-Za-z_][\w-]*)', selector):
            if name not in ids and name not in seen:
                report.warn(f'{WEB}/app.css', line, f'no element has id "{name}"')
            seen.add(name)
    for m in re.finditer(r'url\(\s*[\'"]?([^\'")]+)', css_text):
        ref = m.group(1)
        if not re.match(r'^[a-z]+:|^#', ref):
            import os
            if not os.path.exists(path(f'{WEB}/{ref}')):
                report.error(f'{WEB}/app.css', line_of(css_text, m.start()), f'url({ref}) does not exist')


def run():
    report = Report('Page: HTML, CSS, scripts')
    html_rel = f'{WEB}/index.html'
    html = read(html_rel)
    text_hygiene(report, html_rel, html)
    page = check_html(report, html_rel, html)
    css_rules, decls, css_all = [], [], ''
    for rel in files('.css'):
        text = read(rel)
        text_hygiene(report, rel, text)
        r, d = parse_css(report, rel, text)
        css_rules += r
        decls += [(rel, *x) for x in d]
        css_all += text
    scripts = [(rel, read(rel)) for rel in files('.js')]
    for rel, text in scripts:
        text_hygiene(report, rel, text)
    check_links(report, html_rel, page, css_rules, css_all, scripts)
    report.css_declarations = decls
    return report
