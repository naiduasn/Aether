"""Independent validation of the fixed Last Drop smoke report. No renderer dependencies."""

import re

from .render import load
from .transfer import check

WINDOWS = [[430, 434], [1014, 1018]]
PARTS = {"motion": [0, 432, 456], "world": [432, 1016, 1032], "atmosphere": [1016, 1440, 1440]}


def seconds(value):
    check(type(value) in (float, int) and 0 < value < 86400, "invalid duration")
    return value


def verify_report(folder):
    check(
        {p.name for p in folder.iterdir()} == {"comparison.json", "timing.json", "farm.json"},
        "unexpected benchmark files",
    )
    path = folder / "comparison.json"
    check(path.stat().st_size <= 1024 * 1024, "oversize smoke report")
    data = load(path)
    check(data["matched_serial"] is True and data["windows"] == WINDOWS, "wrong smoke test")
    check(
        all(data[k] is None for k in ("encoding_s", "gpu_overlap_s", "gpu_utilization")),
        "unmeasured benchmark metrics",
    )
    control = shared = None
    total = 0
    for count, trial in zip((1, 2, 4), data["trials"], strict=True):
        elapsed = seconds(trial["elapsed_s"])
        total += elapsed
        if count == 1:
            serial = elapsed
        check(
            (trial["processes"], trial["incoming"], trial["witnesses"]) == (count, 8, 4)
            and trial["incoming_fps"] == 8 / elapsed,
            "wrong trial totals",
        )
        check(
            data["summary"][str(count)]
            == {
                "min_s": elapsed,
                "max_s": elapsed,
                "median_s": elapsed,
                "incoming_fps": 8 / elapsed,
                "speedup": serial / elapsed,
            },
            "wrong benchmark summary",
        )
        step = 4 // count
        ranges = [(a, a + step) for start, stop in WINDOWS for a in range(start, stop, step)]
        identities = []
        for (a, b), chunk in zip(ranges, trial["chunks"], strict=True):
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
            for (f, name, witness), row in zip(expected, chunk["rows"], strict=True):
                check(
                    row["frame"] == f
                    and row["part"] == row["provenance"]["part"] == name
                    and row["witness"] is witness
                    and row["reused"] is False,
                    "wrong smoke schedule",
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
        if count == 1:
            control = identities
        check(control == identities, "benchmark differs from serial")
    check(total <= seconds(load(folder / "timing.json")["total"]), "invalid worker time")
