#!/bin/zsh
set -euo pipefail
umask 077
cd "${0:A:h}"
exec .venv/bin/python builtin_auth.py
