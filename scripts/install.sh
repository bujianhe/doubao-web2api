#!/usr/bin/env bash
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/bujianhe/doubao-web2api.git}"
TARGET="${1:-$HOME/doubao-web2api}"
EXTRAS="${EXTRAS:-watermark}"

if [ ! -d "$TARGET/.git" ]; then
  echo "==> cloning into $TARGET"
  git clone --depth 1 "$REPO_URL" "$TARGET"
fi

cd "$TARGET"
echo "==> creating venv"
python3 -m venv .venv
.venv/bin/pip install -U pip
echo "==> installing package (extras: ${EXTRAS:-none})"
if [ -n "$EXTRAS" ]; then
  .venv/bin/pip install -e ".[${EXTRAS}]"
else
  .venv/bin/pip install -e .
fi

CHROME_MAC="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
if ! command -v google-chrome >/dev/null 2>&1 && [ ! -x "$CHROME_MAC" ]; then
  echo "==> installing Playwright Chromium"
  .venv/bin/playwright install chromium
fi

cat <<EOF

Installed.

  cd $TARGET
  .venv/bin/doubao-web2api login
  .venv/bin/doubao-web2api serve
  open http://127.0.0.1:8787/ui/

EOF
