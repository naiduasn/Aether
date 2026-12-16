"""Compare fetched Farm receipts for the Quite calmly opening. No media decode."""

import argparse
from pathlib import Path

from farm.bundle import verify
from examples.biscuit.short_spatial import (
    DEPTHS, END, ENGINE, FIRST, ORIGINAL_JOB, ORIGINAL_SHA, SEEK, SHOT, TAKES, THORVG,
    WIDTH, file_sha, frame_range, frozen_files, read, require, short_check, variants, write,
)


def check_inputs(inputs):
    original_path = inputs / "original/short.json"
    require(file_sha(original_path) == ORIGINAL_SHA, "original project differs from the archived bake")
    original = read(original_path)
    library = inputs / "library"
    source_set = "sets/park_tea/1.json"
    spatial_set = "sets/park_tea/2.json"
    original_pins = original["library"]["files"]
    for rel, pin in original_pins.items():
        require(file_sha(library / rel) == pin, f"original Library pin changed: {rel}")
    source = read(library / source_set)
    spatial = read(library / spatial_set)
    require({name: part.pop("depth") for name, part in spatial["parts"].items()} == DEPTHS
            and source == spatial, "room drawings, sockets or geometry changed alongside depth")
    project = dict(original, refs=dict(original["refs"], room="sets/park_tea@2"))
    lock = short_check.lock(library, project)["library"]
    expected_pins = dict(original_pins)
    del expected_pins[source_set]
    expected_pins[spatial_set] = file_sha(library / spatial_set)
    require(lock["files"] == expected_pins, "matched takes must keep every original pin except the room version")
    expected = variants(original, lock, read(inputs / "fixture.json")["nonce"])
    for name, take in expected.items():
        require(read(inputs / name / "short.json") == take, f"{name}: authored inputs differ")
        expected_edit = dict(sequence=1, clips=[dict(id=SHOT, project="short.json", first=FIRST, end=END)])
        require(read(inputs / name / "film.json") == expected_edit, f"{name}: opening clip differs")
    return expected


def inspect(inputs, results, take, project, engine, worker, identity):
    folder = results / take
    status = read(results / f"{take}.status.json")
    job = (results / f"{take}.job").read_text().strip()
    attempt = read(folder / "attempt.json")
    spec = status["spec"]
    manifest = {name: row["sha256"] for name, row in status["result"].items()}
    verify(folder, spec, manifest)
    for name, pin in manifest.items():
        require(file_sha(folder / name) == pin, f"{take}: published artifact hash changed: {name}")
    receipt = read(folder / "receipt.json")
    source = receipt["sources"][SHOT]
    plan = receipt["plan"]
    shot = plan["shots"][SHOT]["identity"]
    frames = read(folder / "frames.json")
    timing = read(folder / "timing.json")
    first, end = frame_range(take)
    sample_range = [first * short_check.STEP, end * short_check.STEP]
    published_attempt, = [row for row in status["attempts"] if row["id"] == attempt["attempt"]]
    require(status["state"] == published_attempt["state"] == "published"
            and status["id"] == attempt["job"] == job
            and status["worker"] == published_attempt["worker"] == attempt["worker"] == spec["worker"] == worker,
            f"{take}: published worker attempt differs")
    require(spec["engine"] == receipt["engine"]["head"] == engine
            and spec["cartoon"] == dict(backend="thorvg", identity=identity, aspect=[16, 9]),
            f"{take}: pinned engine or backend differs")
    require(spec["files"] == frozen_files(inputs, take) and shot["lock"] == project["library"],
            f"{take}: frozen project or Library differs")
    require(plan["frames"] == source["frames"] == [first, end] and plan["samples_range"] == sample_range
            and receipt["samples"] == (end - first) * short_check.STEP and len(frames) == end - first
            and plan["settings"]["width"] == WIDTH and plan["settings"]["height"] == 1080
            and plan["edit"]["fps"] == short_check.FPS and plan["edit"]["rate"] == short_check.RATE
            and receipt["decoded"]["audio"][1:3] == [2, short_check.RATE],
            f"{take}: frame range, clock or decoded format differs")
    require(timing["shots"][SHOT]["reused_frames"] == 0, f"{take}: picture cache was not cold")
    evidence = dict(job=job, attempt=attempt["attempt"], worker=worker, engine=engine, backend_identity=identity,
                    worker_release=read(results / f"{take}.worker.json")["report"]["tools"]["worker_revision"],
                    source=source, shot=shot, decoded=receipt["decoded"], range_pcm_sha256=receipt["range_pcm_sha256"],
                    frames=plan["frames"], frames_sha256=receipt["frames_sha256"], mp4_sha256=receipt["mp4_sha256"],
                    sequence_seconds=timing["total"], worker_seconds=attempt["seconds"],
                    started=published_attempt["started"], ended=published_attempt["ended"],
                    reused_frames=timing["shots"][SHOT]["reused_frames"], movie=f"{take}/movie.mp4")
    return evidence, frames


def changed(left, right):
    return [frame for frame, (a, b) in enumerate(zip(left, right, strict=True), start=FIRST) if a != b]


def report(archive, inputs, results, engine, worker, identity):
    projects = check_inputs(inputs)
    jobs, frames = {}, {}
    for take in TAKES:
        if (results / take / "receipt.json").is_file():
            jobs[take], frames[take] = inspect(inputs, results, take, projects[take], engine, worker, identity)
    prior = archive / "remote/hd"
    archived = read(prior / "receipt.json")
    require(read(prior / "attempt.json")["job"] == ORIGINAL_JOB
            and file_sha(prior / "frames.json") == archived["frames_sha256"]
            and archived["plan"]["shots"][SHOT]["identity"]["project_sha256"] == ORIGINAL_SHA,
            "archived source evidence differs")
    anchor = jobs["original"]
    audio = ("score_pcm_sha256", "stems", "onsets")
    source_ids = ("schedule_sha256", "plan_sha256")
    comparisons = {}
    for pair in (("original", "flat"), ("flat", "parallax"), ("parallax", "staged"), ("staged", "optics")):
        if all(name in frames for name in pair):
            comparisons["_vs_".join(pair)] = changed(*(frames[name] for name in pair))
    nonseek = [job for name, job in jobs.items() if name != "seek"]
    first_motion = projects["flat"]["camera"][1]["at"]
    checks = dict(
        complete=list(jobs) == list(TAKES),
        serial=all(a["ended"] <= b["started"] for a, b in zip(jobs.values(), list(jobs.values())[1:])),
        original_matches_archive=frames["original"] == read(prior / "frames.json")[FIRST:END]
        and anchor["source"]["rgba_sha256"] == archived["sources"][SHOT]["rgba_sha256"]
        and anchor["shot"] == archived["plan"]["shots"][SHOT]["identity"]
        and all(anchor["source"][k] == archived["sources"][SHOT][k] for k in audio),
        sound=all(j["range_pcm_sha256"] == anchor["range_pcm_sha256"] for j in nonseek)
        and all(j["source"][k] == anchor["source"][k] for k in audio for j in jobs.values()),
        schedule=all(j["shot"][k] == anchor["shot"][k] for k in source_ids for j in jobs.values()),
        matched_parallax=comparisons.get("flat_vs_parallax", []) == list(range(first_motion, END)),
        staging_changes_pixels=bool(comparisons.get("parallax_vs_staged")),
        optics_changes_pixels=bool(comparisons.get("staged_vs_optics")),
        cold_seek_matches="seek" in frames and "optics" in frames and frames["seek"] == [frames["optics"][SEEK - FIRST]],
    )
    result = dict(passed=all(checks.values()), checks=checks, source_archive=str(prior.resolve()),
                  archived_job=ORIGINAL_JOB, jobs=jobs, changed_source_frames=comparisons)
    path = results / "verification.json"
    write(path, result)
    for name, ok in checks.items():
        print(f"{name}: {ok}")
    print(path.resolve())
    return result["passed"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("--engine", default=ENGINE)
    parser.add_argument("--worker", default="worker-03")
    parser.add_argument("--identity", default=THORVG)
    args = parser.parse_args()
    return 0 if report(args.archive, args.inputs, args.results, args.engine, args.worker, args.identity) else 1


if __name__ == "__main__":
    raise SystemExit(main())
