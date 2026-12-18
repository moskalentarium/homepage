#!/usr/bin/env bash
# Fetch new Immich photos, create draft posts for new photos, and rebuild the site.
# Extra arguments are passed to tools/sync_site.py (for example --no-drafts or --force).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
exec python3 tools/sync_site.py "$@"
