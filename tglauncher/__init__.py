"""TGetter launcher: checks the installation (Python, packages, file integrity, release
signature), installs signed updates from GitHub Releases with a backup first, and starts the app.

Only the Python standard library (and Tk) is used here, so the launcher keeps working when the
app's own packages are missing or broken and can repair them."""
