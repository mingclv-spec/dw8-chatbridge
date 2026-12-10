#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
[[ "$(id -un)" == sa && "$PWD" == /home/sa/dw8-chatbridge ]] || { echo "Run as sa in /home/sa/dw8-chatbridge"; exit 1; }
# Ubuntu ships python3 without ensurepip unless python3-venv is installed, and
# installing that needs root. Fall back to a pip-less venv populated by the
# system pip (>= 22.3 supports --python), so staging installs without sudo.
if python3 -c 'import ensurepip' 2>/dev/null; then
  python3 -m venv .venv
  .venv/bin/pip install -r requirements.txt
else
  echo "ensurepip unavailable; creating venv without pip and using system pip"
  python3 -m venv --without-pip .venv
  python3 -m pip --python .venv/bin/python install -r requirements.txt
fi
mkdir -p ~/.config/chatbridge/knowledge ~/.local/share/chatbridge
if [[ ! -e ~/.config/chatbridge/staging.env ]]; then
  sed "s/^CHATBRIDGE_OPERATOR_TOKEN=$/CHATBRIDGE_OPERATOR_TOKEN=$(.venv/bin/python -c 'import secrets; print(secrets.token_hex(32))')/" deploy/staging.env.example > ~/.config/chatbridge/staging.env
fi
chmod 600 ~/.config/chatbridge/staging.env
.venv/bin/python -m unittest discover -s tests -v
echo "Tests passed. Review environment and service files before installing units manually."
