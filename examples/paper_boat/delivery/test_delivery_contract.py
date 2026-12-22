"""Delivery contract regressions using only JSON, text and inert hash fixtures shaped like real Farm evidence."""

from contextlib import redirect_stdout
import hashlib
import io
from pathlib import Path
import shlex
import shutil
import sys
import tempfile
import unittest

sys.path[:0] = [str(Path(__file__).resolve().parents[3])]
from examples.paper_boat.delivery import delivery as d  # noqa: E402
from examples.paper_boat.delivery.test_delivery import observation, story  # noqa: E402

ENGINE, THORVG = "a" * 40, "b" * 64
RIGHTS = dict(license="CC0-1.0", author="Contract fixture")
SCORE, STEMS = "5" * 64, {n: n[0] * 64 for n in ("ambience", "dialogue", "effects", "music")}


def quiet(fn, *a, **kw):
    with redirect_stdout(io.StringIO()):
        return fn(*a, **kw)


class DeliveryContract(unittest.TestCase):
    def setUp(self):
        verification = Path.home() / ".aether" / "verification"
        verification.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="paper-boat-contract.", dir=verification)))
        self.story = story()
        self.stage, self.scratch = self.root / "stage", self.root / "scratch"
        self.remote = self.scratch / "remote"
        self.voices = self.root / "voices_result"
        self.build_stage()
        self.write_manifest()
        self.plan = d.plan(self.story, self.stage, ENGINE, THORVG, budget_gb=100)  # one HD master job
        self.jobs = {j["key"]: j for j in self.plan["jobs"]}

    # ---------- fixtures ----------

    def build_stage(self):
        lib = self.stage / "library"
        d.write(lib / "library.json", dict(cartoon_library=1, rights=RIGHTS))
        d.write(lib / "cast" / "milo" / "1.json", dict(kind="rig", rights=RIGHTS))
        d.write(lib / "dialogue" / "milo_hello" / "1.json", dict(kind="dialogue", rights=RIGHTS, audio="1.wav"))
        (lib / "dialogue" / "milo_hello" / "1.wav").write_bytes(b"inert wav fixture")
        self.write_projects()
        caption = "MILO: Look at my boat!\n"
        (self.stage / "delivery").mkdir()
        (self.stage / "delivery" / "paper_boat.srt").write_text("1\n00:00:12,500 --> 00:00:14,000\n" + caption)
        (self.stage / "delivery" / "paper_boat.vtt").write_text("WEBVTT\n\n00:00:12.500 --> 00:00:14.000\n" + caption)

    def write_projects(self, sounds=()):
        lib = self.stage / "library"
        pins = {p: d.sha(lib / p) for p in ("cast/milo/1.json", "dialogue/milo_hello/1.json", "dialogue/milo_hello/1.wav")}
        for key, _, _ in d.shots_of(self.story):
            d.write(self.stage / "projects" / f"{key}.json", dict(
                cartoon=1, title=f"The Paper Boat · {key}", fps=24, sample_rate=48000, duration_s=300,
                time_unit="source_frame", refs=dict(milo="cast/milo@1", milo_hello="dialogue/milo_hello@1"),
                dialogue=[dict(speaker="milo", clip="milo_hello", at=300, end=360)], sounds=list(sounds),
                mouth_overrides={}, library=dict(cartoon_lock=1, files=pins, digest=d.digest(pins))))
        d.write(self.stage / "projects" / "film.json", d.film(self.story))

    def write_manifest(self, **change):
        """A cast manifest in D's shape (voices/manifest.json); the real 1.5D one is all silent placeholders."""
        line = dict(id="milo_hello", speaker="milo", text="Look at my boat!", shot="porch_wide", start=300, end=360,
                    start_sample=600000, span_samples=120000, casting="cast", take=1, status="selected",
                    reason=None, ref="dialogue/milo_hello@1")
        line.update(change)
        d.write(self.voices / "voices" / "manifest.json", dict(film_id="paper_boat", sample_rate=48000, fps=24, lines=[line]))

    def cleared_release(self):
        release = d.read(d.HERE / "release.json")
        release["status"] = "ready"
        for name, state in (("rights", "cleared"), ("cast_rights", "cleared"), ("checklist", "done")):
            for item in release[name]:
                item.update(state=state, evidence="contract fixture")
        for item in release["approvals"]:
            item.update(state="approved", by="contract fixture")
        for key in release["privacy"]:
            release["privacy"][key] = True
        for entry in release["credits"]["entries"]:
            entry.update(name="Contract fixture", consent=True)
        release["package"].update(synopsis="Contract fixture synopsis", copyright_line="Contract fixture copyright",
                                  engine_head=ENGINE, renderer_identity=THORVG)
        return release

    def bind_master(self, release, movie):
        release["package"]["master_sha256"] = movie
        next(a for a in release["approvals"] if a["id"] == "final_master")["master_sha256"] = movie
        return release

    def evidence(self, job, onsets=None):
        """Fetched Farm files for JOB in the real receipt shapes: a sequence receipt (1.4E, 1.5E, r2 film) with
        frames.json and per-clip sources; a preview receipt (r2 stems) with settings, mp4, project, engine.build_sha256
        and top-level onsets, stems and score, and no frames.json. Movie bytes are inert; stems are sparse files."""
        out = self.remote / job["key"]
        if out.exists():
            shutil.rmtree(out)
        out.mkdir(parents=True)
        a, b = job["frames"]
        n, w, h = b - a, job["width"], job["width"] * 9 // 16
        (out / "movie.mp4").write_bytes(f"inert movie {job['key']}\n".encode())
        d.write(out / "farm.json", dict(version=2, worker="worker-03", engine=job["engine"], operation=job["operation"],
                                        project=job["project"], frames=job["frames"], width=w, samples=2,
                                        files=job["files"], outputs=job["outputs"],
                                        cartoon=dict(backend="thorvg", identity=THORVG, aspect=[16, 9])))
        d.write(out / "attempt.json", dict(worker="worker-03", cartoon=dict(backend="thorvg", identity=THORVG)))
        obs = [dict(o) for o in (onsets or [observation()])] + [observation(instance="sound_0_splash", onset=5000000,
                                                                            scheduled=5000000)]
        decoded = dict(video=["h264", w, h, n, "yuv420p"], audio=["aac", 2, 48000, n * 2000 + 384], failures=[])
        if job["operation"] == "sequence":
            frames = [hashlib.sha256(str(i).encode()).hexdigest() for i in range(a, b)]
            d.write(out / "frames.json", frames)
            clips = [dict(id=k, first=x, end=y, start=x, stop=y) for k, x, y in d.shots_of(self.story)]
            sources = {c["id"]: dict(onsets=[dict(o) for o in obs], score_pcm_sha256=SCORE, stems=dict(STEMS))
                       for c in clips}
            for c in clips:
                lo, hi = max(a, c["start"]), min(b, c["stop"])
                if lo < hi:
                    sources[c["id"]].update(frames=[lo, hi], rgba_sha256="9" * 64)
            rec = dict(cartoon=THORVG, cartoon_backend="thorvg", engine=dict(head=job["engine"], build_sha256=None),
                       decoded=decoded, plan=dict(frames=job["frames"], samples_range=[a * 2000, b * 2000],
                                                  settings=dict(width=w, height=h),
                                                  edit=dict(samples=14400000, clips=clips)),
                       samples=n * 2000, frames_sha256=d.sha(out / "frames.json"), mp4_sha256=d.sha(out / "movie.mp4"),
                       range_pcm_sha256=SCORE if (a, b) == (0, 7200) else "r" * 64, sources=sources)
        else:
            rec = dict(cartoon_backend="thorvg", engine=dict(head=job["engine"], build_sha256=THORVG), decoded=decoded,
                       mp4=dict(name=f"{job['project'][:-5]}-{w}px-2spp-{a}-{b}.mp4", sha256=d.sha(out / "movie.mp4")),
                       project=dict(name=job["project"], sha256=job["files"][f"project/{job['project']}"]),
                       onsets=obs, stems=dict(STEMS), score_pcm_sha256=SCORE, range_pcm_sha256="r" * 64, preview=1,
                       settings=dict(aspect="16:9", fps=24, frames=job["frames"], width=w, height=h, sample_rate=48000,
                                     samples=2, samples_range=[a * 2000, b * 2000], shutter=None))
            if "stems" in job["outputs"]:
                (out / "stems").mkdir()
                for name, size in d.STEM_FILES.items():
                    with open(out / "stems" / name, "wb") as f:
                        f.truncate(size)  # sparse: the size of a real full-length set, no data
        d.write(out / "receipt.json", rec)

    def write_evidence(self, onsets=None):
        for k in ("master", "seek", "stems"):
            self.evidence(self.jobs[k], onsets)
        self.release = self.bind_master(self.cleared_release(), d.sha(self.remote / "master" / "movie.mp4"))
        for key, _, _ in d.shots_of(self.story):
            quiet(d.lock, self.story, self.stage, self.scratch / "locks.json", key)

    def report(self, release=None, plan=None):
        code = quiet(d.check, self.story, self.stage, self.scratch, plan or self.plan, release or self.release, self.voices)
        report = d.read(self.scratch / "report.json")
        self.assertEqual(report["deliverable"], code == 0)
        self.assertEqual(report["failures"], sum(not row["ok"] for row in report["checks"]))
        return report

    def failed(self, report):
        return [row["check"] for row in report["checks"] if not row["ok"]]

    def status(self, release=None, report=True):
        return d.status(self.story, self.stage, release or self.release, self.plan,
                        self.scratch / "report.json" if report else None, self.voices)

    def edit_receipt(self, key, fn):
        path = self.remote / key / "receipt.json"
        rec = d.read(path)
        fn(rec)
        d.write(path, rec)

    # ---------- film, plan, locks, recovery ----------

    def test_film_cuts_cover_the_approved_story(self):
        approved = d.read(d.HERE.parent / "story" / "story.json")
        self.assertEqual(d.story_problems(approved), [])
        film = d.film(approved, project="baked.json")
        clips = film["clips"]
        self.assertEqual(film["sequence"], 1)
        self.assertEqual([(c["id"], c["first"], c["end"]) for c in clips],
                         [(s["id"], s["start"], s["end"]) for s in approved["shots"]])
        self.assertEqual(sum(c["end"] - c["first"] for c in clips), 7200)
        self.assertNotIn("transition", clips[0])
        for clip in clips[1:]:
            self.assertEqual(clip["transition"], dict(kind="cut", frames=0, audio="incoming"))
            self.assertEqual(clip["continuity"], dict(camera="reset", subjects={}))
        self.assertTrue(all(c["project"] == f"{c['id']}.json" for c in d.film(approved)["clips"]))

    def test_strict_film_json(self):
        self.assertEqual(d.film_problems(self.story, self.stage), [])
        film = d.read(self.stage / "projects" / "film.json")
        film["clips"][1]["note"] = "not a Director key"
        d.write(self.stage / "projects" / "film.json", film)
        self.assertTrue(any("keys Director" in p for p in d.film_problems(self.story, self.stage)))
        film["clips"][1].pop("note")
        film["clips"][1]["end"] += 1
        d.write(self.stage / "projects" / "film.json", film)
        self.assertTrue(d.film_problems(self.story, self.stage))

    def test_plan_uses_absolute_ranges_and_worker_pins(self):
        self.assertTrue(self.plan["serial"])
        self.assertEqual([(j["key"], j["frames"], j["width"], j["operation"]) for j in self.plan["jobs"]],
                         [("preview_titles", [0, 240], 960, "preview"), ("preview_porch_wide", [240, 6720], 960, "preview"),
                          ("preview_credits", [6720, 7200], 960, "preview"), ("master", [0, 7200], 1920, "sequence"),
                          ("seek", [6696, 6744], 1920, "sequence"), ("stems", [6720, 6768], 960, "preview")])
        master, seek, stems = self.jobs["master"], self.jobs["seek"], self.jobs["stems"]
        self.assertEqual(master["project"], "film.json")
        self.assertEqual(seek["files"], master["files"])
        self.assertEqual(set(master["files"]), {"project/film.json", "project/titles.json", "project/porch_wide.json",
                                                "project/credits.json", "library/cast/milo/1.json",
                                                "library/dialogue/milo_hello/1.json", "library/dialogue/milo_hello/1.wav"})
        self.assertNotIn("--outputs", master["command"])
        self.assertNotIn("--stems", master["fetch"])
        self.assertIn("--outputs stems", stems["command"])
        self.assertIn("--stems", stems["fetch"])
        for job in self.plan["jobs"]:
            args = shlex.split(job["command"])
            self.assertEqual(args[:3], ["farmctl", "submit", job["operation"]])
            for flag, value in (("--worker", "worker-03"), ("--backend", "thorvg"), ("--backend-identity", THORVG),
                                ("--priority", "-10"), ("--frames", "%d:%d" % tuple(job["frames"]))):
                self.assertEqual(args[args.index(flag) + 1], value)
        with self.assertRaisesRegex(ValueError, "engine"):
            d.plan(self.story, self.stage, "main")
        with self.assertRaisesRegex(ValueError, "thorvg"):
            d.plan(self.story, self.stage, ENGINE, "latest")
        self.assertEqual(self.plan["final_settings"], [])
        unpinned = d.plan(self.story, self.stage, ENGINE, budget_gb=100)
        self.assertIn("ThorVG identity not pinned (--thorvg)", unpinned["final_settings"])

    def test_hd_master_splits_into_cut_aligned_parts(self):
        plan = d.plan(self.story, self.stage, ENGINE, THORVG, budget_gb=1920 * 1080 * 4 * 6500 / 1e9)
        parts = [(j["key"], j["frames"]) for j in plan["jobs"] if j["key"].startswith("master")]
        self.assertEqual(parts, [("master_00", [0, 240]), ("master_01", [240, 6720]), ("master_02", [6720, 7200])])
        self.assertEqual(plan["disk"]["master_parts"], [[0, 240], [240, 6720], [6720, 7200]])

    def test_parts_are_evidence_but_never_a_final_movie(self):
        plan = d.plan(self.story, self.stage, ENGINE, THORVG, budget_gb=1920 * 1080 * 4 * 6500 / 1e9)
        self.plan, self.jobs = plan, {j["key"]: j for j in plan["jobs"]}
        self.assertIn("master planned in 3 range parts: evidence only, never one deliverable movie", plan["final_settings"])
        for k, j in self.jobs.items():
            if k.startswith("master") or k in ("seek", "stems"):
                self.evidence(j)
        movies = [d.sha(self.remote / k / "movie.mp4") for k in ("master_00", "master_01", "master_02")]
        self.release = self.bind_master(self.cleared_release(), movies)
        for key, _, _ in d.shots_of(self.story):
            quiet(d.lock, self.story, self.stage, self.scratch / "locks.json", key)
        report = self.report()
        self.assertFalse(report["deliverable"])
        self.assertEqual(sorted(self.failed(report)), sorted([
            "plan: final settings (1920 wide, pinned ThorVG, one master movie)",
            "package: the release metadata and final approval name this one master's movie, engine and renderer",
            "release: non-voice rights, credits, privacy, approvals and checklist complete"]))  # a list is no movie hash
        shutil.rmtree(self.remote / "master_01")
        self.assertTrue(any(n.startswith("evidence: master") for n in self.failed(self.report())))

    def test_revision_plan_and_interrupted_resume_keep_plan_order(self):
        plan = d.plan(self.story, self.stage, ENGINE, THORVG, budget_gb=100, revise=["credits", "titles"])
        self.assertEqual([j["key"] for j in plan["jobs"]], ["preview_titles", "preview_credits", "master", "seek", "stems"])
        with self.assertRaisesRegex(ValueError, "unknown shots"):
            d.plan(self.story, self.stage, ENGINE, THORVG, revise=["missing"])
        self.evidence(self.jobs["preview_credits"])
        self.evidence(self.jobs["stems"])
        self.evidence(self.jobs["master"])
        self.assertEqual(d.binding_problems(self.jobs["preview_credits"], self.remote / "preview_credits"), [])
        farm = d.read(self.remote / "master" / "farm.json")
        d.write(self.remote / "master" / "farm.json", {**farm, "engine": "c" * 40})  # fetched from another main
        pending = d.resume(self.plan, self.stage, self.remote)
        self.assertEqual([j["key"] for j, _ in pending], ["preview_titles", "preview_porch_wide", "master", "seek"])
        self.assertIn("engine", dict((j["key"], w) for j, w in pending)["master"])
        self.write_projects(sounds=[dict(id="new_sound")])  # the stage moved on after planning
        with self.assertRaisesRegex(ValueError, "stale"):
            d.resume(self.plan, self.stage, self.remote)

    def test_lock_retry_preserves_bytes_and_revision_preserves_history(self):
        locks = self.scratch / "locks.json"
        project = self.stage / "projects" / "titles.json"
        first = quiet(d.lock, self.story, self.stage, locks, "titles")
        saved = locks.read_bytes()
        self.assertEqual(quiet(d.lock, self.story, self.stage, locks, "titles"), first)
        self.assertEqual(locks.read_bytes(), saved)
        d.write(project, {**d.read(project), "title": "changed"})
        with self.assertRaisesRegex(ValueError, "reason"):
            quiet(d.lock, self.story, self.stage, locks, "titles")
        self.assertEqual(locks.read_bytes(), saved)
        revised = quiet(d.lock, self.story, self.stage, locks, "titles", reason="fix title")
        history = revised["shots"]["titles"]
        self.assertEqual(history[0], first["shots"]["titles"][0])
        self.assertEqual({k: history[1][k] for k in ("project", "sha256", "range", "revision", "reason")},
                         dict(project="titles.json", sha256=d.sha(project), range=[0, 240], revision=2, reason="fix title"))
        self.assertEqual(history[1]["inputs_sha256"], d.digest(d.inputs(self.stage, "titles.json")))

    def test_lock_binds_library_bytes(self):
        locks = self.scratch / "locks.json"
        for key, _, _ in d.shots_of(self.story):
            quiet(d.lock, self.story, self.stage, locks, key)
        self.assertEqual(d.lock_problems(self.story, d.read(locks), self.stage), [])
        (self.stage / "library" / "dialogue" / "milo_hello" / "1.wav").write_bytes(b"substituted take")
        with self.assertRaisesRegex(ValueError, "does not match its pin"):
            d.inputs(self.stage, "film.json")

    # ---------- check ----------

    def test_empty_scratch_reports_missing_evidence(self):
        report = self.report(d.read(d.HERE / "release.json"))
        self.assertFalse(report["deliverable"])
        failed = self.failed(report)
        for prefix in ("evidence: master", "locks", "release: non-voice", "release: voice"):
            self.assertTrue(any(name.startswith(prefix) for name in failed), failed)

    def test_matched_evidence_passes_then_mutations_fail(self):
        self.write_evidence()
        report = self.report()
        self.assertTrue(report["deliverable"], self.failed(report))
        attempt = self.remote / "master" / "attempt.json"
        original = d.read(attempt)
        d.write(attempt, {**original, "cartoon": dict(backend="thorvg", identity="c" * 64)})
        self.assertFalse(self.report()["deliverable"])
        d.write(attempt, original)
        seek = self.remote / "seek" / "frames.json"
        good = d.read(seek)
        d.write(seek, list(reversed(good)))
        self.assertFalse(self.report()["deliverable"])
        d.write(seek, good)
        self.assertTrue(self.report()["deliverable"])
        (self.remote / "master" / "movie.mp4").write_bytes(b"wrong bytes")
        self.assertFalse(self.report()["deliverable"])

    def test_preview_width_is_never_final(self):
        plan = d.plan(self.story, self.stage, ENGINE, THORVG, width=960)
        self.plan, self.jobs = plan, {j["key"]: j for j in plan["jobs"]}
        self.write_evidence()
        self.assertIn("plan: final settings (1920 wide, pinned ThorVG, one master movie)", self.failed(self.report()))

    def test_silent_placeholder_onset_blocks_delivery_as_a_voice_problem(self):
        self.write_evidence(onsets=[observation(onset=None)])
        report = self.report()
        self.assertEqual(self.failed(report), ["A/V audibility: each line sounds inside its range (silence fails)"])
        self.assertFalse(report["deliverable"])
        self.assertTrue(report["nonvoice_ready"])

    def test_onset_copied_to_an_unrelated_clip_does_not_cover_a_silent_owner(self):
        self.write_evidence()

        def mutate(rec):
            rec["sources"]["porch_wide"]["onsets"][0]["onset_sample"] = None
            for k in ("titles", "credits"):
                rec["sources"][k]["onsets"] = [observation()]
        self.edit_receipt("master", mutate)
        self.assertTrue(any(n.startswith("A/V scheduling") for n in self.failed(self.report())))

    def test_owner_without_an_observation_fails(self):
        self.write_evidence()
        self.edit_receipt("master", lambda rec: rec["sources"]["porch_wide"].update(onsets=[]))
        self.assertTrue(any(n.startswith("A/V scheduling") for n in self.failed(self.report())))

    def test_moved_schedule_inside_the_line_fails(self):
        self.write_evidence(onsets=[observation(onset=620000, scheduled=620000)])
        self.assertTrue(any(n.startswith("A/V scheduling") for n in self.failed(self.report())))

    def test_natural_lead_passes_and_is_reported(self):
        self.write_evidence(onsets=[observation(onset=600048)])
        report = self.report()
        self.assertTrue(report["deliverable"], self.failed(report))
        row = next(r for r in report["checks"] if r["check"].startswith("A/V audibility"))
        self.assertEqual(row["detail"]["lead_samples"], {"milo_hello": 48})

    def test_missing_seek_evidence_blocks_delivery(self):
        self.write_evidence()
        shutil.rmtree(self.remote / "seek")
        self.assertFalse(self.report()["deliverable"])

    def test_incomplete_seek_writes_a_blocked_report(self):
        self.write_evidence()
        (self.remote / "seek" / "receipt.json").unlink()
        self.assertFalse(self.report()["deliverable"])
        (self.remote / "seek" / "receipt.json").write_text("{not json")
        self.assertFalse(self.report()["deliverable"])

    def test_seek_from_another_engine_is_stale_even_with_matching_frames(self):
        self.write_evidence()
        self.edit_receipt("seek", lambda rec: rec["engine"].update(head="c" * 40))
        self.assertFalse(self.report()["deliverable"])

    def test_malformed_receipt_still_writes_a_blocked_report(self):
        self.write_evidence()
        self.edit_receipt("master", lambda rec: rec.pop("sources"))
        self.assertFalse(self.report()["deliverable"])

    def test_stage_changed_after_plan_is_stale(self):
        self.write_evidence()
        self.write_projects(sounds=[dict(id="late_change")])
        failed = self.failed(self.report())
        for prefix in ("plan: still bound", "evidence: master", "locks"):
            self.assertTrue(any(n.startswith(prefix) for n in failed), failed)

    def test_score_must_be_identical_across_shots(self):
        project = self.stage / "projects" / "credits.json"
        d.write(project, {**d.read(project), "sounds": [dict(id="extra")]})
        self.assertTrue(d.score_problems(self.stage, self.story))
        with self.assertRaisesRegex(ValueError, "different scores"):
            d.plan(self.story, self.stage, ENGINE, THORVG)

    def test_shared_bus_and_single_stems_set(self):
        self.write_evidence()
        self.edit_receipt("master", lambda rec: rec["sources"]["credits"].update(score_pcm_sha256="6" * 64))
        self.assertTrue(any(n.startswith("shared bus") for n in self.failed(self.report())))
        self.write_evidence()
        self.edit_receipt("stems", lambda rec: rec["stems"].update(music="7" * 64))
        self.assertTrue(any(n.startswith("stems:") for n in self.failed(self.report())))
        self.write_evidence()
        (self.remote / "master" / "stems").mkdir()  # 32 duplicate sets fetched with the master
        self.assertFalse(self.report()["deliverable"])
        self.write_evidence()
        (self.remote / "stems" / "stems" / "stem-music.wav").unlink()  # a short or partial stems set
        self.assertFalse(self.report()["deliverable"])
        self.write_evidence()

        def drift(rec):  # one clip's copy of the bus observes a sound differently
            rec["sources"]["titles"]["onsets"][1]["onset_sample"] += 1
        self.edit_receipt("master", drift)
        self.assertTrue(any(n.startswith("shared bus") for n in self.failed(self.report())))

    def test_release_package_identity_must_match_receipt(self):
        self.write_evidence()
        for key, wrong in (("engine_head", "d" * 40), ("renderer_identity", "e" * 64), ("master_sha256", "f" * 64)):
            with self.subTest(key=key):
                release = {**self.release, "package": {**self.release["package"], key: wrong}}
                self.assertFalse(self.report(release)["deliverable"])
        unbound = self.bind_master(self.cleared_release(), d.sha(self.remote / "master" / "movie.mp4"))
        next(a for a in unbound["approvals"] if a["id"] == "final_master")["master_sha256"] = "f" * 64
        self.assertIn("the final_master approval does not name this master's movie",
                      next(r for r in self.report(unbound)["checks"] if r["check"].startswith("package"))["detail"])

    def test_placeholders_and_rights_in_the_library_block(self):
        meta = self.stage / "library" / "dialogue" / "milo_hello" / "1.json"
        d.write(meta, {**d.read(meta), "rights": {**RIGHTS, "note": "PLACEHOLDER: digital silence"}})
        self.write_projects()
        self.assertTrue(d.placeholder_problems(self.stage, self.story))
        files = d.inputs(self.stage, "film.json")
        self.assertTrue(any("placeholder" in p for p in d.rights_problems(self.stage, files)))
        d.write(meta, {**d.read(meta), "rights": {}})
        self.write_projects()
        self.assertTrue(any("no licence" in p for p in d.rights_problems(self.stage, d.inputs(self.stage, "film.json"))))

    def test_voice_manifest_must_be_cast_and_match_story_and_stage(self):
        self.assertEqual(d.manifest_problems(self.story, self.stage, self.voices), [])
        self.assertEqual(d.placeholder_problems(self.stage, self.story, self.voices), [])
        self.write_manifest(casting="unassigned", take=None, status="MISSING (silent placeholder)")
        self.assertTrue(d.placeholder_problems(self.stage, self.story, self.voices))
        for change in (dict(speaker="juniper"), dict(shot="titles"), dict(start=301), dict(end=359),
                       dict(start_sample=600048), dict(ref="dialogue/milo_hello_silent@1"), dict(text="Look!")):
            with self.subTest(change=change):
                self.write_manifest(**change)
                self.assertTrue(d.manifest_problems(self.story, self.stage, self.voices))
        self.write_manifest(id="someone_else")
        problems = d.manifest_problems(self.story, self.stage, self.voices)
        self.assertIn("voice milo_hello: missing from the manifest", problems)
        self.assertIn("voice someone_else: not a story line", problems)
        self.assertEqual(d.manifest_problems(self.story, self.stage, None), ["no voice manifest given (--voices)"])
        (self.voices / "voices" / "manifest.json").write_text("{broken")
        self.assertTrue(d.manifest_problems(self.story, self.stage, self.voices))

    # ---------- status ----------

    def test_status_passes_only_a_bound_report(self):
        self.write_evidence()
        self.assertTrue(self.report()["deliverable"])
        self.assertEqual(self.status(), [])
        self.assertTrue(any(b.startswith("nonvoice: evidence") for b in self.status(report=False)))

    def test_status_blocks_unbound_passing_report(self):
        self.write_evidence()
        d.write(self.scratch / "report.json", dict(film_id="another_film", failures=0, checks=[], deliverable=True))
        self.assertEqual(self.status(), ["nonvoice: evidence: the stored report is not this evaluation (forged, stale or rebound)"])

    def test_status_rejects_a_forged_pass_at_preview_width(self):
        plan = d.plan(self.story, self.stage, ENGINE, THORVG, width=960)
        self.plan, self.jobs = plan, {j["key"]: j for j in plan["jobs"]}
        self.write_evidence()
        report = self.report()
        for r in report["checks"]:
            r["ok"] = True
        d.write(self.scratch / "report.json", dict(report, failures=0, nonvoice_ready=True, deliverable=True))
        blockers = self.status()
        self.assertIn("nonvoice: plan: final settings (1920 wide, pinned ThorVG, one master movie)", blockers)
        self.assertIn("nonvoice: evidence: the stored report is not this evaluation (forged, stale or rebound)", blockers)

    def test_status_blocks_report_after_master_evidence_changes(self):
        self.write_evidence()
        self.assertTrue(self.report()["deliverable"])
        self.assertEqual(self.status(), [])
        (self.remote / "master" / "movie.mp4").write_bytes(b"changed after check")
        self.assertTrue(any(b.startswith("nonvoice: evidence") for b in self.status()))

    def test_status_blocks_report_after_stage_locks_plan_or_release_change(self):
        self.write_evidence()
        self.assertTrue(self.report()["deliverable"])
        wrong = {**self.release, "package": {**self.release["package"], "engine_head": "d" * 40}}
        self.assertTrue(any(b.startswith("nonvoice: package") for b in self.status(wrong)))
        self.plan = {**self.plan, "engine": "c" * 40}  # another plan
        self.assertTrue(any("stored report" in b for b in self.status()))
        self.plan = d.plan(self.story, self.stage, ENGINE, THORVG, budget_gb=100)
        locks = d.read(self.scratch / "locks.json")
        locks["shots"]["titles"][-1]["sha256"] = "0" * 64
        d.write(self.scratch / "locks.json", locks)
        self.assertTrue(any(b.startswith("nonvoice: locks") for b in self.status()))
        self.write_projects(sounds=[dict(id="late_change")])
        self.assertTrue(any(b.startswith("nonvoice: plan: still bound") for b in self.status()))

    def test_status_separates_voice_from_nonvoice_readiness(self):
        self.write_evidence(onsets=[observation(onset=None)])
        self.write_manifest(casting="unassigned", take=None, status="MISSING (silent placeholder)")
        report = self.report()
        self.assertTrue(report["nonvoice_ready"])
        self.assertFalse(report["deliverable"])
        blockers = self.status()
        self.assertTrue(blockers)
        self.assertTrue(all(b.startswith("voice:") for b in blockers), blockers)

    # ---------- release gates ----------

    def test_rights_gate_requires_clearance_evidence_and_consent(self):
        release = self.cleared_release()
        release["package"]["master_sha256"] = "f" * 64
        self.assertEqual(d.release_problems(release, self.story), [])
        release["cast_rights"][0]["evidence"] = None
        release["rights"][0]["state"] = "open"
        release["privacy"]["no_personal_data_in_frames_or_captions"] = False
        release["credits"]["entries"][0]["consent"] = False
        blockers = d.release_problems(release, self.story)
        for prefix in ("cast rights milo", "rights cast rigs", "privacy no_personal_data", "credit Voice of Milo"):
            self.assertTrue(any(b.startswith(prefix) for b in blockers), blockers)

    def test_omitting_or_emptying_a_release_gate_does_not_clear_it(self):
        release = self.cleared_release()
        release["package"]["master_sha256"] = "f" * 64
        for key in ("cast_rights", "rights", "privacy", "approvals", "checklist", "package"):
            for empty in (None, [] if key not in ("privacy", "package") else {}):
                with self.subTest(key=key, empty=empty):
                    changed = {**release}
                    if empty is None:
                        del changed[key]
                    else:
                        changed[key] = empty
                    self.assertTrue(any(b.startswith(f"{key}: missing or empty") for b in
                                        d.release_problems(changed, self.story)))
        no_credits = {**release, "credits": {**release["credits"], "entries": []}}
        self.assertTrue(d.release_problems(no_credits, self.story))

    def test_dropping_one_required_entry_does_not_clear_it(self):
        release = self.cleared_release()
        release["package"]["master_sha256"] = "f" * 64
        drops = dict(checklist=("id", "restore"), approvals=("id", "final_master"), cast_rights=("role", "juniper"),
                     rights=("asset", "music"))
        for section, (field, value) in drops.items():
            with self.subTest(section=section):
                changed = {**release, section: [i for i in release[section] if i[field] != value]}
                self.assertIn(f"{section} {value}: missing", d.release_problems(changed, self.story))
        for section, key in (("privacy", "evidence_paths_kept_private"), ("package", "renderer_identity")):
            with self.subTest(section=section):
                changed = {**release, section: {k: v for k, v in release[section].items() if k != key}}
                self.assertIn(f"{section} {key}: missing", d.release_problems(changed, self.story))


    def test_malformed_release_fields_are_problems_not_tracebacks(self):
        release = self.cleared_release()
        for section, junk in (("checklist", "done"), ("approvals", [1, "x"]), ("privacy", ["yes"]), ("package", "ok"),
                              ("credits", None), ("cast_rights", {"milo": "cleared"})):
            with self.subTest(section=section):
                self.assertTrue(d.release_problems({**release, section: junk}, self.story))
        self.assertTrue(d.release_problems({**release, "credits": {**release["credits"], "entries": ["name"]}}, self.story))
        self.assertTrue(d.release_problems({**release, "credits": {**release["credits"], "min_frames": "lots"}}, self.story))
        self.assertEqual(d.release_problems([], self.story), ["release.json is not an object"])
        self.write_evidence()
        bad = {**self.release, "approvals": "approved", "package": ["x"]}
        report = self.report(bad)
        self.assertFalse(report["deliverable"])


@unittest.skipUnless((Path.home() / ".aether/verification/pb15f.L3qXEgRJ/r2/remote/stems/receipt.json").exists()
                     and (Path.home() / ".aether/verification/paper-boat-1.5f-post-r2.pupLjSmd/stage").exists(),
                     "private r2 worker evidence not on this Mac")
class RealWorkerEvidence(unittest.TestCase):
    """Read-only checks against the fetched 1.5F r2 worker outputs (960 wide, silent voices: never final proof)."""
    R = Path.home() / ".aether/verification/pb15f.L3qXEgRJ/r2/remote"
    STAGE = Path.home() / ".aether/verification/paper-boat-1.5f-post-r2.pupLjSmd/stage"
    ENGINE, THORVG = "7673773d9f3364643c49e7c7b4647d2b207c218e", "a6c135d9600e9a5fd27fd678dafc64955059a45f40e76b7eb572f01d20c32f15"

    def test_stems_preview_matches_its_planned_job(self):
        j = d.job("stems", "preview", self.STAGE, "wobble.json", (2988, 3060), 960, d.inputs(self.STAGE, "wobble.json"),
                  self.ENGINE, self.THORVG, outputs=("stems",))
        self.assertEqual(d.binding_problems(j, self.R / "stems"), [])
        wrong = dict(j, frames=[2988, 3061])
        self.assertTrue(d.binding_problems(wrong, self.R / "stems"))
        v = d.view(d.read(self.R / "stems" / "receipt.json"), "preview")
        self.assertEqual((v["identity"], v["samples"]), (self.THORVG, 72 * 2000))

    def test_film_sequence_matches_and_shares_one_bus_with_the_stems_preview(self):
        j = d.job("master", "sequence", self.STAGE, "film.json", (0, 7200), 960, d.inputs(self.STAGE, "film.json"),
                  self.ENGINE, self.THORVG)
        self.assertEqual(d.binding_problems(j, self.R / "film"), [])
        film = d.view(d.read(self.R / "film" / "receipt.json"), "sequence")
        stems = d.view(d.read(self.R / "stems" / "receipt.json"), "preview")
        self.assertEqual(d.bus_problems({**film["sources"], **stems["sources"]}), [])
        self.assertEqual(film["range_pcm"], next(iter(film["sources"].values()))["score_pcm_sha256"])
        story = d.read(d.HERE.parent / "story" / "story.json")
        sched, aud, _ = d.onset_problems(story, film["sources"])
        self.assertEqual((sched, len(aud)), ([], 18))  # scheduled right; every line silent

if __name__ == "__main__":
    unittest.main()
