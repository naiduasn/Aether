"""Coordinator policy and enrollment tests. No GPU or network required."""

import json
import os
import platform
import secrets
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from fastapi.testclient import TestClient

from .__main__ import package, prerequisites
from .model import GIB, STALE, TOOLS
from .registry import Registry, app


class FarmTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.registry = Registry(self.root)
        self.client = TestClient(app(self.registry))
        self.addCleanup(self.client.close)
        self.invite = self.registry.invite("test")
        self.key = secrets.token_urlsafe(32)
        self.report = {
            "version": 2,
            "gpu": "test GPU",
            "arch": "arm64",
            "os_build": "test",
            "metal_error": None,
            "free": 10 * GIB,
            "memory": 16 * GIB,
            "power": "ac",
            "ac_only": True,
            "tools": {t: "ok" for profile in TOOLS.values() for t in profile},
        }

    def beat(self, key=None, invitation=None, **overrides):
        headers = {"Authorization": "Bearer " + (key or self.key)}
        if invitation:
            headers["Invitation"] = invitation
        return self.client.post("/v1/heartbeat", headers=headers, json=self.report | overrides)

    def test_enroll_restart_expire_reconnect_revoke(self):
        self.assertEqual(self.registry.workers()[0]["state"], "invited")
        with patch("farm.registry.time.time", return_value=100):
            self.assertEqual(self.beat(invitation=self.invite).json()["state"], "online")
            self.assertEqual(self.beat(invitation=self.invite).status_code, 200)
        registry = Registry(self.root)
        with patch("farm.registry.time.time", return_value=100 + STALE):
            self.assertEqual(registry.workers()[0]["blocked"]["preview"], ["offline"])
            self.assertEqual(self.beat().json()["state"], "online")
        registry.revoke("test")
        self.assertEqual(self.beat(invitation=self.invite).status_code, 403)
        self.assertEqual(registry.workers()[0]["blocked"]["production"], ["revoked"])

    def test_one_use_and_no_public_admin(self):
        self.assertEqual(self.beat().status_code, 403)
        self.assertEqual(self.beat(invitation=self.invite).status_code, 200)
        self.assertEqual(self.beat(secrets.token_urlsafe(32), self.invite).status_code, 403)
        self.assertEqual(self.client.get("/workers").status_code, 404)
        data = json.dumps(self.registry.workers())
        for secret in (self.invite, self.key):
            self.assertNotIn(secret, data)
            self.assertNotIn(secret.encode(), self.registry.path.read_bytes())

    def test_existing_identity_cannot_consume_another_invitation(self):
        self.beat(invitation=self.invite)
        second = self.registry.invite("second")
        self.assertEqual(self.beat(invitation=second).json()["name"], "test")
        self.registry.revoke("test")
        self.assertEqual(self.beat(invitation=second).status_code, 403)
        self.assertEqual(self.beat(secrets.token_urlsafe(32), second).json()["name"], "second")

    def test_invalid_report_does_not_consume_invitation(self):
        for override in ({"free": -1}, {"version": 3}, {"state": "online"}, {"memory": "16"}):
            self.assertEqual(self.beat(invitation=self.invite, **override).status_code, 422)
        self.assertEqual(self.registry.workers()[0]["state"], "invited")
        self.registry.revoke("test")
        self.assertEqual(self.beat(invitation=self.invite).status_code, 403)

    def test_disk_and_memory(self):
        self.beat(invitation=self.invite)
        self.assertEqual(
            self.registry.workers("test", 10 * GIB, 16 * GIB)[0]["blocked"]["production"], []
        )
        reasons = self.registry.workers("test", 11 * GIB, 17 * GIB)[0]["blocked"]["production"]
        self.assertIn("free disk", reasons[0])
        self.assertIn("physical memory", reasons[1])

    def test_power_and_compute_fail_closed(self):
        for source in ("unknown", "battery"):
            result = self.beat(invitation=self.invite, power=source).json()
            for reasons in result["blocked"].values():
                self.assertIn("AC power", reasons[0])
        self.assertEqual(self.beat(ac_only=False, power="battery").json()["blocked"]["preview"], [])
        result = self.beat(gpu=None, metal_error="readback mismatch").json()
        for reasons in result["blocked"].values():
            self.assertEqual(reasons, ["readback mismatch"])

    def test_independent_profiles(self):
        for profile, other in (("preview", "production"), ("production", "preview")):
            tools = {t: "1" for t in TOOLS[profile]}
            result = self.beat(invitation=self.invite, tools=tools).json()["blocked"]
            self.assertEqual(result[profile], [])
            self.assertTrue(result[other])

    def test_standalone_setup_tracks_main(self):
        script = self.root / "Prepare-Aether-Worker.command"
        prerequisites(script)
        with self.assertRaises(FileExistsError):
            prerequisites(script)
        self.assertIn("refs/heads/main", script.read_text())
        self.assertNotIn(self.invite, script.read_text())
        self.assertEqual(script.stat().st_mode & 0o777, 0o700)
        subprocess.run(["zsh", "-n", script], check=True)

    @unittest.skipUnless(
        platform.system() == "Darwin" and platform.machine() == "arm64", "Mac worker"
    )
    def test_refresh_follows_main_and_preserves_edits(self):
        script = Path(__file__).with_name("Prepare-Aether-Worker.command").resolve()
        origin = self.root / "origin"
        worker = self.root / "worker"

        def git(*args):
            return subprocess.check_output(
                ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args],
                cwd=self.root,
                text=True,
            ).strip()

        git("init", "-q", "-b", "main", origin)
        (origin / "source").write_text("one")
        git("-C", origin, "add", "source")
        git("-C", origin, "commit", "-qm", "initial")
        git("clone", "-q", origin, worker)
        env = dict(
            os.environ,
            AETHER_ENGINE=str(worker),
            GIT_CONFIG_COUNT="1",
            GIT_CONFIG_KEY_0=f"url.{origin.as_uri()}.insteadOf",
            GIT_CONFIG_VALUE_0="https://github.com/naiduasn/Aether.git",
        )
        cmd = ["zsh", script, "--refresh-engine"]
        (origin / "source").write_text("two")
        git("-C", origin, "commit", "-qam", "update")
        (worker / "source").write_text("local edit")
        result = subprocess.run(cmd, check=False, env=env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Preserved local changes", result.stderr)
        self.assertEqual((worker / "source").read_text(), "local edit")
        git("-C", worker, "restore", "source")
        subprocess.run(cmd, env=env, capture_output=True, check=True)
        self.assertEqual((worker / "source").read_text(), "two")

    def test_package_contents(self):
        (self.root / "coordinator.pem").write_text("public")
        out = self.root / "test.zip"
        package(self.root, self.registry, {"host": "mini.local", "port": 8443}, "studio", out)
        with ZipFile(out) as archive:
            names = {name.removeprefix("Aether-studio/") for name in archive.namelist()}
            self.assertEqual(
                names,
                {
                    "coordinator.pem",
                    "worker.json",
                    "Setup-And-Start.command",
                    "Start-Worker.command",
                    "Start-Render-Worker.command",
                    "Prepare-Aether-Worker.command",
                    "farm/__init__.py",
                    "farm/worker.py",
                    "farm/upgrade.py",
                    "farm/probe.py",
                    "farm/probe.mm",
                    "farm/transfer.py",
                    "farm/render.py",
                },
            )
            self.assertTrue(
                archive.getinfo("Aether-studio/Start-Worker.command").external_attr >> 16 & 0o100
            )
            config = json.loads(archive.read("Aether-studio/worker.json"))
        self.assertEqual(self.beat(invitation=config["invitation"]).json()["name"], "studio")

    def test_upgrade_request_is_local_and_acknowledged_by_target(self):
        self.beat(invitation=self.invite)
        target = "a" * 40
        with self.assertRaises(ValueError):
            self.registry.request_upgrade("test", target)
        self.beat(tools={"worker_revision": "bundled"})
        self.registry.request_upgrade("test", target)
        pending = self.beat(tools={"worker_revision": "bundled"}).json()["upgrade"]
        self.assertEqual(pending["revision"], target)
        self.assertEqual(self.beat(tools={"worker_revision": "b" * 40}).json()["upgrade"], pending)
        self.assertNotIn("upgrade", self.beat(tools={"worker_revision": target}).json())
        self.assertEqual(self.client.post("/v1/upgrade").status_code, 404)

    def test_stage_and_activate_preserve_registration(self):
        from . import upgrade

        root = self.root / "worker"
        root.mkdir()
        (root / "device.key").write_text("original")
        engine = self.root / "engine"
        engine.mkdir()
        git = lambda *a: subprocess.check_output(["git", "-C", engine, *a], text=True).strip()
        git("init", "-q", "-b", "main")
        src = Path(__file__).resolve().parent
        (engine / "farm").mkdir()
        for name in (*upgrade.MODULES, "Prepare-Aether-Worker.command"):
            (engine / "farm" / name).write_bytes((src / name).read_bytes())
        git("add", "farm")
        git(
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "fixture",
        )
        revision = git("rev-parse", "HEAD")
        git(
            "config",
            "url." + engine.as_uri() + ".insteadOf",
            "https://github.com/naiduasn/Aether.git",
        )
        (engine / "farm/worker.py").write_text("invalid local copy")
        with self.assertRaises(ValueError):
            upgrade.stage(root, engine, "../bad")
        with self.assertRaisesRegex(ValueError, "main moved"):
            upgrade.stage(root, engine, "a" * 40)
        staged = upgrade.stage(root, engine, revision)
        self.assertFalse((root / upgrade.ACTIVE).exists())
        self.assertEqual((staged / "farm/worker.py").read_bytes(), (src / "worker.py").read_bytes())
        self.assertFalse((staged / "device.key").exists())
        upgrade.activate(root, revision)
        self.assertEqual((root / upgrade.ACTIVE).read_text(), revision)
        self.assertEqual((root / "device.key").read_text(), "original")

    def test_worker_waits_for_job_before_upgrade(self):
        from unittest.mock import Mock

        from . import worker

        args = Mock(engine=self.root, scratch=self.root, registration=self.root, once=False)
        static = {"tools": {"worker_revision": "bundled"}, "gpu": "test"}
        status = {"name": "test", "state": "online", "blocked": {}}
        newer = status | {"upgrade": {"revision": "a" * 40, "request_id": "test"}}
        pool, call = Mock(), Mock(return_value={"attempt": "a" * 32})
        future = pool.submit.return_value
        future.done.return_value = False
        future.result.return_value = True

        def stage(*_):
            future.result.assert_called_once()
            self.assertEqual(call.call_args.args, ("POST", "/v1/work/" + "a" * 32 + "/renew"))
            raise SystemExit

        with (
            patch.object(worker, "report", return_value={}),
            patch.object(worker, "send", side_effect=[status, newer, newer]),
            patch.object(worker, "wait", side_effect=[Mock(done=False), Mock(done=True)]),
            patch.object(worker.upgrade, "stage", side_effect=stage) as update,
            self.assertRaises(SystemExit),
        ):
            worker.poll(args, {}, None, "test", static, call, pool)
        update.assert_called_once_with(self.root, self.root, "a" * 40)
