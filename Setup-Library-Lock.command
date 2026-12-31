#!/bin/zsh
set -euo pipefail
umask 077
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
echo 'Choose a separate library passphrase. Keep a copy securely away from this Mac.'
echo 'Do not reuse your login password or Saved recovery phrase. Input will be hidden.'
exec .venv/bin/python library_lock.py
