"""Planning, retry, resume and audit checks. All but --plan require build/core."""

import contextlib
import errno
import fcntl
import io
import json
import os
import signal
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import core

from . import recovery

# One frame before the Motion/World join, then two with an outgoing witness.
SPAN = ("431", "434")
ROWS = [
    (431, "motion", False),
    (432, "motion", True),
    (432, "world", False),
    (433, "motion", True),
    (433, "world", False),
]
MODULE = [sys.executable, "-m", "examples.integration.recovery"]


def cli(*args):
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with (
        patch.object(sys, "argv", ["recovery", *map(str, args)]),
        contextlib.redirect_stdout(out),
        contextlib.redirect_stderr(err),
    ):
        try:
            recovery.main()
        except SystemExit as exc:
            code = exc.code
    return (
        code,
        [json.loads(line) for line in out.getvalue().splitlines()],
        err.getvalue(),
    )


class Plan(unittest.TestCase):
    def test_plan(self):
        for bounds, incoming, witnesses in (
            ((), 1440, 40),
            (("--range", *SPAN), 3, 2),
            (("--range", "455", "457"), 2, 1),
            (("--range", "1032", "1440"), 408, 0),
        ):
            done = subprocess.run(
                [*MODULE, "--plan", *bounds], capture_output=True, check=True
            )
            job = json.loads(done.stdout)
            self.assertEqual((job["incoming"], job["witnesses"]), (incoming, witnesses))
            self.assertEqual(list(job["parts"]), ["motion", "world", "atmosphere"])

    def test_timeout_bounds(self):
        for value in ("0", "-1", "nan", "inf", "1e999", "3601", "bad"):
            code, _, _ = cli("--plan", "--renderer-timeout-seconds", value)
            self.assertEqual(code, 2, value)

    def test_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            for args in (
                ("--plan", "--range", "3", "3"),
                ("--plan", "--range", "0", "1441"),
                ("--plan", "--range", "-1", "2"),
                (out, "--spp", "1"),
                (out, "--range", *SPAN),
                ("--range", *SPAN, "--spp", "1"),
            ):
                self.assertEqual(cli(*args)[0], 2, args)
            self.assertFalse(out.exists())


@unittest.skipUnless(core.HOST.exists(), "make build/core first")
class Recovery(unittest.TestCase):
    """Fake only the GPU dispatch. EXR commit, cache reuse and audit stay real."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "cache"
        self.real = core.recover
        self.calls = []
        self.native = check_output = subprocess.check_output
        self.identity = identity = check_output([core.HOST, "--identity"])

        def dispatch(command, *args, **kwargs):
            if command[0] != core.HOST or command[-1] == "--identity":
                return check_output(command, *args, **kwargs)
            w, h, frame = struct.unpack_from("<3I", kwargs["input"])
            return identity + struct.pack("<f", frame / 1000) * (w * h * 3)

        fake = patch.object(subprocess, "check_output", dispatch)
        fake.start()
        self.addCleanup(fake.stop)

    def go(self, *args, fail=lambda key, n: None, bounds=SPAN):
        def recover(output, key, *rest, **kwargs):
            self.calls.append((key["frame"], key["part"]))
            error = fail(key, self.calls.count(self.calls[-1]))
            if error:
                raise error
            return self.real(output, key, *rest, **kwargs)

        self.calls.clear()
        with patch.object(core, "recover", recover):
            return cli(self.out, "--range", *bounds, "--spp", "1", *args)

    def ready(self):
        lines = (self.out / "ready.jsonl").read_bytes().splitlines()
        return [json.loads(line) for line in lines]

    def assert_ready(self, rows):
        shape = [(r["frame"], r["provenance"]["part"], r["witness"]) for r in rows]
        self.assertEqual(shape, ROWS)

    def files(self):
        return {p: p.read_bytes() for p in self.out.rglob("*") if p.is_file()}

    @staticmethod
    def broken(frame, part="world", times=99):
        def fail(key, attempt):
            if (key["frame"], key["part"]) == (frame, part) and attempt <= times:
                return subprocess.CalledProcessError(1, "core")

        return fail

    def stall(self, calls, *args, bounds=SPAN, retries=1):
        """Replace only numbered native calls with a child ignoring stdin."""
        dispatch = subprocess.check_output
        seen, children = [], []
        popen = subprocess.Popen

        def start(*args, **kwargs):
            child = popen(*args, **kwargs)
            children.append(child)
            return child

        def inject(command, **kwargs):
            if command[0] == core.HOST:
                seen.append(command[-1])
                if len(seen) in calls:
                    self.assertEqual(kwargs.get("timeout"), 0.25)
                    # A finite sleep also bounds a regression in the driver.
                    with patch.object(subprocess, "Popen", start):
                        return self.native(
                            [sys.executable, "-c", "import time; time.sleep(5)", *command],
                            **kwargs,
                        )
                if command[-1] == "--identity":
                    return self.identity.decode() if kwargs.get("text") else self.identity
            return dispatch(command, **kwargs)

        with patch.object(subprocess, "check_output", inject):
            result = self.go(
                "--renderer-timeout-seconds", "0.25", "--retries", str(retries),
                *args, bounds=bounds,
            )
        self.assertEqual(len(children), len(calls))
        for child in children:
            self.assertEqual(child.returncode, -signal.SIGKILL)
            with self.assertRaises(ChildProcessError):
                os.waitpid(child.pid, os.WNOHANG)
        return result

    def test_timeout_at_join(self):
        # Setup, stream identity, 431, Motion 432, World 432. A retry
        # re-probes identity, then reuses both committed EXRs.
        code, rows, err = self.stall({5, 7})
        self.assertEqual(code, 2, err)
        self.assertIn("frame 432 render world", err)
        self.assertIn("repeat the same command", err)
        self.assertEqual([r["frame"] for r in rows], [431])
        self.assertFalse((self.out / "ready.jsonl").exists())
        self.assertEqual(len(list(self.out.glob("*/frame.json"))), 2)
        code, rows, err = self.go()
        self.assertEqual(code, 0, err)
        self.assertEqual([r["reused"] for r in rows], [True, True, False, False, False])
        self.assertEqual(self.go("--verify")[0], 0)

    def test_timeout_budget_survives_success(self):
        # Stall 431, succeed on retry, then stall Motion 432.
        code, rows, err = self.stall({3, 6})
        self.assertEqual(code, 2, err)
        self.assertEqual([r["frame"] for r in rows], [431])
        self.assertIn("frame 432 render motion", err)
        self.assertFalse((self.out / "ready.jsonl").exists())

    def test_transient_timeout(self):
        code, rows, err = self.stall({5})
        self.assertEqual(code, 0, err)
        self.assertTrue(rows[1]["reused"])
        self.assertEqual(rows, self.ready())
        self.assert_ready(rows)

    def test_identity_timeouts(self):
        bounds = ("431", "432")
        for call, stage in ((1, "setup"), (2, "render"), (3, "final verification")):
            self.assertEqual(self.go(bounds=bounds)[0], 0)
            code, _, err = self.stall({call}, bounds=bounds, retries=0)
            self.assertEqual(code, 2, err)
            self.assertIn(stage + " identity", err)
            self.assertFalse((self.out / "ready.jsonl").exists())
        self.assertEqual(self.go(bounds=bounds)[0], 0)
        before = self.files()
        # A different range must not invalidate the original job on timeout.
        self.assertEqual(self.stall({1}, retries=0)[0], 2)
        self.assertEqual(self.files(), before)
        self.assertEqual(self.stall({1}, "--verify", bounds=bounds)[0], 0)
        self.assertEqual(self.files(), before)
        for calls in ({1, 2}, {2, 3}, {1, 3}):
            code, _, err = self.stall(calls, "--verify", bounds=bounds)
            self.assertEqual(code, 2, err)
            self.assertIn("identity", err)
            self.assertEqual(self.files(), before)

    def test_setup_exit_withdraws_only_matching_log(self):
        bounds = ("431", "432")
        self.assertEqual(self.go(bounds=bounds)[0], 0)
        before = self.files()
        crash = subprocess.CalledProcessError(1, "core")
        with patch.object(recovery.Timeouts, "identity", side_effect=crash):
            self.assertEqual(self.go("--verify", bounds=bounds)[0], 2)
            self.assertEqual(self.go()[0], 2)
            self.assertEqual(self.files(), before)
            self.assertEqual(self.go(bounds=bounds)[0], 2)
        self.assertFalse((self.out / "ready.jsonl").exists())

    def test_mixed_failures(self):
        stall = subprocess.TimeoutExpired(["core", "--volume"], 1)
        crash = subprocess.CalledProcessError(1, "core")
        for failures in ((crash, stall), (stall, crash)):
            def fail(key, n, failures=failures):
                if (key["frame"], key["part"]) == (432, "world"):
                    return failures[n - 1]

            code, _, err = self.go(fail=fail)
            self.assertEqual(code, 2, err)
            self.assertFalse((self.out / "ready.jsonl").exists())
            self.assertEqual(self.calls.count((432, "world")), 2)
            self.assertEqual((433, "world") in self.calls, failures[-1] is crash)

    def test_clean_reuse_and_verify(self):
        code, printed, err = self.go()
        self.assertEqual(code, 0, err)
        self.assert_ready(self.ready())
        self.assertEqual(printed, self.ready())
        first = [(r["key"], r["pixels"], r["sha256"]) for r in printed]
        code, printed, err = self.go()
        self.assertEqual(code, 0, err)
        self.assertTrue(all(r["reused"] for r in printed))
        self.assertEqual([(r["key"], r["pixels"], r["sha256"]) for r in printed], first)
        before = self.files()
        code, _, err = self.go("--verify")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.files(), before)

    def test_persistent_failure(self):
        for retries, attempts in ((None, 2), ("0", 1), ("3", 4)):
            args = () if retries is None else ("--retries", retries)
            code, printed, err = self.go(*args, fail=self.broken(432))
            self.assertEqual(code, 2, err)
            self.assertIn("failed frames: [432]", err)
            self.assertEqual(self.calls.count((432, "world")), attempts)
            # Later frames still render, but an incomplete log is never published.
            self.assertIn((433, "world"), self.calls)
            self.assertEqual({r["frame"] for r in printed}, {431, 433})
            self.assertFalse((self.out / "ready.jsonl").exists())
            self.assertEqual(self.go("--verify")[0], 2)
        code, printed, err = self.go()
        self.assertEqual(code, 0, err)
        self.assertEqual(
            [r["reused"] for r in printed], [True, True, False, True, True]
        )
        self.assert_ready(self.ready())

    def test_transient_failure(self):
        code, printed, err = self.go(fail=self.broken(432, times=1))
        self.assertEqual(code, 0, err)
        self.assertEqual(printed, self.ready())
        self.assert_ready(printed)
        self.assertEqual(self.calls.count((432, "world")), 2)
        self.assertEqual(
            [r["reused"] for r in printed], [False, True, False, False, False]
        )

    def test_failure_drops_previous_log(self):
        self.assertEqual(self.go()[0], 0)
        (self.out / self.ready()[-1]["key"] / "linear.exr").unlink()
        self.assertEqual(self.go(fail=self.broken(433))[0], 2)
        self.assertFalse((self.out / "ready.jsonl").exists())

    def test_retry_bounds_and_fatal_errors(self):
        for retries in ("-1", "4"):
            self.assertEqual(self.go("--retries", retries)[0], 2)
            self.assertFalse(self.out.exists())
        code, _, err = self.go(
            fail=lambda key, n: (
                ValueError("bad pixels") if key["frame"] == 432 else None
            )
        )
        self.assertEqual(code, 2)
        self.assertIn("bad pixels", err)
        self.assertEqual(len(self.calls), 2)
        self.assertFalse((self.out / "ready.jsonl").exists())

    def test_io_retry_and_full_disk(self):
        def fault(number):
            return lambda key, n: OSError(number, "injected") if n == 1 else None

        self.assertEqual(self.go(fail=fault(errno.ENOSPC), bounds=("431", "432"))[0], 2)
        self.assertEqual(self.calls, [(431, "motion")])
        self.assertFalse((self.out / "ready.jsonl").exists())
        self.assertEqual(self.go(fail=fault(errno.EIO), bounds=("431", "432"))[0], 0)
        self.assertEqual(self.calls, [(431, "motion")] * 2)

    def test_failed_ready_rename(self):
        replace = Path.replace

        def fail(path, destination):
            if destination.name == "ready.jsonl":
                raise OSError("injected publication error")
            return replace(path, destination)

        with patch.object(Path, "replace", fail):
            code, _, err = self.go(bounds=("431", "432"))
        self.assertEqual(code, 2)
        self.assertIn("injected publication error", err)
        self.assertEqual(
            {p.name for p in self.out.iterdir() if p.is_file()},
            {".lock", "render.json"},
        )

    def test_changed_inputs_before_publication(self):
        render = recovery.render

        def change(*args):
            rows = render(*args)
            recovery.p.RETURN += "\n// changed during render\n"
            return rows

        with (
            patch.object(recovery.p, "RETURN", recovery.p.RETURN),
            patch.object(recovery, "render", change),
        ):
            code, _, err = self.go(bounds=("431", "432"))
        self.assertEqual(code, 2)
        self.assertIn("render inputs changed during run", err)
        self.assertFalse((self.out / "ready.jsonl").exists())

    def test_resealed_wrong_origin(self):
        self.assertEqual(self.go(bounds=("431", "432"))[0], 0)
        record = self.out / self.ready()[0]["key"] / "frame.json"
        data = json.loads(record.read_bytes())
        del data["seal"]
        data["created"]["camera"] = "0" * 64
        core.publish_json(record, dict(data, seal=core.digest(core.encode(data))))
        for args in (("--verify",), ()):
            code, _, err = self.go(*args, bounds=("431", "432"))
            self.assertEqual(code, 2)
            self.assertIn("origin camera", err)
        self.assertFalse((self.out / "ready.jsonl").exists())

    def test_corrupt_cache(self):
        self.assertEqual(self.go()[0], 0)
        folder = self.out / self.ready()[2]["key"]
        exr = (folder / "linear.exr").read_bytes()
        for name, damage in (
            ("linear.exr", lambda b: b[:-1] + bytes([b[-1] ^ 1])),
            ("linear.exr", lambda b: b[:100]),
            ("frame.json", lambda b: b.replace(b'"spp":1', b'"spp":2')),
            ("frame.json", lambda b: b""),
        ):
            path = folder / name
            good = path.read_bytes()
            path.write_bytes(damage(good))
            before = self.files()
            code, _, err = self.go("--verify")
            self.assertEqual(code, 2, name)
            self.assertIn("432 world", err)
            self.assertEqual(self.files(), before)  # Verify never repairs.
            code, printed, err = self.go()
            self.assertEqual(code, 0, err)
            self.assertEqual(
                [r["reused"] for r in printed], [True, True, False, True, True]
            )
            self.assertEqual((folder / "linear.exr").read_bytes(), exr)
            self.assertEqual(self.go("--verify")[0], 0)

    def test_tampered_log(self):
        self.assertEqual(self.go()[0], 0)
        path = self.out / "ready.jsonl"
        good = path.read_bytes()
        rows = self.ready()

        def edit(index, **fields):
            return [dict(r, **fields) if i == index else r for i, r in enumerate(rows)]

        for bad in (
            rows[:-1],
            rows + rows[-1:],
            [rows[1], rows[0], *rows[2:]],
            edit(0, pixels="0" * 64),
            edit(0, sha256="0" * 64),
            edit(0, key=rows[2]["key"]),
            edit(1, witness=False),
            edit(0, provenance=dict(rows[0]["provenance"], batch=2)),
        ):
            path.write_bytes(b"".join(core.encode(r) + b"\n" for r in bad))
            self.assertEqual(self.go("--verify")[0], 2, bad)
        path.write_bytes(good[:-20])
        self.assertEqual(self.go("--verify")[0], 2)
        path.unlink()
        self.assertEqual(self.go("--verify")[0], 2)

    def test_mixed_settings(self):
        self.assertEqual(self.go()[0], 0)
        before = self.files()
        for args, bounds in (
            (("--spp", "2"), SPAN),
            (("--seed", "16"), SPAN),
            (("--batch", "2"), SPAN),
            ((), ("431", "433")),
        ):
            for mode in ((), ("--verify",)):
                code, _, err = self.go(*args, *mode, bounds=bounds)
                self.assertEqual(code, 2, args)
                self.assertIn("settings or inputs changed", err)
                self.assertEqual(self.calls, [])
                self.assertEqual(self.files(), before)
        with patch.object(recovery.p, "RETURN", recovery.p.RETURN + "\n// edit\n"):
            self.assertIn("settings or inputs changed", self.go()[2])
        self.assertEqual(self.files(), before)

    def test_lock(self):
        self.assertEqual(self.go()[0], 0)
        before = self.files()
        with (self.out / ".lock").open("ab") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            for mode in ((), ("--verify",)):
                self.assertEqual(self.go(*mode)[0], 2)
                self.assertEqual(self.calls, [])
        self.assertEqual(self.files(), before)
        self.assertEqual(self.go("--verify")[0], 0)

    def test_verify_leaves_missing_output_alone(self):
        self.assertEqual(self.go("--verify")[0], 2)
        self.assertFalse(self.out.exists())


@unittest.skipUnless(core.HOST.exists(), "make build/core first")
class Interrupted(unittest.TestCase):
    """Real Metal at full resolution. Stop between the two owners of frame 432."""

    def test_sigterm_reaps_renderer(self):
        # Signal only this test driver while it owns a sleeping native child.
        hook = """
import os, runpy, signal, subprocess, sys
from engine import core

class Stall(subprocess.Popen):
    def __init__(self, command, **kwargs):
        self.stall = command[0] == core.HOST
        if self.stall:
            command = [sys.executable, "-c", "import time; time.sleep(5)"]
        super().__init__(command, **kwargs)

    def communicate(self, *args, **kwargs):
        if self.stall:
            print(self.pid, flush=True)
            os.kill(os.getpid(), signal.SIGTERM)
        return super().communicate(*args, **kwargs)

subprocess.Popen = Stall
runpy.run_module("examples.integration.recovery", run_name="__main__")
"""
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, "-c", hook, tmp, "--range", *SPAN, "--spp", "1"],
                check=False, capture_output=True, timeout=30,
            )
            self.assertEqual(result.returncode, 128 + signal.SIGTERM, result.stderr)
            with self.assertRaises(ProcessLookupError):
                os.kill(int(result.stdout), 0)
            self.assertFalse((Path(tmp) / "ready.jsonl").exists())

    def test_kill_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            resume, clean = Path(tmp) / "resume", Path(tmp) / "clean"

            def command(out, *extra):
                return [*MODULE, out, "--range", *SPAN, "--spp", "1", *extra]

            hook = """
import os, signal
from examples.integration import recovery
recover = recovery.core.recover
def stop(output, key, *args, **kwargs):
    if (key["frame"], key["part"]) == (432, "world"):
        os.kill(os.getpid(), signal.SIGKILL)
    return recover(output, key, *args, **kwargs)
recovery.core.recover = stop
recovery.main()
"""
            killed = subprocess.run(
                [sys.executable, "-c", hook, *command(resume)[len(MODULE) :]],
                capture_output=True,
                timeout=120,
                check=False,
            )
            self.assertEqual(killed.returncode, -signal.SIGKILL, killed.stderr)
            first = json.loads(killed.stdout)
            self.assertEqual(first["frame"], 431)
            self.assertEqual(len(list(resume.glob("*/frame.json"))), 2)
            self.assertFalse((resume / "ready.jsonl").exists())
            logs = []
            for out in (resume, clean):
                done = subprocess.run(command(out), capture_output=True, check=True)
                logs.append([json.loads(line) for line in done.stdout.splitlines()])
                subprocess.run(
                    command(out, "--verify"), capture_output=True, check=True
                )
            resumed, fresh = logs
            self.assertEqual(
                [r["reused"] for r in resumed], [True, True, False, False, False]
            )
            self.assertEqual(resumed[0]["pixels"], first["pixels"])
            self.assertFalse(any(r["reused"] for r in fresh))
            for a, b in zip(resumed, fresh, strict=True):
                for field in ("frame", "key", "pixels", "sha256"):
                    self.assertEqual(a[field], b[field])
                self.assertEqual(
                    (resume / a["key"] / "linear.exr").read_bytes(),
                    (clean / b["key"] / "linear.exr").read_bytes(),
                )


if __name__ == "__main__":
    unittest.main()
