#!/bin/zsh
set -euo pipefail
umask 077
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
exec .venv/bin/python herd_view.py
