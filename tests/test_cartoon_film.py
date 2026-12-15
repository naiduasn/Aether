"""Data-only regression checks for the two-location Tea-cake short."""

from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from director import cartoon, speech
from examples.biscuit import film_art, film_check, scene_voices
from resonance import tune

HERE = Path(__file__).resolve().parents[1] / "examples/biscuit"
LIBRARY = HERE / "library"
ART = (
    "sets/bakery/1.json", "sets/terrace/1.json", "props/teacake_plate/1.json",
    "props/teacake/1.json", "props/teacake_bite/1.json", "cast/milo/5.json",
    "cast/juniper/4.json",
)
PARENT_CAST = {
    "cast/milo/4.json": "7b47bb2f5b14b25121cd13f94806f2758fb8f711972da524e6a7326b6ac5ee3d",
    "cast/juniper/3.json": "432ff65a415e5b07d043737c23c259bcd5a8a836278a29f8d3bcfa45ca60fd8b",
}
# Representative bake outputs used only to exercise the data paths.
IMPACTS = {"land": 878, "bounce": 886}


def frame(project, value):
    return project["cues"][value] if isinstance(value, str) else value


def caption_ms(stamp, sep):
    clock, millis = stamp.split(sep)
    hours, minutes, seconds = map(int, clock.split(":"))
    return (hours * 3600 + minutes * 60 + seconds) * 1000 + int(millis)


class TeaCakeFilm(unittest.TestCase):
    def setUp(self):
        self.performances = {
            name: film_check.read(HERE / f"film_{name}.json") for name in ("bakery", "terrace")
        }
        self.sound = film_check.read(HERE / "film_sound.json")
        self.projects = {
            name: film_check.merged(performance, self.sound, IMPACTS)
            for name, performance in self.performances.items()
        }

    def test_shots_cover_one_source_clock(self):
        for name, project in self.projects.items():
            with self.subTest(location=name):
                self.assertEqual(
                    (project["fps"], project["sample_rate"], project["duration_s"], project["time_unit"]),
                    (24, 48000, 60, "source_frame"),
                )
                self.assertEqual(project["refs"]["room"], f"sets/{name}@1")
                self.assertEqual(project["cues"]["cut_terrace"], 624)
        self.assertEqual(film_check.LOCATION_CUT, 624)
        shots = film_check.SHOTS
        clips = film_check.film()["clips"]
        self.assertEqual(len(clips), len(shots))
        self.assertEqual(len({shot[0] for shot in shots}), len(shots))
        self.assertEqual(shots[0][2], 0)
        self.assertEqual(shots[-1][3], 1440)
        self.assertIn(624, [shot[3] for shot in shots])
        for index, (key, location, first, end) in enumerate(shots):
            with self.subTest(shot=key):
                self.assertLess(first, end)
                self.assertEqual(location, "bakery" if first < 624 else "terrace")
                self.assertEqual(clips[index]["project"], f"{location}.json")
                self.assertEqual((clips[index]["id"], clips[index]["first"], clips[index]["end"]), (key, first, end))
                if index:
                    self.assertEqual(shots[index - 1][3], first)
                    self.assertEqual(clips[index]["transition"], {"kind": "cut", "frames": 0, "audio": "incoming"})

    def test_merged_halves_share_sound_on_the_same_clock(self):
        bakery, terrace = (self.projects[name] for name in ("bakery", "terrace"))
        film_check.check_shared(bakery, terrace)
        for line in self.sound["dialogue"]:
            clip = line["clip"]
            with self.subTest(clip=clip):
                self.assertEqual(bakery["refs"][clip], terrace["refs"][clip])
        for project in (bakery, terrace):
            for key, value in self.sound.items():
                self.assertEqual(project[key], value)
            for event in project["dialogue"] + project["sounds"]:
                start = frame(project, event["at"])
                end = frame(project, event["end"]) if "end" in event else start + event["frames"]
                with self.subTest(event=event.get("id", event.get("clip"))):
                    self.assertGreaterEqual(start, 0)
                    self.assertLess(start, end)
                    self.assertLessEqual(end, 1440)

    def test_tune_note_onsets_and_combined_pan(self):
        project = self.projects["terrace"]
        events = [event for event in project["sounds"] if event["generator"] == "tune"]
        self.assertTrue(events)
        for event in events:
            start = frame(project, event["at"])
            end = start + event["frames"]
            for index, (offset, _, _, _, pan) in enumerate(tune.check(**event["args"])):
                with self.subTest(event=event["id"], note=index):
                    onset = start + offset * project["fps"]
                    self.assertGreaterEqual(onset, start)
                    self.assertLess(onset, end)
                    self.assertLessEqual(abs(event.get("pan", 0) + pan), 1)

    def test_library_refs_have_rights_and_valid_art(self):
        refs = {ref for project in self.projects.values() for ref in project["refs"].values()}
        for ref in sorted(refs):
            with self.subTest(ref=ref):
                kind, path = cartoon.item_path(ref)
                item = film_check.read(LIBRARY / path)
                self.assertEqual(item["kind"], cartoon.KINDS[kind])
                rights = item["rights"]
                for field in ("license", "author", "note"):
                    self.assertIsInstance(rights[field], str)
                    self.assertTrue(rights[field].strip(), field)
                if kind == "dialogue":
                    self.assertIn("public domain in the usa only", rights["license"].lower())
                    self.assertIn("librivox", rights["note"].lower())
                else:
                    cartoon.figure(item, path)

    def test_new_dialogue_metadata_matches_voice_pins_and_spans(self):
        project = self.projects["terrace"]
        lines = {line["clip"]: line for line in project["dialogue"]}
        self.assertEqual(scene_voices.RATE, project["sample_rate"])
        for name in ("juniper_cake", "milo_tea_cake", "milo_hungry"):
            with self.subTest(clip=name):
                line = lines[name]
                self.assertEqual(project["refs"][name], f"dialogue/{name}@1")
                item = film_check.read(LIBRARY / "dialogue" / name / "1.json")
                source, first, end, script, wav_pin = scene_voices.CLIPS[name, 1]
                url, source_pin = scene_voices.SOURCES[source]
                self.assertEqual(item["speaker"], line["speaker"])
                self.assertEqual(item["script"], script)
                self.assertEqual(item["audio"], "1.wav")
                self.assertRegex(wav_pin, r"\A[0-9a-f]{64}\Z")
                self.assertEqual(item["audio_sha256"], wav_pin)
                for provenance in (url, source_pin, f"{first}-{end}"):
                    self.assertIn(provenance, item["rights"]["note"])
                samples = end - first
                self.assertGreaterEqual(first, 0)
                self.assertGreater(samples, 0)
                span = frame(project, line["end"]) - frame(project, line["at"])
                self.assertLessEqual(samples, span * film_check.STEP)
                speech.checked(item["lipsync"]["cues"], samples, name)

    def test_generated_art_matches_library_and_preserves_parent_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            regenerated = Path(tmp)
            for rel, pin in PARENT_CAST.items():
                data = (LIBRARY / rel).read_bytes()
                self.assertEqual(sha256(data).hexdigest(), pin, rel)
                target = regenerated / rel
                target.parent.mkdir(parents=True)
                target.write_bytes(data)
            with redirect_stdout(StringIO()):
                self.assertEqual(film_art.main([tmp]), 0)
            self.assertEqual(
                {path.relative_to(regenerated).as_posix() for path in regenerated.rglob("*.json")},
                set(ART) | PARENT_CAST.keys(),
            )
            for rel in (*ART, *PARENT_CAST):
                with self.subTest(item=rel):
                    self.assertEqual((regenerated / rel).read_bytes(), (LIBRARY / rel).read_bytes())

    def test_cast_keeps_original_rigs_with_a_new_brow(self):
        for actor, old, new in (("juniper", 3, 4), ("milo", 4, 5)):
            with self.subTest(actor=actor):
                for project in self.projects.values():
                    self.assertEqual(project["refs"][actor], f"cast/{actor}@{new}")
                parent = film_check.read(LIBRARY / "cast" / actor / f"{old}.json")
                rig = film_check.read(LIBRARY / "cast" / actor / f"{new}.json")
                self.assertEqual(rig["parts"]["brow"]["parent"], "head")
                self.assertEqual(rig["parts"]["brow"]["drawing"], "brow")
                for field in ("drawings", "parts"):
                    self.assertEqual({k: v for k, v in rig[field].items() if k != "brow"}, parent[field])
                for field in ("kind", "sockets", "poses"):
                    self.assertEqual(rig[field], parent[field])
                if actor == "juniper":
                    self.assertIn("#20968a", [shape["fill"] for shape in rig["drawings"]["scarf"]])
                else:
                    self.assertIn("young otter", rig["rights"]["note"])

    def test_caption_sidecars_agree_and_cover_script(self):
        srt = (HERE / "film.srt").read_text(encoding="utf-8").strip()
        header, vtt = (HERE / "film.vtt").read_text(encoding="utf-8").strip().split("\n\n", 1)
        self.assertEqual(header, "WEBVTT")
        captions = []
        for index, block in enumerate(srt.split("\n\n"), 1):
            number, timing, body = block.split("\n", 2)
            self.assertEqual(number, str(index))
            start, end = timing.split(" --> ")
            captions.append((caption_ms(start, ","), caption_ms(end, ","), body))
        vtt_captions = []
        for block in vtt.split("\n\n"):
            timing, body = block.split("\n", 1)
            start, end = timing.split(" --> ")
            vtt_captions.append((caption_ms(start, "."), caption_ms(end, "."), body))
        self.assertEqual(captions, vtt_captions)

        last_end, dialogue = 0, []
        for start, end, body in captions:
            with self.subTest(caption=body):
                self.assertGreaterEqual(start, last_end)
                self.assertGreaterEqual(end - start, 800)
                self.assertLessEqual(end, 60_000)
                for line in body.splitlines():
                    if line.startswith(("[", "♪")):
                        continue
                    self.assertRegex(line, r"^(MILO|JUNIPER): ")
                    dialogue.append(line)
            last_end = end
        project = self.projects["terrace"]
        expected = [
            line for _, _, body in film_check.cues_of(project)
            for line in body.splitlines() if re.match(r"^[A-Z]+: ", line)
        ]
        self.assertTrue(expected)
        self.assertEqual(dialogue, expected)

    def test_brow_variant_changes_only_terrace_reaction(self):
        def staged_bake(_library, project):
            return dict(project, cues=dict(project["cues"], **IMPACTS)), None

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            for name, project in self.projects.items():
                (out / f"{name}.json").write_text(json.dumps(project), encoding="utf-8")
            # The real lock reads WAVs and the real bake calls Godot.
            with patch.object(film_check, "lock", side_effect=lambda _, project: project), \
                    patch.object(film_check, "bake", side_effect=staged_bake), redirect_stdout(StringIO()):
                film_check.variants(LIBRARY, out)
            variant = out / "v" / "brow"
            self.assertEqual(film_check.read(variant / "bakery.json"), self.projects["bakery"])
            self.assertEqual(film_check.read(variant / "film.json"), film_check.film())
            terrace = film_check.read(variant / "terrace.json")
        base = self.projects["terrace"]
        expected = dict(base, cues=dict(base["cues"], brow=base["cues"]["brow"] + 12))
        self.assertEqual(terrace, expected)
        film_check.check_shared(self.projects["bakery"], terrace)


if __name__ == "__main__":
    unittest.main()
