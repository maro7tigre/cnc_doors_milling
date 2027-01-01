"""Integration tests against the actual AXIS extension, with no controller."""

import unittest
from unittest.mock import patch
from pathlib import Path

from ui.gcode_ide.linuxcnc_preview import runtime
from ui.gcode_ide.program import simulate


class DispatchTests(unittest.TestCase):
    def test_backend_identity_and_failure(self):
        with patch("ui.gcode_ide.linuxcnc_preview.runtime", return_value=None):
            self.assertEqual(simulate("G0 X1\nM2").engine, "Estimate")
        with patch(
            "ui.gcode_ide.linuxcnc_preview.runtime",
            return_value=(Path("/missing-preview"), "LinuxCNC · System"),
        ):
            result = simulate("G0 X1\nM2")
            self.assertFalse(result.complete)
            self.assertFalse(result.moves)
            self.assertIn("LinuxCNC preview", result.issues[0].message)


@unittest.skipUnless(runtime(), "Install LinuxCNC 2.9 or build the AXIS preview extension")
class NativeTests(unittest.TestCase):
    def path(self, source, **options):
        program = simulate(source, **options)
        self.assertTrue(program.engine.startswith("LinuxCNC"))
        self.assertTrue(program.complete, program.issues)
        return program.moves

    def test_do_while(self):
        result = simulate("""o23 do
    M66 P0 L3 Q1
    o24 if [#5399 NE -1]
        o23 break
    o24 endif
    (MSG, Zone 1 not ready)
    M0
o23 while [1]
G0 X5
M2""")
        self.assertTrue(result.complete, result.issues)
        self.assertEqual([(i.line, i.warning) for i in result.issues], [(2, True)])
        self.assertEqual(result.moves[0].line, 9)

    def test_native_errors(self):
        for block, message in [
            ("X2 X3", "Multiple x words on one line"),
            ("G90 G91", "Two g codes used from same modal group"),
            ("G2 X2 R0.1 F100", "Arc radius too small to reach end point"),
            ("M66 P0 L3 Q0", "Zero timeout with wait type != immediate return"),
            ("M6 T1000", "Requested tool 1000 not found in the tool table"),
            ("(ABORT,No go)", "No go"),
        ]:
            with self.subTest(block=block):
                result = simulate(f"N500 G0 X1\n{block}\nG0 X10\nM2")
                self.assertFalse(result.complete)
                self.assertEqual(
                    [(i.line, i.message) for i in result.issues if not i.warning], [(2, message)]
                )
                self.assertEqual([m.line for m in result.moves], [1])

    def test_fragment_and_expansion(self):
        self.assertEqual(
            simulate("G0 X1").issues[0].message,
            "File ended with no percent sign (%) or program end (M2)",
        )
        moves = self.path("G0 X[#<_x_sign>*5]", sign=-1, fragment=True)
        self.assertEqual(moves[0].points[-1][0], -5)
        result = simulate("G91\n{$body}\nM2", {"body": "G0 X{L1:4}\nX2\nX3 X4"})
        self.assertEqual([m.line for m in result.moves], [2, 2])
        self.assertEqual(result.moves[-1].points[-1][0], 6)
        self.assertEqual(result.issues[0].line, 2)

    def test_cycles_and_planes(self):
        moves = self.path("G81 X5 Z-2 R1 F100\nG80\nM2")
        self.assertEqual([m.points[-1][2] for m in moves], [1, 1, -2, 1])
        for plane, word in [(17, "I"), (18, "K"), (19, "J")]:
            (arc,) = self.path(f"G{plane} G2 {word}5 F10\nM2")
            self.assertEqual((arc.plane, arc.mode), (plane, 2))
            self.assertGreater(len(arc.points), 100)
            self.assertEqual(arc.points[0], arc.points[-1])

    def test_tools_and_units(self):
        moves = self.path("M6 T21\nG43 H21\nG0 X#5400 Y#5410\nG20 Z1\nM2", diameter=8.5)
        self.assertEqual(moves[-1].points[-1], (21, 8.5, 25.4))

    def test_limits(self):
        result = simulate("G0 X1\nX2\nM2", budget=1)
        self.assertIn("limit", result.issues[0].message)
        for source in ["(LOGOPEN,/tmp/preview)", ";py,pass", "O<../file> call", "#1=#<_hal[pin]>"]:
            self.assertIn("Offline preview", simulate(source + "\nM2").issues[0].message)

    def test_door_templates(self):
        if __package__:
            from .test_program import EXAMPLES, door_variables
        else:
            from test_program import EXAMPLES, door_variables

        def read(name):
            return (EXAMPLES / (name + ".gcode")).read_text()

        for name, total in [("Hinge_concealed", 46), ("Hinge_entrance", 24), ("Lock_normal", 136)]:
            self.assertEqual(len(self.path(read(name), fragment=True)), total)
        for side, sign in [("Left", -1), ("Right", 1)]:
            moves = self.path(read(side + " Door G-Code"), variables=door_variables(read))
            self.assertEqual(len(moves), 190)
            self.assertEqual(moves[2].points[-1][0], sign * 150)
            self.assertEqual(sum(m.line == 80 for m in moves), 46)
