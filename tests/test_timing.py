import math
from pathlib import Path
import tempfile
import unittest

from ui.gcode_ide import machine_config as config
from ui.gcode_ide.program import simulate_approximate
from ui.gcode_ide.timing import clock, timed

ROUND = "G90 G17 F3000\nG0 X0 Y0\n" + "G1 X100\nG3 Y22 J11\nG1 X0\nG3 Y0 J-11\n" * 10
LOOSE = "G64 P1\nG90 F8000\n" + "".join(f"G1 X{30*i} Y{20*(i%2)}\n" for i in range(1, 40))
STOPS = LOOSE.replace("G64 P1", "G61.1")
RAMPS = "G90 G0 X0\nF3000\n" + "".join(f"G1 X{100*(i%2)} Y{-i} Z{i%3}\n" for i in range(1, 40))
HELIX = "G90 G18 G0 X0 Y0 Z0\nG1 X10 F1500\n" + "".join(
    f"G2 X10 Z0 I-10 K0 Y{-5*i}\n" for i in range(1, 7)
)


def seconds(source, machine=config.DEFAULT):
    return [move.seconds for move in timed(simulate_approximate(source).moves, machine)]


class Timing(unittest.TestCase):
    def test_matches_the_linuxcnc_planner(self):
        # Seconds that tp.c of LinuxCNC 2.9 took with the same limits and a 4 ms servo period.
        for source, real in PLANNER:
            self.assertAlmostEqual(sum(seconds(source)) / real, 1, delta=0.05)

    def test_rapids_follow_the_slowest_axis(self):
        self.assertAlmostEqual(seconds("G61 G0 X1000")[0], 1000 / 380 + 380 / 350, places=2)
        self.assertAlmostEqual(seconds("G61 G0 Z-200")[0], 2 * math.sqrt(200 / 180), places=2)

    def test_dwell_and_feed_modes(self):
        feed = seconds("G61 G1 X100 F1000")[0]
        self.assertAlmostEqual(seconds("G61 G4 P2.5\nG1 X100 F1000")[0], feed + 2.5, places=3)
        self.assertAlmostEqual(seconds("G61 G93 G1 X100 F10")[0], feed, places=3)
        self.assertAlmostEqual(seconds("G61 G20 G1 X10 F100")[0], 6, delta=0.2)

    def test_limits_come_from_the_ini(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "slow.ini"
            path.write_text(
                "[RS274NGC]\nRS274NGC_STARTUP_CODE = G21 G64 P0.05\n[TRAJ]\nMAX_LINEAR_VELOCITY = 100\n"
                "[AXIS_X]\nMAX_VELOCITY = 50\n[JOINT_1]\nMAX_ACCELERATION = 20\n"
            )
            slow = config.load(path)
        self.assertEqual((slow.velocity, slow.acceleration), ((50, 450, 320), (350, 20, 180)))
        self.assertEqual((slow.max_velocity, slow.tolerance), (100, 0.05))
        self.assertGreater(seconds("G61 G0 X1000", slow)[0], 20)

    def test_clock(self):
        self.assertEqual([clock(s) for s in (0, 59.6, 441, 3725)], ["0:00", "1:00", "7:21", "1:02:05"])


PLANNER = [(ROUND, 54.18), (LOOSE, 20.76), (STOPS, 22.93), (RAMPS, 83.76), (HELIX, 16.2)]

if __name__ == "__main__":
    unittest.main()
