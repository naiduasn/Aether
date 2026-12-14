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


def command(backend, root, cache, frames, spp, batch, profile, builds):
    p = PROFILES[profile]
    common = [str(root / cache), *map(str, frames), "--spp", str(spp), "--batch", str(batch),
              "--seed", str(p["seed"]), "--scale", str(p["scale"])]
    if backend == "metal":
        return [sys.executable, "-m", "examples.integration.production", *common]
    return [sys.executable, "-m", "examples.integration.cuda.backend", *common,
            "--backend", backend, "--builds", str(builds)]


def launch(cmd, out, err, stop_after=None):
    """Run in its own session. stop_after=N kills the whole group after N rows."""
    env = dict(os.environ, CORE_TIMING="1")
    start = time.monotonic()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, env=env,
                            start_new_session=True)
    rows = 0
    interrupted = False
    for line in proc.stdout:
        out.write(line)
        out.flush()
        rows += 1
        if stop_after and rows >= stop_after:
            os.killpg(proc.pid, signal.SIGKILL)  # our own new session only
            interrupted = True
            break
    proc.stdout.close()
    _, status, usage = os.wait4(proc.pid, 0)
    wall = time.monotonic() - start
    code = os.waitstatus_to_exitcode(status)
    if not interrupted and code:
        raise subprocess.CalledProcessError(code, cmd)
    # ru_maxrss: bytes on macOS, KiB on Linux. Largest process in the waited tree.
    scale = 1 if platform.system() == "Darwin" else 1024
    return {"wall": wall, "rows": rows, "peak_rss_bytes": usage.ru_maxrss * scale,
            "exit": code, "interrupted": interrupted}


def run(root, backend, stage, profile):
    if stage not in STAGES or backend not in BACKENDS or profile not in PROFILES:
        raise ValueError("unknown stage, backend or profile")
    base = root / backend
    base.mkdir(parents=True, exist_ok=True)
    cache, frames, spp, batch = stage_plan(profile, stage)
    builds = base / "builds"
    if stage == "cold":
        if builds.exists() or (base / cache).exists():
            raise ValueError("cold needs an empty build and frame cache")
    elif backend != "metal" and not builds.exists():
        raise ValueError("run the cold stage first")
    if stage == "verify" and not (base / "warm.json").exists():
        raise ValueError("verify needs a finished warm stage")
    cmd = command(backend, base, cache, frames, spp, batch, profile, builds)
    summary = {"stage": stage, "backend": backend, "profile": profile, "frames": frames,
               "spp": spp, "batch": batch, "cache": cache, "command": cmd}
    stem = base / stage
    with stem.with_suffix(".jsonl").open("xb") as out, stem.with_suffix(".err").open("xb") as err:
        if stage == "recover":
            # Interrupt after the first committed row, then resume in a new process.
            first = launch(cmd, out, err, stop_after=1)
            if not first["interrupted"]:
                raise ValueError("recover: run finished before the interruption")
            with stem.with_name("recover-resume.jsonl").open("xb") as out2:
                summary["resume"] = launch(cmd, out2, err)
            summary["interrupt"] = first
        else:
            summary.update(launch(cmd, out, err))
    summary["exr_bytes"] = sum(p.stat().st_size for p in (base / cache).glob("*/linear.exr"))
    if backend == "metal":
        summary["identity"] = subprocess.check_output(["build/core", "--identity"], text=True).strip()
    with stem.with_suffix(".json").open("x") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps({k: summary[k] for k in summary if k != "command"}), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("stage", choices=STAGES)
    p.add_argument("--backend", required=True, choices=BACKENDS)
    p.add_argument("--profile", default="matched", choices=PROFILES)
    a = p.parse_args()
    run(a.root, a.backend, a.stage, a.profile)


if __name__ == "__main__":
    main()
