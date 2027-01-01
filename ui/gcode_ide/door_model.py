"""Previewed moves expressed on the door they cut, for the 3D view.

Door frame: `a` runs down from the top of the door, `b` runs across the surface being cut
and `d` is the depth below it. Machine axes follow the door templates: X along the height
(negative for a left door), Y from the hinge edge to the lock edge, Z up from the table.
"""

from dataclasses import dataclass
from statistics import median

OFFCUT = 300
NAMES = {"hinge": "Hinge", "lock": "Lock", "face": "Barrel"}


@dataclass(frozen=True)
class Door:
    height: float
    width: float
    thickness: float

    @classmethod
    def read(cls, variables):
        """Door size from the $ variables, or None while a size is missing."""
        try:
            size = [float(variables[f"door_{k}"]) for k in ("height", "width", "depth")]
        except (KeyError, TypeError, ValueError):
            return None
        return cls(*size) if min(size) > 0 else None


def _runs(moves):
    """Split at positioning rapids. Each run is one stay of the tool in or near the wood."""
    run = []
    for index, move in enumerate(moves):
        if move.plane == 17 and not move.mode:
            if run:
                yield run
            run = []
        else:
            run.append(index)
    if run:
        yield run


def _side(moves, run, width):
    points = [p for i in run for p in moves[i].points]
    middle = median(p[1] for p in points)
    outside = min(p[1] for p in points) <= 0 or max(p[1] for p in points) >= width
    if any(moves[i].plane == 18 for i in run) or outside:
        return "hinge" if middle < width / 2 else "lock"
    return "face"


def _above(moves, runs, door, surface):
    """Height above the face of a lock or hinge that never touches the door, else 0.

    The example lock template adds its Z where the hinge template subtracts it. The machine makes
    up for that in tool offsets the preview cannot see, so the 3D view mirrors the start point.
    """
    lifts = {}
    for side in ("hinge", "lock"):
        for run, s in runs:
            feeds = [p for i in run if moves[i].mode for p in moves[i].points]
            inside = [p for p in feeds if 0 < p[1] < door.width]
            if s == side and inside and min(p[2] for p in inside) >= surface:
                lifts[side] = moves[run[0]].points[0][2] - surface
    return lifts


def _shape(moves, runs, door, surface, sign, diameters, fallback):
    operations, placed = [], []
    lifts = _above(moves, runs, door, surface)
    for run, side in runs:

        def local(p, side=side):
            x, y, z = p
            if side == "face":
                return sign * x, door.width - y, surface - z
            return sign * x, surface - z + 2 * lifts.get(side, 0), y if side == "hinge" else door.width - y

        # `G53 Z0` is far above a real door, but the preview has machine zero on the table.
        # The feed back up from there would drill the door from below.
        first = moves[run[0]].points
        if side == "face" and local(first[0])[2] > 0 >= local(first[-1])[2]:
            run = run[1:]

        diameter = diameters.get({"face": "barrel"}.get(side, side), fallback)
        paths = [(i, [local(p) for p in moves[i].points]) for i in run]
        wet = [
            p
            for i, path in paths
            if moves[i].mode
            for pair in zip(path, path[1:])
            if max(pair[0][2], pair[1][2]) > 1e-6
            for p in pair
        ]
        if not wet:
            continue
        r = diameter / 2
        box = [
            min(p[0] for p in wet) - r, max(p[0] for p in wet) + r,
            min(p[1] for p in wet) - r, max(p[1] for p in wet) + r,
        ]
        for i, path in paths:
            placed.append({
                "op": len(operations), "index": i, "rapid": not moves[i].mode,
                "p": [round(v, 4) for p in path for v in p],
            })
        operations.append({"side": side, "diameter": diameter, "bounds": box})
    return operations, placed, lifts


def _number(operations):
    """Number hinges from the top of the door down. Runs over the same spot are one hinge."""
    number, reach = 0, float("-inf")
    for op in sorted(operations, key=lambda o: o["bounds"][0]):
        op["name"] = NAMES[op["side"]]
        if op["side"] == "hinge":
            if op["bounds"][0] > reach:
                number += 1
            reach = max(reach, op["bounds"][1])
            op["name"] += f" {number}"


def _barrel_notes(operations, door):
    """The example template measures the barrel from the hinge edge, Door Setup from the lock edge."""
    if not any(op["side"] == "lock" for op in operations):
        return []
    face = [op["bounds"] for op in operations if op["side"] == "face"]
    if not face or min(b[2] for b in face) < door.width / 2:
        return []
    return ["Barrel is cut at the hinge edge, not beside the lock. Check its Y in the door template."]


def door_scene(moves, door, diameter, diameters=None):
    """A whole door program. Returns None when nothing reaches the wood."""
    runs = [(run, _side(moves, run, door.width)) for run in _runs(moves)]
    if not runs:
        return None
    xs = [p[0] for run, _ in runs for i in run for p in moves[i].points]
    sign = -1 if median(xs) < 0 else 1
    # Z zero sits on the table or on the door, depending on the template's G52.
    heights = [p[2] for run, side in runs if side != "face" for i in run for p in moves[i].points]
    if heights:
        surface = door.thickness if median(heights) > 0 else 0.0
    else:
        lowest = min(p[2] for run, _ in runs for i in run for p in moves[i].points)
        surface = 0.0 if lowest < -door.thickness / 4 else door.thickness
    return _result(moves, runs, door, surface, sign, diameters or {}, diameter)


def profile_scene(moves, kind, diameter, sign=1, relative=True):
    """One hinge, lock or barrel program on an offcut, started where the door templates start it."""
    points = [p for m in moves if m.mode for p in m.points]
    if not points:
        return None
    xs, zs = [sign * p[0] for p in points], [p[2] for p in points]
    deepest = max(abs(p[1]) for p in points)
    thickness = 40.0
    door = Door(max(xs) - min(xs) + 2 * diameter + 120, max(OFFCUT, 2 * deepest), thickness)
    if kind == "barrel":
        ys = [p[1] for p in points]
        shift = (door.width / 2 - (min(ys) + max(ys)) / 2, thickness + (20 if relative else 0))
    else:
        start = -20 if kind == "hinge" else door.width + 20
        shift = (start, thickness / 2 - (min(zs) + max(zs)) / 2)
    along = door.height / 2 - (min(xs) + max(xs)) / 2
    side = "face" if kind == "barrel" else kind
    moved = [_Moved(m, sign * along, *shift) for m in moves]
    return _result(moved, [(range(len(moves)), side)], door, thickness, sign, {}, diameter)


class _Moved:
    def __init__(self, move, x, y, z):
        self.mode, self.plane = move.mode, move.plane
        self.points = [(p[0] + x, p[1] + y, p[2] + z) for p in move.points]


def _result(moves, runs, door, surface, sign, diameters, diameter):
    operations, placed, lifts = _shape(moves, runs, door, surface, sign, diameters, diameter)
    if not operations:
        return None
    _number(operations)
    return {
        "door": {
            "height": door.height, "width": door.width, "thickness": door.thickness,
            "hand": "left" if sign < 0 else "right",
        },
        "operations": operations,
        "moves": placed,
        "notes": [
            f"{NAMES[side]} starts {lift:g} mm above the face. Shown {lift:g} mm below it, "
            "check the tool offset on the machine."
            for side, lift in lifts.items()
        ] + _barrel_notes(operations, door),
        "count": len(moves),  # includes moves that never come near the wood
    }
