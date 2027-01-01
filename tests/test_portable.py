import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ui.gcode_ide import linuxcnc_preview as bridge, machine_config as config
from ui.gcode_ide.program import simulate, simulate_approximate
from ui.gcode_ide.linuxcnc_reference import ERROR, G_GROUP, M_GROUP, WORD_RULES


class SelectionTests(unittest.TestCase):
    def test_order_and_incompatible_system(self):
        with patch.dict("os.environ", {"CNC_LINUXCNC_DIR": ""}):
            order = list(bridge.candidates())
            self.assertEqual(order[0], (bridge.SYSTEM, "System"))
            self.assertEqual(order[-1][1], "Bundled")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            options = [(root / "sys", "System"), (root / "bundle", "Bundled")]
            for directory, kind in options:
                directory.mkdir()
                (directory / "gcode.so").touch()
                (directory / "VERSION").write_text("2.9.10")
            good = dict(error=None, moves=[[1, 0, [[1, 2, 0]], 17, {}]])
            with patch.object(bridge, "candidates", return_value=options), patch.object(
                bridge, "run"
            ) as run:
                bad = dict(error="Duplicate", line=1)
                run.side_effect = [good, bad, OSError("wrong ABI"), good, bad, OSError(), OSError()]
                select = bridge.runtime.__wrapped__
                self.assertEqual(select(), (options[0][0], "LinuxCNC 2.9.10 · System"))
                self.assertEqual(select(), (options[1][0], "LinuxCNC 2.9.10 · Bundled"))
                self.assertIsNone(select())

    def test_source_tables(self):
        self.assertEqual(len(ERROR), 198)
        self.assertEqual(set(WORD_RULES), set("D$EHIJKLPQR"))
        self.assertEqual(G_GROUP[92.1], 16)
        self.assertEqual(M_GROUP[66], 5)

    def test_portable_expressions_and_flow(self):
        source = """#1=2
#2=10
o5 if [0]
G0 X0
o5 elseif [##1 EQ 10]
G0 X[ATAN[1]/[1]]
o5 else
G0 X2
o5 endif
M2"""
        result = simulate_approximate(source, fragment=False)
        self.assertTrue(result.complete, result.issues)
        self.assertEqual([m.points[-1][0] for m in result.moves], [45])

    def test_machine_sanitization(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.ini"
            path.write_text(
                "[TRAJ]\nCOORDINATES=XYZ\n[RS274NGC]\nREMAP=M100 python=bad\n[HAL]\nHALFILE=machine.hal"
            )
            self.assertNotIn("REMAP", config.load(path).ini())
            path.write_text("[RS274NGC]\nRS274NGC_STARTUP_CODE=(py,pass)")
            with self.assertRaises(ValueError):
                config.load(path)


@unittest.skipUnless(bridge.runtime(), "Native comparison requires LinuxCNC")
class ComparisonTests(unittest.TestCase):
    def test_machine_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "mill.ini"
            path.write_text("""[TRAJ]
COORDINATES = XYZ
SPINDLES = 2
[AXIS_X]
MAX_LIMIT = 10
[EMCIO]
TOOL_TABLE = mill.tbl
[RS274NGC]
RS274NGC_STARTUP_CODE = G91
SUBROUTINE_PATH = subs
""")
            (root / "mill.tbl").write_text("T21 P3 D6 Z12 ; test\n")
            (root / "subs").mkdir()
            (root / "subs" / "move.ngc").write_text("o<move> sub\nG0 X5\no<move> endsub\n")
            machine = config.load(path)
        with patch.object(config, "current", machine):
            result = simulate("M6 T21\nG0 X#5410\no<move> call\nM2")
            self.assertTrue(result.complete, result.issues)
            self.assertEqual(result.moves[-1].points[-1][0], 11)
            self.assertTrue(any("MAX_LIMIT" in i.message for i in result.issues))
            self.assertIn("not found", simulate("T2 M6\nM2").issues[0].message)
        with patch.object(config, "current", config.MachineConfig(units="inch")):
            self.assertEqual(simulate("G0 X1\nM2").moves[0].points[-1][0], 25.4)

    def test_errors(self):
        for line in (
            "G1 X2 X3",
            "G90 G91",
            "G456",
            "G0 F-1",
            "G2 X4 I1",
            "G0 X[1/0]",
            "G0 I1",
            "G0 K1",
            "G0 H1",
            "G0 R1",
            "G0 P1",
            "G0 Q1",
            "M66 P0 L3 Q0",
            "G81 Z-1",
        ):
            with self.subTest(line=line):
                source = line + "\nM2"

                def errors(run):
                    return [(i.line, i.message) for i in run(source).issues if not i.warning]

                self.assertTrue(errors(simulate_approximate))
                self.assertEqual(errors(simulate_approximate), errors(simulate))

    def test_geometry(self):
        sources = [
            "G10 L2 P1 X10\nG54 G0 X2\nG52 X5\nG0 X1\nG55 G0 X1",
            "G0 X10\nG10 L20 P2 X1\nG55 G0 X3",
            "G43.1 Z8\nG0 Z1\nG53 G0 Z1",
            "G0 Z5\nG98 G81 X2 R1 Z-2 F120\nX4",
            "G83 X3 R2 Z-7 Q2 F100",
            "G91 G18 G81 X4 Y-5 R1 L3 F60",
            "G0 X10\nG91 G81 R1 Z-4 ^60 L6 F10",
            "G5.1 X15 Y20 I3 J4 F25",
            "G0 X12\nG92 X0\nG0 X3\nG92.1\nG0 X2",
            "G41.1 D6 G1 X10 F100\nY-10\nG40 X20",
            "G0 Z5\nG38.2 Z-4 F100",
        ]
        for path in (Path(__file__).resolve().parents[1] / "examples/linuxcnc").glob("*.gcode"):
            if "Door" not in path.name:
                sources.append(path.read_text())
        for source in sources:
            with self.subTest(source=source[:40]):
                a = simulate(source, fragment=True)
                b = simulate_approximate(source)
                self.assertTrue(a.complete, a.issues)
                self.assertTrue(b.complete, b.issues)
                self.assertEqual(len(a.moves), len(b.moves))
                for x, y in zip(a.moves, b.moves):
                    self.assertEqual((x.line, x.mode, x.plane), (y.line, y.mode, y.plane))
                    for p, q in zip(x.points[-1], y.points[-1]):
                        self.assertAlmostEqual(p, q, places=6)
