#!/usr/bin/env bash
# Fetch new Immich photos, create draft posts for new photos, rebuild the site,
# commit and push the generated site files plus src/posts, then send a desktop
# notification once the push succeeds.
# Extra arguments are passed to tools/sync_site.py (for example --no-drafts, --force, --no-push).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

notify() {
  local title="$1"
  local body="$2"
  if command -v notify-send >/dev/null 2>&1; then
    notify-send --app-name="Temeria" "$title" "$body" 2>/dev/null || true
  elif command -v kdialog >/dev/null 2>&1; then
    kdialog --title "$title" --passivepopup "$body" 6 2>/dev/null || true
  fi
}

log="$(mktemp)"
trap 'rm -f "$log"' EXIT

set +e
python3 tools/sync_site.py "$@" 2>&1 | tee "$log"
status=${PIPESTATUS[0]}
set -e

if [ "$status" -ne 0 ]; then
  notify "Temeria update failed" "Sync or build failed. Check the terminal output."
  exit "$status"
fi

if grep -q "git    pushed to origin/main" "$log"; then
  commit_msg="$(grep 'git    committed:' "$log" | tail -n 1 | sed 's/^git    committed: //')"
  notify "Temeria updated" "${commit_msg:-Changes pushed to GitHub.}"
elif grep -q "git    nothing new to publish" "$log"; then
  notify "Temeria is up to date" "Nothing new to publish."
fi
