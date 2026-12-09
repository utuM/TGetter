"""Picks the next task for an agent from tasks-list.md and changes task statuses in it.

The list is a Markdown table with the columns Task, Status and Depends on. The Task cell holds
either a link such as [proxy-support](proxy-support.md) or a plain name. Depends on holds the
names of other tasks separated by commas, or "-", or nothing.

Run:  python tasks/next_task.py                        prints the task to take, or why there is none
      python tasks/next_task.py --allow-dirty          the same, but allows uncommitted changes when a
                                                       new task is given out
      python tasks/next_task.py set <name> <status>    changes the status of one task

Before a new task (status todo) is given out, the repository must be ready for it: the current
branch is the default branch of origin (master or main), the working tree is clean, nothing is
left unpushed, and the branch is not behind its upstream as far as the last fetch knows. A task
that an earlier session left unfinished is given out on a dirty tree too, because the
uncommitted changes are its own. Uncommitted Markdown files in tasks/ (the list and the task
descriptions) never block a task: the owner adds tasks without a pull request of their own, and
git carries those changes over to the task's branch, so they are committed with that task.

Every task is done on its own branch, task/<name>. Setting a todo task to "in progress" while on
the default branch creates that branch and switches to it before the status is written, so the
status change and all the work of the task end up in the same pull request.

Exit codes: 0 when a task is printed or a status is changed, 1 when there is nothing to take,
2 when the list itself has a problem (a missing task, a cycle, an unknown status) or git cannot
be used, 3 when the repository is not ready for a new task."""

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
EXIT_NOT_READY = 3
# Used only when git does not know the default branch of origin, for example without a remote.
BASE_BRANCH_FALLBACK = 'main'
BRANCH_PREFIX = 'task/'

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
    """Rewrites the Status cell of one row and keeps every other byte of the file as it was.

    When a todo task is set to "in progress", its branch is created and checked out first. If git
    refuses, the status is left unchanged, so the list never claims a start that did not happen.
    Returns the old status and the name of the branch that was created, or None."""
    if status not in STATUSES:
        raise ListProblem(f'"{status}" is not a known status; the known ones are: {", ".join(STATUSES)}.')
    lines, newline, tasks = table_read(list_path)
    task = next((t for t in tasks if t.name == name), None)
    if task is None:
        raise ListProblem(f'There is no task called "{name}" in the list.')
    branch = None
    if task.status == 'todo' and status == STATUS_UNFINISHED:
        branch = git_switch_to_task_branch(name)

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
    return task.status, branch


def git_run(*args, strip=True):
    """Runs one git command in the project folder and returns its exit code and output.

    Pass strip=False when leading spaces matter, as in "git status --porcelain", where the first
    two columns of every line hold the status and may be spaces."""
    try:
        result = subprocess.run(['git', '-C', ROOT, *args], capture_output=True, text=True,
                                encoding='utf-8', errors='replace')
    except FileNotFoundError:
        raise ListProblem('git is not installed or not on PATH.')
    # On failure git explains the reason on stderr, so that text is returned instead.
    output = result.stdout if result.returncode == 0 else (result.stderr or result.stdout)
    return result.returncode, output.strip() if strip else output


def git_get_base_branch():
    """Returns the branch new tasks start from: the default branch of origin, as recorded by clone or
    by "git remote set-head origin --auto", or the fallback name when git does not know it."""
    code, ref = git_run('symbolic-ref', '--short', 'refs/remotes/origin/HEAD')
    if code == 0 and ref.startswith('origin/'):
        return ref[len('origin/'):]
    return BASE_BRANCH_FALLBACK


def git_get_branch():
    """Returns the name of the current branch, and fails when the folder is not a git repository."""
    code, _ = git_run('rev-parse', '--is-inside-work-tree')
    if code != 0:
        raise ListProblem('the project folder is not a git repository.')
    code, branch = git_run('symbolic-ref', '--short', 'HEAD')
    if code != 0:
        raise ListProblem('HEAD is detached; switch to a branch first.')
    return branch


def change_is_task_file(line):
    """Tells whether a line of "git status --porcelain" is about a Markdown file in tasks/."""
    path = line[3:]
    if ' -> ' in path:
        path = path.split(' -> ', 1)[1]
    path = path.strip().strip('"')
    return path.startswith('tasks/') and path.endswith('.md')


def git_get_state():
    """Returns the uncommitted changes as git status lines, split into the ones that block a new
    task and the ones in task files, and the number of commits the current branch is ahead of and
    behind its upstream.

    Both numbers are None when the branch has no upstream, because then there is nothing to compare
    the local commits with. "Behind" is only as fresh as the last fetch or pull."""
    _, status = git_run('status', '--porcelain', strip=False)
    lines = [line for line in status.split('\n') if line.strip()]
    changes = [line for line in lines if not change_is_task_file(line)]
    task_changes = [line for line in lines if change_is_task_file(line)]
    code, counts = git_run('rev-list', '--left-right', '--count', '@{upstream}...HEAD')
    parts = counts.split()
    if code != 0 or len(parts) != 2 or not all(part.isdigit() for part in parts):
        return changes, task_changes, None, None
    behind, ahead = int(parts[0]), int(parts[1])
    return changes, task_changes, ahead, behind


def git_switch_to_task_branch(name):
    """Creates the branch of a task from the default branch and switches to it.

    Nothing happens when the task's branch is already the current one, for example when a session
    sets the status again. Any other branch is refused, because the task must start from the
    default branch."""
    branch = BRANCH_PREFIX + name
    current = git_get_branch()
    if current == branch:
        return None
    base = git_get_base_branch()
    if current != base:
        raise ListProblem(f'a new task starts from {base}, but the current branch is {current}.')
    code, _ = git_run('check-ref-format', '--branch', branch)
    if code != 0:
        raise ListProblem(f'"{branch}" is not a valid branch name; rename the task.')
    code, _ = git_run('rev-parse', '--verify', '--quiet', 'refs/heads/' + branch)
    if code == 0:
        raise ListProblem(f'the branch {branch} already exists; delete or rename it first.')
    code, output = git_run('switch', '-c', branch)
    if code != 0:
        raise ListProblem(f'git could not create {branch}: {output}')
    return branch


def main(argv):
    list_path = os.path.join(HERE, LIST_NAME)
    try:
        if argv[:1] == ['set']:
            if len(argv) < 3:
                print('Usage: next_task.py set <name> <status>')
                return EXIT_PROBLEM
            # A status such as "in progress" may arrive as two arguments when it is not quoted.
            name, status = argv[1], ' '.join(argv[2:]).lower()
            old, branch = task_set_status(list_path, name, status)
            if branch:
                print(f'Created and switched to the branch {branch}.')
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

        # A new task must start from the default branch with all earlier work committed, pushed
        # and pulled, so that its branch holds only its own changes. Only uncommitted changes may
        # be allowed by the owner; the branch rules have no exception.
        branch = git_get_branch()
        if task.status == 'todo':
            changes, task_changes, ahead, behind = git_get_state()
            base = git_get_base_branch()
            reasons = []
            if branch != base:
                reasons.append(f'the current branch is {branch}; switch to {base} first')
            if changes and not allow_dirty:
                reasons.append('there are uncommitted changes:')
                reasons.extend('    ' + line for line in changes)
            if ahead:
                reasons.append(f'{ahead} commit(s) on {branch} are not pushed')
            if behind:
                reasons.append(f'{branch} is {behind} commit(s) behind its upstream; pull first')
            if reasons:
                print(f'Not starting "{task.name}":')
                for reason in reasons:
                    print(f'  {reason}')
                print('Stop and ask the owner to get the repository ready.')
                return EXIT_NOT_READY
            if ahead is None:
                print(f'Note: {branch} has no upstream, so unpushed and unpulled commits were not checked.')
            if task_changes:
                print('Note: these task files are not committed; they will move to the task branch:')
                for line in task_changes:
                    print(f'    {line}')
        file_path = os.path.join(HERE, *task.file.split('/'))
        print(f'Task: {task.name}')
        print(f'Status: {task.status}')
        print(f'File: {os.path.relpath(file_path, os.path.dirname(HERE))}'
              + ('' if os.path.isfile(file_path) else '  (this file does not exist)'))
        task_branch = BRANCH_PREFIX + task.name
        if task.status == STATUS_UNFINISHED:
            print('An earlier session did not finish this task: read its Notes before you continue.')
            if branch != task_branch:
                print(f'Warning: the task belongs on {task_branch}, but the current branch is {branch}.')
        else:
            print(f'Start it with: next_task.py set {task.name} in progress  (this creates {task_branch})')
        if len(chain) > 1:
            print('Taken because of dependencies: ' + ' -> '.join(chain))
        return EXIT_TAKEN
    except ListProblem as problem:
        print(f'Problem: {problem}')
        return EXIT_PROBLEM


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
