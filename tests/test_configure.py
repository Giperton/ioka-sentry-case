import importlib.util
import os
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "configure.py"
SPEC = importlib.util.spec_from_file_location("configure", SCRIPT)
configure = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(configure)


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.template = configure.parse_template(SCRIPT.parents[1] / ".env.example")

    def test_generated_secrets_are_distinct_and_non_default(self):
        first = configure.render(self.template, {})
        second = configure.render(self.template, {})
        a = dict(line.split("=", 1) for line in first.splitlines())
        b = dict(line.split("=", 1) for line in second.splitlines())
        self.assertGreaterEqual(len(a["LAUNCHPAD_RPC_SHARED_SECRET"]), 32)
        self.assertNotEqual(a["LAUNCHPAD_RPC_SHARED_SECRET"], b["LAUNCHPAD_RPC_SHARED_SECRET"])
        self.assertEqual(a["SENTRY_BIND"], "127.0.0.1:9000")

    def test_public_bind_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "127.0.0.1"):
            configure.render(self.template, {"SENTRY_BIND": "0.0.0.0:9000"})

    def test_weak_secret_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "at least 32"):
            configure.render(self.template, {"LAUNCHPAD_RPC_SHARED_SECRET": "supersecret"})

    def test_invalid_project_name_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "COMPOSE_PROJECT_NAME"):
            configure.render(self.template, {"COMPOSE_PROJECT_NAME": "Case Name\\nBAD=1"})

    def test_replay_disabling_profile_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Session Replay"):
            configure.render(self.template, {"COMPOSE_PROFILES": "errors-only"})

    def test_existing_config_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            (state / "self-hosted" / ".git").mkdir(parents=True)
            target = state / "self-hosted" / ".env.custom"
            target.write_text("SENTRY_BIND=127.0.0.1:9001\n")
            old = os.environ.get("SENTRY_STATE_DIR")
            try:
                os.environ["SENTRY_STATE_DIR"] = str(state)
                self.assertEqual(configure.main(), 0)
                self.assertEqual(target.read_text(), "SENTRY_BIND=127.0.0.1:9001\n")
                self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            finally:
                if old is None:
                    os.environ.pop("SENTRY_STATE_DIR", None)
                else:
                    os.environ["SENTRY_STATE_DIR"] = old


if __name__ == "__main__":
    unittest.main()
