"""Run one matched benchmark stage on one backend. Each stage is one fresh process.

Stages write <root>/<backend>/<stage>.{jsonl,err,json} with exclusive creation,
so a retry needs a new root. compare.py reads them and fails closed.
"""

import argparse
import json
import os
import platform
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

STILLS = [263, 432, 589, 997, 998, 1004, 1010, 1015, 1016, 1439]
CLIPS = [list(range(261, 266)), list(range(587, 592)), list(range(997, 1002))]
PROFILES = {
    # The predeclared matched benchmark. 1920 x 804, seed 15, batch 1.
    "matched": {"scale": 2, "seed": 15, "stills": (STILLS, 32), "clips": (CLIPS, 4)},
    # A small end-to-end run of the same pipeline for a local CPU smoke.
    "smoke": {"scale": 1, "seed": 15, "stills": ([998, 1016], 1), "clips": ([[997, 998, 999]], 1)},
}
STAGES = ("cold", "warm", "repeat", "batch", "verify", "recover", "clips")
DEFAULT_TIMEOUT = 3600.0  # seconds per stage process, compilation included
BACKENDS = ("metal", "cuda", "cpu")


def stage_plan(profile, stage):
    """(cache folder, frames, spp, batch) for one stage."""
    p = PROFILES[profile]
    frames, spp = p["stills"]
    if stage == "clips":
        clips, spp = p["clips"]
        return "clips", [f for clip in clips for f in clip], spp, 1
    cache = {"verify": "warm"}.get(stage, stage)
    return cache, frames, spp, 2 if stage == "batch" else 1


def command(backend, root, cache, frames, spp, batch, profile, builds, timeout):
    p = PROFILES[profile]
    common = [str(root / cache), *map(str, frames), "--spp", str(spp), "--batch", str(batch),
              "--seed", str(p["seed"]), "--scale", str(p["scale"])]
    if backend == "metal":
        # production.py has no timeout of its own: the stage watchdog bounds it.
        return [sys.executable, "-m", "examples.integration.production", *common]
    return [sys.executable, "-m", "examples.integration.cuda.backend", *common,
            "--backend", backend, "--builds", str(builds), "--timeout", str(timeout)]


_REAP = threading.Lock()


def _kill(proc):
    """SIGKILL the child's own session, only while the child is unreaped (its
    pid, and so its group id, cannot have been reused)."""
    with _REAP:
        if proc.returncode is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def _reap(proc):
    """Reap under the lock _kill takes, so a kill never races pid reuse.
    ponytail: 50 ms poll; os.waitid(WNOWAIT) would avoid it but is not on macOS."""
    while True:
        with _REAP:
            pid, status, usage = os.wait4(proc.pid, os.WNOHANG)
            if pid:
                proc.returncode = os.waitstatus_to_exitcode(status)
                return usage
        time.sleep(0.05)


def launch(cmd, out, err, stop_after=None, timeout=DEFAULT_TIMEOUT):
    """Run in its own session, bounded by timeout seconds of wall time including
    compilation. stop_after=N kills the whole group after N rows."""
    env = dict(os.environ, CORE_TIMING="1")
    start = time.monotonic()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, env=env,
                            start_new_session=True)
    expired = threading.Event()

    def watchdog():
        expired.set()
        _kill(proc)

    timer = threading.Timer(timeout, watchdog)
    timer.start()
    rows = 0
    interrupted = False
    try:
        for line in proc.stdout:
            out.write(line)
            out.flush()
            rows += 1
            if stop_after and rows >= stop_after:
                _kill(proc)
                interrupted = True
                break
        proc.stdout.close()
        usage = _reap(proc)
    except BaseException:
        timer.cancel()
        _kill(proc)
        if proc.returncode is None:
            _reap(proc)
        raise
    timer.cancel()
    wall = time.monotonic() - start
    code = proc.returncode
    if expired.is_set():
        raise subprocess.TimeoutExpired(cmd, timeout)
    if not interrupted and code:
        raise subprocess.CalledProcessError(code, cmd)
    # ru_maxrss: bytes on macOS, KiB on Linux. Largest process in the waited tree.
    scale = 1 if platform.system() == "Darwin" else 1024
    return {"wall": wall, "rows": rows, "peak_rss_bytes": usage.ru_maxrss * scale,
            "exit": code, "interrupted": interrupted}


def preflight(root, backend, profile, expect=None):
    """Cheap input digests before any expensive stage; --expect pins the reference's."""
    from .backend import preflight as inputs

    p = PROFILES[profile]
    frames = [*p["stills"][0], *(f for clip in p["clips"][0] for f in clip)]
    found = dict(inputs(frames), backend=backend, profile=profile)
    if expect and expect != found["digest"]:
        raise ValueError(f"preflight digest {found['digest']} != expected {expect}")
    base = root / backend
    base.mkdir(parents=True, exist_ok=True)
    with (base / "preflight.json").open("x") as f:
        json.dump(found, f, indent=2)
    print(found["digest"], flush=True)


def run(root, backend, stage, profile, timeout=DEFAULT_TIMEOUT):
    if stage not in STAGES or backend not in BACKENDS or profile not in PROFILES:
        raise ValueError("unknown stage, backend or profile")
    base = root / backend
    base.mkdir(parents=True, exist_ok=True)
    cache, frames, spp, batch = stage_plan(profile, stage)
    builds = base / "builds"
    if stage == "cold":
        if not (base / "preflight.json").exists():
            raise ValueError("run the preflight stage first")
        if builds.exists() or (base / cache).exists():
            raise ValueError("cold needs an empty build and frame cache")
    elif backend != "metal" and not builds.exists():
        raise ValueError("run the cold stage first")
    if stage == "verify" and not (base / "warm.json").exists():
        raise ValueError("verify needs a finished warm stage")
    cmd = command(backend, base, cache, frames, spp, batch, profile, builds, timeout)
    summary = {"stage": stage, "backend": backend, "profile": profile, "frames": frames,
               "spp": spp, "batch": batch, "cache": cache, "command": cmd, "timeout": timeout}
    stem = base / stage
    with stem.with_suffix(".jsonl").open("xb") as out, stem.with_suffix(".err").open("xb") as err:
        if stage == "recover":
            # Interrupt after the first committed row, then resume in a new process.
            first = launch(cmd, out, err, stop_after=1, timeout=timeout)
            if not first["interrupted"]:
                raise ValueError("recover: run finished before the interruption")
            with stem.with_name("recover-resume.jsonl").open("xb") as out2:
                summary["resume"] = launch(cmd, out2, err, timeout=timeout)
            summary["interrupt"] = first
        else:
            summary.update(launch(cmd, out, err, timeout=timeout))
    summary["exr_bytes"] = sum(p.stat().st_size for p in (base / cache).glob("*/linear.exr"))
    if backend == "metal":
        summary["identity"] = subprocess.check_output(["build/core", "--identity"], text=True).strip()
    with stem.with_suffix(".json").open("x") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps({k: summary[k] for k in summary if k != "command"}), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("stage", choices=("preflight", *STAGES))
    p.add_argument("--backend", required=True, choices=BACKENDS)
    p.add_argument("--profile", default="matched", choices=PROFILES)
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                   help="seconds per stage process, compilation included; also each renderer")
    p.add_argument("--expect", help="preflight digest printed on the reference machine")
    a = p.parse_args()
    if a.stage == "preflight":
        preflight(a.root, a.backend, a.profile, a.expect)
    else:
        run(a.root, a.backend, a.stage, a.profile, a.timeout)


if __name__ == "__main__":
    main()
