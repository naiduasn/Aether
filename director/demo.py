"""Compare fresh and incremental Windward schedules in a new directory."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent


def run(module, *args):
    raw = subprocess.check_output([sys.executable, "-S", f"-m", f"director.{module}", *args])
    return json.loads(raw)


def snapshot(folder):
    return {p.name: (p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes())
            for p in folder.glob("*.schedule.json")}


def compare(root, name, source, *edit):
    cut = root / name
    run("motion", source, HERE / "paths.json", HERE / "contract.json",
        "--delay-seconds", "0.12503125", "--export", cut, *edit)
    work = root / "work"
    before = snapshot(work)
    # Pin the documented comparison independently of the generated export.
    reviewed = "aa27147fb833e17447b4df863004ecf6e93b5b35bfa002ec66bb7a30bc6b8d23"
    review = ["--review", "--expected-revision", reviewed] if edit else []
    result = run("sync", cut, work, *review)
    after = snapshot(work)
    fresh = root / f"{name}-fresh"
    run("sync", cut, fresh, *review)
    control = snapshot(fresh)
    written = 0
    for track, row in result["outputs"].items():
        filename = row["file"]
        content = after[filename][2]
        if content != control[filename][2]:
            raise ValueError(f"{name}: {filename} differs from fresh build")
        if row["action"] == "reuse":
            if before[filename] != after[filename]:
                raise ValueError(f"{name}: {filename} was rewritten")
        else:
            written += len(content)
        row["bytes"] = len(content)
        row["sha256"] = sha256(content).hexdigest()
        del row["reason"]
    return dict(cut=name, revision=result["revision"], warning_count=len(result["warnings"]),
                handoff_bytes=sum(p.stat().st_size for p in cut.iterdir()),
                fresh_bytes=sum(len(row[2]) for row in control.values()),
                incremental_bytes=written, outputs=result["outputs"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--review", action="store_true", required=True,
                        help="accept the documented four sunrise warnings for this comparison")
    root = parser.parse_args().directory
    root.mkdir(parents=True)
    source = HERE / "windward.json"
    mix = json.loads(source.read_text(encoding="utf-8"))
    attack = next(row for row in mix["bindings"] if row["id"] == "bus.mix_attack")
    attack["offsets_seconds"][0] = "-0.30"
    mixed = root / "mix.json"
    mixed.write_text(json.dumps(mix, indent=2), encoding="utf-8")
    results = [compare(root, "baseline", source),
               compare(root, "mix", mixed),
               compare(root, "sunrise", mixed, "--set", "sunrise", "21.90"),
               compare(root, "repeat", mixed, "--set", "sunrise", "21.9")]
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
