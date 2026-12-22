import unittest
from pathlib import Path

from doorwizard.linuxcnc.program import simulate_approximate as simulate

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/linuxcnc"


def door_variables(read):
    variables = dict(
        door_depth=40,
        door_height=2100,
        door_width=900,
        hinge_z_position=20,
        lock_active=2,
        lock_x_position=900,
        lock_z_position=20,
        barrel_active=0,
        barrel_x_position=900,
        barrel_y_position=50,
        hinges_gcode=read("Hinge_concealed"),
        lock_gcode=read("Lock_normal"),
        barrel_gcode="",
    )
    for n in range(1, 11):
        variables[f"hinge{n}_active"] = int(n == 1)
        variables[f"hinge{n}_x_position"] = 150 * n
    return variables


class ProgramTests(unittest.TestCase):
    def path(self, source, **kw):
        result = simulate(source, **kw)
        self.assertTrue(result.complete, result.issues)
        self.assertFalse([i for i in result.issues if not i.warning])
        return result.moves

    def test_order_units_and_comments(self):
        moves = self.path("%\n/n50x1g0g20 (X5)\n X 1 . 5g91 ;g90\nG21 G90 Z-1\nM2\nX100\n%")
        self.assertEqual([m.line for m in moves], [2, 3, 4])
        self.assertAlmostEqual(moves[-1].points[-1][0], 63.5)
        self.assertEqual(moves[-1].points[-1][2], -1)

    def test_offsets_and_machine_coordinates(self):
        moves = self.path("G52 X10 Z-20\nG0 X1 Z2\nG53 G0 Z0\nX2")
        self.assertEqual([m.points[-1] for m in moves], [(11, 0, -18), (11, 0, 0), (12, 0, 0)])

    def test_planes_and_rotation(self):
        for plane, center, axis in [(17, "I1", 1), (18, "K1", 0), (19, "J1", 2)]:
            cw, ccw = self.path(f"G{plane} G2 {center} F30\nG3 {center}")
            self.assertGreater(cw.points[1][axis], 0)
            self.assertLess(ccw.points[1][axis], 0)
            self.assertEqual(ccw.points[0], ccw.points[-1])

    def test_arcs(self):
        short, long = self.path("G2 X1 Y1 R1 F10\nG3 X0 Y0 R-1")
        self.assertGreater(len(long.points), 2 * len(short.points))
        moves = self.path("G0 X10\nG90.1 G3 I5 J0 P2 Z-4 F10")
        points = moves[-1].points
        self.assertEqual(points[-1], (10, 0, -4))
        self.assertAlmostEqual(points[len(points) // 2][2], -2, delta=0.03)

    def test_static_diagnostics_and_stop(self):
        r = simulate("G0 X1\nG1 X3 X5\nG0 G1\nG456\nX\nZ5")
        self.assertFalse(r.complete)
        self.assertEqual(len(r.moves), 1)
        self.assertEqual([e.line for e in r.issues], [2, 3, 4, 5])
        self.assertEqual((r.issues[0].column, r.issues[0].length), (6, 2))

    def test_rejected_blocks(self):
        for line in (
            "G2 X5 R1",
            "G3 X1 I0",
            "G2 I1 R2",
            "G17 G2 K1",
            "G90.1 G3 I1",
            "G53 G91 X1",
            "G80 X3",
            "X[1/0]",
            "X[",
            "X{L1}",
            "(unfinished",
            "O10 if [1]",
            "G1 F-10 X1",
            "M3 M4",
            "G3 I1 P0",
        ):
            with self.subTest(line=line):
                result = simulate(line)
                self.assertFalse(result.complete)
                self.assertTrue(any(not i.warning for i in result.issues))

    def test_unsupported_stops_path(self):
        result = simulate("G0 X1\nG76 Z-1 R1\nX3")
        self.assertFalse(result.complete)
        self.assertTrue(result.issues[-1].warning)
        self.assertEqual(len(result.moves), 1)

    def test_zone_ready_loop(self):
        result = simulate("\n" * 6 + """o23 do
    M66 P0 L3 Q1
    o24 if [#5399 NE -1]
        o23 break
    o24 endif
    (MSG, Zone 1 not ready)
    M0
o23 while [1]
G0 X5""")
        self.assertTrue(result.complete)
        self.assertEqual(result.moves[0].points[-1], (5, 0, 0))
        self.assertEqual([(i.line, i.warning) for i in result.issues], [(8, True)])
        self.assertIn("#5399", result.issues[0].message)

    def test_do_while_and_loop_control(self):
        moves = self.path("""#1=0
o23 do
    #1=[#1+1]
    o24 if [#1 EQ 1]
        o23 continue
    o24 endif
    G0 X#1
    o23 break
o23 while [1]
o25 do
    Y3
o25 while [0]""")
        self.assertEqual([m.points[-1] for m in moves], [(2, 0, 0), (2, 3, 0)])
        self.assertEqual(len(self.path("o1 do\nG0 X1\no1 continue\no1 while [0]")), 1)
        for code in ("o1 do", "o1 while [1]", "o2 break", "o1 do\no2 break\no1 while [0]"):
            self.assertTrue(any(not i.warning for i in simulate(code).issues))

    def test_loop_limit(self):
        result = simulate("O1 while [1]\nG0 X1\nO1 endwhile", budget=12)
        self.assertFalse(result.complete)
        self.assertIn("limit", result.issues[-1].message)

    def test_parameter_timing_and_precedence(self):
        moves = self.path("#1=3\n#1=4 G0 X#1\nY[2+#1**2*3] Z[SIN[30]]")
        self.assertEqual(moves[0].points[-1][0], 3)
        self.assertEqual(moves[1].points[-1][1], 50)
        self.assertAlmostEqual(moves[1].points[-1][2], 0.5)

    def test_template_origin(self):
        moves = self.path("G91\n{$body}\nM30", variables={"body": "G0 X{L1:4}\nX2"})
        self.assertEqual([m.line for m in moves], [2, 2])
        self.assertEqual(moves[-1].points[-1][0], 6)

    def test_real_profiles_and_door_calls(self):
        def read(name):
            return (EXAMPLES / (name + ".gcode")).read_text()

        for name, total in [("Hinge_concealed", 46), ("Hinge_entrance", 24), ("Lock_normal", 136)]:
            self.assertEqual(len(self.path(read(name))), total)
        variables = door_variables(read)
        for name, sign in [("Left", -1), ("Right", 1)]:
            moves = self.path(read(name + " Door G-Code"), variables=variables)
            self.assertEqual(len(moves), 190)
            self.assertEqual(sum(m.line == 80 for m in moves), 46)
            self.assertEqual(moves[2].points[-1][0], sign * 150)
            self.assertEqual(moves[2].calls, (12,))
