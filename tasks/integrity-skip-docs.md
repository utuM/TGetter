# Do not block start on changes to documentation files

## What
A change to README.md or .gitignore makes the app refuse to start ("Modified: README.md"),
although neither file is ever run. Keep these files in the signed file list, so releases and
updates still ship and check them, but stop the start-up check from reporting them.

This task is approved to change tglauncher/integrity.py, tests/test_integrity.py and
tests/test_launcher.py. Still show the plan and wait for approval before changing files.

## Done when
- tglauncher/integrity.py has one tuple naming the files the start-up check skips
  (README.md and .gitignore), with a comment that says why they are skipped.
- verify_integrity() does not report a skipped file as Modified or Missing; every other file is
  checked exactly as before, including unexpected modules in the packages.
- update_manifest.py still lists and hashes README.md and .gitignore, so they stay in the
  signed list.
- Release and update checks in tglauncher/release.py still reject an archive whose README.md
  differs from the signed list.
- test_integrity.py checks that a modified README.md and a modified .gitignore pass, and that a
  modified module is still detected.
- test_launcher.py checks that a release archive with a changed README.md is still rejected,
  unless such a check already exists.
- README.md says, where it describes the integrity check, that these two files are not checked
  at start-up and why.
- All checks in CLAUDE.md pass.

## Notes
Start-up check: tgetter_app.py and tglauncher/checks.py both call verify_integrity().
Release and update checks: tglauncher/release.py reads the manifest (around lines 128 and 144)
and must keep using every listed file.
