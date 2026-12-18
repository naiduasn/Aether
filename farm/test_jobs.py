"""Exercise the editor/worker boundary without a GPU, using synthetic receipts."""

import hashlib
import json
import secrets
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from .model import GIB, TOOLS
from .registry import Registry, app, digest
from .render import Cancelled, LogStream, fetch_inputs, production_cache, supervise
from .transfer import Refused, pull, push


def sha(value):
    return hashlib.sha256(value).hexdigest()


def caller(api, auth):
    """The worker and editor transfer contract, served in process."""

    def call(method, endpoint, upload=None, offset=0, download=None, data=None, headers=None):
        fields = dict(auth, **(headers or {}))
        if upload is not None:
            kwargs = {"content": upload.read_bytes()[offset:]}
        elif isinstance(data, bytes):
            kwargs = {"content": data}
        else:
            kwargs = {"json": data}
        response = api.request(method, endpoint, headers=fields, **kwargs)
        if download is not None and response.status_code in (200, 206):
            with download.open("ab" if response.status_code == 206 else "wb") as stream:
                stream.write(response.content)
            return response.status_code
        if response.status_code != 200:
            raise Refused(response.status_code, response.text)
        return response.json()

    return call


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
        self.spec = self.make_spec()
        self.job = self.submit()

    def make_spec(self, **overrides):
        return {
            "version": 2,
            "engine": "a" * 40,
            "operation": "preview",
            "project": "test.json",
            "worker": "mini",
            "frames": [1, 3],
            "width": 320,
            "samples": 1,
            "files": {"project/test.json": sha(self.project)},
            "outputs": [],
        } | overrides

    def enroll(self, name, **report):
        key = secrets.token_urlsafe(32)
        headers = {"Authorization": "Bearer " + key, "Library": "1"}
        self.report = {
            "version": 2,
            "arch": "arm64",
            "os_build": "test",
            "gpu": "test",
            "metal_error": None,
            "memory": 16 * GIB,
            "free": 10 * GIB,
            "power": "ac",
            "ac_only": True,
            "tools": {name: "test" for name in TOOLS["preview"] + TOOLS["production"]},
        } | report
        result = self.api.post(
            "/v1/heartbeat",
            json=self.report,
            headers=headers | {"Invitation": self.registry.invite(name)},
        )
        self.assertEqual(result.status_code, 200)
        return headers

    def beat(self, headers, **report):
        self.assertEqual(
            self.api.post("/v1/heartbeat", headers=headers, json=self.report | report).status_code,
            200,
        )

    def put(self, data, scope="/v1", headers=None, offset=0, length=None):
        return self.api.put(
            f"{scope}/blobs/{sha(data)}",
            content=data[offset:],
            headers=(headers or self.editor)
            | {"Upload-Offset": str(offset), "Upload-Length": str(length or len(data))},
        )

    def submit(self, spec=None, blobs=(None,), **policy):
        for data in blobs:
            self.assertEqual(self.put(data or self.project).status_code, 200)
        response = self.api.post(
            "/v1/jobs", headers=self.editor, json={"spec": spec or self.spec} | policy
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"]

    def claim(self, headers=None):
        return self.api.post("/v1/claim", headers=headers or self.worker).json()

    def state(self, job=None):
        return self.api.get("/v1/jobs/" + (job or self.job), headers=self.editor).json()

    def test_blender_jobs_need_an_opted_in_worker(self):
        data = b"print()"
        spec = self.make_spec(
            operation="blender",
            worker=None,
            project=None,
            frames=[],
            files={"blender/a.py": sha(data)},
            blender={"cwd": "", "args": ["-P", "a.py"]},
        )
        self.api.post(f"/v1/jobs/{self.job}/cancel", headers=self.editor)
        job = self.submit(spec, blobs=[data])
        self.assertIsNone(self.claim())
        tools = dict(self.report["tools"], blender="Blender 5")
        opted = self.enroll("gpu", tools=tools)
        self.assertEqual(self.claim(opted)["job"], job)

    def result(self, attempt, failures=None, movie=b"fixture", project_hash=None, spec=None):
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
        return {
            "farm.json": json.dumps(spec or self.spec).encode(),
            "receipt.json": json.dumps(receipt).encode(),
            "movie.mp4": movie,
            "timing.json": b'{"total": 1.0}',
            "attempt.json": json.dumps({"attempt": attempt}).encode(),
        }

    def publish(self, attempt, files, headers=None):
        scope = "/v1/work/" + attempt
        for data in files.values():
            self.put(data, scope, headers or self.worker)
        manifest = {n: {"sha256": sha(d), "size": len(d)} for n, d in files.items()}
        return self.api.post(
            scope + "/result", headers=headers or self.worker, json={"files": manifest}
        )

    def test_ownership(self):
        other = self.enroll("other")
        self.assertIsNone(self.claim(other))  # pinned to mini
        self.assertEqual(self.api.post("/v1/claim", headers=self.editor).status_code, 403)
        self.assertEqual(self.api.get("/v1/jobs", headers=self.worker).status_code, 403)
        work = self.claim()
        self.assertEqual((work["job"], work["worker"], work["spec"]), (self.job, "mini", self.spec))
        self.assertIsNone(self.claim(other))

    def test_one_publication_and_fenced_peers(self):
        other = self.enroll("other")
        attempt = self.claim()["attempt"]
        path = f"/v1/work/{attempt}/blobs/{sha(self.project)}"
        self.assertEqual(self.api.get(path, headers=other).status_code, 409)
        self.assertEqual(self.api.get(path, headers=self.worker).content, self.project)
        self.assertEqual(
            self.api.get(f"/v1/work/{attempt}/blobs/{sha(b'x')}", headers=self.worker).status_code,
            404,
        )
        data = self.result(attempt)
        self.assertEqual(self.publish(attempt, data, other).status_code, 409)
        with patch("farm.jobs.decode", side_effect=ValueError("unreadable video")):
            self.assertEqual(self.publish(attempt, data).status_code, 422)
        self.assertEqual(self.state()["state"], "running")
        with patch("farm.jobs.decode"):
            self.assertEqual(self.publish(attempt, data).status_code, 200)
            self.assertEqual(self.publish(attempt, data).status_code, 409)
        status = self.state()
        self.assertEqual(status["state"], "published")
        self.assertEqual(status["result"]["movie.mp4"]["sha256"], sha(b"fixture"))
        self.assertEqual([a["state"] for a in status["attempts"]], ["published"])

    def test_rejected_receipts_never_publish(self):
        attempt = self.claim()["attempt"]
        for data in (
            self.result(attempt, ["audio mismatch"]),
            self.result(attempt, movie=b"wrong"),
            self.result(attempt, project_hash="different"),
            self.result("b" * 32),
            self.result(attempt) | {"stems/a.wav": b"not requested"},
            self.result(attempt) | {"../escape": b"x"},
        ):
            with patch("farm.jobs.decode"):
                self.assertEqual(self.publish(attempt, data).status_code, 422)
        missing = {"movie.mp4": {"sha256": sha(b"never sent"), "size": 10}}
        response = self.api.post(
            f"/v1/work/{attempt}/result", headers=self.worker, json={"files": missing}
        )
        self.assertEqual(response.status_code, 422)
        self.api.post(f"/v1/work/{attempt}/failure", json={"error": "failed"}, headers=self.worker)
        self.assertEqual(self.state()["state"], "failed")

    @unittest.skipUnless(shutil.which("ffprobe"), "requires FFprobe")
    def test_matching_hash_cannot_publish_undecodable_bytes(self):
        attempt = self.claim()["attempt"]
        response = self.publish(attempt, self.result(attempt))
        self.assertEqual(response.status_code, 422)
        self.assertIn("ffprobe", response.json()["detail"])
        self.assertEqual(self.state()["state"], "running")

    def test_resources_and_revocation(self):
        self.beat(self.worker, power="battery")
        self.assertIsNone(self.claim())
        self.beat(self.worker)
        attempt = self.claim()["attempt"]
        self.registry.revoke("mini")
        self.assertEqual(self.publish(attempt, self.result(attempt)).status_code, 403)
        status = self.state()
        self.assertEqual(status["state"], "failed")
        self.assertEqual(status["attempts"][0]["state"], "expired")

    def test_late_result_after_reassignment(self):
        first = self.claim()["attempt"]
        self.assertEqual(
            self.api.post(f"/v1/work/{first}/renew", headers=self.worker).status_code, 200
        )
        later = time.time() + 1000
        with patch("time.time", return_value=later):
            self.assertEqual(self.state()["state"], "queued")
            self.beat(self.worker)
            second = self.claim()["attempt"]
        self.assertNotEqual(first, second)
        with patch("farm.jobs.decode"):
            self.assertEqual(self.publish(first, self.result(first)).status_code, 409)
            self.assertEqual(self.publish(second, self.result(second)).status_code, 200)
            self.assertEqual(self.publish(first, self.result(first)).status_code, 409)
        status = self.state()
        self.assertEqual(status["retries"], 0)
        self.assertEqual([a["state"] for a in status["attempts"]], ["expired", "published"])
        self.assertIn("lease expired", status["attempts"][0]["error"])

    def test_bounded_retries(self):
        for _ in range(2):
            attempt = self.claim()["attempt"]
            self.api.post(
                f"/v1/work/{attempt}/failure",
                json={"error": "GPU fault", "retry": True},
                headers=self.worker,
            )
        status = self.state()
        self.assertEqual(status["state"], "failed")
        self.assertEqual(len(status["attempts"]), 2)
        job = self.submit(retries=3)
        attempt = self.claim()["attempt"]
        self.api.post(
            f"/v1/work/{attempt}/failure", json={"error": "stale pin"}, headers=self.worker
        )
        self.assertEqual(self.state(job)["state"], "failed")  # not retryable
        self.assertEqual(
            self.api.post(
                "/v1/jobs", headers=self.editor, json={"spec": self.spec, "retries": 9}
            ).status_code,
            422,
        )

    def test_worker_restart_abandons_its_attempt(self):
        first = self.claim()["attempt"]
        # The worker process died. Its next start claims while the coordinator still holds
        # the old lease. That attempt can never publish.
        second = self.claim()["attempt"]
        self.assertNotEqual(first, second)
        with patch("farm.jobs.decode"):
            self.assertEqual(self.publish(first, self.result(first)).status_code, 409)
            self.assertEqual(self.publish(second, self.result(second)).status_code, 200)
        self.assertEqual([a["state"] for a in self.state()["attempts"]], ["abandoned", "published"])

    def test_cancellation_fences_queued_and_running(self):
        queued = self.submit()
        attempt = self.claim()["attempt"]
        self.assertEqual(
            self.api.post(f"/v1/jobs/{queued}/cancel", headers=self.editor).status_code, 200
        )
        self.assertEqual(
            self.api.post(f"/v1/jobs/{self.job}/cancel", headers=self.editor).status_code, 200
        )
        self.assertEqual(
            self.api.post(f"/v1/jobs/{self.job}/cancel", headers=self.editor).status_code, 409
        )
        self.assertEqual(
            self.api.post(f"/v1/work/{attempt}/renew", headers=self.worker).status_code, 409
        )
        with patch("farm.jobs.decode"):
            self.assertEqual(self.publish(attempt, self.result(attempt)).status_code, 409)
        self.assertIsNone(self.claim())
        for job in (queued, self.job):
            self.assertEqual(self.state(job)["state"], "cancelled")
            self.assertIsNone(self.state(job)["result"])

    def test_priority_order_persists(self):
        low = self.submit(priority=-5)
        high = self.submit(priority=10)
        later = self.submit(priority=10)
        self.assertEqual(
            self.api.post(
                f"/v1/jobs/{low}/priority", headers=self.editor, json={"priority": 50}
            ).status_code,
            200,
        )
        restarted = TestClient(app(self.registry))
        order = []
        for _ in range(4):
            work = restarted.post("/v1/claim", headers=self.worker).json()
            order.append(work["job"])
            restarted.post(
                f"/v1/work/{work['attempt']}/failure", headers=self.worker, json={"error": "x"}
            )
        restarted.close()
        self.assertEqual(order, [low, high, later, self.job])

    def test_battery_drains_without_spending_a_retry(self):
        laptop = self.enroll("laptop")
        job = self.submit(self.make_spec(worker=None))
        self.api.post(f"/v1/jobs/{self.job}/cancel", headers=self.editor)
        attempt = self.claim(laptop)["attempt"]
        self.beat(laptop, power="battery")
        self.assertEqual(
            self.api.post(f"/v1/work/{attempt}/renew", headers=laptop).status_code, 409
        )
        status = self.state(job)
        self.assertEqual((status["state"], status["retries"]), ("queued", 1))
        self.assertEqual(status["attempts"][0]["state"], "drained")
        self.assertIsNone(self.claim(laptop))
        self.assertEqual(self.claim()["job"], job)  # the AC-powered Mac picks it up

    def test_rejected_renewal_cannot_revive_drained_attempt(self):
        attempt = self.claim()["attempt"]
        path = f"/v1/work/{attempt}/renew"
        self.beat(self.worker, power="battery")
        self.assertEqual(self.api.post(path, headers=self.worker).status_code, 409)
        self.beat(self.worker, power="ac")
        self.assertEqual(self.api.post(path, headers=self.worker).status_code, 409)
        self.assertEqual(self.state()["attempts"][0]["state"], "drained")

    def test_coordinator_restart_keeps_attempt(self):
        attempt = self.claim()["attempt"]
        with sqlite3.connect(self.registry.path) as db:
            db.execute("UPDATE attempts SET deadline=?", (time.time() + 1,))
        restarted = TestClient(app(Registry(self.root)))
        self.addCleanup(restarted.close)
        with patch("farm.jobs.time.time", return_value=time.time() + 60):
            self.assertEqual(
                restarted.post(f"/v1/work/{attempt}/renew", headers=self.worker).status_code, 200
            )

    def test_logs_stream_and_resume(self):
        attempt = self.claim()["attempt"]
        path = f"/v1/work/{attempt}/log"
        post = lambda body, offset: self.api.post(
            path, content=body, headers=self.worker | {"Upload-Offset": str(offset)}
        )
        self.assertEqual(post(b"hello ", 0).json()["offset"], 6)
        self.assertEqual(post(b"hello world\n", 0).json()["offset"], 12)  # resent prefix
        self.assertEqual(post(b"gap", 20).status_code, 409)
        log = self.api.get(f"/v1/jobs/{self.job}/log?offset=6", headers=self.editor).json()
        self.assertEqual((log["text"], log["offset"], log["running"]), ("world\n", 12, True))
        self.assertEqual(
            self.api.get(f"/v1/jobs/{self.job}/log", headers=self.worker).status_code, 403
        )

    def test_resumable_upload_and_corruption(self):
        data = secrets.token_bytes(100_000)
        h = sha(data)
        self.assertEqual(
            self.api.post("/v1/blobs", headers=self.editor, json={h: len(data)}).json(), {h: 0}
        )
        partial = self.api.put(
            f"/v1/blobs/{h}",
            content=data[:40_000],
            headers=self.editor | {"Upload-Offset": "0", "Upload-Length": str(len(data))},
        )
        self.assertEqual(partial.json(), {"offset": 40_000})
        self.assertEqual(
            self.api.post("/v1/blobs", headers=self.editor, json={h: len(data)}).json(), {h: 40_000}
        )
        self.assertEqual(self.put(data, offset=10).status_code, 409)
        corrupt = data[:40_000] + b"x" * 60_000
        response = self.api.put(
            f"/v1/blobs/{h}",
            content=corrupt[40_000:],
            headers=self.editor | {"Upload-Offset": "40000", "Upload-Length": str(len(data))},
        )
        self.assertEqual(response.status_code, 422)
        self.assertFalse((self.root / "blobs" / h).exists())
        self.assertEqual(
            self.api.post("/v1/blobs", headers=self.editor, json={h: len(data)}).json(), {h: 0}
        )
        self.assertEqual(self.put(data).json(), {"offset": len(data)})
        self.assertEqual(
            self.api.post("/v1/blobs", headers=self.editor, json={h: len(data)}).json(), {}
        )
        ranged = self.api.get(f"/v1/blobs/{h}", headers=self.editor | {"Range": "bytes=99000-"})
        self.assertEqual((ranged.status_code, ranged.content), (206, data[99_000:]))
        self.assertEqual(self.api.get(f"/v1/blobs/{h}", headers=self.worker).status_code, 403)

    def test_push_and_pull_resume_and_reuse(self):
        call = caller(self.api, self.editor)
        folder = self.root / "editor"
        folder.mkdir()
        big = folder / "big.wav"
        big.write_bytes(secrets.token_bytes(300_000))
        small = folder / "small.json"
        small.write_bytes(self.project)
        files = {sha(big.read_bytes()): big, sha(self.project): small}
        # An interrupted earlier submission left 100 kB on the coordinator.
        self.put(big.read_bytes()[:100_000], length=300_000)
        self.api.put(
            f"/v1/blobs/{sha(big.read_bytes())}",
            content=big.read_bytes()[:100_000],
            headers=self.editor | {"Upload-Offset": "0", "Upload-Length": "300000"},
        )
        stats = push(call, "/v1", files)
        self.assertEqual(
            stats,
            {"bytes": 200_000, "resumed_from": 100_000, "discarded": 0, "files": 2, "reused": 1},
        )
        again = push(call, "/v1", files)
        self.assertEqual((again["bytes"], again["reused"]), (0, 2))
        target = folder / "copy.wav"
        part = folder / "copy.wav.part"
        part.write_bytes(big.read_bytes()[:123_456])
        self.assertEqual(
            pull(call, "/v1/blobs/" + sha(big.read_bytes()), sha(big.read_bytes()), target),
            300_000 - 123_456,
        )
        self.assertEqual(target.read_bytes(), big.read_bytes())
        part.write_bytes(b"corrupted prefix")
        target.unlink()
        self.assertEqual(
            pull(call, "/v1/blobs/" + sha(big.read_bytes()), sha(big.read_bytes()), target),
            300_000 - 16 + 300_000,
        )
        self.assertEqual(target.read_bytes(), big.read_bytes())
        changed = folder / "changed.json"
        changed.write_bytes(b"edited after hashing")
        with self.assertRaises(Refused):
            push(call, "/v1", {sha(b"original"): changed})

    @patch("farm.transfer.PAUSE", 0)
    def test_upload_reconciles_before_resending(self):
        payload = b"lost connection"
        h = sha(payload)
        path = self.root / "input"
        path.write_bytes(payload)
        offsets = []
        real = caller(self.api, self.editor)

        def interrupted(method, endpoint, **options):
            if method == "PUT":
                offsets.append(options["offset"])
                if len(offsets) == 1:
                    (self.root / "blobs/partial" / h).write_bytes(payload[:6])
                    raise BrokenPipeError()
            return real(method, endpoint, **options)

        push(interrupted, "/v1", {h: path})
        self.assertEqual(offsets, [0, 6])
        self.assertEqual((self.root / "blobs" / h).read_bytes(), payload)

    def test_recover_complete_unpublished_upload(self):
        payload = b"interrupted before rename"
        h = sha(payload)
        (self.root / "blobs/partial" / h).write_bytes(payload)
        path = self.root / "input"
        path.write_bytes(payload)
        stats = push(caller(self.api, self.editor), "/v1", {h: path})
        self.assertEqual(stats["bytes"], 0)
        self.assertEqual((self.root / "blobs" / h).read_bytes(), payload)

    @patch("farm.transfer.PAUSE", 0)
    def test_download_retries_from_latest_byte(self):
        payload = b"abcdefgh"
        target = self.root / "output"
        target.with_suffix(".part").write_bytes(payload[:2])
        ranges = []

        def interrupted(method, endpoint, *, download, headers):
            ranges.append(headers["Range"])
            with download.open("ab") as stream:
                if len(ranges) == 1:
                    stream.write(payload[2:5])
                    raise ConnectionResetError()
                stream.write(payload[5:])
            return 206

        self.assertEqual(pull(interrupted, "unused", sha(payload), target), 6)
        self.assertEqual(ranges, ["bytes=2-", "bytes=5-"])
        self.assertEqual(target.read_bytes(), payload)

    def test_sequence_keeps_each_shots_stems(self):
        from .render import stem_files

        out = self.root / "output"
        expected = {}
        for shot in ("shot-0000", "shot-0001"):
            folder = out / shot / "stems"
            folder.mkdir(parents=True)
            stem = folder / "stem-music.wav"
            stem.write_bytes(shot.encode())
            expected[f"stems/{shot}/stem-music.wav"] = stem
        self.assertEqual(stem_files(out), expected)

    def test_worker_input_cache(self):
        work = self.claim()
        call = caller(self.api, self.worker)
        cache = self.root / "scratch-cache"
        records = []
        for name in ("one", "two"):
            folder = self.root / name
            folder.mkdir()
            record = {}
            fetch_inputs(call, "/v1/work/" + work["attempt"], work["spec"], folder, cache, record)
            records.append(record["inputs"])
            self.assertEqual((folder / "inputs/project/test.json").read_bytes(), self.project)
            self.assertEqual(json.loads((folder / "inputs/job.json").read_text()), work["spec"])
        self.assertEqual(records[0], {"files": 1, "cached": 0, "bytes": len(self.project)})
        self.assertEqual(records[1], {"files": 1, "cached": 1, "bytes": 0})
        # A damaged cache entry is replaced, never used.
        (cache / "blobs" / sha(self.project)).unlink()
        (cache / "blobs" / sha(self.project)).write_bytes(b"damaged")
        folder = self.root / "three"
        folder.mkdir()
        record = {}
        fetch_inputs(call, "/v1/work/" + work["attempt"], work["spec"], folder, cache, record)
        self.assertEqual(record["inputs"]["cached"], 0)
        self.assertEqual((folder / "inputs/project/test.json").read_bytes(), self.project)

    def test_log_stream_client(self):
        work = self.claim()
        log = self.root / "render.log"
        stream = LogStream(caller(self.api, self.worker), "/v1/work/" + work["attempt"], log)
        stream.flush()  # nothing yet
        log.write_bytes(b"first\n")
        stream.flush()
        log.write_bytes(b"first\nsecond\n")
        stream.flush()
        text = self.api.get(f"/v1/jobs/{self.job}/log", headers=self.editor).json()["text"]
        self.assertEqual(text, "first\nsecond\n")

    def test_reject_untrusted_inputs(self):
        for name in ("../escape", "project/../../escape.json", "project/evil.py", "/absolute"):
            spec = self.make_spec(files={name: sha(self.project)})
            response = self.api.post("/v1/jobs", headers=self.editor, json={"spec": spec})
            self.assertEqual(response.status_code, 422, name)
        spec = self.make_spec(files={"project/test.json": sha(b"never uploaded")})
        self.assertEqual(
            self.api.post("/v1/jobs", headers=self.editor, json={"spec": spec}).status_code, 409
        )
        (self.root / "blobs" / sha(self.project)).write_bytes(b"bit rot")
        self.assertEqual(
            self.api.post("/v1/jobs", headers=self.editor, json={"spec": self.spec}).status_code,
            409,
        )
        self.assertEqual(
            self.api.post("/v1/blobs", headers=self.editor, json={sha(self.project): 1}).json(),
            {sha(self.project): 0},
        )
        self.put(self.project)
        self.assertEqual(self.put(b"changed", headers=self.worker).status_code, 403)
        self.assertEqual(
            self.api.post("/v1/jobs", headers=self.worker, json={"spec": self.spec}).status_code,
            403,
        )
        for bad in (
            {"outputs": ["exr"]},
            {"outputs": ["stems", "stems"]},
            {"version": 1, "worker": None},
        ):
            response = self.api.post(
                "/v1/jobs", headers=self.editor, json={"spec": self.make_spec(**bad)}
            )
            self.assertEqual(response.status_code, 422, bad)
        self.assertEqual(len(self.api.get("/v1/jobs", headers=self.editor).json()), 1)

    def test_old_worker_is_told_to_update(self):
        old = self.enroll("old", version=1)
        reasons = self.registry.workers("old")[0]["blocked"]["preview"]
        self.assertIn("W0.4 worker update", reasons[0])
        self.assertIsNone(self.claim(old))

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
            return self.api.post("/v1/jobs", json={"spec": spec | changes}, headers=self.editor)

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
        self.assertEqual(self.api.post("/v1/claim", headers=headers).json()["job"], job)
        attempt = self.state(job)["attempt"]
        proof = (
            Path(__file__).resolve().parents[1] / "examples/integration/proof/gpu/m2-confirm.json"
        )
        data = json.loads(proof.read_bytes())

        def send(report):
            files = {
                "farm.json": spec,
                "timing.json": {"total": 90},
                "comparison.json": report,
                "attempt.json": {"attempt": attempt},
            }
            return self.publish(
                attempt, {k: json.dumps(v).encode() for k, v in files.items()}, worker
            ).status_code

        self.assertEqual(send(data | {"matched_serial": False}), 422)
        self.assertEqual(send(data | {"summary": {}}), 422)
        for field, wrong in (("pixels", "0" * 64), ("reused", True), ("gpu_s", -1), ("frame", 1)):
            broken = json.loads(proof.read_bytes())
            broken["trials"][2]["chunks"][0]["rows"][0][field] = wrong
            self.assertEqual(send(broken), 422)
        self.assertEqual(send(data), 200)
        self.assertEqual(send(data), 409)
        self.assertEqual(self.api.get("/v1/jobs/" + job, headers=self.editor).status_code, 200)

        self.assertEqual(self.state(job)["cleanup"], {"state": "pending"})
        self.assertIsNone(self.claim(headers))
        cleanup = headers | {"Benchmark-Cleanup": "1"}
        task = self.claim(cleanup)
        self.assertEqual(task["cleanup"], sha(json.dumps(data).encode()))
        self.assertEqual(task["attempt"], attempt)
        self.assertEqual(self.claim(cleanup), task)
        url = "/v1/cleanup/" + attempt
        receipt = {"removed": 36, "bytes": 100, "missing": 0, "skipped": 0}
        self.assertEqual(self.api.post(url, headers=self.worker, json=receipt).status_code, 409)
        self.assertEqual(self.api.post(url, headers=headers, json={}).status_code, 422)
        self.assertEqual(self.api.post(url, headers=headers, json=receipt).status_code, 200)
        self.assertIsNone(self.claim(cleanup))
        self.assertEqual(self.state(job)["cleanup"], receipt | {"state": "complete"})
        self.assertEqual(self.state(job)["state"], "published")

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
            return self.api.post("/v1/jobs", json={"spec": spec | fields}, headers=self.editor)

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
        self.assertEqual(self.api.post("/v1/claim", headers=headers).json()["job"], job)
        film = {"operation": "benchmark-film", "frames": [0, 1440]}
        self.assertEqual(submit(**film, project="../bad").status_code, 422)
        self.assertEqual(submit(**film, project=job).status_code, 409)
        with self.registry.connect() as db:
            db.execute(
                "UPDATE jobs SET state='published',result=? WHERE id=?",
                (json.dumps({"comparison.json": {"sha256": sha(b"test")}}), job),
            )
        self.assertEqual(submit(**film, project=job, engine="b" * 40).status_code, 409)
        movie = submit(**film, project=job).json()["id"]
        self.assertIsNone(self.api.post("/v1/claim", headers=headers).json())
        self.put(b"test")
        film_claim = self.claim(worker | {"GPU-Benchmark-Film": "1"})
        self.assertEqual(film_claim["job"], movie)
        self.assertEqual(film_claim["spec"]["film_processes"], 4)
        self.assertEqual(film_claim["reference"], sha(b"test"))
        ref = f"/v1/work/{film_claim['attempt']}/blobs/{film_claim['reference']}"
        self.assertEqual(self.api.get(ref, headers=worker).content, b"test")
        self.assertEqual(submit(**film, project=job, film_processes=8).status_code, 409)
        with self.registry.connect() as db:
            db.execute(
                "UPDATE jobs SET spec=? WHERE id=?",
                (json.dumps(spec | {"operation": "benchmark-scale"}), job),
            )
        self.assertEqual(submit(**film, project=job, engine="b" * 40).status_code, 200)
        self.assertEqual(submit(**film, project=job, film_processes=8).status_code, 409)
        self.report["tools"]["gpu_benchmark_film_8"] = "1"
        self.api.post("/v1/heartbeat", headers=worker, json=self.report)
        self.assertEqual(submit(**film, project=job, film_processes=8).status_code, 200)
        self.assertEqual(submit(**film, project=job, film_processes=6).status_code, 422)


class Migration(unittest.TestCase):
    """A W0.2 coordinator directory upgrades in place without losing results."""

    def test_upgrade_preserves_w02_state(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            Registry(root)
            spec = {
                "version": 1,
                "worker": "mini",
                "engine": "a" * 40,
                "operation": "preview",
                "project": "p.json",
                "frames": [0, 2],
                "width": 320,
                "samples": 1,
                "files": {"project/p.json": sha(b"{}")},
            }

            def archive(path, files):
                with zipfile.ZipFile(path, "w") as z:
                    for name, data in files.items():
                        z.writestr(name, data)

            with sqlite3.connect(root / "workers.sqlite") as db:
                db.execute("""CREATE TABLE jobs(id TEXT PRIMARY KEY, worker TEXT, spec TEXT,
                    state TEXT, deadline REAL, input_hash TEXT, result_hash TEXT, error TEXT)""")
                for job, state in (
                    ("p" * 32, "published"),
                    ("q" * 32, "queued"),
                    ("r" * 32, "running"),
                    ("f" * 32, "failed"),
                ):
                    db.execute(
                        "INSERT INTO jobs(id,worker,spec,state) VALUES(?,?,?,?)",
                        (job, "mini", json.dumps(spec), state),
                    )
            inputs = {"job.json": json.dumps(spec), "project/p.json": b"{}"}
            archive(
                root / ("p" * 32 + ".result"), {"movie.mp4": b"m", "farm.json": json.dumps(spec)}
            )
            archive(root / ("q" * 32 + ".input"), inputs)
            archive(root / ("r" * 32 + ".input"), inputs)
            api = TestClient(app(Registry(root)))
            (root / "editor.sha256").write_text(digest("Bearer e"))
            rows = {
                r["id"][0]: r
                for r in api.get("/v1/jobs", headers={"Authorization": "Bearer e"}).json()
            }
            api.close()
            self.assertEqual(rows["p"]["state"], "published")
            self.assertEqual(rows["p"]["result"]["movie.mp4"]["sha256"], sha(b"m"))
            self.assertEqual(rows["q"]["state"], "queued")
            self.assertEqual(rows["r"]["state"], "queued")
            self.assertEqual(rows["f"]["state"], "failed")
            self.assertTrue((root / "blobs" / sha(b"{}")).is_file())
            self.assertTrue((root / ("p" * 32 + ".result")).is_file())
            # Running the upgrade again changes nothing.
            TestClient(app(Registry(root))).close()


class Supervision(unittest.TestCase):
    def test_cancel_stops_the_whole_process_group(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "render.log"
            stop = threading.Event()
            threading.Timer(0.5, stop.set).start()
            start = time.monotonic()
            with self.assertRaises(Cancelled):
                supervise(["/bin/sh", "-c", "sleep 29.7 & sleep 29.7"], folder, None, log, stop)
            self.assertLess(time.monotonic() - start, 10)
            self.assertNotIn(
                "sleep 29.7",
                subprocess.run(
                    ["ps", "-axo", "command"], check=False, capture_output=True, text=True
                ).stdout,
            )
            with self.assertRaises(subprocess.CalledProcessError):
                supervise(
                    ["/bin/sh", "-c", "echo out; exit 3"], folder, None, log, threading.Event()
                )
            self.assertIn("out", log.read_text())

    def test_retry_respects_surviving_range_writer(self):
        import fcntl

        from .render import wait_for_writer

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with (folder / ".lock").open("wb") as held:
                fcntl.flock(held, fcntl.LOCK_EX)
                stop = threading.Event()
                with self.assertRaises(TimeoutError):
                    wait_for_writer(folder, stop, timeout=0)
                stop.set()
                with self.assertRaises(Cancelled):
                    wait_for_writer(folder, stop)
            wait_for_writer(folder, threading.Event(), timeout=0)

    def test_production_cache_follows_renderer_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder)
            same, state = production_cache(cache, "j" * 32, "a" * 64)
            self.assertEqual(state, "fresh")
            same.mkdir(parents=True)
            (same / "render.json").write_text("{}")
            self.assertEqual(production_cache(cache, "j" * 32, "a" * 64), (same, "resumed"))
            other, state = production_cache(cache, "j" * 32, "b" * 64)
            self.assertEqual(state, "fresh")
            self.assertNotEqual(other, same)


if __name__ == "__main__":
    unittest.main()
