"""One isolated AXIS preview per process. Never load controller configuration."""

import ctypes
import json
import math
from pathlib import Path
import re
import resource
import sys

if __name__ != "__main__":
    raise ImportError("The LinuxCNC worker must run in its own process")

for kind, limit in (
    (resource.RLIMIT_CPU, 2),
    (resource.RLIMIT_AS, 512 << 20),
    (resource.RLIMIT_CORE, 0),
    (resource.RLIMIT_FSIZE, 24 << 20),
):
    resource.setrlimit(kind, (limit, limit))

sys.path.insert(0, sys.argv[1])
import gcode
from rs274.interpret import Translated, ArcsToSegmentsMixin


def xyz(position):
    # AXIS canonical coordinates are inches, even for metric programs.
    values = tuple(round(v * 25.4, 9) for v in position[:3])
    if not all(math.isfinite(v) and abs(v) <= 1e8 for v in values):
        raise ValueError("Preview coordinate outside drawing limits")
    return values


settings = json.loads(Path("settings.json").read_text())
axis_names = "XYZABCUVW"
tools = settings["tools"]
blocks = Path("program.ngc").read_text(encoding="utf8").split("\n")
scale = 1 if settings["units"] == "mm" else 25.4


class Canon(Translated, ArcsToSegmentsMixin):
    parameter_file = "sim.var"
    lo = (0.0,) * 9
    rotation_cos = 1.0
    rotation_sin = 0.0
    line = 0
    failure = None
    tool = 1
    arcdivision = 128

    def __init__(self, diameter, budget):
        self.diameter = diameter
        self.remaining = budget
        self.points = 0
        self.moves = []
        self.feed = 0
        self.tolerance = settings["tolerance"]
        self.exact = False
        self.read = 0
        self.per_turn = 0
        self.rest = None

    def next_line(self, state):
        self.line = state.sequence_number
        self.exact = state.path_mode in (610, 611)
        self.per_turn = state.speed if state.feed_mode == 950 else 0
        # Blocks without motion are not reported, so catch up on the ones in between.
        for block in blocks[self.read if self.read < self.line else self.line - 1 : self.line]:
            self.read_tolerance(block, 25.4 if state.units == 200 else 1)
        self.read = self.line

    def read_tolerance(self, block, unit):
        """The parser does not report the P word of G64. Expressions in it count as no P."""
        words = "".join(re.sub(r"\([^)]*\)|;.*", "", block).upper().split())
        if re.search(r"G0*64(?![\d.])", words):
            given = re.search(r"P(\d*\.?\d+)", words)
            self.tolerance = float(given[1]) * unit if given else 0

    def get_external_length_units(self):
        return 1.0 / scale

    def get_external_angular_units(self):
        return 1.0

    def get_axis_mask(self):
        return sum(1 << i for i, a in enumerate(axis_names) if a in settings["axes"])

    def get_block_delete(self):
        return False

    check_abort = get_block_delete

    def get_tool(self, pocket):
        if tools:
            index = (pocket or self.tool) - 1
            return tuple(tools[index]) if 0 <= index < len(tools) else (-1, *(0.0,) * 12, 0)
        number = (pocket or self.tool) if pocket < 100 else -1
        return (number, *(0.0,) * 9, self.diameter / scale, 0.0, 0.0, 0)

    def change_tool(self, pocket):
        self.tool = pocket
        self.rest = self.rest or 0

    def dwell(self, seconds):
        self.rest = (self.rest or 0) + seconds

    def set_feed_rate(self, rate):
        self.feed = rate * 25.4

    def ignore(self, *args):
        pass

    comment = message = set_feed_mode = ignore
    set_traverse_rate = tool_offset = user_defined_function = ignore

    def move(self, mode, positions):
        self.remaining -= 1
        self.points += len(positions)
        if self.remaining < 0 or self.points > 250000:
            self.failure = "Preview motion limit reached"
            raise ValueError(self.failure)
        points = [xyz(self.lo)]
        points.extend(map(xyz, positions))
        pace = dict(
            feed=self.feed * (self.per_turn or 1) if mode else 0,
            tolerance=-1 if self.exact else self.tolerance,
            rest=self.rest,
        )
        self.rest = None
        self.moves.append((self.line, mode, points, {1: 17, 3: 18, 2: 19}[self.plane], pace))
        self.lo = positions[-1]

    def straight_feed_translated(self, *position):
        self.move(1, [position])

    straight_probe = Translated.straight_feed

    def straight_traverse_translated(self, *position):
        self.move(0, [position])

    def rigid_tap(self, x, y, z):
        start = self.lo
        self.straight_feed(x, y, z, *start[3:])
        self.move(1, [start])

    def arc_feed(self, *args):
        if abs(args[4]) > 100:
            self.failure = "Preview arc turn limit reached"
            raise ValueError(self.failure)
        segments = gcode.arc_to_segments(self, *args, self.arcdivision)
        self.move(2 if args[4] < 0 else 3, segments)


def setup_tool_table(diameter):
    # Mirror LinuxCNC 2.9 emc/sai/driver.cc. libtooldata uses $HOME/.tool.mmap
    # independently of the canon.get_tool callbacks for T, H and D lookups.
    if Path.home() != Path.cwd() or not Path("machine.ini").is_file():
        raise RuntimeError("A private preview home is required")
    lib = ctypes.CDLL("libtooldata.so.0")
    create = lib._Z17tool_mmap_creatorPK13EMC_TOOL_STATi
    create.argtypes = (ctypes.c_void_p, ctypes.c_int)
    load = lib._Z13tooldata_loadPKcPPc
    load.argtypes = (ctypes.c_char_p, ctypes.c_void_p)
    if tools:
        rows = [
            " ".join(f"{k}{v}" for k, v in zip("TP" + axis_names + "DIJQ", (t[0], i, *t[1:])))
            for i, t in enumerate(tools, 1)
        ]
    else:
        rows = [f"T{i} P{i} D{diameter/scale}" for i in range(1, 100)]
    Path("tools.tbl").write_text("\n".join(rows) + "\n")
    if create(None, 0) or load(b"tools.tbl", None):
        raise RuntimeError("Could not initialize the preview tool table")


canon = Canon(float(sys.argv[2]), int(sys.argv[3]))
setup_tool_table(canon.diameter)
# The parser starts in exact stop, a real LinuxCNC in G64.
startup = ["G21" if scale == 1 else "G20", "G64"]
if settings["startup"]:
    startup.append(settings["startup"])
if sys.argv[4]:
    startup.append("#<_x_sign>=" + sys.argv[4])
try:
    code, sequence = gcode.parse("program.ngc", canon, startup)
    # gcodemodule adds one to its returned sequence on read errors.
    # next_line still holds the physical block that failed.
    result = dict(
        moves=canon.moves,
        line=canon.line or sequence,
        error=gcode.strerror(code) if code > gcode.MIN_ERROR else None,
    )
except Exception as exc:
    result = dict(moves=[], line=canon.line, error=canon.failure or f"Preview stopped ({exc})")
Path("result.json").write_text(json.dumps(result, allow_nan=False))
