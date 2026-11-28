#!/usr/bin/env bash
set -euo pipefail
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
state_dir="${SENTRY_STATE_DIR:-$repo_root/.state}"
upstream="$state_dir/self-hosted"
expected="ed4000de385bcd8393f588b28bd320d512b2f165"
mkdir -p "$state_dir"
chmod 700 "$state_dir"
if [[ ! -d "$upstream/.git" ]]; then
  if [[ -e "$upstream" ]]; then
    echo "Refusing to overwrite non-Git path: $upstream" >&2
    exit 1
  fi
  git clone --quiet --depth 1 --branch 26.11.0 https://github.com/getsentry/self-hosted.git "$upstream"
fi
actual="$(git -C "$upstream" rev-parse HEAD)"
if [[ "$actual" != "$expected" ]]; then
  echo "Unexpected upstream revision: $actual (expected $expected)" >&2
  exit 1
fi
echo "$upstream"
