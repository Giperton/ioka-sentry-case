#!/usr/bin/env python3
"""Four small incident drills. No connection to the Sentry installation."""
import errno
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def clickhouse():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        original = root / "original.part"
        backup = root / "backup.part"
        restored = root / "restored.part"
        backup.write_bytes(b"event_id,kind\n42,error\n")
        expected = hashlib.sha256(backup.read_bytes()).hexdigest()
        original.write_bytes(backup.read_bytes()[:-5])
        validator = """
import hashlib, json, sys
from pathlib import Path
data = Path(sys.argv[1]).read_bytes()
valid = hashlib.sha256(data).hexdigest() == sys.argv[2]
print(json.dumps({"checksum": "ok" if valid else "mismatch",
                  "event_42": b"42,error" in data}))
sys.exit(0 if valid else 1)
"""
        def start(path):
            return subprocess.run(
                [sys.executable, "-c", validator, str(path), expected],
                check=False, capture_output=True, text=True
            )
        for attempt in range(1, 4):
            probe = start(original)
            assert probe.returncode == 1 and json.loads(probe.stdout)["checksum"] == "mismatch"
            print(f"start {attempt}: exit=1, checksum mismatch")
        assert hashlib.sha256(backup.read_bytes()).hexdigest() == expected
        restored.write_bytes(backup.read_bytes())
        probe = start(restored)
        assert probe.returncode == 0 and json.loads(probe.stdout)["event_42"]
        assert original.read_bytes() != restored.read_bytes()
        print("recovery: exit=0, event 42 readable, original preserved")


def memory():
    child = """
import resource, sys
limit = 96 * 1024 * 1024
resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
size = int(sys.argv[1])
try:
    block = bytearray(size * 1024 * 1024)
except MemoryError:
    print("MemoryError under RLIMIT_AS", flush=True)
    sys.exit(42)
print("allocated", size, "MiB", flush=True)
"""
    high = subprocess.run([sys.executable, "-c", child, "160"], capture_output=True, text=True)
    assert high.returncode == 42 and "MemoryError" in high.stdout
    print("160 MiB request: exit=42, MemoryError under a 96 MiB process limit")
    with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]) as victim:
        victim.kill()
        assert victim.wait() == -signal.SIGKILL
    print("independent SIGKILL drill: shell exit=137; OOM attribution is not established")
    low = subprocess.run([sys.executable, "-c", child, "32"], check=True, capture_output=True, text=True)
    assert low.stdout.strip() == "allocated 32 MiB"
    print("recovery: 32 MiB request succeeded under the same limit")


def disk():
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "disk"
        target.mkdir()
        subprocess.run(["mount", "-t", "tmpfs", "-o", "size=8M,nr_inodes=128",
                        "ioka-lab", str(target)], check=True)
        try:
            rows = Path("/proc/self/mountinfo").read_text().splitlines()
            assert any(f" {target} " in row and " - tmpfs ioka-lab " in row for row in rows)
            capacity = os.statvfs(target)
            assert capacity.f_blocks * capacity.f_frsize <= 8 * 1024 * 1024
            block = bytes(1024 * 1024)
            with (target / "filler").open("wb", buffering=0) as filler:
                for _ in range(8):
                    assert filler.write(block) == len(block)
            try:
                (target / "event").write_bytes(b"event")
            except OSError as error:
                assert error.errno == errno.ENOSPC
            else:
                raise AssertionError("expected ENOSPC")
            print("write: ENOSPC on isolated 8 MiB tmpfs")
            (target / "filler").unlink()
            (target / "event").write_bytes(b"event")
            assert (target / "event").read_bytes() == b"event"
            print("recovery: filler removed, new write and read succeeded")
        finally:
            subprocess.run(["umount", str(target)], check=True)


def replay():
    state = {"segments": {}, "blocked": True}

    class Handler(BaseHTTPRequestHandler):
        def answer(self, status, data):
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())

        def do_POST(self):
            assert self.path == "/ingest"
            item = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["segments"][item["replay_id"]] = item["segment"]
            self.answer(202, {"accepted": True})

        def do_GET(self):
            path = urlsplit(self.path).path.strip("/").split("/")
            if len(path) != 2 or path[0] != "segment" or path[1] not in state["segments"]:
                self.answer(404, {"error": "missing segment"})
            elif state["blocked"]:
                self.answer(503, {"error": "segment store unavailable"})
            else:
                self.answer(200, {"segment": state["segments"][path[1]]})

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        base = f"http://127.0.0.1:{server.server_port}"
        def send(path, body=None):
            request = Request(base + path, data=json.dumps(body).encode() if body else None)
            try:
                with urlopen(request, timeout=3) as response:
                    return response.status, json.load(response)
            except HTTPError as error:
                with error:
                    return error.code, json.load(error)
        try:
            assert send("/ingest", {"replay_id": "demo-1", "segment": ["click", "error"]})[0] == 202
            status, payload = send("/segment/demo-1")
            assert status == 503 and payload["error"] == "segment store unavailable"
            print("ingest demo-1: HTTP 202; segment demo-1: HTTP 503")
            state["blocked"] = False
            assert send("/ingest", {"replay_id": "demo-2", "segment": ["click", "error"]})[0] == 202
            assert send("/segment/demo-2") == (200, {"segment": ["click", "error"]})
            assert send("/segment/demo-1")[0] == 200
            print("recovery: new and old segments HTTP 200; click and error in new segment")
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    drills = {"clickhouse": clickhouse, "memory": memory, "disk": disk, "replay": replay}
    if len(sys.argv) != 2 or sys.argv[1] not in drills:
        sys.exit("Usage: python3 incident-lab.py clickhouse|memory|disk|replay")
    drills[sys.argv[1]]()
