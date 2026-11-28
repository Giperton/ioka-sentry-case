#!/usr/bin/env bash
set -euo pipefail
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
state_dir="${SENTRY_STATE_DIR:-$repo_root/.state}"
if ! docker info >/dev/null 2>&1; then
  echo 'Docker daemon is unavailable to this user.' >&2
  exit 1
fi
if ! docker compose version >/dev/null 2>&1; then
  echo 'Docker Compose v2 is required.' >&2
  exit 1
fi
if ! grep -qm1 -w avx2 /proc/cpuinfo; then
  echo 'Sentry 26.11.0 ClickHouse requires AVX2; this CPU does not expose it.' >&2
  exit 1
fi
if (( $(nproc) < 4 )); then
  echo 'At least 4 CPUs are required for the feature-complete profile.' >&2
  exit 1
fi
memory_kb="$(awk '/MemTotal:/ { print $2 }' /proc/meminfo)"
swap_kb="$(awk '/SwapTotal:/ { print $2 }' /proc/meminfo)"
if (( memory_kb < 14000000 || swap_kb < 15000000 )); then
  echo 'Recommended minimum: 16 GB RAM and 16 GB swap (current host is below it).' >&2
  exit 1
fi
free_kb="$(df -Pk "$state_dir" | awk 'NR == 2 { print $4 }')"
if (( free_kb < 20971520 )); then
  echo 'At least 20 GiB free disk space is required.' >&2
  exit 1
fi
# Upstream external volumes have global sentry-* names. Refuse to adopt another installation.
if [[ ! -f "$state_dir/.installation-owned" ]] && docker volume ls --format '{{.Name}}' | grep -Eq '^sentry-(data|postgres|clickhouse|kafka|redis|seaweedfs)$'; then
  echo 'Existing Sentry volumes detected; refusing to reuse another installation.' >&2
  exit 1
fi
echo 'Preflight passed'
