import json
import math
import os
from pathlib import Path
import re
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QDialog, QLabel, QMessageBox

from ui.dialogs.type_editor import TypeEditor
from ui.gcode_ide.door_model import Door, door_scene
from ui.gcode_ide.program import simulate
from ui.main_window import MainWindow
from ui.generator import Cut, Design, generate, presets
from ui.generator.dialog import GeneratorDialog
from ui.generator.design import parse_size
from ui.widgets.custom_editor import CustomEditor
from ui.widgets.variable_editor import VariableEditor

EXAMPLES = Path(__file__).parents[1] / "examples/linuxcnc"
KINDS = ("hinge", "lock", "barrel")


def run(design, sign=1, source=None):
    return simulate(source or generate(design), {"door_depth": 40}, sign=sign, diameter=design.tool, fragment=True)


def swept(design, moves, sign):
    """Cutter centres at full depth and at every depth, in the axes of the drawing."""
    into = 1 if design.kind == "hinge" else -1
    for move in moves:
        for a, b in zip(move.points, move.points[1:]):
            steps = max(1, math.ceil(math.dist(a, b) / 0.8))
            for i in range(steps + 1):
                x, y, z = (p + (q - p) * i / steps for p, q in zip(a, b))
                if design.kind == "barrel":
                    yield sign * x, y, -z - 20, move
                else:
                    yield sign * x, -z, into * y - 20, move


def outside(design, cut, x, y):
    """How far a point is outside the outline of a cut, negative inside."""
    (a, b), (length, width), r = design.center(cut), cut.size(), cut.corner()
    dx, dy = abs(x - a) - (length / 2 - r), abs(y - b) - (width / 2 - r)
    return math.hypot(max(dx, 0), max(dy, 0)) + min(max(dx, dy), 0) - r


class Toolpaths(unittest.TestCase):
    def check(self, design, sign):
        program = run(design, sign)
        self.assertTrue(program.complete, program.issues)
        self.assertEqual([i for i in program.issues if not i.warning], [])
        self.assertLess(max(map(abs, program.moves[-1].points[-1])), 1e-6, "comes back to the start")
        r = design.tool / 2
        depth = {id(c): 41 if c.through else c.depth for c in design.cuts}
        floor = {id(c): set() for c in design.cuts}
        for x, y, d, move in swept(design, program.moves, sign):
            if d < 0.001:
                continue
            fits = [c for c in design.cuts if outside(design, c, x, y) <= -r + 0.02 and d <= depth[id(c)] + 0.001]
            self.assertTrue(fits, f"gouge at {x:.2f} {y:.2f} {d:.2f}, line {move.line}")
            for c in fits:
                if abs(d - depth[id(c)]) < 0.001:
                    floor[id(c)].add((round(x, 1), round(y, 1)))
        for cut in design.cuts:
            centers = floor[id(cut)]
            (a, b), (length, width) = design.center(cut), cut.size()
            for i in range(21):
                for j in range(13):
                    x, y = a + (i / 20 - 0.5) * length, b + (j / 12 - 0.5) * width
                    if outside(design, cut, x, y) > -0.1:
                        continue
                    near = min(math.hypot(x - p, y - q) for p, q in centers)
                    self.assertLessEqual(near, r + 0.35, f"{cut.name} leaves wood at {x:.1f} {y:.1f}")

    def test_ready_made_drawings(self):
        for kind in KINDS:
            for name, design in presets(kind).items():
                for sign in (1, -1):
                    with self.subTest(name=name, sign=sign):
                        self.check(design, sign)

    def test_awkward_sizes(self):
        cuts = [
            Cut("Exact slot", length=60, width=12, depth=7),
            Cut("Exact hole", "hole", length=12, depth=9),
            Cut("Tall pocket", "pocket", length=20, width=70, radius=7, depth=6, drill=True),
            Cut("Square pocket", "pocket", length=40, width=40, radius=6, depth=5.5),
            Cut("Round pocket", "pocket", length=40, width=40, radius=90, depth=4),
            Cut("Big hole", "hole", length=63.7, depth=11.3, drill=True),
            Cut("Short slot", length=24.05, width=24, depth=2),
        ]
        for kind in KINDS:
            for cut in cuts:
                for sign in (1, -1):
                    with self.subTest(kind=kind, cut=cut.name, sign=sign):
                        self.check(Design(kind, [cut], tool=12), sign)

    def test_positions(self):
        design = Design("lock", [
            Cut("A", length=100, width=20, depth=3, along=-30, across=4),
            Cut("B", "hole", length=16, depth=20, inside="A", along=-20, across=1),
            Cut("C", "hole", length=16, depth=9, along=15, across=-6, from_top=False, from_edge=False),
        ])
        self.assertEqual([design.center(c) for c in design.cuts], [(20, 14), (0, 15), (15, -6)])
        self.check(design, 1)
        self.check(design, -1)

    def test_climbs_on_both_hands(self):
        # Seen from the tool the loop runs counterclockwise. Angle signs follow the right hand rule.
        for kind, axes, seen in (("hinge", (0, 2), 1), ("lock", (0, 2), -1), ("barrel", (0, 1), 1)):
            for sign in (1, -1):
                design = Design(kind, [Cut("Hole", "hole", length=40, depth=5)])
                arcs = [m for m in run(design, sign).moves if m.mode in (2, 3)]
                area = sum(a[axes[0]] * b[axes[1]] - b[axes[0]] * a[axes[1]]
                           for m in arcs for a, b in zip(m.points, m.points[1:]))
                center = [(min(p[i] for m in arcs for p in m.points) + max(p[i] for m in arcs for p in m.points)) / 2 for i in axes]
                area -= sum(center[0] * (b[axes[1]] - a[axes[1]]) - center[1] * (b[axes[0]] - a[axes[0]])
                            for m in arcs for a, b in zip(m.points, m.points[1:]))
                self.assertGreater(area * seen, 0, (kind, sign))


class Templates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_profile_fields_cover_the_sizes(self):
        fields = VariableEditor()
        fields.update_variables(generate(presets("hinge")["Concealed hinge"]))
        self.assertEqual({k: v.text() for k, v in fields.variables.items()},
                         {"L1": "111", "L2": "23.5", "L3": "7", "L4": "77.5", "L5": "37"})
        words = [label.text() for label in fields.findChildren(QLabel)]
        self.assertIn("Plate width, Body width", words)

    def test_names_that_start_with_l_are_custom_fields(self):
        fields = CustomEditor()
        fields.update_customs("{L1:7} {L12} {$door_depth} {Lock:3} {slow feed:10}")
        self.assertEqual(sorted(fields.customs), ["Lock", "slow feed"])

    def test_a_profile_can_change_a_size(self):
        design = presets("hinge")["Concealed hinge"]
        source = generate(design).replace("{L1:111}", "140")
        design.cut("Plate").length = 140
        self.assertEqual(run(design, source=source).moves[-5].points, run(design).moves[-5].points)

    def test_profile_sizes_that_cannot_be_cut_stop_the_program(self):
        design = presets("hinge")["Concealed hinge"]
        design.bind(design, "step", "L9")
        for old, new in (("{L2:23.5}", "12"), ("{L9:5}", "0"), ("{L1:111}", "20")):
            self.assertIn(old, generate(design))
            program = run(design, source=generate(design).replace(old, new))
            self.assertFalse(program.complete, new)

    def test_older_profiles_use_the_default_of_a_new_variable(self):
        fill = MainWindow.replace_profile_variables
        self.assertEqual(fill(None, "{L1:7} {L2:-3} {Slow feed:9} {L3} {$door_depth}", {"L1": "8", "L2": ""}, {}),
                         "8 -3 9 {L3} {$door_depth}")

    def test_the_profile_can_choose_the_tool(self):
        types = {"T": {"tool_diameter": 15, "generator": {"design": {"names": {"tool": "L6"}}}}}
        for values, diameter in (({"L6": "12"}, 12), ({}, 15), ({"L6": "x"}, 15)):
            window = SimpleNamespace(
                hinges_profiles={"P": {"type": "T", "l_variables": values}}, hinges_types=types,
                locks_profiles={}, locks_types={}, barrels_profiles={}, barrels_types={},
                get_dollar_variable=lambda name: "P")
            self.assertEqual(MainWindow.get_tool_diameters(window), {"hinge": diameter})

    def test_fixed_sizes(self):
        design = presets("hinge")["Concealed hinge"]
        design.fix_all()
        self.assertNotIn("{", generate(design))
        self.assertTrue(run(design).complete)

    def test_what_can_be_typed(self):
        for text, size in {
            "111": ("", 111), "7,5 mm": ("", 7.5), "-80": ("", -80), "L1:111": ("L1", 111), "{l2 : 3.5}": ("L2", 3.5),
            "L1=111 mm": ("L1", 111), "L1 111": ("L1", 111), "L3": ("L3", None), "L4:-20": ("L4", -20),
            "slow feed:900 mm/min": ("slow feed", 900),
        }.items():
            self.assertEqual(parse_size(text), size, text)
        for text in ("", "11o", "L1:", "L1:x", "{$door_depth}", "1:2", "a}b:1"):
            with self.assertRaises(ValueError, msg=text):
                parse_size(text)

    def test_sizes_that_share_a_variable(self):
        design = presets("hinge")["Concealed hinge"]
        plate, body = design.cuts
        design.set(body, "width", 26)
        self.assertEqual((plate.width, body.width), (26, 26))
        design.bind(body, "depth", "L3")
        self.assertEqual(body.depth, 7)
        design.bind(body, "depth", "L3", 9)
        self.assertEqual(plate.depth, 9)
        with self.assertRaises(ValueError):
            design.bind(design, "feed", "L3")
        design.bind(plate, "along", "L1")
        self.assertEqual(plate.along, 111)
        with self.assertRaises(ValueError):
            design.bind(plate, "along", "L1", -5)
        center = design.center(plate)
        design.shift(plate, "along", -5)
        self.assertEqual((plate.along, plate.length, "along" in plate.names), (-5, 111, False), center)
        design.bind(body, "depth", "", 30)
        self.assertEqual((plate.depth, body.depth, design.next_name()), (9, 30, "L5"))

    def test_drawings_of_the_first_version_keep_their_fields(self):
        data = {"version": 1, "kind": "hinge", "adjustable": True, "tool": 15,
                "cuts": [{"name": "Plate", "length": 111, "width": 23.5, "depth": 7, "along": 0, "across": 2}]}
        source = generate(Design.from_dict(data))
        for field in ("{Plate length:111}", "{Plate across:2}", "{tool diameter:15}", "{depth per pass:5}"):
            self.assertIn(field, source)
        self.assertNotIn("{Plate along", source)
        self.assertNotIn("{", generate(Design.from_dict(data | {"adjustable": False})))

    def test_whole_door(self):
        values = {"door_height": 2100, "door_width": 900, "door_depth": 40, "hinge_z_position": 6,
                  "lock_x_position": 1050, "lock_z_position": -20, "lock_active": 3,
                  "barrel_x_position": 1050, "barrel_y_position": 850, "barrel_active": 4}
        for i in range(1, 11):
            values |= {f"hinge{i}_active": i if i < 3 else 0, f"hinge{i}_x_position": 150 + 1500 * (i - 1)}
        for hand in ("Right", "Left"):
            source = (EXAMPLES / f"{hand} Door G-Code.gcode").read_text(encoding="utf-8")
            for kind, key in (("hinge", "hinges"), ("lock", "lock"), ("barrel", "barrel")):
                source = source.replace(f"{{${key}_gcode}}", generate(next(iter(presets(kind).values()))))
            program = simulate(source, values)
            self.assertTrue(program.complete, program.issues)
            scene = door_scene(program.moves, Door.read(values), 15, {"barrel": 8})
            boxes = {op["name"]: [round(v, 1) for v in op["bounds"]] for op in scene["operations"]}
            self.assertEqual(boxes["Hinge 1"], [150, 261, 6, 29.5])
            self.assertEqual(boxes["Hinge 2"], [1650, 1761, 6, 29.5])
            self.assertEqual(boxes["Lock"], [970, 1205, 9, 31])
            self.assertEqual(scene["notes"], [])
            holes = [op["bounds"] for op in scene["operations"] if op["name"] == "Barrel"]
            self.assertAlmostEqual(min(b[0] for b in holes), 1040, delta=0.1)

    def test_drawings_survive_saving(self):
        for kind in KINDS:
            for design in presets(kind).values():
                self.assertEqual(Design.from_dict(json.loads(json.dumps(design.to_dict()))), design)
        for bad in (None, [], {}, {"kind": "hinge", "cuts": [{"name": "x", "shape": "star"}]}):
            with self.assertRaises(ValueError):
                Design.from_dict(bad)

    def test_names_stay_unique_and_safe(self):
        design = presets("hinge")["Concealed hinge"]
        body = design.cuts[1]
        design.rename(design.cuts[0], "Pl{a}t:e (1)")
        self.assertEqual((design.cuts[0].name, body.inside), ("Plate 1", "Plate 1"))
        design.rename(body, "Plate 1")
        self.assertEqual(body.name, "Plate 1 2")
        center = design.center(body)
        design.move(body, -1)
        self.assertEqual((design.cuts[0], body.inside, design.center(body)), (body, "", center))


class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def open(self, kind, design=None):
        dialog = GeneratorDialog(kind, design)
        # The web view of the 3D tab is not needed here.
        dialog.editor.simulator.door.page = object()
        self.addCleanup(dialog.deleteLater)
        dialog.show()
        return dialog

    def type(self, dialog, key, text):
        box = dialog.sizes[key]
        box.selectAll()
        QTest.keyClicks(box, text)
        QTest.keyClick(box, Qt.Key_Return)

    def test_draw_type_and_undo(self):
        dialog = self.open("hinge")
        self.assertFalse(dialog.use.isEnabled())
        dialog.add("slot")
        cut = dialog.current
        self.type(dialog, "length", "120")
        self.assertEqual((cut.length, dialog.list.count()), (120, 1))
        self.type(dialog, "tool", "50")
        self.assertIn("does not fit", dialog.message.text())
        self.assertFalse(dialog.use.isEnabled())
        dialog.undo()
        self.assertEqual(dialog.design.tool, 15)
        dialog.build()
        self.assertTrue(dialog.use.isEnabled())
        dialog.undo()
        dialog.undo()
        self.assertEqual(dialog.design.cuts, [])
        dialog.redo()
        self.assertEqual(len(dialog.design.cuts), 1)

    def test_variables_in_the_size_boxes(self):
        dialog = self.open("hinge")
        dialog.add("slot")
        self.type(dialog, "length", "L1:111")
        dialog.build()
        self.assertIn("{L1:111} (Slot length)", dialog.source)
        self.assertEqual(dialog.sizes["length"].text(), "L1:111 mm")
        dialog.sizes["width"].switch.trigger()
        self.assertEqual(dialog.current.names, {"length": "L1", "width": "L2"})
        dialog.add("slot")
        self.type(dialog, "length", "L1")
        QTest.keyClick(dialog.sizes["length"], Qt.Key_Up)
        self.assertEqual([c.length for c in dialog.design.cuts], [112, 112])
        self.type(dialog, "feed", "L1")
        self.assertIn("another variable", dialog.message.text())
        self.assertEqual(dialog.sizes["feed"].text(), "1500 mm/min")
        steps = len(dialog.past)
        self.type(dialog, "depth", "7x")
        self.assertIn("L1:111", dialog.message.text())
        self.assertEqual((dialog.sizes["depth"].text(), len(dialog.past)), ("10 mm", steps))
        self.type(dialog, "length", "90")
        self.assertEqual([c.length for c in dialog.design.cuts], [112, 90])
        dialog.undo()
        self.assertEqual(dialog.current.names["length"], "L1")
        dialog.change_all(False)
        self.assertEqual([c.names for c in dialog.design.cuts], [{}, {}])

    def test_every_picture_button_has_words(self):
        dialog = self.open("lock", presets("lock")["Mortise lock"])
        buttons = [b for b in dialog.findChildren(QAbstractButton) if not b.icon().isNull()]
        self.assertGreater(len(buttons), 15)
        for button in buttons:
            self.assertTrue(button.text() or button.toolTip(), button)

    def test_drag_on_the_drawing(self):
        dialog = self.open("lock", presets("lock")["Mortise lock"])
        board = dialog.board
        dialog.select(dialog.design.cuts[1])
        handle = board.handles()["depth"].toPoint()
        scale = board.view()["scale"]
        QTest.mousePress(board, Qt.LeftButton, Qt.NoModifier, handle)
        for step in (5, 10, 20):
            QTest.mouseMove(board, handle - QPoint(0, step))
        QTest.mouseRelease(board, Qt.LeftButton, Qt.NoModifier, handle - QPoint(0, 20))
        body = dialog.design.cuts[1]
        self.assertAlmostEqual(body.depth, 83 - 20 / scale, delta=0.6)
        self.assertEqual(dialog.sizes["depth"].value, body.depth)
        self.assertEqual(body.names["depth"], "L7")
        self.assertEqual(len(dialog.past), 1)
        dialog.undo()
        self.assertEqual(dialog.design.cuts[1].depth, 83)

    def test_changing_the_reference_keeps_the_place(self):
        dialog = self.open("hinge", presets("hinge")["Concealed hinge"])
        plate, body = dialog.design.cuts
        before = dialog.design.center(plate), dialog.design.center(body)
        dialog.measure("from_top", False)
        self.assertEqual(plate.along, 55.5)
        dialog.select(body)
        dialog.place(0)
        self.assertEqual((dialog.design.center(plate), dialog.design.center(body)), before)

    def test_type_keeps_its_drawing(self):
        editor = TypeEditor("hinge", {"name": "T", "gcode": "G1 X1"})
        self.addCleanup(editor.deleteLater)
        seen = []

        def use(dialog):
            seen.append(len(dialog.design.cuts))
            if not dialog.design.cuts:
                dialog.start_from("Concealed hinge")
            dialog.build()
            return QDialog.Accepted

        with patch.object(GeneratorDialog, "exec", use), patch.object(QMessageBox, "question") as ask:
            ask.return_value = QMessageBox.No
            self.assertFalse(editor.open_generator())
            self.assertEqual(editor.gcode_edit.toPlainText(), "G1 X1")
            ask.return_value = QMessageBox.Yes
            self.assertTrue(editor.open_generator())
            self.assertTrue(re.search("G-code generator", editor.gcode_edit.toPlainText()))
            asked = ask.call_count
            self.assertTrue(editor.open_generator())
            self.assertEqual((seen, ask.call_count), ([0, 0, 2], asked))


if __name__ == "__main__":
    unittest.main()
