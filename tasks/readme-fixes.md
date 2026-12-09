# Fix README inaccuracies

## What
README.md disagrees with the code in a few places, and one paragraph is in the wrong section.
Bring it in line with the project as it is now. Change README.md only; no code changes.

## Done when
- Line 15 lists every package that uv installs from uv.lock, including pywebview
  (compare with the dependencies in pyproject.toml).
- Line 17 also names install.ps1, and says which script is for which system.
- The rows for `.sig` and `release-key.pub` in "Project layout" say that these files appear
  only after `tools\release.py keygen` or `sign`, and are not in a fresh checkout.
- The sentence about what test_launcher.py covers (now at line 193, inside the page preview
  paragraph) is moved into the paragraph about the tests that starts at line 189.
- `tools\update_manifest.py` lists only README.md as changed, and all checks in CLAUDE.md pass.

## Notes
README.md is in the integrity manifest, so the manifest must be updated after the change.
Keep the existing wrapping style of each paragraph you edit.

Status 2026-12-09 (agent): all README.md edits are done (items 1-4 met). `update_manifest.py`
lists only README.md as changed. test_integrity, test_sessions, test_launcher and test_webapp
pass. `test_lint.py --strict` failed only on tasks/tasks-list.md:4 (a link to
integrity-skip-docs.md, which did not exist yet). Once that file was added, all five checks passed
and the task was set to done.
