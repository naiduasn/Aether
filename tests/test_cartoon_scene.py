"""Data-only checks for One muffin left, with optional pinned Godot no-draw solves."""

from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from director import cartoon, cartoon_godot, cartoon_perform as cp, speech
from examples.biscuit.scene_check import matches_export
from examples.biscuit.scene_voices import CLIPS

ROOT = Path(__file__).resolve().parents[1]
BISCUIT = ROOT / "examples/biscuit"
LIBRARY = BISCUIT / "library"
STEP = 2000


def read(path):
    return cartoon.parse(path.read_bytes(), path.name)


def frame(project, value):
    return project["cues"].get(value, value)


def prepare(library, project, **kwargs):
    canvas = project["canvas"]
    return cartoon.prepare(library, project, canvas["width"], canvas["height"], **kwargs)


def pinned_godot():
    try:
        cartoon_godot.runtime()
    except ValueError as error:
        raise unittest.SkipTest(f"pinned Godot unavailable: {error}") from error


def scene_library():
    root = os.environ.get("AETHER_SCENE_LIBRARY")
    if not root:
        raise unittest.SkipTest("set AETHER_SCENE_LIBRARY to a materialized scene Library")
    return Path(root)


def dialogue_item(name, version):
    return read(LIBRARY / "dialogue" / name / f"{version}.json")


def sample_count(name, version=1):
    _, first, end, _, _ = CLIPS[name, version]
    return end - first


class ExportChecks(unittest.TestCase):
    def test_wrong_job_cannot_stand_in_for_hd_or_seek(self):
        def accepted(key, width, first, end):
            height = width * 9 // 16
            run = dict(width=width, range=f"{first}:{end}")
            spec = dict(width=width, frames=[first, end])
            receipt = dict(plan=dict(settings=dict(width=width, height=height), frames=[first, end]),
                           decoded=dict(video=["h264", width, height, end - first]),
                           samples=(end - first) * STEP)
            return matches_export(key, run, spec, receipt)

        self.assertTrue(accepted("base", 960, 0, 720))
        self.assertTrue(accepted("hd", 1920, 0, 720))
        self.assertTrue(accepted("seek", 960, 480, 530))
        self.assertFalse(accepted("hd", 960, 0, 720))
        self.assertFalse(accepted("hd", 1920, 0, 719))
        self.assertFalse(accepted("seek", 960, 0, 720))
        self.assertFalse(accepted("seek", 960, 481, 531))


class GazeTests(unittest.TestCase):
    def request(self, target, *, actor="milo", where=None, authored=None, **settings):
        perf = read(BISCUIT / "contact.json")
        walk = next(a for a in perf["actions"] if a["actor"] == actor and "walk" in a)
        perf["actions"] = [dict(actor=actor, at=0, joints={"root": {"x": 0, "y": 470}}), walk]
        perf["actions"].append(dict(actor=actor, at=90, until=100, gaze=dict(target=target, **settings)))
        if authored:
            perf["actions"].append(dict(actor=actor, at=95, **authored))
        return cp.request(LIBRARY, perf, actor, where)

    @staticmethod
    def where(spec, frame):
        if spec.get("part") in ("milo.head", "juniper.head", "milo.body", "juniper.body"):
            return [0, 0, 0]
        return [12, 5]

    def test_rejects_gaze_without_scene(self):
        """Even a fixed target needs the actor's head and parent transforms from a scene."""
        with self.assertRaisesRegex(ValueError, "gaze.*needs a contact scene"):
            self.request([12, 5])

    def test_rejects_invalid_timing_and_limits(self):
        """A zero or negative limit/length, or a lead that consumes the window, must fail."""
        for settings in (dict(lead=10), dict(lead=-1), dict(limit=0), dict(limit=-1),
                         dict(frames=0), dict(frames=-1), dict(lead=4, frames=7)):
            with self.subTest(settings=settings):
                with self.assertRaisesRegex(ValueError, "positive limit and frames.*lead.*until"):
                    self.request([12, 5], where=self.where, **settings)

    def test_rejects_unknown_targets(self):
        """Typos in the target must fail during validation instead of reaching the locator."""
        for target, error in ((dict(part="juniper.missing"), "unknown part"),
                              (dict(prop="missing"), "unknown prop"),
                              (dict(socket="juniper.missing"), "unknown socket"),
                              (dict(socket="room.missing"), "unknown set socket"),
                              (dict(prop="biscuit_left."), "unknown prop"),
                              (dict(socket=7), "target names are strings"),
                              ("milo.head", "expected a point or a target object")):
            with self.subTest(target=target):
                with self.assertRaisesRegex(ValueError, error):
                    self.request(target, where=self.where)

    def test_rejects_authored_keys_inside_gaze(self):
        """Generated keys may never silently overwrite authored head angles or eye drawings."""
        for authored, channel in ((dict(joints={"head": {"angle": 3}}), "head.angle"),
                                  (dict(drawings={"eyes": "eyes_front"}), "eyes.drawing")):
            with self.subTest(channel=channel):
                with self.assertRaisesRegex(ValueError, rf"{channel} is keyed inside the gaze"):
                    self.request([12, 5], where=self.where, authored=authored)

    def test_resolves_each_target_kind(self):
        """All five target types must resolve, including world offsets and frame-specific locator calls."""
        room = read(LIBRARY / "sets/kitchen/1.json")
        x, y = cp.static_socket(room, "plate")
        for target, fixed in (([12, 5], [12, 5]),
                              (dict(socket="room.plate", offset=[12 - x, 5 - y]), [12, 5]),
                              (dict(prop="biscuit_left"), None),
                              (dict(socket="juniper.paw_l"), None),
                              (dict(part="juniper.head", offset=[2, 0]), None)):
            with self.subTest(target=target):
                located = []

                def where(spec, f):
                    if "at" in spec:
                        located.append((spec["at"], f, spec))
                        return [10 if "offset" in target else 12, 5, 0]
                    return [0, 0, 0]

                req = self.request(target, where=where)
                reference = self.request([12, 5], where=self.where)
                self.assertEqual(req["fk"]["head.angle"], reference["fk"]["head.angle"])
                self.assertEqual([(at, f) for at, f, _ in located],
                                 [(f, f) for f in range(90, 100)] if fixed is None else [])
                if fixed is None:
                    key = next(iter(target))
                    self.assertTrue(all(spec[key] == target[key] for _, _, spec in located))

    def test_signed_clamp_and_parent_relative_angle(self):
        """Mirroring, gain or computing the turn in world space would change these angles."""
        for actor, facing in (("milo", 1), ("juniper", -1)):
            for dx, dy, body, want in ((10, 10, 0, 20), (4, 8, 0, 11), (10, 10, 30, 10.5)):
                with self.subTest(actor=actor, target=(dx, dy), body=body):
                    def where(spec, f):
                        return [0, 0, facing * body if spec["part"].endswith(".body") else 7]

                    options = {"limit": 11} if want == 11 else {}
                    req = self.request([facing * dx, dy], actor=actor, where=where, **options)
                    self.assertEqual(req["facing"], facing)
                    self.assertEqual(req["fk"]["head.angle"][0][2], facing * want)

    def test_eyes_threshold_lead_and_head_ease(self):
        """Eyes step at the downward threshold and the head eases once before following each frame."""
        def where(spec, f):
            if "prop" not in spec:
                return [0, 0, 0]
            # At f=91, dy is exactly half the radius. At f=90 and f=92 it is greater.
            return {90: [0, 10], 91: [math.sqrt(3), 1], 92: [3, 2]}.get(f, [10, f - 94])

        req = self.request(dict(prop="biscuit_left"), where=where, lead=2, frames=3, limit=45)
        self.assertEqual(req["steps"]["eyes.drawing"],
                         [[90, "eyes_down"], [91, "eyes_front"], [92, "eyes_down"], [93, "eyes_front"]])
        head = req["fk"]["head.angle"]
        self.assertEqual(head[0], [92, 3, 23.58, "sine", "in_out"])
        self.assertEqual(head[1:], [[f, 1, round(math.degrees(math.atan((f - 94) / 10)) * 0.7, 2), "linear", "in"]
                                    for f in range(95, 100)])


def edges(points):
    return list(zip(points, points[1:] + points[:1]))


def intersects(a, b, c, d):
    def cross(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return (cross(a, b, c) * cross(a, b, d) <= 0 and cross(c, d, a) * cross(c, d, b) <= 0
            and all(max(min(a[i], b[i]), min(c[i], d[i])) <= min(max(a[i], b[i]), max(c[i], d[i]))
                    for i in (0, 1)))


def simple(points):
    sides = edges(points)
    return (len(sides) >= 3 and len({tuple(p) for p in points}) == len(sides)
            and sum(a[0] * b[1] - a[1] * b[0] for a, b in sides) != 0
            and not any(intersects(*side, *other) for i, side in enumerate(sides)
                        for j, other in enumerate(sides) if 1 < j - i < len(sides) - 1))


class SceneDataTests(unittest.TestCase):
    def setUp(self):
        self.scene = read(BISCUIT / "scene.json")

    def test_muffin_geometry(self):
        """Both halves must fit together, keep the floor contact and have simple outlines."""
        self.assertFalse(simple([[0, 0], [2, 2], [0, 2], [2, 0]]))
        halves = []
        for side in ("left", "right"):
            item = read(LIBRARY / "props" / f"muffin_{side}" / "1.json")
            self.assertEqual(item["kind"], "prop")
            self.assertEqual(len(item["parts"]), 1)
            part, = item["parts"].values()
            self.assertIsNone(part["parent"])
            self.assertEqual(part["at"], [0, 0])
            shapes = item["drawings"][part["drawing"]]
            polys = [s["poly"] for s in shapes if "poly" in s]
            for poly in polys:
                self.assertTrue(simple(poly), (side, poly))
            bottoms = [max(y for _, y in poly) for poly in polys]
            bottoms += [cy + ry for _, cy, _, ry in (s["ellipse"] for s in shapes if "ellipse" in s)]
            self.assertEqual(max(bottoms), 9)
            halves.append(polys)
        # Compare the ragged center seam and outer bounds, irrespective of artwork order.
        def seam(polys):
            return {frozenset((tuple(a), tuple(b))) for poly in polys for a, b in edges(poly)
                    if abs(a[0]) <= 1 and abs(b[0]) <= 1}

        left, right = halves
        self.assertGreaterEqual(len(seam(left)), 7)
        self.assertEqual(seam(left), seam(right))
        lp = [point for poly in left for point in poly]
        rp = [point for poly in right for point in poly]
        self.assertAlmostEqual(-min(x for x, _ in lp), max(x for x, _ in rp), delta=0.5)
        self.assertAlmostEqual(min(y for _, y in lp), min(y for _, y in rp), delta=0.5)

    def test_biscuit_prop_bytes(self):
        """Adding the muffin may not change the original biscuit or either 1.3B half."""
        for name in ("biscuit", "biscuit_left", "biscuit_right"):
            path = LIBRARY / "props" / name / "1.json"
            old = subprocess.check_output(["git", "show", f"origin/main:{path.relative_to(ROOT)}"], cwd=ROOT)
            self.assertEqual(path.read_bytes(), old, name)

    def test_dialogue_pins_rights_and_clock(self):
        """A missing voice ref, bad WAV pin, changed clock or overrun must fail using JSON alone."""
        scene = self.scene
        self.assertEqual((scene["fps"], scene["sample_rate"], scene["fps"] * scene["duration_s"]), (24, 48000, 720))
        lock = scene["library"]
        self.assertEqual(lock["cartoon_lock"], 1)
        self.assertEqual(lock["digest"], speech.digest(lock["files"]))
        for ref in scene["refs"].values():
            _, rel = cartoon.item_path(ref)
            self.assertEqual(lock["files"][rel], sha256((LIBRARY / rel).read_bytes()).hexdigest(), rel)
        lines = {d["clip"]: d for d in scene["dialogue"]}
        self.assertEqual(len(scene["dialogue"]), 6)
        self.assertEqual(set(lines), {name for name, v in CLIPS if v == 1})
        self.assertEqual({k for k, ref in scene["refs"].items() if ref.startswith("dialogue/")}, set(lines))
        for prop in ("muffin_left", "muffin_right"):
            self.assertEqual(scene["refs"][prop], f"props/{prop}@1")
        for (name, version), (_, first, end, script, pin) in CLIPS.items():
            with self.subTest(clip=name, version=version):
                d, item = lines[name], dialogue_item(name, version)
                samples = end - first
                self.assertGreater(samples, 0)
                self.assertEqual(item["kind"], "dialogue")
                self.assertEqual(item["speaker"], name.split("_", 1)[0])
                self.assertEqual(item["speaker"], d["speaker"])
                self.assertEqual(item["script"], script)
                self.assertEqual(item["audio"], f"{version}.wav")
                self.assertEqual(item["audio_sha256"], pin)
                self.assertIn("USA", item["rights"]["note"])
                self.assertIn("not cleared for worldwide release", item["rights"]["note"])
                lips = item["lipsync"]
                self.assertEqual({k: v for k, v in lips.items() if k != "cues"},
                                 dict(generator="rhubarb", version="1.14.0", recognizer="pocketSphinx"))
                speech.checked(lips["cues"], samples, name)
                self.assertLessEqual(frame(scene, d["at"]) * STEP + samples, frame(scene, d["end"]) * STEP)
                if version == 1:
                    self.assertEqual(scene["refs"][name], f"dialogue/{name}@1")
                    self.assertEqual(lock["files"][f"dialogue/{name}/1.wav"], pin)

    def test_override_binding(self):
        """A correction follows its exact take and generated cues and rejects a replacement take."""
        override = self.scene["mouth_overrides"]["milo_calmly"]
        first = dialogue_item("milo_calmly", 1)
        first["facts"] = {"samples": sample_count("milo_calmly")}
        self.assertEqual(override["audio_sha256"], first["audio_sha256"])
        self.assertEqual(override["cues_sha256"], speech.digest(first["lipsync"]["cues"]))
        corrected = speech.effective(first, override, "milo_calmly")
        self.assertIn([65760, "B", "override"], corrected)
        with self.assertRaisesRegex(ValueError, "stale overrides made for clip"):
            speech.effective(dialogue_item("milo_calmly", 2), override, "milo_calmly")
        changed = deepcopy(first)
        changed["lipsync"]["cues"][1][0] += 1
        with self.assertRaisesRegex(ValueError, "stale overrides made for other generated cues"):
            speech.effective(changed, override, "milo_calmly")

    def test_film_cuts_and_dialogue_spans(self):
        """The six hard cuts cover every frame and only cut 502 crosses audible dialogue."""
        film = read(BISCUIT / "scene-film.json")
        self.assertEqual(film["sequence"], 1)
        clips = film["clips"]
        endpoints = [0, 142, 304, 396, 502, 612, 720]
        self.assertEqual([(c["first"], c["end"]) for c in clips], list(zip(endpoints, endpoints[1:])))
        self.assertTrue(all(c["project"] == "scene.json" for c in clips))
        self.assertNotIn("transition", clips[0])
        for clip in clips[1:]:
            self.assertEqual(clip["transition"], dict(kind="cut", frames=0, audio="incoming"))
        crossings = []
        for d in self.scene["dialogue"]:
            start = frame(self.scene, d["at"])
            end_sample = start * STEP + sample_count(d["clip"])
            crossings.extend((cut, d["clip"], start) for cut in endpoints[1:-1]
                             if start * STEP < cut * STEP < end_sample)
        self.assertEqual(crossings, [(502, "milo_calmly", 470)])

    def test_prepare_refuses_stale_override(self):
        """Re-pinning a valid replacement clip must still fail on the old mouth correction."""
        library = scene_library()
        project = deepcopy(self.scene)
        project["refs"]["milo_calmly"] = "dialogue/milo_calmly@2"
        # Only the dialogue and its lock are under test. Prepare accepts ordinary
        # actions, and the Foley plan refers to impacts defined by the solver.
        project["actions"] = []
        project["sounds"] = []
        override = project.pop("mouth_overrides")
        checked = prepare(library, project, pinned=False)
        project["library"] = checked["lock"]
        plan = next(line for line in checked["sound"] if line.get("clip") == "dialogue/milo_calmly@2")
        self.assertEqual(plan["samples"], sample_count("milo_calmly", 2))
        project["mouth_overrides"] = override
        with self.assertRaisesRegex(ValueError, r"mouth_overrides\.milo_calmly: stale overrides made for clip"):
            prepare(library, project)


class LegacyTests(unittest.TestCase):
    # Request and contact metric digests recorded from the 1.3B implementation
    # (85e9297), before the gaze action was added.
    def test_single_actor_bake_and_request(self):
        """The original solo performance must keep its request and exact baked bytes."""
        pinned_godot()
        perf = read(BISCUIT / "performance.json")
        # The solo performance pins a generated F3 clip. Use its existing bytes
        # from the materialized copy if the checkout only has the tracked files.
        library = LIBRARY if (LIBRARY / "dialogue/milo_reply_01/2.wav").is_file() else scene_library()
        with patch.object(cp, "gaze", side_effect=AssertionError("legacy performance entered gaze")):
            project, request, _, _ = cp.bake(library, perf)
        self.assertEqual(speech.digest(request), "5a20464d75bebeaae89816015eaf553de9e970929dd6132de52d9f6eebd02339")
        self.assertEqual(sha256((json.dumps(project, indent=1) + "\n").encode()).hexdigest(),
                         "77e90d8f0329ae1840105b61116ec0deb809fd430e1d6845326a3b8ab5176798")

    def test_contact_request_handoffs_release_and_impacts(self):
        """The original contact performance retains its final requests and fall/handoff metrics."""
        pinned_godot()
        perf = read(BISCUIT / "contact.json")
        with patch.object(cp, "gaze", side_effect=AssertionError("legacy contact entered gaze")):
            baked = cp.bake_scene(LIBRARY, perf)
        self.assertEqual(speech.digest(baked[1]), "5af62fdff710a7f651d2572013353b15a9aec403fe5f3f50c364654f183f6f97")
        metrics = cp.contact_metrics(LIBRARY, *baked)
        self.assertEqual(speech.digest({k: metrics[k] for k in ("handoffs", "falls")}),
                         "5cb28555b5eb945d2be11ebd3eab240198a8169e4fa512add98311b2c1ad5940")


def setUpModule():
    global SCENE, SCENE_BAKE
    try:
        library = scene_library()
        pinned_godot()
    except unittest.SkipTest:
        return  # The JSON tests have no external prerequisites.
    SCENE = read(BISCUIT / "scene.json")
    SCENE_BAKE = cp.bake_scene(library, SCENE)


class SolvedSceneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library = scene_library()
        pinned_godot()
        cls.baked = SCENE_BAKE
        cls.project = cls.baked[0]
        cls.items, _ = cartoon.resolve(cls.library, cls.project)
        cls.prepared = prepare(cls.library, cls.project)
        cls.picture = cls.prepared["picture"]
        cls.metrics = cp.contact_metrics(cls.library, *cls.baked)

    def test_solve_is_deterministic(self):
        """A fresh no-draw solve must produce byte-identical projects, requests, and physics outputs."""
        again = cp.bake_scene(self.library, SCENE)
        self.assertEqual(json.dumps(again).encode(), json.dumps(self.baked).encode())

    def test_ownership_and_handoffs(self):
        """Every prop must have exactly one expected owner on every frame and stay within reach."""
        frames = self.metrics["frames"]
        self.assertEqual(frames, 720)
        perf = SCENE
        moves = defaultdict(list)
        for move in perf["attachments"]:
            moves[frame(perf, move["at"])].append(move)
        self.assertEqual(set(self.metrics["owners"]), set(perf["props"]))
        expected = dict(perf["props"])
        for f in range(frames):
            for move in moves[f]:
                prop = move["prop"]
                self.assertEqual(expected[prop], move["from"])
                expected[prop] = move["to"]
            for prop, rows in self.metrics["owners"].items():
                self.assertEqual([owner for start, end, owner in rows if start <= f < end],
                                 [expected[prop]], (prop, f))
            self.assertEqual(cartoon.evaluate(self.picture, f)["owners"], expected, f)

        handoffs = {(h["frame"], h["prop"]): h for h in self.metrics["handoffs"]}
        self.assertEqual(len(handoffs), len(perf["attachments"]))
        for f, events in moves.items():
            for move in events:
                prop = move["prop"]
                handoff = handoffs[f, prop]
                with self.subTest(frame=f, prop=prop):
                    self.assertEqual(handoff["owner"], [move["from"], move["to"]])
                    # A cheek socket carries the bite into the head. Its pivot
                    # is inside the cheek, so hand-grip reach bounds do not apply.
                    if not move["to"].endswith(".cheek"):
                        self.assertLess(handoff["taker_to_prop"], 12)
                        self.assertLess(handoff["giver_to_taker"], 16)
                    if move["to"] == "carrier.hold":
                        self.assertLess(handoff["taker_to_prop"], 0.01)

    def test_release_and_floor_contact(self):
        """The slip must preserve the held pose and velocity, with impact audio and a clear rest spot."""
        carrier = self.metrics["falls"]["carrier"]
        release, rest = carrier["release"], carrier["rest_frame"]
        self.assertEqual(release, self.project["cues"]["slip"])
        current = cartoon.worlds(self.picture, release)
        previous = dict(self.picture, ownership={
            prop: [row for row in rows if row["at"] < release]
            for prop, rows in self.picture["ownership"].items()
        })
        held = cartoon.worlds(previous, release)
        for prop in carrier["props"]:
            layer = f"{prop}/{cp.prop_part(self.items, prop)}"
            for a, b in zip(current[layer]["world"], held[layer]["world"]):
                self.assertAlmostEqual(a, b, delta=0.01)
        physics = self.baked[3]["carrier"]["request"]
        fps = self.metrics["fps"]
        self.assertLess(math.dist(carrier["steps"]["at"], [v / fps for v in physics["velocity"]]), 0.002)
        self.assertLess(math.dist(carrier["steps"]["before"], carrier["steps"]["at"]), 0.2)
        self.assertLess(carrier["max_penetration"], 0.5)
        for i, cue in enumerate(("land", "bounce")):
            impact = carrier["impacts"][i]["frame"]
            self.assertEqual(impact, self.project["cues"][cue])
            self.assertEqual(carrier["named"][cue], impact)
            name = f"muffin_{cue}"
            self.assertEqual(carrier["sounds"][name], dict(cue=cue, frame=impact))
            sound = next(s for s in self.prepared["sound"] if s["instance"] == name)
            self.assertEqual(sound["start_sample"], impact * STEP)
            self.assertLess(impact, rest)
        self.assertLess(rest, self.project["cues"]["pickup_floor"])
        worlds = cartoon.worlds(self.picture, rest)
        rest_x = carrier["rest"][0]
        for actor, compare in (("milo", self.assertLess), ("juniper", self.assertGreater)):
            for _, _, foot in cp.LEGS:
                key = f"{actor}/{foot}"
                self.assertGreater(carrier["rest_gap_to_feet"][key], 0, key)
                compare(worlds[key]["world"][4], rest_x, key)

    def test_bites_hide_behind_the_head(self):
        """Each bite piece handed to a cheek lies wholly inside the eater's head ellipses, so the half shows the bite."""
        bites = [m for m in self.project["attachments"] if m["to"].endswith(".cheek")]
        self.assertEqual(len(bites), 4)
        for move in bites:
            actor, f = move["to"].split(".")[0], frame(self.project, move["at"])
            with self.subTest(prop=move["prop"], frame=f):
                w = cartoon.worlds(self.picture, f)
                m, h = w[f"{move['prop']}/bite"]["world"], cartoon.inverse(w[f"{actor}/head"]["world"])
                shapes = self.picture["drawings"][f"{actor}/head"]["shapes"]
                ellipses = [s["ellipse"] for s in shapes if "ellipse" in s and s["ellipse"][2] > 9]
                piece, = self.picture["drawings"][f"{move['prop']}/bite"]["shapes"]
                for x, y in piece["poly"]:
                    X, Y = m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]
                    u, v = h[0] * X + h[2] * Y + h[4], h[1] * X + h[3] * Y + h[5]
                    self.assertTrue(any(((u - cx) / rx) ** 2 + ((v - cy) / ry) ** 2 < 1 for cx, cy, rx, ry in ellipses))
                self.assertEqual(cartoon.evaluate(self.picture, f)["owners"][move["prop"]], move["to"])

    def test_heads_and_planted_feet(self):
        """Heads must not intersect and grounded ankles must stay planted during the performance."""
        self.assertEqual(self.metrics["head_clash"], {})
        self.assertEqual(set(self.metrics["actors"]), {"milo", "juniper"})
        for actor, info in self.metrics["actors"].items():
            for leg, check in info["feet"].items():
                self.assertLess(check["max_drift"], 0.05, (actor, leg))

    def test_mouth_closures_follow_each_clip(self):
        """The visible closure frames must match effective lip-sync, including the corrected take."""
        items, _ = cartoon.resolve(self.library, self.project)
        for line in self.project["dialogue"]:
            name, actor = line["clip"], line["speaker"]
            with self.subTest(clip=name):
                item = items[name]
                samples = item["facts"]["samples"]
                self.assertEqual(samples, sample_count(name))
                effective = speech.effective(item, self.project["mouth_overrides"].get(name), name)
                start = frame(self.project, line["at"])
                keyed = dict(speech.frames(effective, STEP, samples))
                want, actual, shape = [], [], None
                for offset in range((samples + STEP - 1) // STEP):
                    shape = keyed.get(offset, shape)
                    f = start + offset
                    if shape == "A":
                        want.append(f)
                    if cartoon.worlds(self.picture, f)[f"{actor}/mouth"]["drawing"] == f"{actor}/mouth_a":
                        actual.append(f)
                self.assertEqual(actual, want)
