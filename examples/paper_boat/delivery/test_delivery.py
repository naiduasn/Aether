"""Data-only unit checks for delivery.py: no media, no Farm, no rendering."""

import json
from pathlib import Path
import sys
import unittest

sys.path[:0] = [str(Path(__file__).resolve().parents[3])]
from examples.paper_boat.delivery import delivery as d  # noqa: E402


def story(**kw):
    s = dict(film_id="paper_boat", fps=24, frames=7200, sample_rate=48000,
             shots=[dict(id="titles", start=0, end=240, set="card", action="title card"),
                    dict(id="porch_wide", start=240, end=6720, set="porch", action="film"),
                    dict(id="credits", start=6720, end=7200, set="card", action="credits")],
             lines=[dict(id="milo_hello", speaker="milo", start=300, end=360, text="Look at my boat!")],
             cues=dict(credits_in=6720),
             titles=[dict(id="title_main", start=24, end=216, text="The Paper Boat")],
             credits=[dict(id="credits_cast", start=6744, end=6960, text="Milo · Juniper"),
                      dict(id="credits_made", start=6960, end=7152, text="An original Aether short")])
    s.update(kw)
    return s


def observation(onset=600048, scheduled=600000, instance="line_0_milo_hello"):
    return dict(instance=instance, onset_sample=onset, scheduled_sample=scheduled, contribution_sha256="c" * 64)


class Delivery(unittest.TestCase):
    def test_contract(self):
        self.assertEqual(d.story_problems(story()), [])
        gap = story(shots=[dict(id="a", start=0, end=100), dict(id="b", start=120, end=7200)])
        self.assertTrue(any("gap or overlap" in p for p in d.story_problems(gap)))
        self.assertTrue(d.story_problems(story(frames=720)))
        self.assertTrue(any("credits_in" in p for p in d.story_problems(story(cues={}))))
        self.assertTrue(any("inside one shot" in p for p in d.story_problems(
            story(lines=[dict(id="x", speaker="milo", start=230, end=250, text="x")]))))

    def test_the_approved_story_passes(self):
        self.assertEqual(d.story_problems(d.read(d.HERE.parent / "story" / "story.json")), [])

    def test_parts_are_cut_aligned_and_within_budget(self):
        self.assertEqual(d.parts(story(), 960, 100e9), [(0, 7200)])
        per = 1920 * 1080 * 4
        self.assertEqual(d.parts(story(), 1920, per * 6500), [(0, 240), (240, 6720), (6720, 7200)])
        self.assertEqual(d.parts(story(), 1920, per * 3000),
                         [(0, 240), (240, 3240), (3240, 6240), (6240, 7200)])
        with self.assertRaisesRegex(ValueError, "no 1920-wide frame"):
            d.parts(story(), 1920, per - 1)
        real = d.read(d.HERE.parent / "story" / "story.json")
        ranges = d.parts(real, 1920, 20e9)
        self.assertEqual((ranges[0][0], ranges[-1][1]), (0, 7200))
        self.assertTrue(all(a[1] == b[0] and a[1] in d.cuts_of(real) for a, b in zip(ranges, ranges[1:])))
        self.assertTrue(all((b - a) * per <= 20e9 for a, b in ranges))

    def test_estimates(self):
        e = d.estimate(1920, 7200, shots=32)
        self.assertEqual(e["raw_frames"], 1920 * 1080 * 4 * 7200)
        self.assertEqual(e["avoided_stems"], 31 * d.STEM_SET_BYTES)
        self.assertEqual(d.STEM_SET_BYTES, 691200440)  # r2: one float64 bus and four float32 stems, full length

    def test_onsets(self):
        s = story()
        every = lambda o: {k: dict(onsets=[o]) for k in ("titles", "porch_wide", "credits")}  # noqa: E731
        self.assertEqual(d.onset_problems(s, every(observation())), ([], [], {"milo_hello": 48}))
        sched, aud, _ = d.onset_problems(s, every(observation(onset=None)))
        self.assertEqual((sched, len(aud)), ([], 1))  # silence is a voice problem, scheduling is fine
        self.assertTrue(d.onset_problems(s, every(observation(onset=620000, scheduled=620000)))[0])
        self.assertTrue(d.onset_problems(s, every(observation(onset=720000)))[1])
        src = every(observation())
        src["porch_wide"] = dict(onsets=[observation(onset=None)])
        self.assertTrue(d.onset_problems(s, src)[0])  # one source disagrees about the shared bus
        self.assertTrue(d.onset_problems(s, dict(porch_wide=dict(onsets=[]), credits=dict(onsets=[observation()])))[0])
        self.assertTrue(d.onset_problems(s, every(observation(instance="line_0_big_milo_hello")))[0])

    def test_bus(self):
        good = dict(onsets=[observation(), observation(instance="sound_3_splash")], score_pcm_sha256="5", stems={"m": "1"})
        self.assertEqual(d.bus_problems(dict(a=good, b=dict(good, onsets=list(reversed(good["onsets"]))))), [])
        odd = dict(good, onsets=[observation(), observation(instance="sound_3_splash", onset=9)])
        self.assertTrue(d.bus_problems(dict(a=good, b=odd)))
        self.assertTrue(d.bus_problems(dict(a=good, b=dict(good, score_pcm_sha256="6"))))

    def test_captions(self):
        srt = "1\n00:00:12,500 --> 00:00:14,000\nMILO: Look at my boat!\n"
        self.assertEqual(d.caption_problems(story(), d.parse_captions(srt)), [])
        self.assertTrue(d.caption_problems(story(), d.parse_captions(srt.replace("12,500", "11,000"))))

    def test_template_is_blocked(self):
        release = json.loads((d.HERE / "release.json").read_text())
        self.assertEqual(release["status"], "blocked")
        self.assertTrue(d.release_problems(release, story()))


if __name__ == "__main__":
    unittest.main()
