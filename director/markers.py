"""Signal conventions for the synthetic Pulse short only."""

from fractions import Fraction
from struct import iter_unpack

from .timeline import pair


class Pulse:
    def __init__(self, cut, channels):
        if cut["project"] != "Pulse" or channels != 2:
            raise ValueError("Pulse needs its stereo fixture")
        self.cut = cut
        self.hits = {name: [] for name in ("contact", "flash", "strike", "thunder")}
        self.active = [False, False]
        a, b = cut["cues"]["orbital.silence"]["points"]
        self.start = a["cue_sample"]
        self.stop = b["sample_end_exclusive"] if "sample_end_exclusive" in b else b["cue_sample"]
        if self.start >= self.stop:
            raise ValueError("empty orbital.silence")
        self.leak = None

    def picture(self, index, rgb):
        if rgb == b"\xff\xff\xff" * (len(rgb) // 3):
            self.hits["contact"].append(index)
        elif rgb == b"\x00\xff\xff" * (len(rgb) // 3):
            self.hits["flash"].append(index)

    def audio(self, start, pcm):
        for index, frame in enumerate(iter_unpack("<hh", pcm), start):
            if self.start <= index < self.stop and any(frame) and self.leak is None:
                self.leak = index
            for side, name in enumerate(("strike", "thunder")):
                active = frame[side] != 0
                if active and not self.active[side]:
                    self.hits[name].append(index)
                self.active[side] = active

    def report(self):
        cues = self.cut["cues"]
        rate = self.cut["sample_rate_hz"]
        rows = []
        for name, hits in self.hits.items():
            picture = name in ("contact", "flash")
            unit = "frame" if picture else "cue_sample"
            scale = Fraction(*self.cut["fps"]) if picture else Fraction(rate)
            point = cues[name]["points"][0]
            target = point[unit]
            diagnosis = "missing" if not hits else "multiple markers"
            if len(hits) == 1:
                diagnosis = "on time" if hits[0] == target else "early" if hits[0] < target else "late"
            row = dict(cue=name, unit=unit, authored_seconds=point["seconds"],
                       expected=target, expected_seconds=pair(target / scale),
                       observed=hits, observed_seconds=[pair(i / scale) for i in hits],
                       delta=[i - target for i in hits], diagnosis=diagnosis, passed=hits == [target])
            if name == "thunder":
                origin = cues["lightning"]["points"][0]["cue_sample"]
                row.update(lightning_sample=origin, expected_delay_samples=target - origin,
                           observed_delay_samples=[i - origin for i in hits])
            rows.append(row)
        rows.append(dict(cue="orbital.silence", expected_silent_samples=[self.start, self.stop],
                         first_nonzero_sample=self.leak, passed=self.leak is None,
                         diagnosis="silent" if self.leak is None else "audio in silence"))
        return rows
