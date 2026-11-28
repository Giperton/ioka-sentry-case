#!/usr/bin/env python3
"""Create a private, persistent .env.custom without exposing secrets in Git."""
import os
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = (
    "COMPOSE_PROJECT_NAME",
    "COMPOSE_PROFILES",
    "SENTRY_BIND",
    "SENTRY_EVENT_RETENTION_DAYS",
    "SENTRY_TASKWORKER_CONCURRENCY",
)


def parse_template(path: Path) -> dict[str, str]:
    result = {}
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator or key in result:
            raise ValueError(f"invalid or duplicate template key: {key}")
        result[key] = value
    return result


def render(template: dict[str, str], environ: dict[str, str]) -> str:
    values = {key: environ.get(key, template[key]) for key in FIELDS}
    if values["COMPOSE_PROFILES"] != "feature-complete":
        raise ValueError("COMPOSE_PROFILES must be feature-complete for Session Replay")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", values["COMPOSE_PROJECT_NAME"]):
        raise ValueError("invalid COMPOSE_PROJECT_NAME")
    if not values["SENTRY_BIND"].startswith("127.0.0.1:"):
        raise ValueError("SENTRY_BIND must use 127.0.0.1 for this local case")
    port = values["SENTRY_BIND"].partition(":")[2]
    if not port.isdigit() or not 1 <= int(port) <= 65535:
        raise ValueError("invalid SENTRY_BIND port")
    for key in ("SENTRY_EVENT_RETENTION_DAYS", "SENTRY_TASKWORKER_CONCURRENCY"):
        if not values[key].isdigit() or int(values[key]) < 1:
            raise ValueError(f"{key} must be a positive integer")
    secret = environ.get("LAUNCHPAD_RPC_SHARED_SECRET") or secrets.token_urlsafe(48)
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,}", secret):
        raise ValueError("LAUNCHPAD_RPC_SHARED_SECRET must be at least 32 safe characters")
    values["LAUNCHPAD_RPC_SHARED_SECRET"] = secret
    return "".join(f"{key}={value}\n" for key, value in values.items())


def main() -> int:
    state = Path(os.environ.get("SENTRY_STATE_DIR", ROOT / ".state")).resolve()
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(state, 0o700)
    upstream = state / "self-hosted"
    if not (upstream / ".git").is_dir():
        raise RuntimeError("run scripts/fetch_upstream.sh first")
    target = upstream / ".env.custom"
    if target.exists():
        if target.is_symlink() or not target.is_file():
            raise RuntimeError(".env.custom is not a regular file")
        os.chmod(target, 0o600)
        print("Existing private configuration retained")
        return 0
    content = render(parse_template(ROOT / ".env.example"), os.environ)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as file:
        file.write(content)
    print("Private configuration created with mode 0600")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"configuration failed: {exc}", file=sys.stderr)
        sys.exit(1)
