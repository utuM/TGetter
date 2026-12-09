# Project notes for agents

Architecture and file map: README.md, section "Project layout".
The window's modules are described in tgetter/webapp/__init__.py.

## Tasks
Run `.venv\Scripts\python tasks\next_task.py`. It prints the task to take and its file,
or why there is none. Work on that task only.
If it exits with code 3, the repository is not ready for a new task: show its output,
stop and wait. Use `--allow-dirty` only when the owner says so in this session.
Change statuses only with `next_task.py set <name> <status>`.
Start a task with `set <name> in progress`: it creates the branch `task/<name>` and switches to it.
Set `done` when every "Done when" item is met and all checks pass.
If you stop before that, leave the task `in progress` and write in the task file's Notes
what is done and what is left.

## Checks — IMPORTANT
1. After adding, changing or removing any project file, run
   `.venv\Scripts\python tools\update_manifest.py`
   and make sure its Added/Changed/Removed list holds only the files you meant to change.
   Without it, the app refuses to start, and the tests do not see new files,
   because they copy only the files listed in tgetter.sha256.
2. Then run each test; every one must exit with code 0:
   `.venv\Scripts\python tests\test_integrity.py`
   `.venv\Scripts\python tests\test_sessions.py`
   `.venv\Scripts\python tests\test_launcher.py`
   `.venv\Scripts\python tests\test_webapp.py`
   `.venv\Scripts\python tests\test_lint.py --strict`
3. Never change, skip or delete a test, and never add `# noqa` or `// lint-ignore`,
   to make a check pass.
4. If the same failure remains after three attempts, stop and describe it.

## Ask first
Stop, describe the proposal and wait for approval before you:
- add a module, a package or a dependency (pyproject.toml, uv.lock);
- change sessions.py, integrity.py, ed25519.py or any release code;
- remove any file or a set of files.

## Never
- Change anything in `.venv\`, `.tools\`, `data\`, `backups\`, `dist\` or `~/.tgetter/`.
- Run `tools\release.py keygen`, `sign` or `release`.
- Print session contents, API hashes or phone numbers.
- Run `git commit`, `git push` or anything else that changes git history; the owner commits.
