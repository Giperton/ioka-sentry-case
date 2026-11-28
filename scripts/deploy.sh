#!/usr/bin/env bash
set -euo pipefail
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
state_dir="${SENTRY_STATE_DIR:-$repo_root/.state}"
export SENTRY_STATE_DIR="$state_dir"
upstream="$("$repo_root/scripts/fetch_upstream.sh")"
python3 "$repo_root/scripts/configure.py"
"$repo_root/scripts/preflight.sh"
cd "$upstream"
docker compose --env-file .env --env-file .env.custom config --format json | python3 "$repo_root/scripts/check_compose.py"
# Mark the isolated state directory before the installer creates global volumes.
# This permits retry after an interrupted first install without adopting pre-existing volumes.
touch "$state_dir/.installation-owned"
chmod 600 "$state_dir/.installation-owned"
./install.sh --skip-user-creation --no-report-self-hosted-issues
docker compose --env-file .env --env-file .env.custom up -d --wait
bind="$(sed -n 's/^SENTRY_BIND=//p' .env.custom | tail -1)"
curl --fail --silent --show-error --max-time 15 "http://$bind/auth/login/" >/dev/null
echo "Sentry login page responds on http://$bind/"
echo "Create the initial admin: cd $upstream && docker compose --env-file .env --env-file .env.custom run --rm web createuser"
