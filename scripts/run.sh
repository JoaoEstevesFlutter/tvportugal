#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

# Compile Portuguese translation locally if msgfmt is available.
if command -v msgfmt >/dev/null 2>&1 && [ -f po/pt.po ]; then
    mkdir -p build-locale/pt/LC_MESSAGES
    msgfmt -o build-locale/pt/LC_MESSAGES/tv-portugal.mo po/pt.po
fi

export TV_PORTUGAL_DEBUG="${TV_PORTUGAL_DEBUG:-1}"
exec python3 -m tv_portugal "$@"
