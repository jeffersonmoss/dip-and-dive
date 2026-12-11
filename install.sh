#!/bin/bash
# Installs Dip'n'Dive on a Mac. Run it again to update or repair.
#   curl -fsSL https://raw.githubusercontent.com/jeffersonmoss/dip-and-dive/main/install.sh | bash
# Everything goes into "~/Library/Application Support/Dip and Dive" and "~/Dip and Dive". No administrator password is needed.
set -euo pipefail

main() {
  local app="$HOME/Library/Application Support/Dip and Dive" repo="jeffersonmoss/dip-and-dive" uv_version="0.13.14"
  local here src target sha
  if [ "$(uname -s)" != "Darwin" ]; then echo "This installer is for macOS. On Windows use install.ps1."; exit 1; fi
  if [ "$(id -u)" = 0 ]; then echo "Please run this without sudo."; exit 1; fi
  case "$(uname -m)" in
    arm64) target=aarch64-apple-darwin sha=698daab0890891db80485b6f400c1952b322c651f0a2a0213ce933da91e6a368 ;;
    *) target=x86_64-apple-darwin sha=6d070845aa31c6733cc1e6e1900ffbbbfbaad6069a5a52a6ce5f745f179c9c3b ;;
  esac
  work="$(mktemp -d "${TMPDIR:-/tmp}/dip-and-dive-install.XXXXXX")"
  trap 'rm -rf "$work"' EXIT

  echo; echo "Installing Dip'n'Dive"; echo
  here="$(cd "$(dirname "${BASH_SOURCE[0]:-/nonexistent}")" 2>/dev/null && pwd || true)"
  if [ -n "$here" ] && [ -f "$here/helper/run_helper.py" ] && [ -f "$here/extension/manifest.json" ]; then
    src="$here"
  else
    echo "  Downloading Dip'n'Dive..."
    curl -fsSL "https://github.com/$repo/archive/refs/heads/main.tar.gz" -o "$work/source.tar.gz"
    mkdir "$work/source"; tar -xzf "$work/source.tar.gz" -C "$work/source" --strip-components 1
    src="$work/source"
  fi

  mkdir -p "$app/bin"; chmod 700 "$app"
  if [ "$("$app/bin/uv" --version 2>/dev/null | cut -d' ' -f2)" != "$uv_version" ]; then
    curl -fsSL "https://github.com/astral-sh/uv/releases/download/$uv_version/uv-$target.tar.gz" -o "$work/uv.tar.gz"
    if [ "$(shasum -a 256 "$work/uv.tar.gz" | cut -d' ' -f1)" != "$sha" ]; then echo "The download was damaged. Please run this again."; exit 1; fi
    tar -xzf "$work/uv.tar.gz" -C "$work"; mv -f "$work/uv-$target/uv" "$app/bin/uv"
  fi
  export UV_NO_CONFIG=1 UV_PYTHON_INSTALL_DIR="$app/python" UV_CACHE_DIR="$app/cache" UV_PYTHON_PREFERENCE=only-managed
  echo "  Downloading Python and the tools it needs (about 200 MB)..."
  "$app/bin/uv" python install --quiet --no-bin 3.13
  if ! "$app/env/bin/python" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 13))' 2>/dev/null; then
    "$app/bin/uv" venv --quiet --clear --python 3.13 "$app/env"
  fi
  "$app/bin/uv" pip sync --quiet --require-hashes --only-binary :all: --python "$app/env/bin/python" "$src/helper/requirements.txt"
  rm -rf "$app/cache"
  PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 "$app/env/bin/python" "$src/installer/setup_app.py" "$src" "$app"
  echo; echo "Done."; echo
}

main "$@"
