"""Programmed XYZ geometry in mm. No tool table or controller interaction."""

from dataclasses import dataclass
import math

from .expressions import Unsupported, finite

# Positive rotation follows the right-hand rule about the third axis.
PLANES = {17: (0, 1, 2), 18: (2, 0, 1), 19: (1, 2, 0)}
GROUPS = [
    (4, 5.3, 10, 28, 28.1, 30, 30.1, 52, 53, 92, 92.1, 92.2, 92.3),
    (
        0,
        1,
        2,
        3,
        5,
        5.1,
        5.2,
        33,
        33.1,
        38.2,
        38.3,
        38.4,
        38.5,
        70,
        71,
        71.1,
        71.2,
        72,
        72.1,
        72.2,
        73,
        74,
        76,
        *range(80, 90),
    ),
    (17, 18, 19, 17.1, 18.1, 19.1),
    (90, 91),
    (90.1, 91.1),
    (93, 94, 95),
    (20, 21),
    (40, 41, 42, 41.1, 42.1),
    (43, 43.1, 43.2, 49),
    (98, 99),
    (54, 55, 56, 57, 58, 59, 59.1, 59.2, 59.3),
    (61, 61.1, 64),
    (96, 97),
    (7, 8),
]
G_GROUP = {g: i for i, group in enumerate(GROUPS) for g in group}
M_GROUP = {
    m: i
    for i, group in enumerate(
        [
            (0, 1, 2, 30, 60, 99),
            range(62, 69),
            (6, 61),
            (3, 4, 5, 19, 70, 71, 72, 73),
            (7, 8, 9),
            (48, 49, 50, 51, 52, 53),
            range(100, 200),
            (98,),
        ]
    )
    for m in group
}


@dataclass(frozen=True)
class Move:
    line: int
    mode: int
    points: tuple
    calls: tuple = ()
    plane: int = 17


def arc(start, end, words, plane, clockwise, absolute, scale, offset):
    u, v, w = PLANES[plane]
    i, j, k = ("IJK"[a] for a in (u, v, w))
    turns = words.get("P", 1)
    if turns < 1 or int(turns) != turns:
        raise ValueError("Arc P must be a positive integer")
    if k in words:
        raise ValueError(f"Use {i}/{j} in G{plane}, omit {k}")
    x, y = start[u], start[v]
    dx, dy = end[u] - x, end[v] - y
    chord = math.hypot(dx, dy)
    direction = -1 if clockwise else 1
    if "R" in words:
        if i in words or j in words:
            raise ValueError("Choose R or center offsets for an arc")
        r = words["R"] * scale
        if chord < 1e-9:
            raise ValueError(f"Use {i}/{j} for a full circle")
        if chord > 2 * abs(r) + 1e-7:
            raise ValueError("Arc diameter is shorter than the chord")
        h = direction * math.copysign(math.sqrt(max(0, r * r - chord * chord / 4)), r)
        cx, cy = x + dx / 2 - dy * h / chord, y + dy / 2 + dx * h / chord
    else:
        if absolute and (i not in words or j not in words):
            raise ValueError(f"G90.1 needs both {i} and {j}")
        cx = words.get(i, 0) * scale + (offset[u] if absolute else x)
        cy = words.get(j, 0) * scale + (offset[v] if absolute else y)
    radius = math.hypot(x - cx, y - cy)
    other = math.hypot(end[u] - cx, end[v] - cy)
    if min(radius, other) < 0.00005 * 25.4:
        raise ValueError(f"Arc needs a nonzero R or {i}/{j} center")
    # LinuxCNC 2.9.10 interp_internal.hh and interp_arc.cc defaults.
    absolute_tol = 2 * math.sqrt(2) * (0.01 if scale == 1 else 0.001 * scale)
    tolerance = min(100 * absolute_tol, max(absolute_tol, 0.001 * max(radius, other)))
    if abs(radius - other) > tolerance:
        raise ValueError(f"Arc radii differ ({radius:.4f} vs {other:.4f} mm)")
    a = math.atan2(y - cy, x - cx)
    b = math.atan2(end[v] - cy, end[u] - cx)
    sweep = (direction * (b - a)) % math.tau if chord > 1e-9 else math.tau
    sweep = direction * (sweep + (turns - 1) * math.tau)
    # At most 5 degrees per segment, target chord error <= 0.025 mm.
    step = min(math.pi / 36, math.sqrt(0.2 / radius))
    count = max(1, math.ceil(abs(sweep) / step))
    if count > 12000:
        raise Unsupported("Arc exceeds preview resolution budget")
    points = [start]
    for n in range(1, count):
        t = n / count
        angle = a + sweep * t
        p = [0.0] * 3
        r_at_t = radius + (other - radius) * t
        p[u], p[v] = cx + r_at_t * math.cos(angle), cy + r_at_t * math.sin(angle)
        p[w] = start[w] + (end[w] - start[w]) * t
        points.append(tuple(p))
    return (*points, end)


class Machine:
    def __init__(self):
        self.position = self.offset = (0.0, 0.0, 0.0)
        self.modal = {1: 0, 2: 17, 3: 90, 4: 91.1, 6: 21, 5: 94}
        self.feed = 0
        self.unit = 1
        self.tool = -1

    def block(self, codes, words, warn):
        for g in codes.values():
            if g in (41, 42, 41.1, 42.1, 43, 43.2):
                warn("Programmed contour only. Tool offsets ignored")
            if g in (53, 55, 56, 57, 58, 59, 59.1, 59.2, 59.3):
                warn("Machine and work origins assumed coincident")
            if g in (5.3, 7, 10, 17.1, 18.1, 19.1, 28, 28.1, 30, 30.1, 43.1, 92, 92.1, 92.2, 92.3):
                raise Unsupported(f"G{g:g} is outside the XYZ preview")
        if set(words).intersection("ABCUVW"):
            raise Unsupported("Only XYZ motion is simulated")
        self.modal.update({k: v for k, v in codes.items() if k})
        self.unit = unit = 1 if self.modal[6] == 21 else 25.4
        mode = self.modal[1]
        if mode not in (0, 1, 2, 3, 80):
            raise Unsupported(f"G{mode:g} motion is not simulated")
        if "T" in words:
            self.tool = words["T"]
        self.feed = words.get("F", self.feed)
        if self.feed < 0 or words.get("S", 0) < 0:
            raise ValueError("Feed and spindle speed cannot be negative")
        if codes.get(0) == 4 and "P" not in words:
            raise ValueError("G4 dwell requires P")
        if codes.get(0) == 52:
            if 1 in codes or not set(words).intersection("XYZ"):
                raise ValueError("Use G52 with axis offsets on a separate block")
            self.offset = tuple(
                words[c] * unit if c in words else old for c, old in zip("XYZ", self.offset)
            )
            return
        machine = codes.get(0) == 53
        relative = self.modal[3] == 91
        if machine and (relative or mode not in (0, 1)):
            raise ValueError("G53 requires G90 and G0 or G1")
        if not set(words).intersection("XYZIJKR") and codes.get(1) not in (2, 3):
            return
        if mode == 80:
            raise ValueError("Motion cancelled by G80. Specify a motion code")
        if mode and (self.feed <= 0 or (self.modal[5] == 93 and "F" not in words)):
            warn("Set a positive feed F before cutting")
        start = self.position
        base = (0, 0, 0) if machine else start if relative else self.offset
        end = tuple(
            finite(words[c] * unit + base[n]) if c in words else start[n]
            for n, c in enumerate("XYZ")
        )
        if mode in (2, 3):
            points = arc(
                start,
                end,
                words,
                self.modal[2],
                mode == 2,
                self.modal[4] == 90.1,
                unit,
                self.offset,
            )
        else:
            if set(words).intersection("IJKR"):
                raise ValueError("Unexpected arc word outside G2/G3")
            points = (start, end)
        self.position = end
        return int(mode), points
