"""Shell scripts and config files: bash syntax (bash -n), PowerShell syntax (its own parser),
batch files (CRLF line endings, goto/call labels, parentheses), JSON and TOML."""

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib

from lint.common import Report, files, path, read, text_hygiene

GIT_BASH = (r'C:\Program Files\Git\bin\bash.exe', r'C:\Program Files (x86)\Git\bin\bash.exe')
PS_PARSE = ("$e = $null; "
            "[void][System.Management.Automation.Language.Parser]::ParseFile($args[0], [ref]$null, [ref]$e); "
            "foreach ($x in $e) { '{0}|{1}' -f $x.Extent.StartLineNumber, $x.Message }")


def _bash():
    if sys.platform != 'win32':
        return shutil.which('bash')
    # Not System32\bash.exe: that one is WSL and may not be set up.
    return next((p for p in GIT_BASH if os.path.isfile(p)), None)


def check_sh(report, rel, text, bash):
    if '\r' in text:
        report.error(rel, 0, 'CRLF line endings: bash fails on them (save the file with LF)')
    if not text.startswith('#!'):
        report.warn(rel, 1, 'no #! line')
    if bash:
        out = subprocess.run([bash, '-n', path(rel)], capture_output=True, text=True, errors='replace')
        for line in (out.stderr or '').splitlines():
            m = re.search(r'line (\d+): (.*)', line)
            report.error(rel, int(m.group(1)) if m else 0, f'bash: {m.group(2) if m else line}')


def check_ps1(report, rel, shell):
    quoted = "'" + path(rel).replace("'", "''") + "'"
    out = subprocess.run([shell, '-NoProfile', '-NonInteractive', '-Command', '& {' + PS_PARSE + '} ' + quoted],
                         capture_output=True, text=True, errors='replace', timeout=60)
    for line in out.stdout.splitlines():
        if '|' in line:
            num, msg = line.split('|', 1)
            report.error(rel, int(num) if num.isdigit() else 0, f'PowerShell: {msg}')


def check_bat(report, rel, raw, text):
    if re.search(rb'(?<!\r)\n', raw):
        report.error(rel, 0, 'LF line endings: cmd.exe can miss labels and misread lines in them (save with CRLF)')
    lines = text.replace('\r\n', '\n').split('\n')
    labels = {m.group(1).lower() for m in (re.match(r'^\s*:(\w+)', ln) for ln in lines) if m}
    depth = 0
    for i, line in enumerate(lines, 1):
        code = re.sub(r'"[^"]*"', '""', line)
        if re.match(r'^\s*(rem\b|::)', code, re.I):
            continue
        for m in re.finditer(r'\b(?:goto|call)\s+:?(\w+)', code, re.I):
            target = m.group(1).lower()
            jumps = m.group(0).lower().startswith('goto') or ':' in m.group(0)    # "call x" runs a program
            if jumps and target != 'eof' and target not in labels:
                report.error(rel, i, f'label ":{m.group(1)}" does not exist')
        depth += code.count('(') - code.count(')')
        if depth < 0:
            report.error(rel, i, 'unmatched ")"')
            depth = 0
    if depth > 0:
        report.error(rel, len(lines), f'{depth} "(" never closed')


def run():
    report = Report('Scripts and config files')
    bash = _bash()
    shell = shutil.which('powershell') or shutil.which('pwsh')
    sh_files, ps_files = files('.sh'), files('.ps1')
    if sh_files and not bash:
        report.note('bash not found: .sh files were not syntax-checked.')
    if ps_files and not shell:
        report.note('PowerShell not found: .ps1 files were not syntax-checked.')
    for rel in sh_files + ps_files + files('.bat', '.cmd') + files('.json', '.toml', '.lock'):
        with open(path(rel), 'rb') as f:
            raw = f.read()
        text = read(rel)
        if text is None:
            report.error(rel, 0, 'not UTF-8 text')
            continue
        if rel.endswith(('.json', '.toml', '.lock')):
            try:
                json.loads(text) if rel.endswith('.json') else tomllib.loads(text)
            except (ValueError, tomllib.TOMLDecodeError) as e:
                report.error(rel, getattr(e, 'lineno', 0), f'does not parse: {e}')
            continue
        text_hygiene(report, rel, text)
        if rel.endswith('.sh'):
            check_sh(report, rel, text, bash)
        elif rel.endswith('.ps1'):
            if shell:
                check_ps1(report, rel, shell)
        else:
            check_bat(report, rel, raw, text)
    return report
