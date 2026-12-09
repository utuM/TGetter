"""Python: syntax and compiler warnings, undefined names, unused imports, duplicate definitions,
a few common mistakes, and text hygiene. A small pyflakes, built on ast and symtable."""

import ast
import builtins
import symtable
import warnings

from lint.common import Report, files, read, text_hygiene

MAX_LINE = 120
MAX_LINE_TESTS = 180      # tests keep one check per line, and have long test vectors
MODULE_DUNDERS = {'__file__', '__name__', '__doc__', '__spec__', '__path__', '__package__', '__loader__',
                  '__builtins__', '__annotations__', '__dict__', '__class__'}


def _walk_tables(table):
    yield table
    for child in table.get_children():
        yield from _walk_tables(child)


def _module_names(top, tree):
    """Every name the module defines: assignments, imports, defs and classes at the top level,
    and names that functions declare global and assign."""
    names = {s.get_name() for s in top.get_symbols() if s.is_assigned() or s.is_imported() or s.get_namespaces()}
    for table in _walk_tables(top):
        for s in table.get_symbols():
            if s.is_declared_global() and s.is_assigned():
                names.add(s.get_name())
    return names


def _undefined_names(report, rel, top, tree):
    if any(isinstance(n, ast.ImportFrom) and any(a.name == '*' for a in n.names) for n in ast.walk(tree)):
        return       # a star import can define anything
    known = _module_names(top, tree) | set(dir(builtins)) | MODULE_DUNDERS
    seen = set()
    for table in _walk_tables(top):
        for s in table.get_symbols():
            name = s.get_name()
            implicit_global = s.is_global() and not s.is_declared_global() or table is top
            if s.is_referenced() and implicit_global and not s.is_assigned() and name not in known:
                seen.add(name)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in seen:
            report.error(rel, node.lineno, f'undefined name {node.id!r}')
            seen.discard(node.id)


def _unused_imports(report, rel, top, tree):
    exported = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == '__all__' for t in node.targets):
            try:
                exported = set(ast.literal_eval(node.value))
            except ValueError:
                pass
    tables = list(_walk_tables(top))
    referenced = {s.get_name() for t in tables for s in t.get_symbols() if s.is_referenced()}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        for alias in node.names:
            if alias.name == '*':
                continue
            bound = alias.asname or alias.name.split('.')[0]
            if bound not in referenced and bound not in exported and not rel.endswith('__init__.py'):
                report.warn(rel, node.lineno, f'{bound!r} is imported but not used')


def _duplicate_definitions(report, rel, tree):
    for node in ast.walk(tree):
        body = getattr(node, 'body', None)
        if not isinstance(body, list):
            continue
        seen = {}
        for item in body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                decorated = any(isinstance(d, ast.Attribute) and d.attr in ('setter', 'getter', 'deleter')
                                or isinstance(d, ast.Name) and d.id == 'overload' for d in item.decorator_list)
                if item.name in seen and not decorated:
                    report.error(rel, item.lineno, f'{item.name!r} is defined again (first on line {seen[item.name]}); '
                                                   'the first definition is lost')
                seen[item.name] = item.lineno


def _common_mistakes(report, rel, tree):
    # The part after ":" in f'{n:.1f}' is itself a JoinedStr without placeholders: not a mistake.
    specs = {id(n.format_spec) for n in ast.walk(tree) if isinstance(n, ast.FormattedValue) and n.format_spec}
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            report.warn(rel, node.lineno, 'bare "except:" also catches KeyboardInterrupt and SystemExit')
        elif isinstance(node, ast.Compare):
            for op, right in zip(node.ops, node.comparators):
                if isinstance(op, (ast.Eq, ast.NotEq)) and isinstance(right, ast.Constant) and right.value is None:
                    report.warn(rel, node.lineno, 'compare with None using "is" / "is not"')
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in node.args.defaults + [d for d in node.args.kw_defaults if d is not None]:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    report.warn(rel, default.lineno,
                                f'mutable default argument in {node.name}() is shared by all calls')
        elif isinstance(node, ast.JoinedStr) and id(node) not in specs \
                and not any(isinstance(v, ast.FormattedValue) for v in node.values):
            report.warn(rel, node.lineno, 'f-string without any {placeholder}')


def check_file(report, rel):
    text = read(rel)
    if text is None:
        report.error(rel, 0, 'not UTF-8 text')
        return
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        try:
            compile(text, rel, 'exec', dont_inherit=True)
        except SyntaxError as e:
            report.error(rel, e.lineno or 0, f'syntax error: {e.msg}')
            return
    for w in caught:
        # An invalid escape like "\d" is a warning today and an error in a future Python.
        report.error(rel, getattr(w, 'lineno', 0), f'{w.category.__name__}: {w.message}')
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')        # already reported above
        tree = ast.parse(text, rel)
        top = symtable.symtable(text, rel, 'exec')
    _undefined_names(report, rel, top, tree)
    _unused_imports(report, rel, top, tree)
    _duplicate_definitions(report, rel, tree)
    _common_mistakes(report, rel, tree)
    text_hygiene(report, rel, text, max_len=MAX_LINE_TESTS if rel.startswith('tests/') else MAX_LINE)


def run():
    report = Report('Python')
    for rel in files('.py', '.pyw'):
        check_file(report, rel)
    return report
