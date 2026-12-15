"""Independent validation of the fixed Last Drop benchmark report. No renderer dependencies."""

import hashlib
import json
import re
from statistics import median

from .render import load
from .transfer import check

SMOKE = [[430, 434], [1014, 1018]]
LONG = [[420, 468], [1004, 1052]]
PARTS = {"motion": [0, 432, 456], "world": [432, 1016, 1032], "atmosphere": [1016, 1440, 1440]}


def seconds(value):
    check(type(value) in (float, int) and 0 < value < 86400, "invalid duration")
    return value


def verify_report(folder, *, operation):
    long = operation in ("benchmark-long", "benchmark-scale")
    windows = LONG if long else SMOKE
    incoming, witnesses = (96, 40) if long else (8, 4)
    modes = (
        {"p1": (1, 0), "p2": (2, 0), "p4": (4, 0), "f1": (1, 1), "f2": (1, 2), "f3": (1, 3)}
        if long
        else {"1": (1, 0), "2": (2, 0), "4": (4, 0)}
    )
    if operation == "benchmark-scale":
        modes = {f"p{n}": (n, 0) for n in (1, 4, 6, 8)}
        order = ["p1", "p4", "p6", "p8", "p1", "p6", "p8", "p4", "p1", "p8", "p4", "p6"]
    else:
        names = list(modes)
        order = names + names[2:] + names[:2] + names[4:] + names[:4] if long else names
    times = {name: [] for name in modes}
    expected = {"comparison.json", "timing.json", "farm.json"}
    if (folder / "attempt.json").is_file():
        expected.add("attempt.json")
    check(
        {p.name for p in folder.iterdir()} == expected,
        "unexpected benchmark files",
    )
    path = folder / "comparison.json"
    check(path.stat().st_size <= (8 if long else 1) * 1024 * 1024, "oversize benchmark report")
    data = load(path)
    check(data["matched_serial"] is True and data["windows"] == windows, "wrong benchmark test")
    check(
        all(data[k] is None for k in ("encoding_s", "gpu_overlap_s", "gpu_utilization")),
        "unmeasured benchmark metrics",
    )
    control = shared = None
    total = 0
    for name, trial in zip(order, data["trials"], strict=True):
        count, flights = modes[name]
        if long:
            check(trial["mode"] == name and trial["flights"] == flights, "wrong renderer mode")
        elapsed = seconds(trial["elapsed_s"])
        total += elapsed
        times[name].append(elapsed)
        check(
            (trial["processes"], trial["incoming"], trial["witnesses"])
            == (count, incoming, witnesses)
            and trial["incoming_fps"] == incoming / elapsed,
            "wrong trial totals",
        )
        step = (windows[0][1] - windows[0][0]) // count
        ranges = [(a, a + step) for start, stop in windows for a in range(start, stop, step)]
        identities = []
        for (a, b), chunk in zip(ranges, trial["chunks"], strict=True):
            check(chunk.get("flights", 0) == flights, "wrong lane count")
            spec = chunk["spec"]
            s = spec["shared"]
            if shared is None:
                shared = s
            check(
                s == shared
                and s["renderer"]
                and spec["parts"] == PARTS
                and spec["range"] == [a, b]
                and seconds(chunk["elapsed_s"]) <= elapsed
                and (s["width"], s["height"], s["seed"], s["spp"], spec["batch"])
                == (1920, 804, 15, 2, 1),
                "wrong chunk settings",
            )
            expected = [
                (f, name, f >= cut)
                for f in range(a, b)
                for name, (first, cut, end) in PARTS.items()
                if first <= f < end
            ]
            for ticket, ((f, part, witness), row) in enumerate(
                zip(expected, chunk["rows"], strict=True), 1
            ):
                if flights:
                    check(
                        row["ticket"] == ticket and row["lane"] == (ticket - 1) % flights,
                        "wrong flight order",
                    )
                check(
                    row["frame"] == f
                    and row["part"] == row["provenance"]["part"] == part
                    and row["witness"] is witness
                    and row["reused"] is False,
                    "wrong benchmark schedule",
                )
                check(
                    seconds(row["native_s"]) <= seconds(row["seconds"]) <= chunk["elapsed_s"]
                    and (row["gpu_s"] is None or seconds(row["gpu_s"]) <= row["native_s"]),
                    "invalid row timing",
                )
                hashes = tuple(row[k] for k in ("key", "pixels", "sha256"))
                check(all(re.fullmatch("[0-9a-f]{64}", h) for h in hashes), "invalid hash")
                if identities and identities[-1][0] == f:
                    check(identities[-1][1][1:] == hashes[1:], "join mismatch")
                identities.append((f, hashes))
        if control is None:
            control = identities
        check(control == identities, "benchmark differs from serial")
    serial = median(times[order[0]])
    expected_summary = {
        str(count): {
            "min_s": min(values),
            "max_s": max(values),
            "median_s": median(values),
            "incoming_fps": incoming / median(values),
            "speedup": serial / median(values),
        }
        for count, values in times.items()
    }
    check(data["summary"] == expected_summary, "wrong benchmark summary")
    check(total <= seconds(load(folder / "timing.json")["total"]), "invalid worker time")


def verify_winner(folder, raw):
    comparison = json.loads(raw)
    winner = min(
        (trial["mode"] for trial in comparison["trials"]),
        key=lambda mode: comparison["summary"][mode]["median_s"],
    )
    render = load(folder / "render.json")
    info = render["benchmark"]
    check(
        info["comparison_sha256"] == hashlib.sha256(raw).hexdigest() and info["mode"] == winner,
        "film does not match winning benchmark",
    )
    chunks = comparison["trials"][0]["chunks"]
    check(
        all(chunk["spec"]["shared"] == render["shared"] for chunk in chunks),
        "film renderer or inputs differ from benchmark",
    )
    control = [r for chunk in chunks for r in chunk["rows"]]
    film = [json.loads(line) for line in (folder / "ready.jsonl").read_bytes().splitlines()]
    sample = [r for r in film if any(a <= r["frame"] < b for a, b in LONG)]
    for a, b in zip(control, sample, strict=True):
        check(
            all(a[key] == b[key] for key in ("frame", "witness", "key", "pixels", "sha256")),
            "film differs from published benchmark",
        )
