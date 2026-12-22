import json
import math
import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from ui.dialogs.type_editor import TypeEditor
from ui.gcode_ide.door_model import Door, door_scene
from ui.gcode_ide.program import simulate
from ui.generator import Cut, Design, generate, presets
from ui.generator.dialog import GeneratorDialog
from ui.widgets.custom_editor import CustomEditor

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
        fields = CustomEditor()
        fields.update_customs(generate(presets("lock")["Mortise lock"]))
        self.assertEqual(list(sorted(fields.customs))[:4], ["Faceplate along", "Faceplate depth", "Faceplate length", "Faceplate width"])
        self.assertEqual(fields.customs["Lock body depth"].text(), "83")
        fields.update_customs("{L1:7} {L12} {$door_depth} {Lock:3} {slow feed:10}")
        self.assertEqual(sorted(fields.customs), ["Lock", "slow feed"])

    def test_a_profile_can_change_a_size(self):
        design = presets("hinge")["Concealed hinge"]
        source = generate(design).replace("{Plate length:111}", "140")
        design.cut("Plate").length = 140
        self.assertEqual(run(design, source=source).moves[-5].points, run(design).moves[-5].points)

    def test_profile_sizes_that_cannot_be_cut_stop_the_program(self):
        design = presets("hinge")["Concealed hinge"]
        for old, new in (("{Body width:23.5}", "12"), ("{depth per pass:5}", "0"), ("{Plate length:111}", "20")):
            program = run(design, source=generate(design).replace(old, new))
            self.assertFalse(program.complete, new)

    def test_fixed_sizes(self):
        design = presets("hinge")["Concealed hinge"]
        design.adjustable = False
        self.assertNotIn("{", generate(design))
        self.assertTrue(run(design).complete)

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

    def test_draw_type_and_undo(self):
        dialog = self.open("hinge")
        self.assertFalse(dialog.use.isEnabled())
        dialog.add("slot")
        cut = dialog.current
        dialog.length.setValue(120)
        self.assertEqual((cut.length, dialog.list.count()), (120, 1))
        dialog.tool.setValue(50)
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
        self.assertEqual(dialog.depth.value(), body.depth)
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
