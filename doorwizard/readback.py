"""Reads a generated program back and checks what it really cuts.

The program text goes through LinuxCNC's interpreter, or the estimate engine without it. The
moves that come out are compared with the drawing, so a mistake in the toolpath, the axis
mapping or the G-code cannot hide behind the code that made it.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math

from .linuxcnc.program import simulate
from .model import size
from .post import Frame, side_name

# Height of machine Z0 above the work zero while reading back, so G53 retracts show as up.
HEADROOM = 500.0
# The estimate engine says this about every G43. The door program always measures from the tip.
EXPECTED = ("Programmed contour only. Tool offsets ignored",)
TOLERANCE = 0.03


@dataclass
class Check:
    level: str
    text: str
    line: int = 0
    key: str = ""


@dataclass
class Travel:
    line: int
    rapid: bool
    owner: int | None
    side: str | None
    points: list


def read(output, door, machine):
    """Run the program in a simulated setup and return moves relative to the door's top face."""
    number = {o: i for i, o in enumerate(OFFSET_ORDER, 1)}[getattr(machine, door.hand).offset]
    setup = f"G10 L2 P{number} X0 Y0 Z{-HEADROOM:g}"
    source = setup + "\n" + output.text
    result = simulate(
        source,
        budget=200000,
        tools={t.number: t.diameter for t in output.tools} or None,
        division=48,
    )
    lift = HEADROOM - (door.thickness if machine.zero == "table" else 0)
    travels = []
    for m in result.moves:
        line = m.line - 1
        # A macro body belongs to the operation that called it.
        owner, side = None, None
        if 1 <= line <= len(output.owners):
            owner, side = output.owners[line - 1], output.sides[line - 1]
        travels.append(
            Travel(line, m.mode == 0, owner, side, [(x, y, z + lift) for x, y, z in m.points])
        )
    assign_macros(output, travels)
    checks = []
    for issue in result.issues:
        if issue.message in EXPECTED:
            continue
        line = max(issue.line - 1, 0)
        if issue.warning and result.complete:
            checks.append(Check("note", issue.message, line))
        else:
            checks.append(Check("error", issue.message, line))
    if not result.complete and not any(c.level == "error" for c in checks):
        checks.append(Check("error", "The program could not be read to the end"))
    return result.engine, travels, checks


OFFSET_ORDER = ("G54", "G55", "G56", "G57", "G58", "G59", "G59.1", "G59.2", "G59.3")


def assign_macros(output, travels):
    """Give moves inside macro subroutines the operation whose call is running."""
    calls = [i for i, op in enumerate(output.operations) if op.cut is None]
    if not calls:
        return
    current = None
    for t in travels:
        if t.owner is not None:
            current = t.owner if output.operations[t.owner].cut is None else None
        elif current is not None and is_macro_line(output, t.line):
            t.owner, t.side = current, output.operations[current].side
        elif not is_macro_line(output, t.line):
            current = None


def is_macro_line(output, line):
    first = getattr(output, "_macro_range", None)
    if first is None:
        starts = [i for i, s in enumerate(output.lines, 1) if s.startswith("o<macro_") and s.endswith("sub")]
        first = (min(starts), max(starts)) if starts else (0, -1)
        output._macro_range = first
    return first[0] <= line <= first[1]


def verify(door, machine, output, travels):
    checks = []
    checks += static_checks(door, output)
    checks += rapid_checks(door, machine, output, travels)
    checks += shape_checks(door, machine, output, travels)
    checks += macro_checks(door, machine, output, travels)
    return checks


def static_checks(door, output):
    checks = []
    for op in output.operations:
        if not op.cut:
            continue
        f, tool, cut = op.cut.feature, op.tool, op.cut
        shape = cut.region
        low_a, high_a, low_b, high_b = shape.bounds()
        across = door.thickness if op.side != "face" else door.width
        into = door.width if op.side != "face" else door.thickness

        def add(level, text):
            checks.append(Check(level, f"{op.label}: {text}", 0, op.key))

        if low_a < -0.01 or high_a > door.height + 0.01:
            add("error", f"runs past the {'top' if low_a < 0 else 'bottom'} of the door")
        near, far = ("lock edge", "hinge edge") if op.side == "face" else ("machined face", "back face")
        if low_b < -0.01 and not f.open:
            hint = "" if op.side == "face" else ". Let it run out over the face if that is intended"
            add("error", f"breaks out through the {near}{hint}")
        elif high_b > across + 0.01:
            add("warning" if f.open else "error", f"breaks out through the {far}")
        elif op.side != "face":
            thin = min(across - high_b, math.inf if f.open else low_b)
            if thin < 3 and cut.depth > 5:
                add("warning", f"leaves only {size(max(thin, 0))} mm of wood beside a deep cut")
        if cut.depth > into + 0.01 and not f.through:
            add("error", f"{size(cut.depth)} mm deep in {size(into)} mm of wood")
        if cut.depth > tool.reach:
            add(
                "error",
                f"{size(cut.depth)} mm deep, but T{tool.number} reaches {size(tool.reach)} mm",
            )
        if f.shape == "pocket" and f.radius < tool.diameter / 2 - 0.01:
            add(
                "note",
                f"corners will have a {size(tool.diameter / 2)} mm radius from T{tool.number}",
            )
    checks += overlap_checks(output)
    return checks


def overlap_checks(output):
    spans = {}
    for op in output.operations:
        if op.cut:
            a0, a1, b0, b1 = op.cut.region.bounds()
            old = spans.get(op.key)
            box = (a0, a1, b0, b1) if old is None else (
                min(a0, old[1][0]), max(a1, old[1][1]), min(b0, old[1][2]), max(b1, old[1][3]))
            spans[op.key] = (op.side, box, op.placement.label)
    items = list(spans.items())
    checks = []
    for i, (key, (side, box, label)) in enumerate(items):
        for _, (other_side, other, other_label) in items[i + 1 :]:
            if side == other_side and all(
                box[n] < other[n + 1] and other[n] < box[n + 1] for n in (0, 2)
            ):
                checks.append(Check("error", f"{label} and {other_label} overlap", 0, key))
    return checks


def rapid_checks(door, machine, output, travels):
    """No rapid may enter wood, except straight along a hole the tool has already made."""
    checks, reported = [], set()
    sign = getattr(machine, door.hand).direction
    low = (min(0, sign * door.height), 0.0, -door.thickness)
    high = (max(0, sign * door.height), door.width, 0.0)
    made = {}
    for t in travels:
        if t.side is None or not t.rapid:
            if t.side and not t.rapid:
                frame = Frame(t.side, sign, door.width)
                for p in t.points:
                    a, b, d = frame.door(*p)
                    if d > 0:
                        spot = (t.side, round(a, 2), round(b, 2))
                        made[spot] = max(made.get(spot, 0), d)
            elif t.rapid and crosses(t.points[0], t.points[-1], low, high):
                if t.line not in reported:
                    reported.add(t.line)
                    checks.append(Check("error", "Rapid move through the door", t.line))
            continue
        start, end = t.points[0], t.points[-1]
        if not crosses(start, end, low, high):
            continue
        frame = Frame(t.side, sign, door.width)
        a0, b0, d0 = frame.door(*start)
        a1, b1, d1 = frame.door(*end)
        along = math.hypot(a1 - a0, b1 - b0) < 0.002
        cleared = made.get((t.side, round(a0, 2), round(b0, 2)), 0)
        if along and (d1 <= d0 or d1 <= cleared + 0.01):
            continue
        if t.line not in reported:
            reported.add(t.line)
            key = output.operations[t.owner].key if t.owner is not None else ""
            checks.append(Check("error", "Rapid move through the door", t.line, key))
    return checks


def crosses(start, end, low, high):
    """Whether a segment enters the inside of a box."""
    enter, leave = 0.0, 1.0
    for s, e, lo, hi in zip(start, end, low, high):
        lo, hi = lo + 0.01, hi - 0.01
        if abs(e - s) < 1e-9:
            if s <= lo or s >= hi:
                return False
            continue
        t0, t1 = sorted(((lo - s) / (e - s), (hi - s) / (e - s)))
        enter, leave = max(enter, t0), min(leave, t1)
    return leave - enter > 1e-9


def shape_checks(door, machine, output, travels):
    """Each cut must stay inside its outline and reach its full size and depth."""
    sign = getattr(machine, door.hand).direction
    seen = {i: [] for i, op in enumerate(output.operations) if op.cut}
    for t in travels:
        if t.owner in seen and not t.rapid:
            frame = Frame(t.side, sign, door.width)
            seen[t.owner].extend((t.line, *frame.door(*p)) for p in t.points)
    checks = []
    for index, points in seen.items():
        op = output.operations[index]
        cut, radius = op.cut, op.tool.diameter / 2
        inside = [p for p in points if p[3] > 0.001]
        if not inside:
            checks.append(Check("error", f"{op.label}: nothing was cut", 0, op.key))
            continue
        stray = next(
            (
                p
                for p in inside
                if cut.region.distance(p[1], p[2]) > TOLERANCE - radius
                or p[3] > cut.depth + TOLERANCE
            ),
            None,
        )
        if stray:
            checks.append(
                Check("error", f"{op.label}: the tool leaves the drawn shape", stray[0], op.key)
            )
        floor = [p for p in inside if p[3] > cut.depth - TOLERANCE]
        reached = (
            [
                min(p[1] for p in floor) - radius,
                max(p[1] for p in floor) + radius,
                min(p[2] for p in floor) - radius,
                max(p[2] for p in floor) + radius,
            ]
            if floor
            else [math.inf] * 4
        )
        if any(abs(r - w) > 2 * TOLERANCE for r, w in zip(reached, cut.region.bounds())):
            checks.append(
                Check("error", f"{op.label}: does not reach its full size and depth", 0, op.key)
            )
    return checks


def macro_checks(door, machine, output, travels):
    """A macro has no drawing to compare with, so only look at where it leaves the door."""
    sign = getattr(machine, door.hand).direction
    checks = []
    for index, op in enumerate(output.operations):
        if op.cut:
            continue
        frame = Frame(op.side, sign, door.width)
        points = [
            frame.door(*p) for t in travels if t.owner == index and not t.rapid for p in t.points
        ]
        points = [p for p in points if p[2] > 0.001]

        def add(level, text):
            checks.append(Check(level, f"{op.label}: {text}", 0, op.key))

        if not points:
            add("error", "its G-code cuts nothing")
            continue
        radius = op.tool.diameter / 2
        across = door.thickness if op.side != "face" else door.width
        near, far = ("lock edge", "hinge edge") if op.side == "face" else ("machined face", "back face")
        if min(p[0] for p in points) < radius - 0.01 or max(p[0] for p in points) > door.height - radius + 0.01:
            add("error", "its G-code runs past the end of the door")
        # Less than half a millimetre of wood is as good as cut through.
        if min(p[1] for p in points) < radius + 0.5:
            add("warning", f"its G-code cuts out through the {near}. Check its start point")
        if max(p[1] for p in points) > across - radius - 0.5:
            add("warning", f"its G-code cuts out through the {far}. Check its start point")
        deepest = max(p[2] for p in points)
        if deepest > op.tool.reach:
            add(
                "error",
                f"{size(deepest)} mm deep, but T{op.tool.number} reaches {size(op.tool.reach)} mm",
            )
    return checks


def minutes(machine, output, travels):
    """Cutting time from the programmed feeds. Acceleration is not modelled."""
    total = machine.tool_change / 60 * len(
        [1 for line in output.lines if line.endswith(" M6")]
    )
    for t in travels:
        length = sum(math.dist(p, q) for p, q in zip(t.points, t.points[1:]))
        if t.line < 1 or t.line > len(output.feeds):
            continue
        # Parking moves start from a made-up machine position.
        if t.rapid:
            total += min(length, 4000) / machine.rapid
            continue
        feed = output.feeds[t.line - 1]
        if not feed and t.owner is not None:
            feed = output.operations[t.owner].tool.feed
        total += length / feed if feed else 0
    return total


def describe(door, machine, output, travels, checks, engine):
    """Everything the interface needs, as plain JSON."""
    sign = getattr(machine, door.hand).direction
    moves = []
    for t in travels:
        if t.side is None:
            continue
        frame = Frame(t.side, sign, door.width)
        flat = []
        for p in t.points:
            flat.extend(round(v, 3) for v in frame.door(*p))
        moves.append({"line": t.line, "rapid": t.rapid, "op": t.owner, "p": flat})
    ops = [
        {
            "key": op.key,
            "label": op.label,
            "side": op.side,
            "tool": op.tool.number,
            "diameter": op.tool.diameter,
            "depth": op.cut.depth if op.cut else None,
            "bounds": [round(v, 3) for v in op.cut.region.bounds()] if op.cut else None,
        }
        for op in output.operations
    ]
    places = [
        {
            "key": p.key,
            "label": p.label,
            "side": p.side,
            "hardware": p.hardware.id,
            "position": round(p.position, 3),
            "a": round(p.a, 3),
            "b": round(p.b, 3),
        }
        for p in output.placements
    ]
    order = {"error": 0, "warning": 1, "note": 2}
    checks = sorted(checks, key=lambda c: order[c.level])
    return {
        "gcode": output.text,
        "engine": engine,
        "moves": moves,
        "operations": ops,
        "placements": places,
        "tools": [t.number for t in output.tools],
        "checks": [asdict(c) for c in checks],
        "ok": not any(c.level == "error" for c in checks),
        "minutes": round(minutes(machine, output, travels), 1),
        "sides": {s: side_name(s) for s in ("hinge", "lock", "face")},
    }


def inspect(door, library, machine, title=""):
    """Generate, read back and check one door."""
    from .post import program

    output = program(door, library, machine, title)
    engine, travels, checks = read(output, door, machine)
    if output.missing:
        checks.append(Check("error", "Some hardware on this door was deleted from the library"))
    if not output.operations:
        checks.append(Check("warning", "Nothing to cut. Pick a hinge, a lock or a handle"))
    checks += verify(door, machine, output, travels)
    return describe(door, machine, output, travels, checks, engine)

