"""Writes one LinuxCNC program for one door.

Machine axes: X runs along the door height, mirrored for the other hand. Y runs from the hinge
edge (0) to the lock edge (door width). Z is 0 on the face that is up on the table.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import re

from . import cam
from .layout import placements
from .model import Door, Machine, ModelError, comment, size

VARIABLE = re.compile(r"\{([^{}$:]+)(?::([^{}]*))?\}")
DOOR_VARIABLE = re.compile(r"\{\$(\w+)\}")
LABEL = re.compile(r"(?i)\bo\s*(\d+)\b")


@dataclass
class Frame:
    """Maps (a, b, d) on one side of the door to machine X, Y, Z and back."""

    side: str
    sign: int
    width: float

    @property
    def plane(self):
        return 17 if self.side == "face" else 18

    def machine(self, a, b, d):
        x = self.sign * a
        if self.side == "hinge":
            return x, d, -b
        if self.side == "lock":
            return x, self.width - d, -b
        return x, self.width - b, -d

    def door(self, x, y, z):
        a = self.sign * x
        if self.side == "hinge":
            return a, -z, y
        if self.side == "lock":
            return a, -z, self.width - y
        return a, self.width - y, -z

    @property
    def arc_kept(self):
        """Whether counterclockwise in (a, b) stays so in the controller's plane."""
        return (self.sign > 0) != (self.side == "face")

    @property
    def climb_ccw(self):
        """Climb direction inside a pocket in (a, b), for M3 on right-handed axes."""
        return (self.sign > 0) == (self.side == "lock")


@dataclass
class Operation:
    """A cut or macro call, with the program lines that perform it."""

    key: str
    label: str
    side: str
    tool: object
    placement: object
    cut: object = None


@dataclass
class Output:
    lines: list = field(default_factory=list)
    # Operation index, side and feed for each program line, None between operations.
    owners: list = field(default_factory=list)
    sides: list = field(default_factory=list)
    feeds: list = field(default_factory=list)
    operations: list = field(default_factory=list)
    placements: list = field(default_factory=list)
    missing: list = field(default_factory=list)
    tools: list = field(default_factory=list)

    @property
    def text(self):
        return "\n".join(self.lines) + "\n"


def word(letter, value):
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return letter + ("0" if text in ("-0", "") else text)


class Writer:
    def __init__(self, out):
        self.out = out
        self.owner = None
        self.side = None
        self.feed = None
        self.at = [None, None, None]

    def line(self, text="", feed=0):
        self.out.lines.append(text)
        self.out.owners.append(self.owner)
        self.out.sides.append(self.side)
        self.out.feeds.append(feed)

    def block(self, text):
        for raw in text.splitlines():
            if raw.strip():
                self.line(raw.rstrip())

    def forget(self):
        self.at = [None, None, None]
        self.feed = None

    def move(self, rapid, target, feed=0, extra=(), code=None):
        words = []
        for i, value in enumerate(target):
            if value is None:
                continue
            value = round(value, 4)
            if self.at[i] != value:
                words.append(word("XYZ"[i], value))
                self.at[i] = value
        if not words and not extra:
            return
        code = code or ("G0" if rapid else "G1")
        words = [code, *words, *extra]
        if not rapid and feed != self.feed:
            words.append(word("F", feed))
            self.feed = feed
        self.line(" ".join(words), feed)


def arcs(start, step):
    """Split arcs over a half turn, so rounding can never flip their direction."""
    piece = (step.end[:2], step.center, step.ccw)
    r = math.dist(start[:2], step.center)
    sweep = cam.piece_length(start[:2], piece) / r
    count = max(1, math.ceil(sweep / math.pi - 1e-6))
    points = cam.points_on(start[:2], piece, count)
    for i, (a, b) in enumerate(points, 1):
        yield (a, b, start[2] + (step.end[2] - start[2]) * i / count)


def write_steps(w, frame, steps):
    here = None
    for step in steps:
        if step.center is None:
            w.move(step.rapid, frame.machine(*step.end), step.feed)
        else:
            first, second = (0, 1) if frame.plane == 17 else (2, 0)
            code = "G3" if step.ccw == frame.arc_kept else "G2"
            center = frame.machine(*step.center, 0)
            for end in arcs(here, step):
                start = frame.machine(*here)
                extra = [
                    word("IJK"[i], center[i] - round(start[i], 4)) for i in sorted((first, second))
                ]
                target = frame.machine(*end)
                # Both plane words are always written: an arc may end where one started.
                for i in (first, second):
                    w.at[i] = None
                w.move(False, target, step.feed, extra, code)
                here = end
        here = step.end


def resolve_macro(hardware, values):
    """Fill a legacy template. Unknown $ names are an error, not a silent blank."""
    params = {**dict(macro_params(hardware.gcode)), **hardware.params}

    def door_value(match):
        if match[1] not in values:
            raise ModelError(f"{hardware.name}: {{${match[1]}}} is not available in a macro")
        return str(values[match[1]])

    def value(match):
        text = params.get(match[1], "")
        if not str(text).strip():
            raise ModelError(f"{hardware.name}: {match[1]} has no value")
        return str(text)

    return VARIABLE.sub(value, DOOR_VARIABLE.sub(door_value, hardware.gcode))


def macro_params(source):
    """(name, default) for each placeholder, in order of appearance."""
    found = {}
    for name, default in VARIABLE.findall(source):
        if name not in found or (default and not found[name]):
            found[name] = default
    return list(found.items())


def door_variables(door, placed):
    values = {
        "door_height": size(door.height),
        "door_width": size(door.width),
        "door_depth": size(door.thickness),
        "orientation": door.hand,
        "machine_x_offset": "0",
        "machine_y_offset": "0",
        "machine_z_offset": "0",
    }
    for p in placed:
        if p.key.startswith("hinge"):
            values[f"{p.key}_x_position"] = size(p.position)
            values["hinge_z_position"] = size(p.b)
        elif p.key == "lock":
            values["lock_x_position"] = size(door.height - p.position)
            values["lock_z_position"] = size(p.b)
        elif p.key == "handle":
            values["barrel_x_position"] = size(door.height - p.position)
            values["barrel_y_position"] = size(p.b)
    return values


def operations(door, placed, machine):
    """Cuts and macros in running order, grouped to keep tool changes down."""
    result = []
    for p in placed:
        if p.hardware.macro:
            tool = machine.tool_for(p.side)
            if tool is None:
                raise ModelError(f"No tool is set up for the {side_name(p.side)}")
            result.append(Operation(p.key, p.label, p.side, tool, p))
            continue
        for f in p.hardware.features:
            if (f.side == "face") != (p.side == "face"):
                continue
            tool = machine.tool_for(p.side, f.tool)
            if tool is None:
                raise ModelError(f"No tool is set up for the {side_name(p.side)}")
            shape = cam.region(f, p.a, p.b, tool)
            depth = f.depth
            if f.through:
                depth = (door.thickness if p.side == "face" else door.width) + machine.overcut
            cut = cam.Cut(f, shape, 0, depth, tool)
            result.append(Operation(p.key, f"{p.label}: {f.name or f.shape.capitalize()}", p.side, tool, p, cut))
    if not door.order:
        sides = list(dict.fromkeys(op.side for op in result))
        tools = list(dict.fromkeys(op.tool.id for op in result))
        result.sort(key=lambda op: (sides.index(op.side), tools.index(op.tool.id)))
    done = {}
    for op in result:
        if op.cut:
            earlier = done.setdefault(op.side, [])
            op.cut.top = min(cam.floor_above(op.cut.region, earlier), op.cut.depth - 0.01)
            earlier.append(op.cut)
    return result


def side_name(side):
    return {"hinge": "hinge edge", "lock": "lock edge", "face": "door face"}[side]


def program(door: Door, library: dict, machine: Machine, title=""):
    """Generate the program. Raises ModelError when something cannot be cut."""
    out = Output()
    out.placements, out.missing = placements(door, library, machine)
    out.operations = operations(door, out.placements, machine)
    hand = getattr(machine, door.hand)
    w = Writer(out)
    label = " ".join(x for x in (title, door.ref) if x) or "DOOR"
    w.line(f"({comment(label).upper()})")
    w.line(
        f"({size(door.height)} x {size(door.width)} x {size(door.thickness)} mm, "
        f"{door.hand.upper()} HAND)"
    )
    for key in dict.fromkeys(p.hardware.id for p in out.placements):
        group = [p for p in out.placements if p.hardware.id == key]
        spots = ", ".join(size(p.position) for p in group)
        w.line(f"({comment(group[0].hardware.name)}: {spots} mm from top)")
    w.line("(Made by CNC Door Wizard. Check tools, zero and clamps before running)")
    w.line()
    w.line("G21 G17 G90 G91.1 G94 G40 G80")
    w.line(hand.offset)
    w.line(f"G52 X0 Y0 Z{size(door.thickness) if machine.zero == 'table' else 0}")
    if any(p.hardware.macro for p in out.placements):
        w.line(f"#<_x_sign> = {hand.direction}")
        write_macros(w, door, out)
    w.block(machine.start)

    current, side = None, None
    for index, op in enumerate(out.operations):
        frame = Frame(op.side, hand.direction, door.width)
        w.owner, w.side = None, None
        if op.tool is not current or op.side != side:
            w.line()
            w.line(f"(--- {side_name(op.side).upper()}, T{op.tool.number} {comment(op.tool.name)} ---)")
            change_tool(w, machine, op.tool, op.tool is not current)
            w.line(f"G{frame.plane}")
            current, side = op.tool, op.side
            if op.tool not in out.tools:
                out.tools.append(op.tool)
            enter = True
        else:
            enter = False
        w.line(f"({comment(op.label)})")
        w.owner, w.side = index, op.side
        if op.cut:
            steps = cam.toolpath(op.cut, frame.climb_ccw, machine.hop)
            start = steps[0].end
            position(w, frame, machine, (start[0], start[1]), enter)
            write_steps(w, frame, steps)
            a, b, _ = steps[-1].end
            w.move(True, frame.machine(a, b, -machine.clearance))
        else:
            position(w, frame, machine, (op.placement.a, op.placement.b), enter)
            w.line(f"o<macro_{op.placement.hardware.id}> call")
            w.forget()
            w.line("G21 G90 G91.1 G94 G40")
            w.line(f"G{frame.plane}")
            a, b, d = op.placement.a, op.placement.b, -machine.clearance
            axis = 2 if op.side == "face" else 1
            target = [None, None, None]
            target[axis] = frame.machine(a, b, d)[axis]
            w.move(True, target)
    w.owner, w.side = None, None
    w.line()
    w.line("(--- END ---)")
    w.line("G90 G17 G40")
    w.block(machine.safe)
    for n in range(machine.spindles):
        w.line(f"M5 ${n}")
    w.line("G49")
    w.line("G52 X0 Y0 Z0")
    w.block(machine.end)
    w.line("M30")
    return out


def change_tool(w, machine, tool, change):
    w.block(machine.safe)
    if change:
        for n in range(machine.spindles):
            w.line(f"M5 ${n}")
        w.line(f"T{tool.number} M6")
        w.line(f"G43 H{tool.number}")
        w.line(f"S{size(tool.rpm)} M3 ${tool.spindle}")
    w.forget()


def position(w, frame, machine, point, enter):
    """Travel to the clearance plane over a point, tool axis first when coming from safe height."""
    x, y, z = frame.machine(*point, -machine.clearance)
    if enter and frame.side != "face":
        w.move(True, (None, y, None))
        w.move(True, (x, None, None))
        w.move(True, (None, None, z))
    else:
        w.move(True, (x, y, None))
        w.move(True, (None, None, z))


def write_macros(w, door, out):
    values = door_variables(door, out.placements)
    seen = {}
    for p in out.placements:
        h = p.hardware
        if not h.macro or h.id in seen:
            continue
        seen[h.id] = prefix = f"m{len(seen) + 1}_"
        w.line()
        w.line(f"o<macro_{h.id}> sub")
        w.line(f"  ({comment(h.name)})")
        body = resolve_macro(h, values)
        for raw in body.splitlines():
            if raw.strip():
                code, mark, note = raw.partition("(")
                code = LABEL.sub(lambda m: f"o<{prefix}{m[1]}>", code)
                w.line("  " + (code + mark + note).rstrip())
        w.line(f"o<macro_{h.id}> endsub")
    w.line()
