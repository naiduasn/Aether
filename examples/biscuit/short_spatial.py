"""Author the Quite calmly opening fixture and record its serial Farm run."""

import argparse
from copy import deepcopy
from hashlib import file_digest
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from uuid import uuid4

from examples.biscuit import short_check

ENGINE = "d010d278f97d32604eb963329d705f8053d3188a"
ORIGINAL_JOB = "cb207f11fc42808be71c73e10b5f066c"
ORIGINAL_SHA = "d7d2e137c0a7376e50d0ae182c76b1b0a269a7c85a597298b4f6d9b027976cf5"
THORVG = "c980b9134e9fcb64189e37acc339ce3a6f9d04f99fb99049598862543a9102d3"
SHOT, FIRST, END = short_check.SHOTS[0]
SEEK = 70
WIDTH = 1920
TAKES = ("original", "flat", "parallax", "staged", "optics", "seek")
# The parked table, cake stand and supported muffin share the actors' plane.
DEPTHS = {
    "stage": 0, "park": 0, "tree": 0.2, "lamp": 0.3, "bench": 0.3,
    "table": 0.5, "stand": 0.5, "hedge": 0.9, "hedge_right": 1,
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def file_sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def frame_range(take):
    return [SEEK, SEEK + 1] if take == "seek" else [FIRST, END]


def variants(original, spatial_lock, nonce):
    # Use every step of the original push and add 10 canvas units of lateral travel
    # on its existing eased progress. The matched takes have identical center/zoom.
    opening = original["camera"][0]
    landing = [c for c in original["camera"] if c["at"] < END][-1]
    flat = deepcopy(original)
    flat["refs"]["room"] = "sets/park_tea@2"
    flat["library"] = spatial_lock
    for key in flat["camera"]:
        if key["at"] < END:
            progress = (key["zoom"] - opening["zoom"]) / (landing["zoom"] - opening["zoom"])
            key["center"][0] = round(key["center"][0] + 10 * progress, 4)
    parallax = deepcopy(flat)
    for key in parallax["camera"]:
        if key["at"] < END:
            key["parallax"] = dict(center=opening["center"], zoom=opening["zoom"], strength=0.32)
    # Put the table in front of the lower bodies, below the faces and near paws.
    # Keep the cake stand (and the muffin it supports) above its tabletop.
    staged = dict(parallax, staging=[
        dict(at=FIRST, set="room", z={"table": 4.35, "stand": 4.36, "hedge_right": 4.35}),
    ])
    optics = dict(staged, focus=[dict(at=FIRST, depth=0.5, radius=1.5)],
                  atmosphere=dict(color="#d8eaf4", strength=0.12))
    takes = dict(original=original, flat=flat, parallax=parallax, staged=staged, optics=optics, seek=dict(optics))
    for take in TAKES[1:]:
        takes[take]["title"] = f"Quite calmly · 1.5F {take} {nonce}"
    return takes


def author(archive, out):
    project = archive / "bake/directed/short.json"
    prior = archive / "remote/hd"
    require(file_sha(project) == ORIGINAL_SHA, "expected the original directed 1.4E bake")
    require(read(prior / "attempt.json")["job"] == ORIGINAL_JOB, "expected the archived 1.4E HD job")
    original = read(project)
    require(read(prior / "farm.json")["files"]["project/short.json"] == ORIGINAL_SHA,
            "archived HD job used different project bytes")
    pins = original["library"]["files"]
    source = archive / "library"
    for rel, pin in pins.items():
        path = source / rel
        require(path.is_file() and path.resolve() == source.resolve() / rel and file_sha(path) == pin,
                f"missing or changed original Library file: {rel}")
    out.mkdir(parents=True, exist_ok=False)
    library = out / "library"
    for rel in pins:
        dest = library / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / rel, dest)
    room = read(library / "sets/park_tea/1.json")
    require(room["parts"].keys() == DEPTHS.keys(), "archived park layout changed")
    for name, depth in DEPTHS.items():
        room["parts"][name]["depth"] = depth
    write(library / "sets/park_tea/2.json", room)
    probe = dict(original, refs=dict(original["refs"], room="sets/park_tea@2"))
    spatial_lock = short_check.lock(library, probe)["library"]
    nonce = uuid4().hex
    for name, take in variants(original, spatial_lock, nonce).items():
        folder = out / name
        folder.mkdir()
        if name == "original":
            shutil.copyfile(project, folder / "short.json")
        else:
            write(folder / "short.json", take)
        write(folder / "film.json", dict(sequence=1, clips=[
            dict(id=SHOT, project="short.json", first=FIRST, end=END),
        ]))
    write(out / "fixture.json", dict(original_job=ORIGINAL_JOB, original_project_sha256=ORIGINAL_SHA, nonce=nonce))


def farm(*args, **kwargs):
    return subprocess.run(["rtk", "proxy", sys.executable, "-B", "-m", "farm", *map(str, args)],
                          check=True, text=True, **kwargs)


def farm_json(*args):
    return json.loads(farm(*args, capture_output=True, timeout=40).stdout)


def frozen_files(inputs, take):
    folder = inputs / take
    pins = read(folder / "short.json")["library"]["files"]
    files = {f"library/{rel}": pin for rel, pin in pins.items()}
    files.update({f"project/{name}": file_sha(folder / name) for name in ("short.json", "film.json")})
    return files


def submit_chain(inputs, results, engine, worker, identity):
    # The worker release is an inventory field. Farm independently verifies the
    # refreshed engine HEAD and actual backend on the worker for each job.
    results.mkdir(parents=True, exist_ok=True)
    with (results / ".running").open("x"):
        pass
    try:
        for take in TAKES:
            job_file = results / f"{take}.job"
            intent = results / f"{take}.submitting"
            if not job_file.exists():
                require(not intent.exists(), f"{take}: recover the interrupted submission before retrying")
                active = [row["id"] for row in farm_json("jobs") if row["state"] in ("queued", "running")]
                require(not active, f"Farm is busy: {active}")
                inventory = next(row for row in farm_json("workers", "--json") if row["name"] == worker)
                require(inventory["state"] == "online" and not inventory["blocked"]["preview"],
                        f"{worker} cannot accept a cartoon job")
                require(inventory["report"]["tools"]["cartoon_thorvg"] == identity, "worker ThorVG pin changed")
                write(results / f"{take}.worker.json", inventory)
                upstream = subprocess.check_output(
                    ["rtk", "proxy", "git", "ls-remote", "--exit-code", "origin", "refs/heads/main"],
                    text=True, timeout=30).split()[0]
                require(upstream == engine, f"published main moved to {upstream}")
                first, end = frame_range(take)
                # A timeout could occur after POST. Leave a durable marker so
                # an operator can recover the acknowledged job without duplicates.
                with intent.open("x") as record:
                    record.write(f"{engine} {worker} {take}\n")
                job = farm("submit", "sequence", inputs / take / "film.json",
                           "--library", inputs / "library", "--frames", f"{first}:{end}", "--width", WIDTH,
                           "--backend", "thorvg", "--backend-identity", identity, "--worker", worker,
                           "--priority", -10, "--retries", 0, stdout=subprocess.PIPE, timeout=120).stdout.strip()
                require(re.fullmatch(r"[0-9a-f]{32}", job), "Farm did not return a job ID")
                with job_file.open("x") as record:
                    record.write(job + "\n")
                intent.unlink()
                print(f"submitted {take} {job}", flush=True)
            job = job_file.read_text().strip()
            status = farm_json("status", job)
            spec = status["spec"]
            require(spec["engine"] == engine and spec["worker"] == worker
                    and spec["cartoon"] == dict(backend="thorvg", identity=identity, aspect=[16, 9])
                    and spec["width"] == WIDTH and spec["frames"] == frame_range(take)
                    and spec["files"] == frozen_files(inputs, take),
                    f"{take} {job}: frozen job differs from the requested inputs")
            if status["state"] in ("queued", "running"):
                with (results / f"{take}.log").open("w") as log:
                    farm("logs", job, "--follow", stdout=log, timeout=600)
                status = farm_json("status", job)
            write(results / f"{take}.status.json", status)
            require(status["state"] == "published", f"{take} {job}: {status['state']} {status.get('error')}")
            if not (results / take).exists():
                farm("fetch", job, results / take, timeout=180)
            print(f"published {take} {job}", flush=True)
    finally:
        (results / ".running").unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("author")
    build.add_argument("archive", type=Path)
    build.add_argument("out", type=Path)
    run = commands.add_parser("farm")
    run.add_argument("inputs", type=Path)
    run.add_argument("results", type=Path)
    run.add_argument("--engine", default=ENGINE)
    run.add_argument("--worker", default="worker-03")
    run.add_argument("--identity", default=THORVG)
    args = parser.parse_args()
    if args.command == "author":
        author(args.archive, args.out)
    else:
        submit_chain(args.inputs, args.results, args.engine, args.worker, args.identity)


if __name__ == "__main__":
    main()
