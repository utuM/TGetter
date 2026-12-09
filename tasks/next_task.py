"""Picks the next task for an agent from tasks-list.md and changes task statuses in it.

The list is a Markdown table with the columns Task, Status and Depends on. The Task cell holds
either a link such as [proxy-support](proxy-support.md) or a plain name. Depends on holds the
names of other tasks separated by commas, or "-", or nothing.

Run:  python tasks/next_task.py                        prints the task to take, or why there is none
      python tasks/next_task.py --allow-dirty          the same, but starts a new task even when the
                                                       previous changes are not committed or pushed
      python tasks/next_task.py set <name> <status>    changes the status of one task

Before a new task (status todo) is given out, the git working tree must be clean and, when the
branch has an upstream, every commit must be pushed. A task that an earlier session left
unfinished is given out on a dirty tree too, because the uncommitted changes are its own.

Exit codes: 0 when a task is printed or a status is changed, 1 when there is nothing to take,
2 when the list itself has a problem (a missing task, a cycle, an unknown status) or git cannot
be used, 3 when the previous changes are not committed or pushed yet."""

import os
import re
import subprocess
import sys

LIST_NAME = 'tasks-list.md'
STATUSES = ('todo', 'in progress', 'done')
# A task that is still in progress when a session starts was left unfinished by an earlier session,
# whether that session stopped on purpose or was interrupted.
STATUS_UNFINISHED = 'in progress'
EXIT_TAKEN = 0
EXIT_NOTHING = 1
EXIT_PROBLEM = 2
EXIT_NOT_COMMITTED = 3

LINK = re.compile(r'^\[([^\]]+)\]\(([^)]+)\)$')
SEPARATOR = re.compile(r'^\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?$')

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


class ListProblem(Exception):
    """The list cannot be used as it is; the message says what to fix."""


class Task:
    """One row of the table, with the line it came from so that the row can be rewritten."""

    def __init__(self, name, file, status, depends, line_index):
        self.name = name
        self.file = file
        self.status = status
        self.depends = depends
        self.line_index = line_index


def row_get_cells(line):
    """Splits a table row into its cells, without the outer pipes and the spaces around each cell."""
    text = line.strip()
    if text.startswith('|'):
        text = text[1:]
    if text.endswith('|'):
        text = text[:-1]
    return [cell.strip() for cell in text.split('|')]


def table_read(list_path):
    """Reads the list file and returns its lines, its line ending, and the tasks in table order."""
    with open(list_path, 'rb') as f:
        raw = f.read().decode('utf-8')
    newline = '\r\n' if '\r\n' in raw else '\n'
    lines = raw.replace('\r\n', '\n').split('\n')

    # The header is the first row that has both a Task and a Status column. The column order is
    # taken from it, so the columns may be moved around without breaking the script.
    columns = None
    tasks = []
    for index, line in enumerate(lines):
        if not line.strip().startswith('|') or SEPARATOR.match(line.strip()):
            continue
        cells = row_get_cells(line)
        if columns is None:
            names = [cell.lower() for cell in cells]
            if 'task' in names and 'status' in names:
                columns = {name: position for position, name in enumerate(names)}
            continue
        tasks.append(task_parse_row(cells, columns, index))
    if columns is None:
        raise ListProblem(f'{LIST_NAME} has no table with the columns Task and Status.')
    if 'depends on' not in columns:
        raise ListProblem(f'{LIST_NAME} has no "Depends on" column.')

    seen = set()
    for task in tasks:
        if task.name in seen:
            raise ListProblem(f'The task "{task.name}" is listed twice.')
        seen.add(task.name)
    return lines, newline, tasks


def task_parse_row(cells, columns, line_index):
    """Turns the cells of one row into a Task and checks that its status is a known one."""
    def cell(column):
        position = columns[column]
        return cells[position] if position < len(cells) else ''

    title = cell('task')
    link = LINK.match(title)
    if link:
        name, file = link.group(1).strip(), link.group(2).strip()
    else:
        name, file = title, title + '.md'
    status = cell('status').lower()
    if status not in STATUSES:
        raise ListProblem(f'The task "{name}" has the status "{status}"; '
                          f'the known ones are: {", ".join(STATUSES)}.')
    depends_text = cell('depends on')
    depends = [] if depends_text in ('', '-') else [d.strip() for d in depends_text.split(',') if d.strip()]
    return Task(name, file, status, depends, line_index)


def task_get_next(tasks):
    """Returns the task to take and the chain of tasks that led to it, or (None, []) when there is none.

    A task that an earlier session started and did not finish is always taken first, because its
    changes are already in the files. Otherwise the topmost todo task is taken. When that task
    depends on tasks that are not done yet, the first of them is taken instead, and the same rule
    is applied to it again, until a task with nothing left to wait for is found."""
    by_name = {task.name: task for task in tasks}
    for task in tasks:
        if task.status == STATUS_UNFINISHED:
            return task, [task.name]

    start = next((task for task in tasks if task.status == 'todo'), None)
    if start is None:
        return None, []
    chain = [start.name]
    task = start
    while True:
        for name in task.depends:
            if name not in by_name:
                raise ListProblem(f'The task "{task.name}" depends on "{name}", which is not in the list.')
        waiting = [by_name[name] for name in task.depends if by_name[name].status != 'done']
        if not waiting:
            return task, chain
        task = waiting[0]
        if task.name in chain:
            raise ListProblem('The dependencies form a cycle: ' + ' -> '.join(chain + [task.name]) + '.')
        chain.append(task.name)


def task_set_status(list_path, name, status):
    """Rewrites the Status cell of one row and keeps every other byte of the file as it was."""
    if status not in STATUSES:
        raise ListProblem(f'"{status}" is not a known status; the known ones are: {", ".join(STATUSES)}.')
    lines, newline, tasks = table_read(list_path)
    task = next((t for t in tasks if t.name == name), None)
    if task is None:
        raise ListProblem(f'There is no task called "{name}" in the list.')

    # The header row is found again to learn which cell holds the status. Only that cell is
    # replaced, so the rest of the row and every other line stay exactly as they were.
    header = next(row_get_cells(line) for line in lines
                  if line.strip().startswith('|') and 'status' in [c.lower() for c in row_get_cells(line)])
    position = [c.lower() for c in header].index('status')
    parts = lines[task.line_index].split('|')
    # A row that starts with "|" has an empty first part, so the cells start one part later.
    offset = 1 if lines[task.line_index].strip().startswith('|') else 0
    parts[position + offset] = ' ' + status + ' '
    lines[task.line_index] = '|'.join(parts)

    with open(list_path, 'wb') as f:
        f.write(newline.join(lines).encode('utf-8'))
    return task.status


def git_run(*args):
    """Runs one git command in the project folder and returns its exit code and output."""
    try:
        result = subprocess.run(['git', '-C', ROOT, *args], capture_output=True, text=True,
                                encoding='utf-8', errors='replace')
    except FileNotFoundError:
        raise ListProblem('git is not installed or not on PATH.')
    return result.returncode, result.stdout.strip()


def git_get_state():
    """Returns the uncommitted changes as git status lines, and the number of unpushed commits.

    The number is None when the branch has no upstream, because then there is nothing to compare
    the local commits with."""
    code, _ = git_run('rev-parse', '--is-inside-work-tree')
    if code != 0:
        raise ListProblem('the project folder is not a git repository.')
    _, status = git_run('status', '--porcelain')
    changes = [line for line in status.split('\n') if line.strip()]
    code, ahead = git_run('rev-list', '--count', '@{upstream}..HEAD')
    unpushed = int(ahead) if code == 0 and ahead.isdigit() else None
    return changes, unpushed


def main(argv):
    list_path = os.path.join(HERE, LIST_NAME)
    try:
        if argv[:1] == ['set']:
            if len(argv) < 3:
                print('Usage: next_task.py set <name> <status>')
                return EXIT_PROBLEM
            # A status such as "in progress" may arrive as two arguments when it is not quoted.
            name, status = argv[1], ' '.join(argv[2:]).lower()
            old = task_set_status(list_path, name, status)
            print(f'{name}: {old} -> {status}')
            return EXIT_TAKEN

        allow_dirty = '--allow-dirty' in argv
        _, _, tasks = table_read(list_path)
        task, chain = task_get_next(tasks)
        if task is None:
            if tasks:
                print('No task to take: every task is done.')
            else:
                print(f'No task to take: {LIST_NAME} has no tasks.')
            return EXIT_NOTHING

        # A new task must start from committed and pushed work, so that its changes can be
        # reviewed and committed on their own. The owner may allow an exception explicitly.
        if task.status == 'todo' and not allow_dirty:
            changes, unpushed = git_get_state()
            if changes or unpushed:
                print(f'Not starting "{task.name}": the previous changes are not committed or pushed yet.')
                for line in changes:
                    print(f'  {line}')
                if unpushed:
                    print(f'  {unpushed} commit(s) not pushed')
                print('Stop and ask the owner to commit and push, or to allow starting anyway.')
                return EXIT_NOT_COMMITTED
            if unpushed is None:
                print('Note: the branch has no upstream, so unpushed commits were not checked.')
        file_path = os.path.join(HERE, *task.file.split('/'))
        print(f'Task: {task.name}')
        print(f'Status: {task.status}')
        print(f'File: {os.path.relpath(file_path, os.path.dirname(HERE))}'
              + ('' if os.path.isfile(file_path) else '  (this file does not exist)'))
        if task.status == STATUS_UNFINISHED:
            print('An earlier session did not finish this task: read its Notes before you continue.')
        if len(chain) > 1:
            print('Taken because of dependencies: ' + ' -> '.join(chain))
        return EXIT_TAKEN
    except ListProblem as problem:
        print(f'Problem: {problem}')
        return EXIT_PROBLEM


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
