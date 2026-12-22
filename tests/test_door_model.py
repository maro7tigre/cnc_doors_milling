import os
from pathlib import Path
import re
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from ui.gcode_ide import GCodeEditor
from ui.gcode_ide.door_model import Door, door_scene, profile_scene
from ui.gcode_ide.program import simulate_approximate

EXAMPLES = Path(__file__).parents[1] / "examples/linuxcnc"
DOOR = {"door_height": 2100, "door_width": 900, "door_depth": 40}
DRILL = "G91 G17\nG1 Z-45 F500\nG0 Z45\nG90"


def example(name):
    source = (EXAMPLES / f"{name}.gcode").read_text(encoding="utf-8")
    return re.sub(r"\{[^{}$:]+:([^{}]*)\}", r"\1", source)


def door_program(hand, **changes):
    values = {
        **DOOR, "hinge_z_position": 8, "lock_x_position": 1050, "lock_z_position": -20,
        "lock_active": 4, "barrel_x_position": 1000, "barrel_y_position": 850, "barrel_active": 5,
    }
    for i in range(1, 11):
        values[f"hinge{i}_active"] = i if i < 4 else 0
        values[f"hinge{i}_x_position"] = 150 + 800 * (i - 1)
    values.update(changes)
    source = (EXAMPLES / f"{hand} Door G-Code.gcode").read_text(encoding="utf-8")
    source = source.replace("{$hinges_gcode}", example("Hinge_concealed"))
    source = source.replace("{$lock_gcode}", example("Lock_normal")).replace("{$barrel_gcode}", DRILL)
    program = simulate_approximate(source, values, fragment=False)
    assert program.complete, program.issues
    return program


class DoorScene(unittest.TestCase):
    def scene(self, hand, **changes):
        return door_scene(door_program(hand, **changes).moves, Door.read(DOOR), 15, {"barrel": 8})

    def test_both_hands_cut_the_same_places(self):
        right, left = self.scene("Right"), self.scene("Left")
        self.assertEqual((right["door"]["hand"], left["door"]["hand"]), ("right", "left"))
        names = [op["name"] for op in right["operations"]]
        self.assertEqual(names, ["Hinge 1", "Hinge 2", "Hinge 3", "Lock", "Barrel"])
        for a, b in zip(right["operations"], left["operations"]):
            self.assertEqual(a["name"], b["name"])
            for p, q in zip(a["bounds"], b["bounds"]):
                self.assertAlmostEqual(p, q, delta=0.05)

    def test_cut_sizes_and_depths(self):
        scene = self.scene("Right")
        hinge, lock, barrel = scene["operations"][0], scene["operations"][3], scene["operations"][4]
        self.assertAlmostEqual(hinge["bounds"][0], 150, delta=0.05)
        self.assertAlmostEqual(hinge["bounds"][1], 261, delta=0.05)
        self.assertAlmostEqual(barrel["bounds"][0], 1096, delta=0.05)
        self.assertEqual(barrel["bounds"][2:], [46, 54])
        depth = {}
        for move in scene["moves"]:
            depth[move["op"]] = max(depth.get(move["op"], 0), *move["p"][2::3])
        self.assertAlmostEqual(depth[0], 37, places=3)
        self.assertAlmostEqual(depth[3], 83, places=3)
        self.assertAlmostEqual(depth[4], 25, places=3)
        self.assertAlmostEqual((lock["bounds"][2] + lock["bounds"][3]) / 2, 20, delta=0.05)
        self.assertEqual(scene["notes"], [])

    def test_lock_programmed_above_the_door_is_shown_in_it_with_a_note(self):
        scene = self.scene("Right", lock_z_position=20)
        lock = scene["operations"][3]
        self.assertGreater(lock["bounds"][2], 0)
        self.assertLess(lock["bounds"][3], 40)
        self.assertIn("20 mm above", scene["notes"][0])

    def test_barrel_at_the_hinge_edge_is_noted(self):
        self.assertIn("Barrel", self.scene("Right", barrel_y_position=50)["notes"][0])

    def test_z_zero_on_top_of_the_door(self):
        source = "G90 G17\nG0 X100 Y-20 Z-20\nG18\nG1 Y10 F500\nG1 X200\nG1 Y-20\nM2"
        moves = simulate_approximate(source, fragment=False).moves
        op, = door_scene(moves, Door.read(DOOR), 10)["operations"]
        self.assertEqual((op["side"], op["bounds"]), ("hinge", [95, 205, 15, 25]))

    def test_nothing_to_cut(self):
        self.assertIsNone(door_scene([], Door.read(DOOR), 15))
        self.assertIsNone(Door.read({"door_height": 2100}))
        self.assertIsNone(profile_scene([], "hinge", 15))

    def test_profiles_reach_into_the_offcut(self):
        for name, kind in (("Hinge_concealed", "hinge"), ("Hinge_entrance", "hinge"), ("Lock_normal", "lock")):
            for sign in (1, -1):
                moves = simulate_approximate(example(name), sign=sign).moves
                scene = profile_scene(moves, kind, 15, sign)
                self.assertEqual([op["side"] for op in scene["operations"]], [kind], name)
                self.assertGreater(max(max(m["p"][2::3]) for m in scene["moves"]), 3)
        scene = profile_scene(simulate_approximate(DRILL).moves, "barrel", 8)
        self.assertEqual(scene["operations"][0]["side"], "face")


class Tabs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_3d_tab_follows_the_program(self):
        editor = GCodeEditor()
        editor.door_variables, editor.tool_diameters = DOOR, {"hinge": 12}
        simulator, calls = editor.simulator, []
        simulator.door.call = lambda name, *args: calls.append((name, args))
        simulator.door.ready = True
        moves = door_program("Right").moves
        simulator.load(moves)
        self.assertEqual(calls, [])
        self.assertIs(simulator.stack.currentWidget(), simulator.canvas)
        simulator.tabs.setCurrentIndex(1)
        name, (scene, limit) = calls[0]
        self.assertEqual((name, limit, scene["count"]), ("load", len(moves), len(moves)))
        self.assertEqual(scene["operations"][0]["diameter"], 12)
        self.assertEqual(simulator.place.count(), 6)
        simulator.slider.setValue(9)
        self.assertIn(("seek", (9, False)), calls)
        simulator.tabs.setCurrentIndex(0)
        calls.clear()
        simulator.slider.setValue(8)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
