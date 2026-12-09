"""Checks every source file of the project for mistakes and warnings: Python, the page's scripts,
HTML and CSS (also loaded once in a headless Edge or Chrome), Markdown, shell and batch scripts,
JSON and TOML. Reads the files only; nothing is run or changed.

Run:  python tests/test_lint.py              errors fail the run, warnings are listed
      python tests/test_lint.py --strict     warnings fail the run too
      python tests/test_lint.py --no-browser skip the headless browser
      python tests/test_lint.py --errors     list errors only

Errors are mistakes (a syntax error, an undefined name, an id or file that does not exist, a call
to a Python method that is not there). Warnings are likely problems or style (unused imports,
long lines, trailing spaces, unused CSS). Put "# noqa" (Python) or "// lint-ignore" (scripts,
CSS) on a line to silence a warning about it on purpose."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _support import check, summary  # noqa: E402
from lint import browser_check, docs_check, python_check, scripts_check, web_check  # noqa: E402


def show(report, errors_only):
    for kind, items in (('ERROR', report.errors), ('warn ', [] if errors_only else report.warnings)):
        for rel, line, message in sorted(items, key=lambda x: (x[0], x[1])):
            print(f'  {kind} {rel}{":" + str(line) if line else ""}  {message}')
    for note in report.notes:
        print(f'  note  {note}')


def main():
    args = set(sys.argv[1:])
    strict, errors_only = '--strict' in args, '--errors' in args
    web = web_check.run()
    reports = [python_check.run(), web]
    if '--no-browser' not in args:
        reports.append(browser_check.run(web.css_declarations))
    reports += [docs_check.run(), scripts_check.run()]
    for report in reports:
        print(f'\n{report.title}: {len(report.errors)} error(s), {len(report.warnings)} warning(s)')
        show(report, errors_only)
        check(f'{report.title}: no errors', not report.errors)
        if strict:
            check(f'{report.title}: no warnings', not report.warnings)
    total_warnings = sum(len(r.warnings) for r in reports)
    if total_warnings and not strict:
        print(f'\n{total_warnings} warning(s) in total (not counted as failures; use --strict to count them).')
    return summary()


if __name__ == '__main__':
    sys.exit(main())
