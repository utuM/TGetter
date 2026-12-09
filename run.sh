#!/usr/bin/env bash
# Starts the TGetter launcher. It checks Python, the packages, the app files and the release
# signature, offers updates, and starts the app. The first start installs everything first.
cd "$(dirname "$0")"
if [ ! -x .tools/uv/uv ] || [ ! -x .venv/bin/python ]; then
    echo "First start: installing uv, Python and the packages into this folder..."
    bash ./install.sh || exit 1
fi
export UV_PYTHON_INSTALL_DIR="$PWD/.tools/python"
export UV_CACHE_DIR="$PWD/.tools/cache"
export UV_PYTHON_PREFERENCE=only-managed
export TGC_UV="$PWD/.tools/uv/uv"
unset VIRTUAL_ENV
exec .tools/uv/uv run --no-project --python 3.13 tg_launcher.py "$@"
