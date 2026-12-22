"""Doors from the model to the program and back."""

import dataclasses
import hashlib
import json
import math
from pathlib import Path
import random
import unittest

from doorwizard import cam, legacy, presets, readback
from doorwizard.layout import hinge_positions, placements
from doorwizard.model import Door, Feature, Hardware, Machine, ModelError, Tool

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/linuxcnc"
FIXTURES = Path(__file__).with_name("fixtures")


def library(*extra):
    return {h.id: h for h in [*presets.library(), *extra]}


def inspect(door, *extra, machine=None):
    return readback.inspect(door, library(*extra), machine or presets.machine())


def texts(result, level="error"):
    return [c["text"] for c in result["checks"] if c["level"] == level]


def cut_bounds(result, key):
    """What the tool really removed for one placement, as ((a0, a1), (b0, b1), (d0, d1))."""
    ops = {i: o for i, o in enumerate(result["operations"]) if o["key"] == key}
    points = []
    for m in result["moves"]:
        if m["op"] in ops and not m["rapid"]:
            r = ops[m["op"]]["diameter"] / 2
            p = m["p"]
            points += [(p[i], p[i + 1], p[i + 2], r) for i in range(0, len(p), 3) if p[i + 2] > 0.001]
    return (
        (min(p[0] - p[3] for p in points), max(p[0] + p[3] for p in points)),
        (min(p[1] - p[3] for p in points), max(p[1] + p[3] for p in points)),
        max(p[2] for p in points),
    )


class LayoutTests(unittest.TestCase):
    def test_shop_spacing(self):
        machine = Machine()
        self.assertEqual(hinge_positions(3, 2100, machine), [150, 810, 1800])
        self.assertEqual(hinge_positions(2, 2100, machine), [150, 1800])
        self.assertEqual(hinge_positions(1, 2100, machine), [1050])
        self.assertEqual(hinge_positions(0, 2100, machine), [])
        self.assertEqual(hinge_positions(2, 1500, machine), [150, 1300])
        for count in range(2, 11):
            spots = hinge_positions(count, 2100, machine)
            self.assertEqual(len(spots), count)
            self.assertEqual(spots, sorted(spots))

    def test_overrides_and_missing_hardware(self):
        door = Door(hinge="gone", lock="mortise-235", lock_height=900, lock_offset=17)
        found, missing = placements(door, library(), Machine())
        self.assertEqual(missing, ["gone"])
        self.assertEqual([(p.key, p.position, p.b) for p in found], [("lock", 1200, 17)])


class ToolpathTests(unittest.TestCase):
    def cleared(self, cut, steps):
        """Depth reached under a grid of points, from the real sweep of the round tool."""
        radius = cut.tool.diameter / 2
        segments, here = [], None
        for step in steps:
            if here and not step.rapid:
                a, b, d = here
                segments.append((step.end[:2], step.end[:2], step.end[2], step.end[2]))
                if step.center:
                    piece = (step.end[:2], step.center, step.ccw)
                    count = max(8, math.ceil(cam.piece_length((a, b), piece)))
                    path = [(a, b), *cam.points_on((a, b), piece, count)]
                else:
                    path = [(a, b), step.end[:2]]
                for i, (p, q) in enumerate(zip(path, path[1:])):
                    n = len(path) - 1
                    d0, d1 = (d + (step.end[2] - d) * (i + k) / n for k in (0, 1))
                    segments.append((p, q, min(d0, d1), max(d0, d1)))
            here = step.end
        return radius, segments

    def check(self, feature, tool, ccw):
        cut = cam.Cut(feature, cam.region(feature, 0, 0, tool), 0, feature.depth, tool)
        steps = cam.toolpath(cut, ccw, 5)
        radius, segments = self.cleared(cut, steps)
        flat = [(p, q) for p, q, low, _ in segments if low > feature.depth - 1e-6]
        for p, q, _, high in segments:
            if high > 1e-6:
                for a, b in (p, q):
                    self.assertLessEqual(cut.region.distance(a, b), 0.01 - radius, "gouge")
            self.assertLessEqual(high, feature.depth + 1e-6)
        a0, a1, b0, b1 = cut.region.bounds()
        for i in range(41):
            for j in range(21):
                a, b = a0 + (a1 - a0) * i / 40, b0 + (b1 - b0) * j / 20
                if cut.region.distance(a, b) > -0.05:
                    continue
                near = min(segment_distance((a, b), p, q) for p, q in flat)
                self.assertLessEqual(near, radius + 0.02, f"wood left at {a:.1f}, {b:.1f}: {feature}")

    def test_everything_inside_the_outline_is_cleared_to_depth(self):
        rng = random.Random(4)
        for n in range(60):
            tool = Tool(diameter=rng.choice([6, 8, 12, 15, 20]), stepover=rng.choice([30, 45, 70, 90]), step=5)
            width = tool.diameter + rng.choice([0, 0.2, 1, 7.3, 18, 40])
            shape = rng.choice(["slot", "pocket", "hole"])
            length = width if shape == "hole" else width + rng.choice([0, 0.3, 12, 90, 200])
            if shape == "pocket" and rng.random() < 0.3:
                length, width = width, length
            entry = rng.choice(["layers", "plunge"])
            feature = Feature(shape=shape, length=length, width=width, radius=rng.choice([0, 5, 11]),
                              depth=rng.choice([0.5, 3, 12, 31]), entry=entry)
            with self.subTest(n=n, shape=shape, length=length, width=width, tool=tool.diameter, entry=entry):
                self.check(feature, tool, rng.random() < 0.5)

    def test_tool_too_wide(self):
        tool = Tool(diameter=15)
        feature = Feature(shape="slot", length=100, width=12, depth=5)
        cut = cam.Cut(feature, cam.region(feature, 0, 0, tool), 0, 5, tool)
        with self.assertRaisesRegex(ModelError, "smaller tool"):
            cam.toolpath(cut, True, 5)


def segment_distance(point, p, q):
    (x, y), (x0, y0), (x1, y1) = point, p, q
    dx, dy = x1 - x0, y1 - y0
    square = dx * dx + dy * dy
    t = max(0, min(1, ((x - x0) * dx + (y - y0) * dy) / square)) if square else 0
    return math.hypot(x - x0 - t * dx, y - y0 - t * dy)


class ProgramTests(unittest.TestCase):
    def test_every_preset_on_both_hands(self):
        for hand in ("right", "left"):
            for hinge in ("concealed-111", "entrance-150"):
                with self.subTest(hand=hand, hinge=hinge):
                    result = inspect(Door(hand=hand, hinge=hinge, lock="mortise-235", handle="handle-euro"))
                    self.assertEqual(texts(result), [])
                    self.assertTrue(result["ok"])
                    self.assertEqual(result["tools"], [21, 22, 1])

    def test_machine_position_of_each_side(self):
        """Read straight from the text, so a mistake shared by post and readback still shows."""
        for hand, sign, offset in (("right", 1, "G54"), ("left", -1, "G55")):
            result = inspect(Door(hand=hand, hinge="concealed-111", hinge_positions=[500], lock="mortise-235"))
            lines = result["gcode"].splitlines()
            self.assertIn(offset, lines)
            self.assertIn("G52 X0 Y0 Z40", lines)
            spots, here, tool = {}, {}, None
            for line in lines:
                for word in line.split("(")[0].split():
                    if word[0] == "T":
                        tool = int(word[1:])
                    elif word[0] in "XYZ":
                        here[word[0]] = float(word[1:])
                if tool and len(here) == 3 and "G53" not in line:
                    spots.setdefault(tool, []).append(tuple(here[k] for k in "XYZ"))
            hinge = [p for p in spots[21] if 0 < p[1] < 100]
            lock = [p for p in spots[22] if 800 < p[1] < 900]
            self.assertAlmostEqual(max(p[1] for p in hinge), 37)
            self.assertAlmostEqual(min(p[1] for p in lock), 900 - 83)
            low, high = sorted((sign * (500 + 7.5), sign * (611 - 7.5)))
            self.assertAlmostEqual(min(p[0] for p in hinge), low, places=2)
            self.assertAlmostEqual(max(p[0] for p in hinge), high, places=2)
            self.assertAlmostEqual((min(p[2] for p in hinge) + max(p[2] for p in hinge)) / 2, -20, places=2)

    def test_drawings_match_the_original_macros(self):
        old = {
            "hinges": {"types": {n: {"gcode": (EXAMPLES / f"{n}.gcode").read_text()} for n in ("Hinge_concealed",)}, "profiles": {}},
            "locks": {"types": {"Lock_normal": {"gcode": (EXAMPLES / "Lock_normal.gcode").read_text()}}, "profiles": {}},
        }
        hinge, lock = legacy.convert(old)[0]
        for hand in ("right", "left"):
            ours = inspect(Door(hand=hand, hinge="concealed-111", lock="mortise-235"))
            theirs = inspect(Door(hand=hand, hinge=hinge.id, hinge_offset=8.25, lock=lock.id), hinge, lock)
            self.assertEqual(texts(theirs), [])
            for key in ("hinge1", "hinge3", "lock"):
                for a, b in zip(cut_bounds(ours, key), cut_bounds(theirs, key)):
                    for p, q in zip(a if isinstance(a, tuple) else (a,), b if isinstance(b, tuple) else (b,)):
                        self.assertAlmostEqual(p, q, delta=0.02, msg=f"{hand} {key}")

    def test_own_order(self):
        result = inspect(Door(hinge="concealed-111", hinge_count=2, lock="mortise-235", order=["lock", "hinge2", "hinge1"]))
        self.assertEqual([p["key"] for p in result["placements"]], ["lock", "hinge2", "hinge1"])
        text = result["gcode"]
        self.assertLess(text.index("T22 M6"), text.index("T21 M6"))

    def test_zero_on_the_door(self):
        machine = dataclasses.replace(presets.machine(), zero="top")
        result = inspect(Door(hinge="concealed-111"), machine=machine)
        self.assertTrue(result["ok"], result["checks"])
        self.assertNotIn("Z40", result["gcode"])


class CheckTests(unittest.TestCase):
    def lock(self, **feature):
        return Hardware(id="test", kind="lock", name="Test", features=[Feature(**{"depth": 10, **feature})])

    def expect(self, door, text, *extra, level="error"):
        result = inspect(door, *extra)
        self.assertTrue(any(text in t for t in texts(result, level)), result["checks"])
        self.assertEqual(result["ok"], level != "error")

    def test_what_stops_an_export(self):
        self.expect(Door(thickness=20, hinge="concealed-111"), "breaks out through the machined face")
        self.expect(Door(hinge="concealed-111", hinge_positions=[-20, 500]), "past the top")
        self.expect(Door(hinge="concealed-111", hinge_positions=[2050]), "past the bottom")
        self.expect(Door(hinge="concealed-111", hinge_positions=[500, 560]), "overlap")
        self.expect(Door(hinge="deleted"), "deleted from the library")
        self.expect(Door(lock="test"), "reaches 100 mm", self.lock(length=100, width=20, depth=120))
        with self.assertRaisesRegex(ModelError, "smaller tool"):
            inspect(Door(lock="test"), self.lock(length=100, width=12))

    def test_thin_wood_only_warns(self):
        self.expect(Door(thickness=28, hinge="concealed-111"), "leaves only", level="warning")

    def macro(self, gcode, offset=20):
        return Hardware(id="test", kind="hinge", name="Macro", ref="face", offset=offset, gcode=gcode)

    def test_macros(self):
        door = Door(hinge="test", hinge_count=1)
        plunge = "G91\nG1 Y{depth:30} F500\nG1 Y-30\nG90"
        self.assertTrue(inspect(door, self.macro(plunge))["ok"])
        self.expect(door, "Rapid move through the door", self.macro("G91\nG0 Y30\nG90"))
        self.expect(door, "cuts nothing", self.macro("G91\nG1 Y5 F500\nG90"))
        self.expect(door, "through the machined face", self.macro(plunge, offset=4), level="warning")
        self.expect(door, "reaches", self.macro("G91\nG1 Y90 F500\nG1 Y-90\nG90"))
        result = inspect(door, self.macro("G91\nG1 Y30 F500 Q\nG90"))
        self.assertFalse(result["ok"])


class LegacyTests(unittest.TestCase):
    def setUp(self):
        data = json.loads((FIXTURES / "mortise_studio.json").read_text())
        self.source, self.design = data["gcode"], data["design"]

    def convert(self, source=None, values=None):
        block = {
            "gcode": source or self.source,
            "mortise_studio": {
                "drawing": {"design": self.design},
                "source_sha256": hashlib.sha256(self.source.encode()).hexdigest(),
            },
        }
        old = {"hinges": {"types": {"T": block}, "profiles": {"Mine": {"type": "T", "l_variables": values or {}}}}}
        return legacy.convert(old)

    def test_studio_drawing_becomes_native_and_cuts_the_same(self):
        for values in ({}, {"L1": "130", "L3": "8", "L5": "6"}):
            drawn = self.convert(values=values)[0][0]
            self.assertFalse(drawn.macro)
            self.assertEqual([f.shape for f in drawn.features], ["slot", "pocket", "hole", "hole", "groove"])
            macro = self.convert(self.source + "\n", values)[0][0]
            self.assertTrue(macro.macro)
            for hand in ("right", "left"):
                door = Door(hand=hand, hinge_positions=[800], hinge_offset=20)
                bounds = []
                for item in (drawn, macro):
                    door.hinge = item.id
                    result = inspect(door, item)
                    self.assertEqual(texts(result), [])
                    bounds.append(cut_bounds(result, "hinge1"))
                for i in range(2):
                    for p, q in zip(bounds[0][i], bounds[1][i]):
                        self.assertAlmostEqual(p, q, delta=0.02)
                self.assertAlmostEqual(bounds[0][2], bounds[1][2], delta=0.001)

    def test_not_a_profile_set(self):
        for bad in ({}, [], {"hinges": 3}, "x"):
            with self.assertRaises(ModelError):
                legacy.convert(bad)


if __name__ == "__main__":
    unittest.main()
