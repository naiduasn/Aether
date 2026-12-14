"""Exercise the editor/worker boundary without a GPU, using synthetic receipts."""

import hashlib
import io
import json
import secrets
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from .model import GIB, TOOLS
from .registry import Registry, app, digest


def sha(value):
    return hashlib.sha256(value).hexdigest()


def archive(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for name, value in files.items():
            z.writestr(name, value if isinstance(value, bytes) else json.dumps(value))
    return stream.getvalue()


class Jobs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.registry = Registry(self.root)
        self.api = TestClient(app(self.registry))
        self.addCleanup(self.api.close)
        self.editor = {"Authorization": "Bearer editor"}
        (self.root / "editor.sha256").write_text(digest("Bearer editor"))
        self.worker = self.enroll("mini")
        self.project = b'{"library":{"digest":"pin"},"fps":24,"duration_s":1}'
        self.spec = {
            "version": 1,
            "engine": "a" * 40,
            "operation": "preview",
            "project": "test.json",
            "worker": "mini",
            "frames": [1, 3],
            "width": 320,
            "samples": 1,
            "files": {"project/test.json": sha(self.project)},
        }
        self.source = archive({"job.json": self.spec, "project/test.json": self.project})
        self.job = self.upload("/v1/jobs", self.source, self.editor).json()["id"]
        self.path = "/v1/work/" + self.job
        self.fetch = "/v1/jobs/" + self.job

    def enroll(self, name):
        key = secrets.token_urlsafe(32)
        headers = {"Authorization": "Bearer " + key, "Library": "1"}
        self.report = {
            "version": 1,
            "arch": "arm64",
            "os_build": "test",
            "gpu": "test",
            "metal_error": None,
            "memory": 16 * GIB,
            "free": 10 * GIB,
            "power": "ac",
            "ac_only": True,
            "tools": {name: "test" for name in TOOLS["preview"]},
        }
        result = self.api.post(
            "/v1/heartbeat",
            json=self.report,
            headers=headers | {"Invitation": self.registry.invite(name)},
        )
        self.assertEqual(result.status_code, 200)
        return headers

    def upload(self, path, body, headers):
        return self.api.post(path, content=body, headers={"X-SHA256": sha(body)} | headers)

    def claim(self):
        return self.api.post("/v1/claim", headers=self.worker).json()

    def result(self, failures=None, movie=b"fixture", project_hash=None):
        receipt = {
            "project": {"sha256": project_hash or sha(self.project)},
            "engine": {"head": "a" * 40},
            "settings": {"width": 320, "height": 134, "frames": [1, 3], "samples": 1},
            "mp4": {"sha256": sha(b"fixture")},
            "decoded": {
                "failures": failures or [],
                "video": ["h264", 320, 134, 2, "yuv420p"],
                "audio": ["aac", 2, 48000, 4096],
                "audio_correlation": [1, 1],
                "max_pts_error": 0,
            },
        }
        return archive(
            {
                "farm.json": self.spec,
                "receipt.json": receipt,
                "movie.mp4": movie,
                "timing.json": {"total": 1.0},
            }
        )

    def test_ownership_and_exactly_one_publication(self):
        other = self.enroll("other")
        self.assertIsNone(self.api.post("/v1/claim", headers=other).json())
        self.assertEqual(self.api.post("/v1/claim", headers=self.editor).status_code, 403)
        self.assertEqual(self.api.get("/v1/jobs", headers=self.worker).status_code, 403)
        self.assertEqual(self.claim()["id"], self.job)
        self.assertIsNone(self.claim())
        self.assertEqual(self.api.get(self.path, headers=other).status_code, 409)
        self.assertEqual(self.api.get(self.path, headers=self.worker).content, self.source)
        self.assertEqual(self.api.get(self.fetch, headers=self.editor).status_code, 409)
        path = self.path + "/result"
        data = self.result()
        self.assertEqual(self.upload(path, data, other).status_code, 409)
        with patch("farm.jobs.decode", side_effect=ValueError("unreadable video")):
            self.assertEqual(self.upload(path, data, self.worker).status_code, 422)
            self.assertEqual(self.api.get(self.fetch, headers=self.editor).status_code, 409)
        with patch("farm.jobs.decode"):
            self.assertEqual(self.upload(path, data, self.worker).status_code, 200)
        self.assertEqual(self.upload(path, data, self.worker).status_code, 409)
        self.assertEqual(self.api.get(self.fetch, headers=self.editor).content, data)

    def test_rejected_receipts_never_publish(self):
        self.claim()
        for data in (
            self.result(["audio mismatch"]),
            self.result(movie=b"wrong"),
            self.result(project_hash="different"),
            b"bad zip",
        ):
            self.assertEqual(self.upload(self.path + "/result", data, self.worker).status_code, 422)
            self.assertEqual(self.api.get(self.fetch, headers=self.editor).status_code, 409)
        self.api.post(self.path + "/failure", json={"error": "failed"}, headers=self.worker)
        self.assertEqual(self.api.get("/v1/jobs", headers=self.editor).json()[0]["state"], "failed")

    @unittest.skipUnless(shutil.which("ffprobe"), "requires FFprobe")
    def test_matching_hash_cannot_publish_undecodable_bytes(self):
        self.claim()
        response = self.upload(self.path + "/result", self.result(), self.worker)
        self.assertEqual(response.status_code, 422)
        self.assertIn("ffprobe", response.json()["detail"])
        self.assertEqual(self.api.get(self.fetch, headers=self.editor).status_code, 409)

    def test_resources_and_revocation(self):
        self.api.post("/v1/heartbeat", headers=self.worker, json=self.report | {"power": "battery"})
        self.assertIsNone(self.claim())
        self.api.post("/v1/heartbeat", headers=self.worker, json=self.report)
        self.assertEqual(self.claim()["id"], self.job)
        self.registry.revoke("mini")
        self.assertEqual(
            self.upload(self.path + "/result", self.result(), self.worker).status_code, 403
        )
        self.assertEqual(self.api.get(self.fetch, headers=self.editor).status_code, 409)

    def test_lease_is_bounded(self):
        self.claim()
        self.assertEqual(self.api.post(self.path + "/renew", headers=self.worker).status_code, 200)
        with patch("farm.jobs.time.time", return_value=3000000000):
            self.assertEqual(
                self.upload(self.path + "/result", self.result(), self.worker).status_code, 409
            )
            self.assertEqual(
                self.api.get("/v1/jobs", headers=self.editor).json()[0]["state"], "failed"
            )

    def test_reject_untrusted_inputs(self):
        for name in ("../escape", "project/../../escape.json", "project/evil.py", "/absolute"):
            body = archive({"job.json": self.spec, name: self.project})
            self.assertEqual(self.upload("/v1/jobs", body, self.editor).status_code, 422)
        body = archive({"job.json": self.spec, "project/test.json": b"changed"})
        self.assertEqual(self.upload("/v1/jobs", body, self.editor).status_code, 422)
        self.assertEqual(self.upload("/v1/jobs", self.source, self.worker).status_code, 403)
        self.assertEqual(len(self.api.get("/v1/jobs", headers=self.editor).json()), 1)

    def test_fixed_benchmark_claim_and_result(self):
        spec = dict(
            self.spec,
            worker="gpu",
            operation="benchmark",
            files={},
            project=None,
            frames=[],
            width=1920,
            samples=2,
        )
        worker = self.enroll("gpu")

        def submit(**changes):
            return self.upload("/v1/jobs", archive({"job.json": spec | changes}), self.editor)

        self.assertEqual(submit().status_code, 409)
        for changes in (
            {"frames": [1, 3]},
            {"samples": 1},
            {"width": 320},
            {"command": "anything"},
        ):
            self.assertEqual(submit(**changes).status_code, 422)
        self.report["tools"] = {name: "ok" for name in TOOLS["production"]}
        self.report["tools"]["gpu_benchmark"] = "1"
        self.api.post("/v1/heartbeat", headers=worker, json=self.report)
        job = submit().json()["id"]
        self.assertIsNone(self.api.post("/v1/claim", headers=worker).json())
        headers = worker | {"GPU-Benchmark": "1"}
        self.api.post("/v1/heartbeat", headers=worker, json=self.report | {"free": GIB})
        self.assertIsNone(self.api.post("/v1/claim", headers=headers).json())
        self.api.post("/v1/heartbeat", headers=worker, json=self.report)
        self.assertEqual(self.api.post("/v1/claim", headers=headers).json()["id"], job)
        path = f"/v1/work/{job}/result"
        proof = (
            Path(__file__).resolve().parents[1] / "examples/integration/proof/gpu/m2-confirm.json"
        )
        data = json.loads(proof.read_bytes())

        def send(report):
            body = archive(
                {"farm.json": spec, "timing.json": {"total": 90}, "comparison.json": report}
            )
            return self.upload(path, body, worker).status_code

        self.assertEqual(send(data | {"matched_serial": False}), 422)
        self.assertEqual(send(data | {"summary": {}}), 422)
        for field, wrong in (("pixels", "0" * 64), ("reused", True), ("gpu_s", -1), ("frame", 1)):
            broken = json.loads(proof.read_bytes())
            broken["trials"][2]["chunks"][0]["rows"][0][field] = wrong
            self.assertEqual(send(broken), 422)
        self.assertEqual(send(data), 200)
        self.assertEqual(send(data), 409)
        self.assertEqual(self.api.get("/v1/jobs/" + job, headers=self.editor).status_code, 200)

    def test_long_benchmark_and_full_film_gates(self):
        worker = self.enroll("long")
        spec = dict(
            self.spec,
            worker="long",
            operation="benchmark-long",
            project=None,
            files={},
            frames=[],
            width=1920,
            samples=2,
        )

        def submit(**fields):
            return self.upload("/v1/jobs", archive({"job.json": spec | fields}), self.editor)

        self.report["tools"] = {name: "ok" for name in TOOLS["production"]}
        self.report["tools"].update(
            gpu_benchmark="1", gpu_benchmark_long="1", gpu_benchmark_film="1"
        )
        self.api.post("/v1/heartbeat", headers=worker, json=self.report)
        self.assertEqual(submit().status_code, 409)
        self.report["free"] = 80 * GIB
        self.api.post("/v1/heartbeat", headers=worker, json=self.report)
        job = submit().json()["id"]
        self.assertIsNone(
            self.api.post("/v1/claim", headers=worker | {"GPU-Benchmark": "1"}).json()
        )
        headers = worker | {"GPU-Benchmark-Long": "1"}
        self.assertEqual(self.api.post("/v1/claim", headers=headers).json()["id"], job)
        film = {"operation": "benchmark-film", "frames": [0, 1440]}
        self.assertEqual(submit(**film, project="../bad").status_code, 422)
        self.assertEqual(submit(**film, project=job).status_code, 409)
        with self.registry.connect() as db:
            db.execute("UPDATE jobs SET state='published' WHERE id=?", (job,))
        self.assertEqual(submit(**film, project=job, engine="b" * 40).status_code, 409)
        movie = submit(**film, project=job).json()["id"]
        self.assertIsNone(self.api.post("/v1/claim", headers=headers).json())
        self.assertEqual(
            self.api.post("/v1/claim", headers=worker | {"GPU-Benchmark-Film": "1"}).json()["id"],
            movie,
        )
