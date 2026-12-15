"""Data-only checks for changing the cast of a locked performance."""

import json
from pathlib import Path
import unittest

from director import cartoon, cartoon_perform as cp

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/biscuit"
LIBRARY = EXAMPLE / "library"


class RecastTests(unittest.TestCase):
    def setUp(self):
        # Exercise the real rig pins without requiring any speech recordings.
        self.source = json.loads((EXAMPLE / "performance.json").read_text())
        refs = self.source["refs"]
        self.source["refs"] = {k: v for k, v in refs.items() if not v.startswith("dialogue/")}
        _, lib = cartoon.resolve(LIBRARY, self.source, pinned=False)
        self.source["library"] = lib.lock()
        self.rig = json.loads((LIBRARY / "cast/juniper/1.json").read_text())

    def test_recast_keeps_other_pins_and_role(self):
        before = json.dumps(self.source)
        alt = cp.recast(LIBRARY, self.source, "cast/juniper@1")
        self.assertEqual(json.dumps(self.source), before)
        self.assertEqual(alt["refs"], dict(self.source["refs"], milo="cast/juniper@1"))
        files = dict(alt["library"]["files"])
        files.pop("cast/juniper/1.json")
        original = dict(self.source["library"]["files"])
        original.pop("cast/milo/3.json")
        self.assertEqual(files, original)
        self.assertEqual(cp.recast(LIBRARY, alt, "cast/milo@3"), self.source)

    def test_refuses_wrong_type_or_missing_cast(self):
        for ref in ("props/biscuit@1", "cast/../juniper@1", "cast/juniper@9", ""):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                cp.recast(LIBRARY, self.source, ref)

    def test_cannot_repair_stale_pin_by_recasting(self):
        for path in ("cast/milo/3.json", "sets/kitchen/1.json", "unread.json"):
            files = dict(self.source["library"]["files"])
            files[path] = "0" * 64
            bad = dict(self.source, library=dict(self.source["library"], files=files, digest=cartoon.digest(files)))
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "pin"):
                cp.recast(LIBRARY, bad, "cast/juniper@1")

    def test_rejects_multiple_roles(self):
        self.source["actions"].append({"actor": "friend"})
        with self.assertRaisesRegex(ValueError, "one rig"):
            cp.recast(LIBRARY, self.source, "cast/juniper@1")

    def test_solver_reads_both_proportions(self):
        for name, span, upper, fore, grip in (("milo", 44, 20, 18, 4), ("juniper", 51, 23, 21, 5)):
            ref = self.source if name == "milo" else cp.recast(LIBRARY, self.source, "cast/juniper@1")
            req = cp.request(LIBRARY, ref)
            bones = {b["name"]: b for b in req["bones"]}
            self.assertEqual(req["walk"]["full"], span)
            self.assertEqual(req["walk"]["reach"], span - 0.5)
            self.assertEqual((bones["arm_l"]["length"], bones["fore_l"]["length"]), (upper, fore))
            self.assertEqual(req["arm"]["socket"], [0, grip])

    def test_rejects_incompatible_rest_chains(self):
        for bone, field, value in (("body", "parent", "head"), ("shin_b", "at", [1, 25]),
                                   ("foot_f", "at", [0, 0]), ("paw_l", "parent", "head"),
                                   ("root", "at", [1, 0]), ("leg_b", "at", [0, -49]),
                                   ("foot_b", "at", [0, 20])):
            with self.subTest(bone=bone), self.assertRaises(ValueError):
                parts = dict(self.rig["parts"])
                parts[bone] = dict(parts[bone], **{field: value})
                cp.proportions(dict(self.rig, parts=parts))
        with self.assertRaisesRegex(ValueError, "grip"):
            cp.proportions(dict(self.rig, sockets={}))
        del self.rig["parts"]["foot_f"]
        with self.assertRaisesRegex(ValueError, "foot_f"):
            cp.proportions(self.rig)
