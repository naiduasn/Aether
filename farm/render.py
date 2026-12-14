"""Fixed local render operations. No command, executable or install path comes from a job."""

import http.client
import json
import os
import re
import subprocess
import time
import zipfile
from pathlib import Path

from .transfer import check, relative, sha, unpack

# Fixed argument lists only. The submission cannot select flags or repeat counts.
BENCHMARKS = {
    "benchmark": "examples.integration.benchmark",
    "benchmark-long": "examples.integration.longrun",
}
GPU_DISK = {"benchmark": 2, "benchmark-long": 50, "benchmark-film": 32}


def head(root):
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()


def engine_revision(root):
    # The farm itself may be under development. Render inputs must match Git.
    changes = subprocess.check_output(
        [
            "git",
            "status",
            "--porcelain",
            "--untracked-files=normal",
            "--",
            "engine",
            "director",
            "examples",
            "resonance/src",
            "Makefile",
        ],
        cwd=root,
    )
    check(not changes, "render source changes detected, use a clean checkout")
    return head(root)


def load(path):
    return json.loads(path.read_bytes())


def run_job(args, work, spec):
    engine = args.engine
    inputs = work / "inputs"
    out = work / "output"
    op = spec["operation"]
    start = time.monotonic()
    env = {
        **os.environ,
        "PYTHONPATH": str(engine) + os.pathsep + str(engine / "resonance/src"),
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }

    def run(*argv):
        with (work / "render.log").open("ab") as log:
            subprocess.run(
                argv,
                check=True,
                cwd=engine,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
            )

    env["AETHER_ENGINE"] = str(engine)
    if args.library:
        env["AETHER_LIBRARY"] = str(args.library)
    run(
        "/bin/zsh",
        Path(__file__).resolve().parents[1] / "Prepare-Aether-Worker.command",
        "--refresh" if args.library else "--refresh-engine",
    )
    check(
        engine_revision(engine) == spec["engine"],
        "main changed since submission. Resubmit this job",
    )
    library_revision = head(args.library) if args.library else None
    check(load(inputs / "job.json") == spec, "job manifest differs")
    if op in ("preview", "sequence"):
        project = inputs / "project" / relative(spec["project"])
        check(args.library is not None, "worker needs --library")
        cmd = [
            args.preview_python,
            "-m",
            "director." + op,
            args.library,
            project,
            out,
            "--width",
            str(spec["width"]),
            "--samples",
            str(spec["samples"]),
        ]
        if spec["frames"]:
            cmd += ["--frames", ":".join(map(str, spec["frames"]))]
        if (inputs / "instruments").is_dir():
            cmd += ["--instruments", inputs / "instruments"]
        run(*cmd)
        receipt = load(out / "receipt.json")
        check(receipt["decoded"]["failures"] == [], "decoded media failed")
        movie = next(out.glob("*.mp4"))
        files = ["receipt.json", "timing.json"]
        if op == "sequence":
            files.append("frames.json")
    elif op in BENCHMARKS:
        check(
            spec["frames"] == []
            and spec["width"] == 1920
            and spec["samples"] == 2
            and spec["project"] is None
            and spec["files"] == {},
            "invalid benchmark",
        )
        run("make", "-B", "build/core")
        run(args.production_python, "-m", BENCHMARKS[op], out)
        (out / "timing.json").write_text(json.dumps({"total": time.monotonic() - start}))
        files = ["comparison.json", "timing.json"]
    elif op in ("production", "benchmark-film"):
        # Keep the recoverable cache on this worker. Return the verified log and silent excerpt.
        first, stop = spec["frames"]
        py = args.production_python
        movie = out / "movie.mp4"
        run("make", "-B", "build/core")
        if op == "benchmark-film":
            check(
                re.fullmatch("[0-9a-f]{32}", spec["project"])
                and [first, stop] == [0, 1440]
                and spec["samples"] == 2,
                "invalid film reference",
            )
            previous = args.scratch / ("aether-" + spec["project"])
            source = load(previous / "inputs/job.json")
            check(
                source["operation"] == "benchmark-long"
                and source["engine"] == spec["engine"]
                and source["worker"] == spec["worker"],
                "incompatible benchmark",
            )
            run(
                py,
                "-m",
                "examples.integration.longrun",
                out,
                "--film-from",
                previous / "output/comparison.json",
            )
        else:
            out.mkdir()
            recover = [
                py,
                "-m",
                "examples.integration.recovery",
                out,
                "--range",
                str(first),
                str(stop),
                "--spp",
                str(spec["samples"]),
            ]
            run(*recover)
            run(*recover, "--verify")
            run(
                py,
                "-m",
                "examples.integration.excerpt",
                out,
                out / "ready.jsonl",
                str(first),
                str(stop),
                movie,
                "--spp",
                str(spec["samples"]),
            )
        run("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", movie, "-f", "null", "-")
        count = int(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-count_frames",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=nb_read_frames",
                    "-of",
                    "csv=p=0",
                    movie,
                ]
            )
        )
        check(count == stop - first, "production movie frame count differs")
        receipt = {
            "frames": [first, stop],
            "decoded_frames": count,
            "mp4_sha256": sha(movie),
            "ready_sha256": sha(out / "ready.jsonl"),
            "render_sha256": sha(out / "render.json"),
        }
        (out / "receipt.json").write_text(json.dumps(receipt))
        (out / "timing.json").write_text(json.dumps({"total": time.monotonic() - start}))
        files = ["receipt.json", "timing.json", "render.json", "ready.jsonl"]
    else:
        raise ValueError("unknown operation")
    check(engine_revision(engine) == spec["engine"], "Aether changed during render")
    if args.library:
        check(head(args.library) == library_revision, "Library changed during render")
    with zipfile.ZipFile(work / "result.zip", "x") as archive:
        if op not in BENCHMARKS:
            archive.write(movie, "movie.mp4")
        for name in files:
            archive.write(out / name, name)
        archive.writestr("farm.json", json.dumps(spec))


def execute(args, claim, call):
    job = claim["id"]
    check(len(job) == 32 and all(c in "0123456789abcdef" for c in job), "invalid job ID")
    work = args.scratch / ("aether-" + job)
    base = "/v1/work/" + job
    print(f"Rendering {job} in {work}", flush=True)
    try:
        work.mkdir(mode=0o700)
        archive = work / "input.zip"
        call("GET", base, download=archive)
        check(sha(archive) == claim["sha256"], "different input archive")
        unpack(archive, work / "inputs")
        archive.unlink()
        run_job(args, work, claim["spec"])
        call("POST", base + "/result", upload=work / "result.zip")
    except (
        ValueError,
        OSError,
        RuntimeError,
        KeyError,
        subprocess.SubprocessError,
        zipfile.BadZipFile,
        http.client.HTTPException,
        StopIteration,
    ) as exc:
        error = str(exc)
        log = work / "render.log"
        if log.exists():
            with log.open("rb") as f:
                f.seek(max(0, log.stat().st_size - 1200))
                error += "\n" + f.read().decode(errors="replace")
        print(error, flush=True)
        call("POST", base + "/failure", data={"error": error[-2000:]})
        return False
    print(f"Published {job}", flush=True)
    return True
