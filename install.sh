#!/usr/bin/env bash
# TGetter installer for Linux.
#
# 1. Downloads uv (a fixed version, checked against its SHA-256) into .tools/uv.
# 2. uv installs Python and exactly the package versions locked in uv.lock (hashes checked)
#    into this folder: Python in .tools/python, packages in .venv. Nothing is installed
#    system-wide and no root rights are needed, so the folder stays portable.
# run.sh calls this automatically on the first start. Running it again repairs the installation.
set -euo pipefail
cd "$(dirname "$0")"

UV_VERSION="0.13.8"
SHA_X86_64="5acfd9177cfecf0bf87578f059728215ccc884388988f55f7a65041b57387d91"
SHA_AARCH64="74f2f5c6024d397481db228db8fc25eed420db192243f88438c118e7e013e585"

TOOLS="$PWD/.tools"
UV="$TOOLS/uv/uv"

if [ ! -x "$UV" ] || ! "$UV" --version 2>/dev/null | grep -q "$UV_VERSION"; then
    case "$(uname -m)" in
        x86_64|amd64)  ARCH=x86_64;  SHA="$SHA_X86_64" ;;
        aarch64|arm64) ARCH=aarch64; SHA="$SHA_AARCH64" ;;
        *) echo "Unsupported processor: $(uname -m)"; exit 1 ;;
    esac
    NAME="uv-$ARCH-unknown-linux-gnu.tar.gz"
    URL="https://github.com/astral-sh/uv/releases/download/$UV_VERSION/$NAME"
    mkdir -p "$TOOLS"
    echo "Downloading uv $UV_VERSION ($NAME)..."
    if command -v curl >/dev/null; then
        curl -fL --proto '=https' --tlsv1.2 -o "$TOOLS/$NAME" "$URL"
    else
        wget -O "$TOOLS/$NAME" "$URL"
    fi
    if ! echo "$SHA  $TOOLS/$NAME" | sha256sum -c --status; then
        rm -f "$TOOLS/$NAME"
        echo "The downloaded uv does not match its expected SHA-256 and was deleted."
        exit 1
    fi
    rm -rf "$TOOLS/uv"
    mkdir -p "$TOOLS/uv"
    tar -xzf "$TOOLS/$NAME" -C "$TOOLS/uv" --strip-components=1
    rm -f "$TOOLS/$NAME"
    echo "uv $UV_VERSION installed in .tools/uv (SHA-256 checked)."
fi

# Everything uv downloads stays in this folder.
export UV_PYTHON_INSTALL_DIR="$TOOLS/python"
export UV_CACHE_DIR="$TOOLS/cache"
export UV_PROJECT_ENVIRONMENT="$PWD/.venv"
export UV_PYTHON_PREFERENCE=only-managed
unset VIRTUAL_ENV

echo "Installing Python and the locked packages (uv sync --frozen)..."
if ! "$UV" sync --frozen --no-install-project; then
    echo "Installing the packages failed (see above). Check the internet connection and run install.sh again."
    exit 1
fi
echo
echo "Done. Start the app with ./run.sh"
