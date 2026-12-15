"""Check the F5 schedule, pose changes, and receipt checks without rendering."""

from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from director import cartoon_f5 as f5
from director.revision import digest


BISCUIT = Path(__file__).resolve().parents[1] / "examples/biscuit"
REPLY = "dialogue/milo_reply_01/"
TITLES = {"F5 trial 1", "F5 trial 2", "F5 trial 3", "F5 seeks", "F5 full", "F5 resume"}


def setUpModule():
    global LIBRARY
    from examples.biscuit import speech_synth

    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    LIBRARY = shutil.copytree(
        BISCUIT / "library", Path(tmp.name) / "library",
        ignore=shutil.ignore_patterns("2.wav", "3.wav"),
    )
    speech_synth.generate(LIBRARY / REPLY)


class PlanTests(unittest.TestCase):
    def test_trial_counts_keys_and_order(self):
        jobs = f5.plan(3)
        self.assertEqual(len(jobs), 76)
        self.assertEqual(len({job["key"] for job in jobs}), 76)
        self.assertEqual(Counter(job["kind"] for job in jobs), {
            "cold": 6, "warm": 6, "revise": 30, "hd": 6, "seek": 10,
            "full": 12, "interrupt": 2, "resume": 2, "hd-reply": 2,
        })
        self.assertEqual({job["title"] for job in jobs}, TITLES)

        steps = [("cold", "base"), ("warm", "base"),
                 *(("revise", edit) for edit in f5.EDITS if edit != "base"), ("hd", "base")]
        for trial in (1, 2, 3):
            with self.subTest(trial=trial):
                order = ("godot", "thorvg") if trial % 2 else ("thorvg", "godot")
                actual = [(job["kind"], job["edit"], job["backend"]) for job in jobs
                          if job["group"] == f"t{trial}"]
                self.assertEqual(actual, [(kind, edit, backend) for kind, edit in steps for backend in order])

    def test_seeks_resume_stems_and_hd_reply(self):
        jobs = f5.plan(3)
        for backend in ("godot", "thorvg"):
            with self.subTest(backend=backend):
                rows = [job for job in jobs if job["backend"] == backend]
                seeks = [frame for job in rows if job["kind"] == "seek"
                         for frame in range(job["first"], job["end"])]
                self.assertEqual(sorted(seeks), list(range(360)))
                self.assertEqual([job["kind"] for job in rows if job["group"] == "resume"],
                                 ["interrupt", "resume"])
                hd_reply = [(job["key"], job["group"], job["first"], job["end"], job["width"], job["title"])
                            for job in rows if job["kind"] == "hd-reply"]
                self.assertEqual(hd_reply, [(f"hd-{backend}-base", "hd", 264, 360, 1920, "F5 full")])
        self.assertEqual([job["key"] for job in jobs if job.get("stems")],
                         [f"full-godot-{edit}" for edit in f5.EDITS])


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.project = f5.read(BISCUIT / "speech.json")
        self.original = deepcopy(self.project)
        self.addCleanup(self.assertEqual, self.project, self.original)
        self.title = "F5 trial 1"

    def edited(self, edit):
        project = f5.edited(self.project, edit, self.title, LIBRARY)
        self.assertEqual(project["title"], self.title)
        return project

    def test_cue_shifts(self):
        for edit, cue in (("spot+12", "spot"), ("mum+12", "mum_calls"), ("reply+12", "reply")):
            with self.subTest(edit=edit):
                expected = deepcopy(self.original)
                expected["title"] = self.title
                expected["cues"][cue] += 12
                self.assertEqual(self.edited(edit), expected)

    def test_camera_changes_only_the_close_key(self):
        expected = deepcopy(self.original)
        expected["title"] = self.title
        key = next(key for key in expected["camera"] if key["at"] == "cut_close")
        key.update(zoom=2.6, center=[570, 340])
        self.assertEqual(self.edited("camera"), expected)

    def test_voice_replaces_only_the_reply_ref_and_pins(self):
        expected = deepcopy(self.original)
        expected["title"] = self.title
        self.assertEqual(expected["refs"]["milo_reply_01"], "dialogue/milo_reply_01@2")
        expected["refs"]["milo_reply_01"] = "dialogue/milo_reply_01@3"
        files = expected["library"]["files"]
        for suffix in ("json", "wav"):
            del files[f"{REPLY}2.{suffix}"]
            rel = f"{REPLY}3.{suffix}"
            files[rel] = hashlib.sha256((LIBRARY / rel).read_bytes()).hexdigest()
        expected["library"]["digest"] = digest(files)
        self.assertEqual(self.edited("voice"), expected)

    def test_predicted_exact_ranges(self):
        for edit, expected in (("base", []), ("mum+12", list(range(207, 223))),
                               ("camera", list(range(192, 264)))):
            with self.subTest(edit=edit):
                self.assertEqual(f5.predicted(LIBRARY, self.project, self.edited(edit)), expected)

    def test_predicted_spot_is_confined_to_the_wide_shot(self):
        changed = f5.predicted(LIBRARY, self.project, self.edited("spot+12"))
        self.assertTrue(changed)
        self.assertTrue(all(0 <= frame < 96 for frame in changed), changed)


class HelperTests(unittest.TestCase):
    def test_span(self):
        self.assertEqual(f5.span([]), [])
        self.assertEqual(f5.span([0]), [[0, 1]])
        self.assertEqual(f5.span([0, 1, 3, 6, 7, 8, 359]), [[0, 2], [3, 4], [6, 9], [359, 360]])

    def test_summary(self):
        self.assertIsNone(f5.summary([]))
        self.assertEqual(f5.summary([0]), dict(n=1, median=0, min=0, max=0))
        self.assertEqual(f5.summary([3, -1, 3]), dict(n=3, median=3, min=-1, max=3))
        self.assertEqual(f5.summary(iter([2.2222, 1.23456])),
                         dict(n=2, median=1.728, min=1.235, max=2.222))


def write_json(path, value):
    path.write_text(json.dumps(value) + "\n")


def fake_hash(*values):
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


def fake_pcm(edit):
    # Distinct bytes per frame and dialogue edit. Camera and gaze preserve the score.
    index = {"voice": 1, "mum+12": 2, "reply+12": 3}.get(edit, 0)
    return b"".join(bytes([(f + index) % 256]) * 12000 for f in range(360))


def write_evidence(root, states):
    """Write receipt-shaped JSON for two trials. Every hash is synthetic."""
    pins = {"godot": "test-godot", "thorvg": "test-thorvg", "worker_revision": fake_hash("head")}
    write_json(root / "tools.json", pins)
    runs = []
    reference = {e: fake_pcm(e) for e in f5.EDITS}
    for job in f5.plan(2):
        key, backend, kind, edit = (job[name] for name in ("key", "backend", "kind", "edit"))
        first, end, width = (job[name] for name in ("first", "end", "width"))
        state = "cancelled" if kind == "interrupt" else "published"
        runs.append(dict(job, state=state, id=key, submit_s=0.25, fetch_s=0.5, total_s=6,
                         submit_transfer={"transfer": {"bytes": 12}}, fetch_transfer={"transfer": {"bytes": 24}}))
        write_json(root / (key + ".state"), dict(id=key, state=state, worker="worker-03", submitted=0,
                                               attempts=[{"started": 1, "ended": 5}]))
        if state == "cancelled":
            continue
        result = root / key
        result.mkdir()
        write_json(result / "attempt.json", dict(
            job=key, worker="worker-03", cartoon=dict(backend=backend, identity=pins[backend]),
            seconds=dict(inputs=1, render=2), inputs=dict(bytes=30),
        ))
        reused = {"warm": 360, "resume": 120}.get(kind, 0)
        write_json(result / "timing.json", dict(total=2, shots={
            "biscuit": dict(reused_frames=reused, render_and_hash=0.5, score=0.25, score_cache="hit"),
        }))
        write_json(result / "frames.json", [
            fake_hash(backend, width, state) for state in states[edit][first:end]
        ])
        dialogue_edit = edit if edit in {"mum+12", "reply+12", "voice"} else "base"
        write_json(result / "receipt.json", dict(
            cartoon_backend=backend, cartoon=pins[backend], engine=dict(head=pins["worker_revision"]),
            decoded=dict(failures=[]), plan=dict(settings=dict(width=width), frames=[first, end],
                                               samples_range=[first * 2000, end * 2000]),
            frames_sha256=hashlib.sha256((result / "frames.json").read_bytes()).hexdigest(),
            range_pcm_sha256=hashlib.sha256(reference[edit][first * 12000:end * 12000]).hexdigest(),
            sources={"wide": {"stems": {
                "dialogue": fake_hash("dialogue", dialogue_edit),
                **{stem: fake_hash(stem) for stem in ("music", "effects", "ambience")},
            }}},
        ))
    (root / "runs.jsonl").write_text("".join(json.dumps(run) + "\n" for run in runs))


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = f5.read(BISCUIT / "speech.json")
        cls.states = {}
        for edit in f5.EDITS:
            variant = f5.edited(cls.project, edit, "F5 full", LIBRARY)
            # The fixture hashes pose data, ignoring the absolute frame label.
            states = [json.loads(pose) for pose in f5.poses(LIBRARY, variant)]
            for state in states:
                state.pop("frame", None)
            cls.states[edit] = [digest(state) for state in states]
        cls.changes = {edit: [frame for frame, (a, b) in enumerate(zip(cls.states["base"], states)) if a != b]
                       for edit, states in cls.states.items()}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        variant = self.root / "variants" / "f5-full" / "base"
        variant.mkdir(parents=True)
        write_json(variant / "speech.json", f5.edited(self.project, "base", "F5 full", LIBRARY))
        write_evidence(self.root, self.states)

    def report(self):
        with patch.object(f5, "reference_pcm", side_effect=lambda out, edit: fake_pcm(edit)):
            return f5.report(self.root, self.changes, LIBRARY)

    def test_valid_evidence(self):
        report = self.report()
        self.assertEqual(report["failures"], [])
        self.assertTrue(report["checks"])
        self.assertEqual(report["timings"]["godot cold base"]["queue_s"],
                         dict(n=2, median=1, min=1, max=1))
        self.assertEqual(report["timings"]["thorvg resume base"]["reused_frames"], [120])

    def test_recovery_matches_the_submitted_performance_except_for_titles(self):
        def stage(folder, name, title):
            folder.mkdir(parents=True, exist_ok=True)
            write_json(folder / "film.json", {"source": "speech.json"})
            write_json(folder / "speech.json", {"title": title, "pose": "reach"})
            files = {"project/" + f: hashlib.sha256((folder / f).read_bytes()).hexdigest()
                     for f in ("film.json", "speech.json")}
            write_json(name, {"spec": {"files": files}})

        stage(self.root / "variants/f5-full/base", self.root / "full-thorvg-base.state", "original")
        root = self.root / "recovery"
        for job in f5.recovery_plan():
            folder = root / f5.slug(job["title"]) / "base"
            stage(folder, root / (job["key"] + ".state"), job["title"])
        f5.recovery_inputs(self.root, submitted=True)
        write_json(folder / "speech.json", {"title": "control", "pose": "other"})
        with self.assertRaisesRegex(ValueError, "same film and performance"):
            f5.recovery_inputs(self.root)
        with self.assertRaisesRegex(ValueError, "differs from the submitted"):
            f5.recovery_inputs(self.root, submitted=True)

    def test_recovery_needs_a_partial_hit_and_an_independent_cold_control(self):
        pins = f5.read(self.root / "tools.json")
        for job in f5.recovery_plan():
            key = job["key"]
            status = "cancelled" if key == "interrupt" else "published"
            write_json(self.root / f"{key}.state", dict(id=key, worker="worker-03", state=status,
                                                        result=None, spec={"title": job["title"]}))
            if key == "interrupt":
                continue
            d = shutil.copytree(self.root / "full-thorvg-base", self.root / key)
            attempt = f5.read(d / "attempt.json")
            write_json(d / "attempt.json", dict(attempt, job=key))
            movie = b"test data"
            (d / "movie.mp4").write_bytes(movie)
            rec = f5.read(d / "receipt.json")
            rec["decoded"]["video"] = ["h264", 2560, 1440, 360]
            rec.update(mp4_sha256=hashlib.sha256(movie).hexdigest(), rgba_sha256=fake_hash("rgba"))
            write_json(d / "receipt.json", rec)
        for retry, cold, expected in [(208, 0, True), (0, 0, False), (360, 0, False), (208, 1, False)]:
            for key, hits in (("resume", retry), ("control", cold)):
                write_json(self.root / key / "timing.json", {"shots": {"film": {"reused_frames": hits}}})
            self.assertEqual(f5.recovered(self.root, pins), expected)

    def test_wrong_audio_slice_fails_even_if_picture_matches(self):
        path = self.root / "t1-godot-voice" / "receipt.json"
        rec = f5.read(path)
        rec["range_pcm_sha256"] = hashlib.sha256(fake_pcm("voice")[:96 * 12000]).hexdigest()
        write_json(path, rec)
        self.assertEqual(self.report()["failures"], ["t1-godot-voice: PCM equals the full film slice"])

    def test_hd_reply_hold_detects_a_changed_hash(self):
        first = 264
        states = self.states["base"]
        frame = next(frame for frame in range(first + 1, 360) if states[frame - 1] == states[frame])
        path = self.root / "hd-godot-base" / "frames.json"
        hashes = f5.read(path)
        hashes[frame - first] = fake_hash("shimmer")
        write_json(path, hashes)

        name = "hd-godot-base: every held frame repeats its pixels (no shimmer)"
        check = self.report()["checks"][name]
        self.assertFalse(check["ok"], f"Changed held frame {frame}, got {check}")
        self.assertTrue(any(start <= frame < end for start, end in check["detail"]["moved"]), check)

    def test_single_mutations_fail_the_expected_checks(self):
        cases = [
            ("t1-godot-base/timing.json", ("shots", "biscuit", "reused_frames"), 1,
             "t1-godot-base: every picture frame rendered cold (0 cache hits)"),
            ("seek-godot-base-192-264/frames.json", (0,), fake_hash("bad seek"),
             "godot: shuffled fresh-process seeks, including [192, 264), equal the full export"),
            ("full-godot-camera/receipt.json", ("sources", "wide", "stems", "dialogue"), fake_hash("bad stem"),
             "godot camera: only these stems change: none"),
            ("resume-thorvg-base/timing.json", ("shots", "biscuit", "reused_frames"), 0,
             "thorvg: a cancelled job leaves verified frames that a resubmission reuses"),
            ("t2-thorvg-base/attempt.json", ("cartoon", "identity"), "different-thorvg",
             "job t2-thorvg-base: published on worker-03 with the pinned identity"),
        ]
        for rel, fields, replacement, check in cases:
            with self.subTest(check=check):
                path = self.root / rel
                original = path.read_text()
                document = json.loads(original)
                parent = document
                for field in fields[:-1]:
                    parent = parent[field]
                parent[fields[-1]] = replacement
                write_json(path, document)
                try:
                    expected = [check]
                    if rel.endswith("/frames.json"):
                        expected.insert(0, f"job {rel.split('/')[0]}: published on worker-03 with the pinned identity")
                    self.assertEqual(self.report()["failures"], expected)
                finally:
                    path.write_text(original)


if __name__ == "__main__":
    unittest.main()
