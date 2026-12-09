"""What the checks share: finding the project's files and collecting what they report."""

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# Not the project's own sources: tools uv installs, personal data, backups, builds, artwork.
SKIP_DIRS = {'.venv', '.tools', 'data', 'backups', 'dist', 'design', '__pycache__', '.git', 'node_modules'}
NOQA = re.compile(r'#\s*noqa\b|//\s*lint-ignore\b|/\*\s*lint-ignore\s*\*/')


def files(*suffixes):
    """Paths (relative, with /) of the project's files that end with one of the suffixes."""
    out = []
    for folder, dirs, names in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            if name.endswith(suffixes):
                out.append(os.path.relpath(os.path.join(folder, name), ROOT).replace(os.sep, '/'))
    return out


def path(rel):
    return os.path.join(ROOT, *rel.split('/'))


def read(rel):
    """The file's text, or None if it is not UTF-8 (the caller reports that)."""
    with open(path(rel), 'rb') as f:
        data = f.read()
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        return None


def line_of(text, index):
    return text.count('\n', 0, index) + 1


class Report:
    """Findings of one group of checks. Errors are mistakes; warnings are likely problems or
    style. A line with "# noqa" (Python) or "// lint-ignore" (JS/CSS) is not warned about."""

    def __init__(self, title):
        self.title = title
        self.errors = []
        self.warnings = []
        self.notes = []
        self._lines = {}

    def _ignored(self, rel, line):
        if not line:
            return False
        if rel not in self._lines:
            text = read(rel) if os.path.isfile(path(rel)) else None
            self._lines[rel] = text.split('\n') if text else []
        lines = self._lines[rel]
        return 0 < line <= len(lines) and bool(NOQA.search(lines[line - 1]))

    def error(self, rel, line, message):
        self.errors.append((rel, line, message))

    def warn(self, rel, line, message):
        if not self._ignored(rel, line):
            self.warnings.append((rel, line, message))

    def note(self, message):
        """Something that could not be checked (a tool is missing), shown but not counted."""
        self.notes.append(message)


def text_hygiene(report, rel, text, max_len=None, tabs_ok=False):
    """Checks every text file shares: line endings, trailing spaces, tabs, final newline, length."""
    if '\r\n' in text and '\n' in text.replace('\r\n', ''):
        report.warn(rel, 0, 'mixed line endings (CRLF and LF)')
    lines = text.replace('\r\n', '\n').split('\n')
    if text and not text.endswith('\n'):
        report.warn(rel, len(lines), 'no newline at the end of the file')
    for i, line in enumerate(lines, 1):
        if line != line.rstrip():
            report.warn(rel, i, 'trailing whitespace')
        if not tabs_ok and '\t' in line[:len(line) - len(line.lstrip())]:
            report.warn(rel, i, 'tab in indentation')
        if max_len and len(line) > max_len:
            report.warn(rel, i, f'line is {len(line)} characters long (limit {max_len})')
