#!/usr/bin/env python3
"""Validate the fully rendered, upstream Compose model without leaking its env."""
import json
import sys


def check(model: dict) -> None:
    services = model["services"]
    required = {"nginx", "web", "relay", "postgres", "kafka", "clickhouse", "snuba-api", "snuba-replays-consumer"}
    missing = required - services.keys()
    if missing:
        raise ValueError(f"missing required services: {', '.join(sorted(missing))}")
    for name, service in services.items():
        for port in service.get("ports", []):
            if name != "nginx" or port.get("host_ip") != "127.0.0.1":
                raise ValueError(f"unexpected host exposure in {name}")
    nginx_ports = services["nginx"].get("ports", [])
    if len(nginx_ports) != 1 or nginx_ports[0].get("target") != 80:
        raise ValueError("nginx must expose exactly one HTTP port")
    for name in ("web", "relay", "snuba-api"):
        image = services[name].get("image", "")
        if ":nightly" in image or ":latest" in image:
            raise ValueError(f"floating image tag in {name}")
    launchpad_secret = services["web"].get("environment", {}).get("LAUNCHPAD_RPC_SHARED_SECRET", "")
    if launchpad_secret in ("", "supersecret") or len(launchpad_secret) < 32:
        raise ValueError("insecure Launchpad secret")


if __name__ == "__main__":
    try:
        check(json.load(sys.stdin))
        print("Rendered Compose contract passed")
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"Compose contract failed: {exc}", file=sys.stderr)
        sys.exit(1)
