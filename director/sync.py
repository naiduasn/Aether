"""Verify a Director export and synchronize local fixture schedules."""

import argparse
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from .revision import digest, inputs, stamp
from .timeline import Clock, decimal_time, fields, show_warnings, unique_object, validate


def read(path, expected=None):
    try:
        raw = path.read_bytes()
        actual = sha256(raw).hexdigest()
        if expected is not None and actual != expected:
            raise ValueError(f"file SHA-256 expected {expected}, got {actual}")
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, OSError) as error:
        raise ValueError(f"{path.name}: {error}") from error


def check_warnings(report):
    """Recompute from pinned rules rather than trusting the handoff's warning list."""
    clock = Clock(Fraction(*report["duration_seconds"]), Fraction(*report["fps"]),
                  report["sample_rate_hz"])
    # validate() expands each grid in place from its authored decimal step.
    checks = report["checks"].copy()
    checks["grids"] = [dict(rule, step_seconds=decimal_time(rule["step_seconds"]))
                       for rule in checks["grids"]]
    cues = {name: {k: v for k, v in cue.items() if k != "ticks"}
            for name, cue in report["cues"].items()}
    expected = validate(checks, cues, clock)
    if (cues != report["cues"] or not isinstance(report["warnings"], list)
            or sorted(map(digest, expected)) != sorted(map(digest, report["warnings"]))):
        raise ValueError("report.json: warnings or ticks disagree with pinned timing rules")


def load(directory, review, expected_revision):
    if review and expected_revision is None:
        raise ValueError("--review requires --expected-revision")
    manifest = read(directory / "manifest.json")
    fields(manifest, {"manifest_version", "revision", "files"})
    if manifest["manifest_version"] != 1:
        raise ValueError("unsupported manifest_version")
    files = manifest["files"]
    fields(files, {"report.json", "aether.json", "resonance.json", "cues.csv"})
    if any(not isinstance(h, str) for h in files.values()):
        raise ValueError("invalid manifest file digest")
    if sha256((directory / "cues.csv").read_bytes()).hexdigest() != files["cues.csv"]:
        raise ValueError("cues.csv: file SHA-256 mismatch")
    report = read(directory / "report.json", files["report.json"])
    if report["export_version"] != 1 or report["track"] != "report":
        raise ValueError("report.json: unsupported handoff")
    revision, keys = report["revision"], report["input_sha256"]
    stamp(report)
    if revision != report["revision"] or revision != manifest["revision"] or keys != report["input_sha256"]:
        raise ValueError("report.json: inconsistent revision or input digests")
    if expected_revision is not None and revision != expected_revision:
        raise ValueError(f"stale export: expected {expected_revision}, got {revision}")
    check_warnings(report)
    show_warnings(report)
    if report["warnings"] and not review:
        raise ValueError("inspect warnings and pass --review to consume this export")
    jobs = {}
    for track in keys:
        worker = report
        if track != "motion":
            name = f"{track}.json"
            worker = read(directory / name, files[name])
            if (worker["track"] != track or worker["export_version"] != 1
                    or worker["revision"] != revision or worker["warnings"] != report["warnings"]
                    or worker["input_sha256"] != keys):
                raise ValueError(f"{name}: inconsistent handoff")
        jobs[track] = inputs(worker, track)
        if digest(jobs[track]) != keys[track]:
            raise ValueError(f"{track}: resolved inputs disagree with report")
    return report, jobs


def schedule(job):
    """Build inspectable indices only on a miss. Keep exact parameters alongside."""
    if job["track"] == "motion":
        return job
    index = {}
    for name, cue in sorted(job["cues"].items()):
        if job["track"] == "aether":
            for frame in range(*cue["frame_range"]):
                index.setdefault(str(frame), []).append(name)
        else:
            for point in cue.get("ticks", cue["points"]):
                if "cue_sample" in point and not point.get("muted"):
                    index.setdefault(str(point["cue_sample"]), []).append(name)
    key = "by_frame" if job["track"] == "aether" else "by_sample"
    return dict(job, **{key: index})


def inspect(path, track, key):
    if path.is_symlink():
        raise ValueError(f"{path.name}: refusing output symlink")
    if path.exists() and not path.is_file():
        raise ValueError(f"{path.name}: expected regular file")
    if not path.exists():
        return "missing"
    try:
        record = read(path)
        fields(record, {"track", "input_sha256", "schedule", "checksum"})
        checksum = record.pop("checksum")
        if digest(record) != checksum:
            return "corrupt checksum"
        if record["track"] != track:
            return f"wrong track: got {record['track']}"
        if record["input_sha256"] != key:
            return f"stale input: got {record['input_sha256']}"
        schedule_data = record["schedule"]
        if not isinstance(schedule_data, dict):
            return "corrupt schedule"
        if track != "motion":
            index = "by_frame" if track == "aether" else "by_sample"
            if not isinstance(schedule_data.pop(index, None), dict):
                return f"corrupt {index}"
        if digest(schedule_data) != key:
            return "schedule inputs disagree with label"
    except (ValueError, RecursionError) as error:
        return f"corrupt: {error}"
    return None


def publish(path, job, key):
    record = dict(track=job["track"], input_sha256=key, schedule=schedule(job))
    record["checksum"] = digest(record)
    out = NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8")
    temp = Path(out.name)
    try:
        with out:
            json.dump(record, out, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            out.write("\n")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def sync(directory, output, *, check=False, review=False, expected_revision=None):
    report, jobs = load(directory, review, expected_revision)
    if output.is_symlink() or (output.exists() and not output.is_dir()):
        raise ValueError("expected dedicated schedule directory")
    if output.resolve() == directory.resolve():
        raise ValueError("use a separate schedule directory")
    if "motion" not in jobs and (output / "motion.schedule.json").exists():
        raise ValueError("cue-only export cannot validate existing motion schedule")
    results = {}
    for track, job in jobs.items():
        path = output / f"{track}.schedule.json"
        key = report["input_sha256"][track]
        reason = inspect(path, track, key)
        action = "reuse"
        if reason:
            action = "invalid" if check else "generate"
        results[track] = dict(file=path.name, input_sha256=key, action=action, reason=reason)
    # Inspect every destination before replacing even the first schedule.
    for track, row in results.items():
        if row["action"] == "generate":
            output.mkdir(parents=True, exist_ok=True)
            publish(output / row["file"], jobs[track], row["input_sha256"])
    return dict(sync_version=1, revision=report["revision"], warnings=report["warnings"],
                outputs=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("handoff", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--check", action="store_true", help="verify without writing")
    parser.add_argument("--review", action="store_true", help="allow reviewed warnings")
    parser.add_argument("--expected-revision", help="reject a different cut")
    args = parser.parse_args()
    try:
        result = sync(args.handoff, args.output, check=args.check, review=args.review,
                      expected_revision=args.expected_revision)
    except (ValueError, OSError, KeyError, TypeError, ArithmeticError, AttributeError, RecursionError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))
    return int(any(r["action"] == "invalid" for r in result["outputs"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
