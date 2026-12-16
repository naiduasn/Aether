"""Run with python -B -m unittest examples.paper_boat.post.test_post.

Set PAPER_BOAT_D_RESULT and PAPER_BOAT_E_PROJECTS to use alternative snapshots.
All build output is data written beneath ~/.aether/verification.
"""

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from director import cartoon
from examples.paper_boat.post import assemble, build

STORY = build.FILM / "story/story.json"
SCRATCH = Path.home() / ".aether/verification"
D_RESULT = SCRATCH / "paper-boat-1.5d-c30cb9b/parent.t8K1TgKi/result"
E_PROJECTS = SCRATCH / "paper-boat-1.5e-stage3.Q1He1AZQ/projects"
OUTPUTS = {"sound.json", "film.json", "titles.json", "cue_sheet.json", "paper_boat.srt", "paper_boat.vtt"}


def build_data(out, story=STORY, voices=None, performance=None):
    with redirect_stdout(io.StringIO()):
        build.build(out, story, voices, performance)


def caption_rows(path):
    pattern = re.compile(r"(\d{2}):(\d{2}):(\d{2})[.,](\d{3})")

    def millis(stamp):
        h, m, s, ms = map(int, pattern.fullmatch(stamp).groups())
        return ((h * 60 + m) * 60 + s) * 1000 + ms

    rows = []
    for block in path.read_text(encoding="utf-8").strip().split("\n\n"):
        if block == "WEBVTT" or block.startswith("NOTE "):
            continue
        lines = block.splitlines()
        if path.suffix == ".srt":
            index, *lines = lines
            if index != str(len(rows) + 1):
                raise AssertionError(f"Unexpected SRT index {index}")
        start, end = map(millis, lines[0].split(" --> "))
        rows.append((start, end, "\n".join(lines[1:])))
    return rows


def scratch_for(test_case):
    SCRATCH.mkdir(parents=True, exist_ok=True)
    scratch = TemporaryDirectory(dir=SCRATCH, prefix="paper-boat-post-test.")
    test_case.addClassCleanup(scratch.cleanup)
    return Path(scratch.name)


class PostTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = scratch_for(cls)
        cls.out = cls.root / "base"
        build_data(cls.out)
        cls.story = build.read(STORY)
        cls.sheet = build.read(cls.out / "cue_sheet.json")
        cls.sound = build.read(cls.out / "sound.json")
        cls.sounds = {row["id"]: row for row in cls.sound["sounds"]}

    def test_cli_is_repeatable_and_writes_only_data(self):
        out = self.root / "cli"
        subprocess.run(
            [sys.executable, "-B", str(build.HERE / "build.py"), str(out), "--story", str(STORY)],
            check=True, capture_output=True, text=True,
        )
        self.assertEqual({p.name for p in out.iterdir()}, OUTPUTS)
        self.assertEqual({p.name for p in self.out.iterdir()}, OUTPUTS)
        for name in sorted(OUTPUTS):
            with self.subTest(file=name):
                self.assertEqual((self.out / name).read_bytes(), (out / name).read_bytes())

    def test_story_clock_and_unmapped_edit(self):
        self.assertEqual(
            tuple(self.sheet[k] for k in ("fps", "frames", "sample_rate", "samples_per_frame")),
            (24, 7200, 48000, 2000),
        )
        film = build.read(self.out / "film.json")
        self.assertEqual(self.sheet["unmapped_shots"], [shot["id"] for shot in self.story["shots"]])
        self.assertEqual(
            [(clip["id"], clip["first"], clip["end"]) for clip in film["clips"]],
            [(shot["id"], shot["start"], shot["end"]) for shot in self.story["shots"]],
        )
        self.assertEqual(len(self.sounds), len(self.sound["sounds"]))
        for row in self.sounds.values():
            with self.subTest(sound=row["id"]):
                self.assertGreater(row["frames"], 0)
                self.assertGreaterEqual(row["at"], 0)
                self.assertLessEqual(row["at"] + row["frames"], 7200)
        self.assertEqual(set(self.sheet["line_timing"].values()), {"story"})

    def test_score_anchors_and_part_timing(self):
        cues = {cue["id"]: cue for cue in self.sheet["music"]}
        self.assertEqual(len(cues), len(build.read(build.HERE / "score.json")["cues"]))
        for cue, frame in {
            "m01_title": 0, "m03_boat_motif": 432, "m05_to_pond": 1632,
            "m08_launch_2": 2856, "m09_sink_2": 2928, "m10_slip": 3060,
            "m12_choice": 3648, "m13_sail": 4680, "m17_credits": 6720,
        }.items():
            self.assertEqual(cues[cue]["at"], frame, cue)
        for cue in cues.values():
            for i, part in enumerate(cue["parts"]):
                sid = f"{cue['id']}_{i}_{part['instrument']}"
                with self.subTest(sound=sid):
                    row = self.sounds[sid]
                    self.assertEqual(row["at"], cue["at"])
                    self.assertEqual(row["args"]["instrument"], part["instrument"])
                    self.assertEqual(row["at"] + row["frames"], part["end"])
                    self.assertEqual(row["frames"] / 24, row["args"]["seconds"])
                    self.assertEqual(len(row["args"]["notes"]), part["notes"])
                    cartoon.foley_args(row["generator"], row["args"], sid)
        # The credits phrase and every release finish about a second before the film ends; the black stays.
        for i, part in enumerate(cues["m17_credits"]["parts"]):
            row = self.sounds[f"m17_credits_{i}_{part['instrument']}"]
            self.assertLessEqual(row["at"] + row["frames"], 7200)
            end = max(n[0] + n[2] + build.RELEASE[part["instrument"]] for n in row["args"]["notes"])
            self.assertLessEqual(row["at"] + end * 24, 7176)

    def test_music_release_is_never_cut(self):
        for row in self.sounds.values():
            if row["generator"] == "tune" and row.get("stem") != "ambience":
                release = build.RELEASE[row["args"]["instrument"]]
                for n in row["args"]["notes"]:
                    self.assertLessEqual(n[0] + n[2] + release, row["args"]["seconds"] + 1e-9, row["id"])
        with self.assertRaisesRegex(ValueError, "cut before their release"):
            build.tune_sound("late", 0, [[0, 60, 3.9, 1]], 96, 0)

    def test_foley_fits_the_headroom_budget(self):
        plan = build.read(build.HERE / "sound.json")
        room = plan["mix"]["foley_headroom"]
        for fx in plan["foley"]:
            size = fx["args"].get("size", 1) if fx["generator"] == "impact" else 1
            self.assertLessEqual(size, 1, fx["id"])
            level = 10 ** (fx["gain_db"] / 20) * fx["args"]["intensity"] * size ** 0.5
            self.assertLessEqual(level * room["peak_per_level"][fx["generator"]], room["budget"], fx["id"])
        # The two events worker-03 measured over 0 dBTP at 20fda3c, as they were, are refused.
        loud = json.loads(json.dumps(plan))
        for fx in loud["foley"]:
            if fx["id"] == "launch_1_splash":
                fx.update(gain_db=-9, args={"surface": "water", "intensity": 0.7, "size": 1.8})
        from unittest import mock
        real = build.read
        with mock.patch.object(build, "read", lambda path: loud if Path(path).name == "sound.json" else real(path)):
            with self.assertRaisesRegex(ValueError, "launch_1_splash predicts a normalized peak"):
                build.plan_post(self.story)

    def test_release_times_match_resonance(self):
        from resonance.tune import VOICES
        self.assertEqual(build.RELEASE, {k: v["release"] for k, v in VOICES.items()})

    def test_quiet_windows_have_no_score_overlap(self):
        """A note sounds for its length plus its instrument's release, until the sound's window ends."""
        windows = {q["id"]: (q["start"], q["end"]) for q in self.sheet["quiet"]}
        self.assertEqual(windows, {"after_sink_2": (2988, 3060), "the_choice": (3420, 3648)})
        for row in self.sounds.values():
            if row["generator"] != "tune" or row.get("stem") == "ambience":
                continue
            release = build.RELEASE[row["args"]["instrument"]]
            for start, pitch, length, *_ in row["args"]["notes"]:
                onset = row["at"] + start * 24
                end = min(row["at"] + (start + length + release) * 24, row["at"] + row["frames"])
                for name, (a, b) in windows.items():
                    if onset < b and a < end:
                        self.fail(f"{row['id']} pitch {pitch} spans [{onset:g}, {end:g}) "
                                  f"and overlaps {name} [{a}, {b})")

    def test_ducking_scales_note_velocity_and_leaves_other_levels(self):
        cue = next(c for c in self.sheet["music"] if c["id"] == "m04_galleon")
        self.assertEqual([p["ducked"] for p in cue["parts"]], [3, 1])
        notes = self.sounds["m04_galleon_0_pluck"]["args"]["notes"]
        scale = 10 ** (-9 / 20)
        self.assertEqual([n[3] for n in notes],
                         [0.7, 0.6, 0.7, round(0.8 * scale, 4),
                          round(0.4 * scale, 4), round(0.7 * scale, 4)])
        self.assertEqual(self.sounds["galleon_creak"]["gain_db"], -17)
        self.assertEqual(self.sounds["porch_chimes_240"]["gain_db"], -30)

    def test_foley_and_ambience_follow_actions_and_sets(self):
        for sid, frame, span, generator in (
            ("boat_unfold", 422, 16, "rustle"), ("launch_1_splash", 2342, 8, "impact"),
            ("sink_1_glug", 2640, 8, "impact"), ("catch_grab", 3120, 8, "impact"),
            ("give_paper", 4440, 13, "rustle"), ("gift_paper", 5983, 18, "rustle"),
        ):
            with self.subTest(sound=sid):
                row = self.sounds[sid]
                self.assertEqual((row["at"], row["frames"], row["generator"]), (frame, span, generator))
        drips = [row for row in self.sound["sounds"] if row["id"].startswith("galleon_drips_")]
        self.assertEqual([row["at"] for row in drips], [3288, 3299, 3310, 3320])
        self.assertEqual(len({row["seed"] for row in drips}), 4)
        beds = self.sheet["beds"]
        self.assertEqual([(b["set"], b["start"], b["end"]) for b in beds],
                         [("porch", 240, 1920)] * 2 + [("pond", 1920, 5760)] * 2
                         + [("porch", 5760, 6720)] * 2)
        for bed in beds:
            row = self.sounds[bed["id"]]
            self.assertEqual(row["stem"], "ambience")
            self.assertEqual((row["at"], row["at"] + row["frames"]), (bed["start"], bed["end"]))

    def test_captions_match_across_formats_with_timed_sdh(self):
        srt, vtt = (self.out / f"paper_boat.{ext}" for ext in ("srt", "vtt"))
        self.assertTrue(vtt.read_text().startswith("WEBVTT\n\nNOTE "))
        rows = caption_rows(srt)
        self.assertEqual(rows, caption_rows(vtt))
        self.assertEqual(len(rows), self.sheet["captions"])
        self.assertEqual(
            [(a, b, label) for a, b, label in rows if label.startswith(("MILO: ", "JUNIPER: "))],
            [(round(line["start"] * 1000 / 24), round(line["end"] * 1000 / 24),
              f"{line['speaker'].upper()}: {line['text']}") for line in self.story["lines"]],
        )
        self.assertIn((35000, 36417, "[Thump]"), rows)
        self.assertIn((105000, 106500, "[Bubbles]"), rows)
        self.assertEqual(sum(text == "[Bubbles]" for _, _, text in rows), 1)
        self.assertIn((152000, 153500, "♪ soft music ♪"), rows)
        self.assertIn((80000, 81500, "[Breeze over water]"), rows)
        for (_, end, _), (start, _, _) in zip(rows, rows[1:]):
            self.assertGreaterEqual(start - end, 83)

    def test_cards_are_the_story_text_and_ranges(self):
        cards = build.read(self.out / "titles.json")
        story = [(t["id"], t["start"], t["end"], t["text"]) for k in ("titles", "credits") for t in self.story[k]]
        self.assertEqual([(t["id"], t["start"], t["end"], t["text"]) for t in cards["cards"]], story)
        self.assertEqual(cards["black"], self.story["cues"]["black"])
        self.assertNotIn("pending", json.dumps(cards))

    def test_voice_override_moves_caption_and_dialogue_on_same_clock(self):
        voices = self.root / "override.json"
        voices.write_text(json.dumps({"lines": [{"id": "milo_look_what", "start": 678, "end": 750}]}))
        out = self.root / "overridden"
        build_data(out, voices=voices)
        line = build.read(out / "sound.json")["dialogue"][0]
        self.assertEqual((line["clip"], line["at"], line["end"]), ("milo_look_what", 678, 750))
        self.assertEqual(build.read(out / "cue_sheet.json")["line_timing"]["milo_look_what"], "voices")
        self.assertIn((28250, 31250, "MILO: Juniper! Look what I made!"), caption_rows(out / "paper_boat.srt"))

    def test_note_window_boundaries(self):
        report = {}
        row = build.tune_sound(
            "boundary", 0,
            [[0, 60, 1, 1], [1, 62, 1, 1], [2, 64, 1, 1], [3, 65, 1, 1], [4, 67, 1, 1]],
            96, 0, stem="ambience", quiet=[(48, 72)], duck=[(24, 48)], duck_scale=0.5, report=report,
        )  # an ambience loop may be cut at its window's end; music may not (test_music_release_is_never_cut)
        # [1, 62] would ring into the quiet window at frame 48: it is shortened so its 0.12 s release ends there.
        self.assertEqual(row["args"]["notes"], [[0, 60, 1, 1], [1, 62, 0.8799, 0.5], [3, 65, 1, 1]])
        self.assertEqual(report, {"notes": 3, "ducked": 1, "dropped_quiet": 1, "shortened_quiet": 1, "cut_at_film_end": 1})
        self.assertLessEqual(24 + (0.8799 + build.RELEASE["mallet"]) * 24, 48)

    def test_sink_2_rings_out_before_the_pause(self):
        cue = next(c for c in self.sheet["music"] if c["id"] == "m09_sink_2")
        self.assertEqual([(p["shortened_quiet"], p["dropped_quiet"], p["end"]) for p in cue["parts"]], [(1, 0, 2988)])
        row = self.sounds["m09_sink_2_0_bass"]
        start, pitch, length = row["args"]["notes"][-1][:3]
        self.assertEqual(pitch, 43)
        self.assertLessEqual(row["at"] + (start + length + build.RELEASE["bass"]) * 24, 2988)

    def test_bad_story_is_rejected_before_outputs(self):
        for case, update, message in (
            ("fps", lambda story: story.update(fps=25), "expects 24 fps"),
            ("gap", lambda story: story["shots"][1].update(start=241), "expected it to start at 240"),
            ("anchor", lambda story: story["cues"].pop("glug"), "no cue for .*glug"),
            ("quiet", lambda story: story["cues"].update(choice=3640, slump=3700), "quiet window the_choice"),
        ):
            with self.subTest(case=case):
                path = self.root / f"{case}.json"
                story = build.read(STORY)
                update(story)
                path.write_text(json.dumps(story))
                out = self.root / f"bad-{case}"
                with self.assertRaisesRegex(ValueError, message):
                    build_data(out, story=path)
                self.assertFalse(out.exists())

    def test_bad_d_and_e_rows_are_rejected_before_outputs(self):
        for component, payload, message in (
            ("voices", {"lines": [{"id": "unknown"}]}, "voices name lines .*unknown"),
            ("voices", {"lines": [{"id": "milo_look_what", "end": 672}]}, "line milo_look_what is"),
            ("performance", {"shots": [{"id": "unknown"}]}, "performance names shots .*unknown"),
        ):
            with self.subTest(component=component, payload=payload):
                path = self.root / f"bad-{component}.json"
                path.write_text(json.dumps(payload))
                out = self.root / "bad-input"
                with self.assertRaisesRegex(ValueError, message):
                    build_data(out, **{component: path})
                self.assertFalse(out.exists())


class SnapshotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = Path(os.environ.get("PAPER_BOAT_D_RESULT", D_RESULT))
        cls.e = Path(os.environ.get("PAPER_BOAT_E_PROJECTS", E_PROJECTS))
        for override, base, names in (
            ("PAPER_BOAT_D_RESULT", cls.d, ("library", "voices/manifest.json", "voices/dialogue.json")),
            ("PAPER_BOAT_E_PROJECTS", cls.e, ("shots.json", "sequence.json")),
        ):
            missing = [str(base / name) for name in names if not (base / name).exists()]
            if missing:
                if override in os.environ:
                    raise FileNotFoundError(", ".join(missing))
                raise unittest.SkipTest(f"Verification snapshot unavailable: {', '.join(missing)}")
        cls.scratch = scratch_for(cls)
        cls.out = cls.scratch / "post"
        build_data(cls.out, voices=cls.d / "voices/manifest.json", performance=cls.e / "shots.json")
        cls.stage = cls.scratch / "stage"
        with redirect_stdout(io.StringIO()):
            cls.result = assemble.assemble(cls.stage, STORY, cls.d, cls.e)

    def test_silent_placeholder_voices_do_not_duck_music(self):
        sheet = build.read(self.out / "cue_sheet.json")
        manifest = build.read(self.d / "voices/manifest.json")
        silent = [l["id"] for l in manifest["lines"] if l["take"] is None]
        self.assertEqual(sheet["silent_placeholder_lines"], silent)
        self.assertEqual(sheet["ducking_lines"], [l["id"] for l in manifest["lines"] if l["take"] is not None])
        if len(silent) == len(manifest["lines"]):
            self.assertEqual(sum(p["ducked"] for c in sheet["music"] for p in c["parts"]), 0)

    def test_assembly_preflight_passes(self):
        self.assertEqual({k: v for k, v in self.result["checks"].items() if not v}, {})
        projects = sorted(p.name for p in (self.stage / "projects").iterdir())
        self.assertEqual(projects, sorted([s["project"] for s in build.read(self.e / "shots.json")["shots"]] + ["film.json"]))
        for ext in ("srt", "vtt"):
            self.assertEqual((self.stage / f"delivery/paper_boat.{ext}").read_bytes(), (self.out / f"paper_boat.{ext}").read_bytes())

    def test_acting_shots_keep_e_lock_picture_and_fields(self):
        for sid, rec in self.result["projects"].items():
            if sid in assemble.CARDS:
                continue
            with self.subTest(shot=sid):
                self.assertTrue(rec["lock_kept"] and rec["picture_kept"] and rec["schedule_kept"] and rec["only_sounds_changed"])

    def test_cards_draw_story_text_boat_and_black(self):
        story = build.read(STORY)
        title = build.read(self.stage / "projects/title.json")
        credits = build.read(self.stage / "projects/credits.json")
        lib = self.stage / "library"
        pic = cartoon.prepare(lib, title, 1920, 1080)["picture"]
        self.assertEqual(pic["ownership"]["boat"][0]["owner"], "card.seat")
        heave = [r[2] for r in pic["tracks"]["card/float"]["y"]]
        self.assertGreater(max(heave), 2)
        self.assertLess(min(heave), -2)
        for t in story["titles"]:
            rows = pic["tracks"][f"card/text_{t['id']}"]["drawing"]
            self.assertEqual([r for r in rows], [[t["start"], f"card/{t['id']}"], [t["end"], None]])
        pic = cartoon.prepare(lib, credits, 1920, 1080)["picture"]
        self.assertTrue({"paper_boat", "small_boat_tipped"} <= set(pic["ownership"]))
        self.assertFalse({"milo", "juniper"} & set(credits["refs"]))
        self.assertEqual(pic["tracks"]["card/black"]["drawing"], [[story["cues"]["black"], "card/black"]])
        for t in story["credits"]:
            rows = pic["tracks"][f"card/text_{t['id']}"]["drawing"]
            self.assertEqual(rows[0], [t["start"], f"card/{t['id']}"])
        # Both boats sit on the table top, apart.
        boats = []
        for b in ("paper_boat", "small_boat_tipped"):
            x = next(a["joints"]["root"]["x"] for a in credits["actions"] if a["actor"] == f"{b}_carrier")
            xs = [q[0] for d in build.read(lib / f"props/{b}/1.json")["drawings"].values() for sh in d for q in sh["poly"]]
            boats.append((x + min(xs), x + max(xs)))
        self.assertLess(boats[0][1], boats[1][0])
        cards = {rel: build.read(lib / rel) for rel in ("cast/pb_title_card/1.json", "cast/pb_credits_card/1.json")}
        for t in story["credits"]:  # a translucent dark plate behind each credit line
            self.assertRegex(cards["cast/pb_credits_card/1.json"]["drawings"][t["id"]][0]["fill"], "^#1d3a4a[0-9a-f]{2}$")
        self.assertNotIn("pending", json.dumps(cards))
        self.assertEqual(set(cards["cast/pb_credits_card/1.json"]["drawings"]), {"black"} | {t["id"] for t in story["credits"]})

    def test_tampered_e_pin_is_refused(self):
        import shutil
        bad = self.scratch / "bad-e"
        shutil.copytree(self.e, bad)
        project = build.read(bad / "wobble.json")
        project["library"]["files"]["library.json"] = "0" * 64
        (bad / "wobble.json").write_text(json.dumps(project))
        with self.assertRaisesRegex(ValueError, "e_locks_pin_d_library"):
            assemble.assemble(self.scratch / "bad-stage", STORY, self.d, bad)
        self.assertFalse((self.scratch / "bad-stage").exists())

    def test_d_dialogue_and_library_fit_in_all_e_projects(self):
        manifest = build.read(self.d / "voices/manifest.json")
        fragment = build.read(self.d / "voices/dialogue.json")
        sound = build.read(self.out / "sound.json")
        sheet = build.read(self.out / "cue_sheet.json")
        self.assertEqual(sheet["line_timing"], {line["id"]: "voices" for line in manifest["lines"]})
        self.assertEqual(
            [{k: v for k, v in line.items() if k != "gain_db"} for line in sound["dialogue"]],
            fragment["dialogue"],
        )
        self.assertEqual(fragment["refs"], {line["id"]: line["ref"] for line in manifest["lines"]})
        expected_dialogue = [(line["ref"], line["start_sample"]) for line in manifest["lines"]]
        for clip in build.read(self.e / "sequence.json")["clips"]:
            with self.subTest(project=clip["project"]):
                project = build.read(self.e / clip["project"])
                self.assertEqual(project["refs"] | fragment["refs"], project["refs"])
                prepared = cartoon.prepare(self.d / "library", dict(project, **sound), 960, 540)
                self.assertEqual(prepared["schedule"]["frames"], 7200)
                self.assertEqual(prepared["schedule"]["samples_per_channel"], 14_400_000)
                self.assertEqual(
                    [(row["clip"], row["start_sample"]) for row in prepared["sound"]
                     if row.get("stem") == "dialogue"], expected_dialogue,
                )

    def test_mapped_edit_matches_e_trims_and_cuts(self):
        e_edit = build.read(self.e / "sequence.json")
        f_edit = build.read(self.out / "film.json")
        sheet = build.read(self.out / "cue_sheet.json")
        self.assertEqual(sheet["unmapped_shots"], [])
        self.assertEqual(len(f_edit["clips"]), len(e_edit["clips"]))
        at = 0
        for f, e in zip(f_edit["clips"], e_edit["clips"]):
            with self.subTest(shot=e["id"]):
                self.assertEqual({key: f[key] for key in e}, e)
                self.assertEqual(f.get("film_start", at), at)
                at += e["end"] - e["first"]
        self.assertEqual(at, 7200)

    def test_mapped_film_is_strict_and_equals_e_sequence(self):
        self.assertEqual(build.read(self.out / "film.json"), build.read(self.e / "sequence.json"))

    def test_mapped_film_uses_director_sequence_schema(self):
        film = build.read(self.out / "film.json")
        e_sequence = build.read(self.e / "sequence.json")
        self.assertEqual(
            (set(film), set(film["clips"][0]), set(film["clips"][1])),
            (set(e_sequence), set(e_sequence["clips"][0]), set(e_sequence["clips"][1])),
        )


if __name__ == "__main__":
    unittest.main()
