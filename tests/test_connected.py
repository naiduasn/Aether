"""Original miniature components. No package, media or native runtime required."""

from copy import deepcopy
import json
import unittest

from director.connected import prepare


class Package:
    def find(self, component):
        return {"id": component, "kind": component, "controls": [
            {"name": key, "unit": "s"} for key in ("start_s", "end_s", "flash_s")
        ]}


class Library:
    @staticmethod
    def resolve(project, pkg, world):
        rows = {x["id"]: dict(x, component=pkg.find(x["component"]),
                              controls=x.get("controls", {}), attach=x.get("attach", {}))
                for x in project["instances"]}
        for iid, row in list(rows.items()):
            c = row["controls"]
            if isinstance(c.get("start_s"), dict):
                event = c["start_s"]["contact"]
                if event not in world["contacts"]:
                    del rows[iid]
                else:
                    row["controls"] = dict(c, start_s=world["contacts"][event]["time_s"] + c["start_s"].get("offset_s", 0))
        return rows

    @staticmethod
    def sample_pose(project, pkg, world, instance, anchor="origin", offset=(0, 0, 0), t=0):
        # Moving test point. Only the boundary oracle belongs in this adapter test.
        if instance in world["tracks"]:
            actions = world["tracks"][instance]
            if t < actions[0]["end_s"]:
                pos = [0, 0, 0]
            else:
                action = next(a for a in actions if t <= a["end_s"])
                target = action.get("target") or actions[actions.index(action) - 1]["target"]
                return Library.sample_pose(project, pkg, world, **target, t=t)
        else:
            pos = [t + offset[0], offset[1], offset[2]]
        return dict(pos=pos, right=[1, 0, 0], up=[0, 1, 0], fwd=[0, 0, 1])

    @classmethod
    def compose(cls, project, pkg, pinned=True, *, world=None):
        sound = []
        rows = cls.resolve(project, pkg, world)
        rate = project["sample_rate"]
        for iid, row in rows.items():
            if row["component"]["kind"] != "sound":
                continue
            c = row["controls"]
            if "pitches" in c:
                notes = [dict(start_sample=round((c["start_s"] + i*c["spacing_s"]) * rate),
                              length_samples=round(c["hold_s"] * rate))
                         for i in range(len(c["pitches"]))]
                sound.append(dict(instance=iid, notes=notes))
            else:
                sound.append(dict(instance=iid, start_sample=round(c["start_s"] * rate),
                                  end_sample=round(c["end_s"] * rate)))
        events = [dict(id=k, **v, position_m=cls.sample_pose(project, pkg, world,
                      **v["target"], t=v["time_s"])["pos"]) for k, v in world["contacts"].items()]
        omitted = [dict(instance=x["id"], component=x["component"], reason="contact absent")
                   for x in project["instances"] if x["id"] not in rows]
        return dict(metal="fixture", sound=sound, world=world, events=events,
                    omitted=omitted, lock={}, controls={k: v["controls"] for k, v in rows.items()})


def phrase(iid, cue):
    return dict(id=iid, component="sound", controls=dict(
        start_s={"cue": cue}, spacing_s=.25, pitches=[62, 67], hold_s=.1))


def shot():
    return dict(duration_s=12, fps=24, sample_rate=48000, cues={"gust": 3}, instances=[
        dict(id="camera", component="camera", controls={"zoom": 2}),
        dict(id="rustle", component="sound", controls=dict(
            start_s={"cue": "gust"}, end_s={"cue": "lift", "offset_s": .2})),
        phrase("chime", "land"),
    ], connected=dict(events=dict(land=dict(after="lift", offset_s=3.5),
                                  lift=dict(after="gust", offset_s=.5)), tracks={}))


def build(project, library=Library):
    return prepare(project, library, Package(), 960)


class Timing(unittest.TestCase):
    def test_offsets_reopen_and_undo(self):
        project = shot()
        saved = json.dumps(project)
        initial = build(project)
        self.assertEqual(saved, json.dumps(project))
        project["cues"]["gust"] += 1
        revised = build(project)
        for result, frame, sample in [(initial, 168, 336000), (revised, 192, 384000)]:
            contact = result["schedule"]["events"]["land"]
            self.assertEqual((contact["frame"], contact["cue_sample"]), (frame, sample))
            rustle, chime = result["sound"]
            self.assertEqual(rustle["start_sample"], sample - 192000)
            self.assertEqual(rustle["end_sample"], sample - 158400)
            self.assertEqual([n["start_sample"] for n in chime["notes"]], [sample, sample + 12000])
        self.assertEqual(initial["controls"]["camera"], revised["controls"]["camera"])
        self.assertEqual(initial, build(json.loads(saved)))

    def test_bad_clock(self):
        for link in ["missing", "land"]:
            project = shot()
            project["connected"]["events"]["lift"]["after"] = link
            with self.assertRaisesRegex(ValueError, "missing|cycle"):
                build(project)
        project = shot()
        project["cues"]["gust"] = 8
        with self.assertRaisesRegex(ValueError, "outside project"):
            build(project)

    def test_disagreeing_sound_plan(self):
        class Broken(Library):
            @classmethod
            def compose(cls, *args, **kwargs):
                result = super().compose(*args, **kwargs)
                result["sound"][1]["notes"][1]["start_sample"] += 1
                return result

        with self.assertRaisesRegex(ValueError, "chime.*samples"):
            build(shot(), Broken)

    def test_reversed_span_and_half_sample(self):
        project = shot()
        project["instances"][1]["controls"]["end_s"] = 2
        with self.assertRaisesRegex(ValueError, "reversed"):
            build(project)
        project = shot()
        project["sample_rate"] = 10
        project["instances"][2]["controls"].update(start_s=.08, spacing_s=.47)
        with self.assertRaisesRegex(ValueError, "samples"):
            build(project)

    def test_no_legacy_fallback(self):
        class Old(Library):
            @classmethod
            def compose(cls, project, pkg, pinned=True):
                return dict(lock=pinned)

        project = shot()
        with self.assertRaisesRegex(ValueError, "connected"):
            build(project, Old)
        del project["connected"]
        self.assertEqual(build(project, Old), {"lock": True, "schedule": {}})


def target(iid, anchor, x=0):
    return dict(instance=iid, anchor=anchor, offset=[x, 0, 0])


def ferry():
    project = shot()
    project["instances"].extend([
        dict(id="drift", component="motion"),
        dict(id="boat", component="shape", attach={"motion": "drift"}),
        dict(id="seed", component="motion"),
    ])
    project["connected"]["tracks"]["seed"] = [
        dict(kind="settle", start="lift", end="land", target=target("boat", "deck", .1), height_m=1),
        dict(kind="ride", end="free"),
        dict(kind="release", velocity_mps=[1, 0, 0]),
    ]
    project["cues"]["free"] = 10
    return project


class Actions(unittest.TestCase):
    def test_ferry(self):
        project = ferry()
        for gust in [3, 4]:
            project["cues"]["gust"] = gust
            result = build(project)["schedule"]
            world = result["world"]
            self.assertEqual(world["version"], 1)
            self.assertEqual(world["width"], 960)
            self.assertLess(world["order"].index("drift"), world["order"].index("seed"))
            settle, ride, release = world["tracks"]["seed"]
            self.assertEqual(settle["target"], ride["target"])
            self.assertEqual(ride["start_s"], gust + 4)
            self.assertEqual(release["start_s"], 10)
            self.assertEqual(result["contacts"][0]["position_m"], [gust + 4.1, 0, 0])

    def test_random_seeks_and_release(self):
        result = prepare(ferry(), Library, Package(), 960, verify_seeks=True)
        probe = result["schedule"]["seeks"]["seed"]
        self.assertGreater(probe["count"], 10)
        self.assertLess(probe["max_drift_m"], 1e-10)
        project = ferry()
        project["connected"]["tracks"]["seed"][-1]["velocity_mps"][0] = 2
        with self.assertRaisesRegex(ValueError, "release drift"):
            prepare(project, Library, Package(), 960, verify_seeks=True)

    def test_conflicts_leave_input_intact(self):
        for reason in ["missing", "cycle", "lock", "max_distance", "contiguous"]:
            project = ferry()
            spec = project["connected"]
            actions = spec["tracks"]["seed"]
            if reason == "cycle":
                project["instances"][-2]["attach"]["motion"] = "seed"
            if reason == "missing":
                actions[0]["target"]["instance"] = "missing"
            if reason == "lock":
                spec["locks"] = {"camera": {"zoom": 1}}
            if reason == "max_distance":
                actions[0]["max_distance_m"] = .5
            if reason == "contiguous":
                actions[1]["start"] = "free"
            saved = deepcopy(project)
            with self.assertRaisesRegex(ValueError, reason):
                build(project)
            self.assertEqual(project, saved)

    def test_malformed_limit_and_choice(self):
        project = ferry()
        project["connected"]["tracks"]["seed"][0]["max_distance_m"] = None
        with self.assertRaisesRegex(ValueError, "finite number"):
            build(project)
        project = ferry()
        project["choices"] = {"side": 0}
        project["connected"]["pans"] = {"chime": {"choice": "side", "values": [0]}}
        with self.assertRaisesRegex(ValueError, "missing choice"):
            build(project)

    def test_delayed_contact_and_omission_contract(self):
        project = ferry()
        project["instances"][2]["controls"]["start_s"] = dict(contact="land", offset_s=.6)
        take = build(project)
        self.assertEqual(take["sound"][1]["notes"][0]["start_sample"], 364800)
        self.assertEqual(take["schedule"]["bindings"]["chime.start_s"]["cue_sample"], 364800)

        class Broken(Library):
            @classmethod
            def compose(cls, *args, **kwargs):
                return dict(super().compose(*args, **kwargs), omitted=["chime"])

        with self.assertRaisesRegex(ValueError, "expected object"):
            build(project, Broken)

    def test_surface_recut(self):
        project = dict(duration_s=12, fps=24, sample_rate=48000, cues={"throw": 1},
                       instances=[dict(id="stone", component="motion"), dict(id="water", component="surface")])
        actions = []
        project["connected"] = dict(tracks={"stone": actions})
        for i in range(1, 4):
            event = f"touch{i}"
            project["cues"][event] = 2*i
            tap = phrase(f"tap{i}", event)
            tap["controls"]["start_s"] = {"contact": event}
            tap["controls"]["pitches"] = [60+i]
            project["instances"].append(tap)
            actions.append(dict(kind="skip", end=event, target=target("water", "surface", i), height_m=1/i))
        actions[0]["start"] = "throw"
        actions.append(dict(kind="sink", velocity_mps=[0, -1, 0]))
        original = build(project)
        del actions[2]
        cut = build(project)
        self.assertEqual(original["sound"][:2], cut["sound"])
        self.assertEqual(original["events"][:2], cut["events"])
        self.assertEqual(cut["schedule"]["omitted"], [
            dict(instance="tap3", component="sound", reason="contact absent")])
        self.assertNotIn("touch3", cut["world"]["contacts"])
        self.assertEqual(cut["world"]["tracks"]["stone"][-1]["start_s"], 4)

    def test_group_switch(self):
        def choice(left, right):
            return dict(choice="side", values=dict(left=left, right=right))

        project = shot()
        project["choices"] = {"side": "left"}
        project["connected"]["pans"] = {"chime": choice(-.6, .6)}
        project["instances"].extend([
            dict(id="plane", component="motion"),
            dict(id="left", component="emitter", controls={"flash_s": choice(4, 11)}),
            dict(id="right", component="emitter", controls={"flash_s": choice(11, 4)}),
        ])
        project["instances"][2]["controls"]["pitches"] = choice([60], [65])
        project["connected"]["tracks"]["plane"] = [
            dict(kind="turn", start="lift", end="land",
                 target=choice(target("left", "center", -1), target("right", "center", 1)))]
        a = build(project)
        project["choices"]["side"] = "right"
        b = build(project)
        self.assertEqual(a["controls"]["camera"], b["controls"]["camera"])
        self.assertEqual(a["controls"]["left"], b["controls"]["right"])
        self.assertNotEqual(a["controls"]["chime"], b["controls"]["chime"])
        self.assertEqual([r["sound"][1]["pan"] for r in (a, b)], [-.6, .6])
        self.assertEqual(b["world"]["tracks"]["plane"][0]["target"]["instance"], "right")


class CameraLibrary(Library):
    @classmethod
    def compose(cls, *args, **kwargs):
        result = super().compose(*args, **kwargs)
        result["metal"] = """float3 shade(float2 uv, float t, constant SceneData& data) {
    Pose pose_lantern = drift(t);
    Pose anchor = drift(0.);
    CameraRay ray = fixture_ray(i_camera, uv, t, pose_lantern, anchor);
    return ray.d;
}
"""
        return result


class Direction(unittest.TestCase):
    def setUp(self):
        self.data = shot()
        self.data["instances"].append(dict(id="lantern", component="shape"))
        self.direction = dict(aim=dict(instance="lantern"),
                              keys=[dict(time_s=0, offset_m=[0, 0, -2], frame=[0, .22])],
                              subjects=[dict(instance="lantern", radius_m=.04, offscreen=[[0, 1]])])
        self.data["connected"]["camera"] = self.direction

    def run_shot(self, **options):
        return prepare(self.data, CameraLibrary, Package(), 960, verify_seeks=True, **options)

    def test_output_bounds_intent_and_reopen(self):
        original = deepcopy(self.data)
        first = self.run_shot()
        self.assertEqual(first, self.run_shot())
        self.assertEqual(self.data, original)
        report = first["schedule"]["camera"]
        self.assertEqual(report["height"], 402)
        self.assertEqual([(i["start"], i["end"], i["severity"], i["reason"]) for i in report["ranges"]],
                         [(0, 24, "info", "clipped"), (24, 288, "warning", "clipped")])
        square = self.run_shot(height=960, samples=3, shutter=.8)
        self.assertEqual(square["schedule"]["camera"]["ranges"], [])
        self.assertIn("pose_lantern.pos", first["metal"])
        self.assertNotIn("fixture_ray(", first["metal"])
        del self.data["connected"]["camera"]
        legacy = self.run_shot()
        self.assertEqual(first["sound"], legacy["sound"])
        self.assertEqual(first["controls"], legacy["controls"])
        self.assertEqual({k: v for k, v in first["schedule"].items() if k != "camera"}, legacy["schedule"])

    def test_locks_and_missing_bindings_fail_closed(self):
        self.data["connected"]["locks"] = {"camera": {"zoom": 2}}
        with self.assertRaisesRegex(ValueError, "unlocked"):
            self.run_shot()
        del self.data["connected"]["locks"]
        for patch in [dict(aim=dict(instance="rustle")), dict(focus=dict(instance="absent")),
                      dict(subjects=[]), dict(subjects=[dict(instance="lantern", radius_m=-1)]),
                      dict(keys=[dict(time_s=0, offset_m=[0, 0, -1]), dict(time_s=2, offset_m=[0, 0, 1])]),
                      dict(focus=dict(instance="lantern"), keys=[dict(time_s=0, offset_m=[1, 0, 0], focus_m=1)])]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.data["connected"]["camera"] = dict(self.direction, **patch)
                self.run_shot()
        self.data["connected"]["camera"] = self.direction
        with self.assertRaisesRegex(ValueError, "shutter pose"):
            build(self.data)

    def test_stationary_pan_and_reopened_focus(self):
        from director import connected, lens
        self.direction.update(aim={"world_m": [0, 0, 0]}, focus={"instance": "lantern"},
                              keys=[dict(time_s=0, offset_m=[0, 0, -2], aperture_m=.02),
                                    dict(time_s=3, pan_rad=.2)])
        self.data["choices"] = {"side": "east"}
        self.data["instances"][-1]["controls"] = {"x": {"choice": "side", "values": {"east": 1}}}
        with self.assertRaisesRegex(ValueError, "two samples"):
            self.run_shot(samples=1)
        result = self.run_shot()
        c = result["schedule"]["camera"]

        class Bound(CameraLibrary):
            @staticmethod
            def sample_pose(project, *args, **kwargs):
                if project["instances"][-1]["controls"]["x"] != 1 or project["cues"]["lift"] != 3.5:
                    raise AssertionError("unresolved choice or cue")
                return Library.sample_pose(project, *args, **kwargs)

        sample = connected.pose_sampler(self.data, Bound, Package(), result["world"])
        a, b = [lens.evaluate(c["keys"], c["aim"], c["focus"], t, sample) for t in (0, 2.75)]
        self.assertEqual(a["origin"], b["origin"])
        self.assertNotEqual(a["forward"], b["forward"])
        self.assertGreater(b["focus_m"], a["focus_m"])
        self.assertIn("cam_shift", result["metal"])
        self.assertIn("pose_lantern.pos", result["metal"])
        self.data["cues"]["gust"] = 4
        with self.assertRaisesRegex(ValueError, "prepared world"):
            connected.pose_sampler(self.data, Bound, Package(), result["world"])

    def test_directed_glow_uses_live_focal_and_keeps_secondary_rays(self):
        from director import lens
        from director.camera import keys

        del self.data["connected"]["camera"]
        scene = self.run_shot()["metal"]
        glow = "scene_emitter_glow(ray.o, ray.d, t, 1. / (i_camera.focal * 960.0), depth)"
        secondary = "bounce_glow(hit, reflected, t, spread)"
        scene = scene.replace("return ray.d;", f"return {glow} + {secondary};")
        move = keys([dict(time_s=0, offset_m=[0, 0, -4]), dict(time_s=2, focal=2)], 2)

        def compose(source):
            return lens.compose(source, move, dict(instance="lantern"), None, ("pose_lantern.pos", None))

        directed = compose(scene)
        self.assertIn("1. / (cam_focal * 960.0)", directed)
        self.assertIn(secondary, directed)
        # Receiver filtering uses the camera pixel angle even in a scene with no emitters.
        receiver = "surface(ray.o, ray.d, 1. / (i_camera.focal * 960.0), i_material.focal)"
        for source in (scene.replace(glow, receiver), scene.replace(glow, receiver + " + " + glow)):
            directed = compose(source.replace("i_camera", "i_other_rig"))
            self.assertIn(receiver.replace("i_camera.focal", "cam_focal"), directed)
            self.assertNotIn("i_other_rig.focal", directed)
            self.assertIn(secondary, directed)
        for bad in [scene.replace("960.0", "width"), scene + scene, scene.replace("Pose anchor", "Pose start")]:
            with self.assertRaises(ValueError):
                compose(bad)
