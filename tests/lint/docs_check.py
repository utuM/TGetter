"""Markdown: closed code fences, links and anchors that lead somewhere, file paths in code that
exist, tables with the same number of cells in every row, heading levels."""

import os
import re

from lint.common import ROOT, Report, files, path, read, text_hygiene

# Paths that are made at run time, so the docs may name them before they exist.
RUNTIME = ('.venv', '.tools', 'data', 'backups', 'dist', '~', '%', '$')
# Made by tools/release.py when a release is signed.
GENERATED = {'release-key.pub', 'tgetter.sha256.sig'}
PATHLIKE = re.compile(r'(?<![\w./\\-])((?:\.?[\w-]+[\\/])+[\w.-]+\.[A-Za-z0-9]{1,6}'
                      r'|[\w-]+\.(?:py|js|css|html|md|bat|sh|ps1|json|toml|lock|sha256|sig|pub|png|ico|zip))'
                      r'(?![\w/\\-])')


def _slug(heading):
    """GitHub's anchor for a heading."""
    text = re.sub(r'[`*_]', '', heading.strip().lower())
    return re.sub(r'\s', '-', re.sub(r'[^\w\s-]', '', text))


def _cells(row):
    row = re.sub(r'`[^`]*`', 'x', row.strip())
    return len([c for c in re.split(r'(?<!\\)\|', row.strip('|'))])


def _check_path(report, rel, line, token, all_names):
    token = token.replace('\\', '/').rstrip('/')
    if token.startswith(RUNTIME) or token in GENERATED or any(c in token for c in '*<>{}'):
        return
    if '/' in token:
        if not os.path.exists(path(token)):
            report.error(rel, line, f'"{token}" does not exist')
    elif token not in all_names:
        report.warn(rel, line, f'no file is called "{token}"')


def check_file(report, rel, all_names):
    text = read(rel)
    if text is None:
        report.error(rel, 0, 'not UTF-8 text')
        return
    text_hygiene(report, rel, text)
    lines = text.split('\n')
    slugs, headings, last_level, fence = set(), {}, 0, None
    for i, line in enumerate(lines, 1):
        if line.lstrip().startswith(('```', '~~~')):
            fence = None if fence else i
            continue
        if fence:
            for token in PATHLIKE.findall(line):
                _check_path(report, rel, i, token, all_names)
            continue
        m = re.match(r'^(#{1,6})\s+(.*)', line)
        if m:
            level = len(m.group(1))
            if last_level and level > last_level + 1:
                report.warn(rel, i, f'heading jumps from level {last_level} to {level}')
            last_level = level
            slug = _slug(m.group(2))
            if slug in headings:
                report.warn(rel, i, f'heading "{m.group(2)}" repeats line {headings[slug]} (same anchor)')
            headings.setdefault(slug, i)
            slugs.add(slug)
    if fence:
        report.error(rel, fence, 'code block (```) is never closed')
    inside = False
    for i, line in enumerate(lines, 1):
        if line.lstrip().startswith(('```', '~~~')):
            inside = not inside
            continue
        if inside:
            continue
        for m in re.finditer(r'(?<!!)\[[^\]]*\]\(([^)\s]+)\)', line):
            target = m.group(1)
            if re.match(r'^[a-z]+:', target):
                continue
            file_part, _, anchor = target.partition('#')
            if file_part and not os.path.exists(os.path.join(os.path.dirname(path(rel)), file_part)):
                report.error(rel, i, f'link to "{file_part}", which does not exist')
            elif not file_part and anchor and anchor not in slugs:
                report.error(rel, i, f'link to "#{anchor}": no heading has that anchor')
        for code in re.findall(r'`([^`]+)`', line):
            for token in PATHLIKE.findall(code):
                _check_path(report, rel, i, token, all_names)
    # Tables: every row has as many cells as the header.
    i = 0
    while i < len(lines) - 1:
        if lines[i].lstrip().startswith('|') and re.match(r'^\s*\|?\s*:?-{3,}', lines[i + 1]):
            width = _cells(lines[i])
            j = i + 1
            while j < len(lines) and lines[j].lstrip().startswith('|'):
                if _cells(lines[j]) != width:
                    report.error(rel, j + 1, f'table row has {_cells(lines[j])} cells, the header has {width}')
                j += 1
            i = j
        else:
            i += 1


def run():
    report = Report('Markdown')
    all_names = set()
    for folder, dirs, names in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in ('.venv', '.tools', '.git', '__pycache__')]
        all_names.update(names)
    for rel in files('.md'):
        check_file(report, rel, all_names)
    return report
