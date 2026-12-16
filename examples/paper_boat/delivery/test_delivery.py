"""Data-only checks for delivery.py: no media, no Farm, no rendering."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path[:0] = [str(Path(__file__).resolve().parents[3])]
from examples.paper_boat.delivery import delivery as d  # noqa: E402


def story(**kw):
    s = dict(film_id="paper_boat", fps=24, frames=7200, sample_rate=48000,
             shots=[dict(id="titles", start=0, end=240, set="porch", action="title card"),
                    dict(id="porch_wide", start=240, end=6720, set="porch", action="film"),
                    dict(id="credits", start=6720, end=7200, set="card", action="credits")],
             lines=[dict(id="milo_hello", speaker="milo", start=300, end=360, text="Look at my boat!")],
             cues=dict(credits_in=6720),
             titles=[dict(id="title_main", start=24, end=216, text="The Paper Boat")],
             credits=[dict(id="credits_cast", start=6744, end=6960, text="Milo · Juniper"),
                      dict(id="credits_made", start=6960, end=7152, text="An original Aether short")])
    s.update(kw)
    return s


class Delivery(unittest.TestCase):
    def test_contract(self):
        self.assertEqual(d.story_problems(story()), [])
        gap = story(shots=[dict(id="a", start=0, end=100), dict(id="b", start=120, end=7200)])
        self.assertTrue(any("gap or overlap" in p for p in d.story_problems(gap)))
        self.assertTrue(d.story_problems(story(frames=720)))
        self.assertTrue(any("credits_in" in p for p in d.story_problems(story(cues={}))))

    def test_film_and_plan(self):
        f = d.film(story())
        self.assertEqual([(c["first"], c["end"]) for c in f["clips"]], [(0, 240), (240, 6720), (6720, 7200)])
        p = d.plan(story(), "/nowhere")
        self.assertEqual([j["key"] for j in p["jobs"]][-2:], ["master", "seek"])
        self.assertTrue(all("worker-03" in j["command"] for j in p["jobs"]))
        r = d.plan(story(), "/nowhere", revise=["porch_wide"])
        self.assertEqual([j["key"] for j in r["jobs"]], ["preview_porch_wide", "master", "seek"])
        runs = json.dumps(dict(key="preview_titles", state="published")) + "\n"
        self.assertEqual(d.resume(p, runs)[0]["key"], "preview_porch_wide")

    def test_lock_is_immutable(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "titles.json").write_text("{}")
            d.lock(story(), t, t / "locks.json", "titles")
            (t / "titles.json").write_text('{"x": 1}')
            with self.assertRaises(ValueError):
                d.lock(story(), t, t / "locks.json", "titles")
            locks = d.lock(story(), t, t / "locks.json", "titles", reason="fix")
            self.assertEqual([e["revision"] for e in locks["shots"]["titles"]], [1, 2])

    def test_captions(self):
        srt = "1\n00:00:12,500 --> 00:00:14,000\nMILO: Look at my boat!\n"
        rows = d.parse_captions(srt)
        self.assertEqual(d.caption_problems(story(), rows), [])
        self.assertTrue(d.caption_problems(story(), d.parse_captions(srt.replace("12,500", "11,000"))))

    def test_template_is_blocked(self):
        release = json.loads((Path(d.__file__).parent / "release.json").read_text())
        blockers = d.status(story(), release)
        self.assertTrue(blockers)
        self.assertTrue(any(b.startswith("evidence:") for b in blockers))


if __name__ == "__main__":
    unittest.main()
