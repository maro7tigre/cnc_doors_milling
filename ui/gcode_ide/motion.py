"""Programmed XYZ geometry in mm. No tool table or controller interaction."""

from dataclasses import dataclass
import math

from .expressions import Unsupported, finite
from .linuxcnc_reference import ERROR

# Positive rotation follows the right-hand rule about the third axis.
PLANES = {17: (0, 1, 2), 18: (2, 0, 1), 19: (1, 2, 0)}


@dataclass(frozen=True)
class Move:
    line: int
    mode: int
    points: tuple
    calls: tuple = ()
    plane: int = 17
    feed: float = 0  # mm/min, 0 on rapids
    tolerance: float = 0  # G64 P in mm, 0 without P, -1 for an exact stop
    rest: float | None = None  # seconds standing still first, None when the motion is not interrupted
    seconds: float = 0


def arc(start, end, words, plane, clockwise, absolute, scale, offset, compensation=0, center=None):
    u, v, w = PLANES[plane]
    i, j, k = ("IJK"[a] for a in (u, v, w))
    turns = words.get("P", 1)
    name = {17: "XY", 18: "XZ", 19: "YZ"}[plane]
    if int(turns) != turns:
        raise ValueError("P value not an integer with M19 G2 or G3")
    if turns < 1:
        raise ValueError("P value should be 1 or greater with G2 or G3")
    if "R" in words and set(words).intersection("IJK"):
        raise ValueError(ERROR["MIXED_RADIUS_IJK_FORMAT_FOR_ARC"])
    if k in words:
        raise ValueError(ERROR[f"{k}_WORD_GIVEN_FOR_ARC_IN_{name}_PLANE"])
    x, y = start[u], start[v]
    dx, dy = end[u] - x, end[v] - y
    chord = math.hypot(dx, dy)
    direction = -1 if clockwise else 1
    if "R" in words:
        if not set(name).intersection(words):
            raise ValueError(
                ERROR[f"{name[0]}_AND_{name[1]}_WORDS_MISSING_FOR_ARC_IN_{name}_PLANE"]
            )
        r = words["R"] * scale
        if chord < 1e-9:
            raise ValueError("Current point same as end point of arc")
        if chord > 2 * abs(r) + 1e-7:
            raise ValueError(ERROR["ARC_RADIUS_TOO_SMALL_TO_REACH_END_POINT"])
        h = direction * math.copysign(math.sqrt(max(0, r * r - chord * chord / 4)), r)
        cx, cy = x + dx / 2 - dy * h / chord, y + dy / 2 + dx * h / chord
    else:
        if not set(words).intersection("IJK"):
            raise ValueError(ERROR["R_I_J_K_WORDS_ALL_MISSING_FOR_ARC"])
        if absolute and (i not in words or j not in words):
            raise ValueError(f"{i if i not in words else j} word missing in absolute center arc")
        cx = words.get(i, 0) * scale + (offset[u] if absolute else x)
        cy = words.get(j, 0) * scale + (offset[v] if absolute else y)
    if center is not None:
        center.extend((cx, cy))
    radius = math.hypot(x - cx, y - cy)
    other = math.hypot(end[u] - cx, end[v] - cy)

    def details():
        def pair(px, py):
            return f"({'XYZ'[u]}{(px-offset[u])/scale:.4f},{'XYZ'[v]}{(py-offset[v])/scale:.4f})"

        return (
            f"start={pair(x,y)} center={pair(cx,cy)} end={pair(end[u],end[v])} "
            f"r1={radius/scale:.4f} r2={other/scale:.4f}"
        )

    if min(radius, other) < 0.00005 * 25.4:
        raise ValueError("Zero-radius arc: " + details())
    # LinuxCNC 2.9.10 interp_internal.hh and interp_arc.cc defaults.
    absolute_tol = 2 * math.sqrt(2) * (0.01 if scale == 1 else 0.001 * scale)
    tolerance = min(100 * absolute_tol, max(absolute_tol, 0.001 * max(radius, other)))
    if abs(radius - other) > tolerance:
        error = abs(radius - other)
        raise ValueError(
            "Radius to end of arc differs from radius to start: "
            + details()
            + f" abs_err={error/scale:.4g} rel_err={100*error/max(radius,other):.4f}%"
        )
    a = math.atan2(y - cy, x - cx)
    b = math.atan2(end[v] - cy, end[u] - cx)
    sweep = (direction * (b - a)) % math.tau if chord > 1e-9 else math.tau
    sweep = direction * (sweep + (turns - 1) * math.tau)
    # AXIS gcodemodule.cc, with the worker's 128 segments per half-turn.
    count = max(3, int(128 * abs(sweep) / math.pi))
    if compensation:
        change = -direction * compensation
        if min(radius, other) + change <= 0:
            raise ValueError(ERROR["TOOL_RADIUS_NOT_LESS_THAN_ARC_RADIUS_WITH_COMP"])

        def shift(point, r):
            out = list(point)
            out[u] += change * (point[u] - cx) / r
            out[v] += change * (point[v] - cy) / r
            return tuple(out)

        start, end = shift(start, radius), shift(end, other)
        radius += change
        other += change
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
    def __init__(self, diameter=15, tolerance=0):
        self.position = self.local = self.length = (0.0, 0.0, 0.0)
        self.work = [self.position] * 9
        self.modal_origins = (54, 55, 56, 57, 58, 59, 59.1, 59.2, 59.3)
        self.modal = {1: 80, 2: 17, 3: 90, 4: 91.1, 6: 21, 5: 94}
        self.feed = 1
        self.diameter = diameter
        self.tolerance = tolerance
        self.rest = None
        self.speed = 0
        self.cutter = 0
        self.actual = self.position
        self.entry = False
        self.trim = None
        self.direction = None
        self.spline_tangent = (0, 0)
        self.controls = []
        self.home = {28: self.position, 30: self.position}
        self.cycle = {}
        self.saved_offset = self.offset
        self.unit = 1
        self.tool = -1
        self.spindle = False
        self.last_straight = self.actual

    def pace(self, mode, path):
        """Feed in mm/min, corner tolerance and pause of the next move."""
        rest, self.rest = self.rest, None
        feed = self.feed * self.unit
        if self.modal[5] == 93:
            feed = self.feed * sum(map(math.dist, path, path[1:]))
        elif self.modal[5] == 95:
            feed *= self.speed
        return dict(feed=feed if mode else 0, tolerance=self.tolerance, rest=rest)

    @property
    def origin_index(self):
        return self.modal_origins.index(self.modal.get(12, 54))

    @property
    def offset(self):
        return tuple(a + b for a, b in zip(self.work[self.origin_index], self.local))

    def setup_origin(self, words):
        l = words.get("L")
        if l not in (2, 20) or "R" in words:
            raise Unsupported("Rotated fixtures and tool-table edits require LinuxCNC")
        p = words.get("P", 0)
        if p != int(p):
            raise ValueError("P value not an integer with G10")
        if not 0 <= p <= 9:
            raise ValueError(f"P value out of range (0-9) with G10 L{l:g}")
        index = int(p) - 1 if p else self.origin_index
        self.work[index] = tuple(
            (
                old
                if c not in words
                else (
                    words[c] * self.unit
                    if l == 2
                    else self.position[i] - self.local[i] - words[c] * self.unit
                )
            )
            for i, (c, old) in enumerate(zip("XYZ", self.work[index]))
        )

    def block(self, codes, words, warn):
        for g in codes.values():
            if g in (43, 43.2):
                warn("Programmed contour only. Tool offsets ignored")
            if g in (7, 17.1, 18.1, 19.1):
                raise Unsupported(f"G{g:g} is outside the XYZ preview")
        if set(words).intersection("ABCUVW"):
            bad = next(c for c in words if c in "ABCUVW")
            raise ValueError(f"Bad character '{bad.lower()}' used")
        previous = self.modal[1]
        if self.cutter and codes.get(2, self.modal[2]) != self.modal[2]:
            raise ValueError(ERROR["CANNOT_CHANGE_PLANES_WITH_CUTTER_RADIUS_COMP_ON"])
        self.modal.update({k: v for k, v in codes.items() if k})
        self.unit = unit = 1 if self.modal[6] == 21 else 25.4
        mode = self.modal[1]
        if codes.get(0) == 10:
            self.setup_origin(words)
            return
        if codes.get(8) == 43.1:
            if 1 in codes:
                raise ValueError(ERROR["CANNOT_USE_TWO_G_CODES_THAT_BOTH_USE_AXIS_VALUES"])
            self.length = tuple(
                words[c] * unit if c in words else old for c, old in zip("XYZ", self.length)
            )
            return
        if codes.get(8) in (43, 49):
            self.length = (0.0,) * 3
        if 7 in codes:
            g = codes[7]
            if g == 40:
                self.cutter = 0
            else:
                if self.cutter:
                    raise ValueError(ERROR["CANNOT_TURN_CUTTER_RADIUS_COMP_ON_WHEN_ON"])
                if self.modal[2] == 19:
                    raise ValueError(ERROR["RADIUS_COMP_ONLY_IN_XY_OR_XZ"])
                diameter = self.diameter
                if g in (41.1, 42.1):
                    if "D" not in words:
                        raise ValueError("D word missing with dynamic compensation")
                    diameter = words["D"] * unit
                self.cutter = (1 if g in (41, 41.1) else -1) * diameter / 2
                self.entry = True
        cycles = (73, 81, 82, 83, 85, 89)
        if codes.get(0) == 5.3:
            if mode != 5.2:
                raise ValueError("Cannot use G5.3 without G5.2 first")
            self.modal[1] = 80
            return self.nurbs(self.controls, self.order)
        tapping = mode == 33.1
        if mode in (33, 33.1):
            if "K" not in words:
                raise ValueError(ERROR["K_WORD_MISSING_WITH_G33"])
            if "F" in words:
                raise ValueError(ERROR["F_WORD_USED_WITH_G33"])
            if not self.spindle:
                raise ValueError(f"Spindle not turning in G{mode:g}")
            words = {k: v for k, v in words.items() if k not in "IK"}
            mode = 1
        if mode in (38.2, 38.3, 38.4, 38.5):
            if self.cutter:
                raise ValueError(ERROR["CANNOT_PROBE_WITH_CUTTER_RADIUS_COMP_ON"])
            if not words.get("F", self.feed):
                raise ValueError(ERROR["CANNOT_PROBE_WITH_ZERO_FEED_RATE"])
            if self.modal[5] == 95:
                raise ValueError("Cannot probe with feed per rev mode")
            warn("Probe contact is unknown. Preview uses the programmed endpoint.")
            mode = 1
        if mode not in (0, 1, 2, 3, 5, 5.1, 5.2, 80, *cycles):
            raise Unsupported(f"G{mode:g} motion is not simulated")
        if "T" in words:
            self.tool = words["T"]
        self.feed = words.get("F", self.feed)
        if self.feed < 0:
            raise ValueError(ERROR["NEGATIVE_F_WORD_USED"])
        if words.get("S", 0) < 0:
            raise ValueError(ERROR["NEGATIVE_SPINDLE_SPEED_USED"])
        if codes.get(0) == 4 and "P" not in words:
            raise ValueError(ERROR["DWELL_TIME_MISSING_WITH_G4"])
        if codes.get(0) in (28.1, 30.1):
            self.home[int(codes[0])] = self.position
            return
        if codes.get(0) in (28, 30):
            if self.cutter:
                raise ValueError(ERROR["CANNOT_USE_G28_OR_G30_WITH_CUTTER_RADIUS_COMP"])
            home = self.home[codes[0]]
            start = self.position
            base = start if self.modal[3] == 91 else self.offset
            mid = tuple(
                words[a] * unit + base[i] if a in words else start[i] for i, a in enumerate("XYZ")
            )
            axes = set(words).intersection("XYZ") or set("XYZ")
            end = tuple(home[i] if a in axes else mid[i] for i, a in enumerate("XYZ"))
            self.actual = self.position = end
            return [(0, (start, mid)), (0, (mid, end))]
        if 16 in codes:
            if codes[16] == 92.1:
                self.saved_offset = (0.0,) * 3
            self.local = self.saved_offset if codes[16] == 92.3 else (0.0,) * 3
        if codes.get(0) in (52, 92):
            if 1 in codes:
                raise ValueError(ERROR["CANNOT_USE_TWO_G_CODES_THAT_BOTH_USE_AXIS_VALUES"])
            if not set(words).intersection("XYZ"):
                raise ValueError(ERROR["ALL_AXES_MISSING_WITH_G52_OR_G92"])
            if self.cutter:
                raise ValueError(ERROR["CANNOT_CHANGE_AXIS_OFFSETS_WITH_CUTTER_RADIUS_COMP"])
            self.saved_offset = self.local = tuple(
                (
                    old
                    if c not in words
                    else words[c] * unit if codes[0] == 52 else pos - origin - words[c] * unit
                )
                for c, old, pos, origin in zip(
                    "XYZ", self.local, self.position, self.work[self.origin_index]
                )
            )
            return
        machine = codes.get(0) == 53
        relative = self.modal[3] == 91
        if machine and (relative or mode not in (0, 1)):
            raise ValueError(
                ERROR["CANNOT_USE_G53_INCREMENTAL" if relative else "MUST_USE_G0_OR_G1_WITH_G53"]
            )
        if mode in cycles and (1 in codes or set(words).intersection("XYZR@^")):
            return self.drill(mode, previous, words, relative)
        if "@" in words or "^" in words:
            x, y = self.polar(self.position, words, relative)
            words = dict(words, X=(x - self.offset[0]) / unit, Y=(y - self.offset[1]) / unit)
            if relative:
                words["X"] = (x - self.position[0]) / unit
                words["Y"] = (y - self.position[1]) / unit
        if not set(words).intersection("XYZIJK") and codes.get(1) not in (0, 1, 2, 3, 5.2):
            return
        if mode == 80:
            raise ValueError(
                ERROR[
                    (
                        "CANNOT_USE_AXIS_VALUES_WITH_G80"
                        if 1 in codes
                        else "CANNOT_USE_AXIS_VALUES_WITHOUT_A_G_CODE_THAT_USES_THEM"
                    )
                ]
            )
        if mode and (self.feed <= 0 or (self.modal[5] == 93 and "F" not in words)):
            if self.modal[5] == 93:
                raise ValueError(
                    ERROR[
                        (
                            "F_WORD_MISSING_WITH_INVERSE_TIME_G1_MOVE"
                            if mode == 1
                            else "F_WORD_MISSING_WITH_INVERSE_TIME_ARC_MOVE"
                        )
                    ]
                )
            raise ValueError(
                ERROR[
                    (
                        "CANNOT_DO_G1_WITH_ZERO_FEED_RATE"
                        if mode == 1
                        else "CANNOT_MAKE_ARC_WITH_ZERO_FEED_RATE"
                    )
                ]
            )
        start = self.position
        base = tuple(-v for v in self.length) if machine else start if relative else self.offset
        end = tuple(
            finite(words[c] * unit + base[n]) if c in words else start[n]
            for n, c in enumerate("XYZ")
        )
        if self.modal[1] in (38.2, 38.4) and start == end:
            raise ValueError(ERROR["START_POINT_TOO_CLOSE_TO_PROBE_POINT"])
        if tapping:
            return [(1, (start, end)), (1, (end, start))]
        if mode in (5, 5.1, 5.2):
            if self.cutter or self.modal[2] != 17 or "Z" in words:
                raise Unsupported("Spline preview requires uncompensated XY motion")
            if mode == 5.2:
                if previous != 5.2:
                    self.controls = [(*start[:2], 1 if "X" in words else words.get("P", 1))]
                    self.order = 3
                self.order = max(self.order, int(words.get("L", 3)))
                if "X" in words and "Y" in words:
                    self.controls.append((*end[:2], words.get("P", 1)))
                return
            if ("I" in words) != ("J" in words) or mode == 5.1 and "I" not in words:
                raise ValueError(
                    "Must specify both I and J with G5.1"
                    if mode == 5.1
                    else "Must specify both I and J, or neither"
                )
            dx, dy = self.spline_tangent
            controls = [
                (*start[:2], 1),
                (start[0] + words.get("I", dx) * unit, start[1] + words.get("J", dy) * unit, 1),
            ]
            if mode == 5:
                if "P" not in words or "Q" not in words:
                    raise ValueError("Must specify both P and Q with G5")
                dx, dy = words["P"], words["Q"]
                controls.append((end[0] + dx * unit, end[1] + dy * unit, 1))
                self.spline_tangent = (-dx, -dy)
            controls.append((*end[:2], 1))
            return self.nurbs(controls, len(controls))
        self.radius_entry = "R" in words
        self.turns = words.get("P", 1)
        self.center = []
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
                self.cutter,
                self.center,
            )
        else:
            if set(words).intersection("IJKR"):
                raise ValueError("Unexpected arc word outside G2/G3")
            points = (start, end)
        self.programmed_start = start
        self.position = end
        return self.compensated(int(mode), points)

    def polar(self, pos, words, relative):
        if self.modal[2] != 17 or set(words).intersection("XY"):
            raise ValueError("Polar coordinates require XY plane without X or Y words")
        x, y = pos[0] - self.offset[0], pos[1] - self.offset[1]
        if relative and not (x or y):
            raise ValueError(
                "Incremental motion with polar coordinates is indeterminate when at the origin"
            )
        r, t = math.hypot(x, y), math.atan2(y, x)
        if "@" in words:
            r = words["@"] * self.unit + (r if relative else 0)
        if "^" in words:
            t = math.radians(words["^"]) + (t if relative else 0)
        return r * math.cos(t) + self.offset[0], r * math.sin(t) + self.offset[1]

    def nurbs(self, controls, order):
        # Clamped uniform knots and AXIS NURBS_FEED sampling. Evaluate
        # rational control points in homogeneous coordinates via de Boor.
        n = len(controls)
        if n < order:
            raise ValueError(
                f"You must specify a number of control points at least equal to the order L = {order}"
            )
        if order > 12 or n > 2000:
            raise Unsupported("Spline exceeds preview limits")
        last = n - order + 1
        knots = [0] * order + list(range(1, last)) + [last] * order
        dt = last / (15 * n)
        t = dt
        moves = []
        while t < last:
            span = int(t) + order - 1
            first = span - order + 1
            d = [(x * w, y * w, w) for x, y, w in controls[first : span + 1]]
            for level in range(1, order):
                for j in range(order - 1, level - 1, -1):
                    i = first + j
                    alpha = (t - knots[i]) / (knots[i + order - level] - knots[i])
                    d[j] = tuple(a + (b - a) * alpha for a, b in zip(d[j - 1], d[j]))
            x, y, w = d[-1]
            end = (finite(x / w), finite(y / w), self.position[2])
            moves.append((1, (self.position, end)))
            self.position = end
            t += dt
        end = (*controls[-1][:2], self.position[2])
        moves.append((1, (self.position, end)))
        self.position = self.actual = end
        return moves

    def compensated(self, mode, points):
        # Keep programmed coordinates separate from the cutter centre. G91
        # increments use the former even while a corner arc is being inserted.
        start = self.actual
        end = points[-1]
        if not self.cutter:
            self.actual = end
            return [(mode, (start, *points[1:]))]
        u, v, w = PLANES[self.modal[2]]
        if mode in (0, 1):
            origin = points[0]
            dx, dy = end[u] - origin[u], end[v] - origin[v]
            length = math.hypot(dx, dy)
            if self.entry and length <= abs(self.cutter):
                raise ValueError(
                    "Length of cutter compensation entry move is not greater than the tool radius"
                )
            if not length:
                target = list(start)
                target[w] = end[w]
                self.actual = tuple(target)
                return [(mode, (start, self.actual))]
            new_direction = (dx / length, dy / length)

            def shift(p):
                out = list(p)
                out[u] -= dy * self.cutter / length
                out[v] += dx * self.cutter / length
                return tuple(out)

            points = (shift(origin), shift(end))
        else:
            if self.entry:
                if self.radius_entry:
                    raise Unsupported("R-format compensated arc entry requires LinuxCNC")
                if math.hypot(self.position[u] - start[u], self.position[v] - start[v]) <= abs(
                    self.cutter
                ):
                    raise ValueError(
                        "Radius of cutter compensation entry arc is not greater than the tool radius"
                    )
                # interp_convert.cc convert_arc_comp1 finds a new centre on
                # the radial line through the compensated end, equidistant
                # from the actual start and the compensated endpoint.
                x, y = self.center[0] - end[u], self.center[1] - end[v]
                dx, dy = start[u] - end[u], start[v] - end[v]
                dot = dx * x + dy * y
                if abs(dot) < 1e-10:
                    raise ValueError(ERROR["TOOL_RADIUS_NOT_LESS_THAN_ARC_RADIUS_WITH_COMP"])
                factor = (dx * dx + dy * dy) / (2 * dot)
                offsets = {"IJK"[u]: x * factor - dx, "IJK"[v]: y * factor - dy, "P": self.turns}
                points = arc(start, end, offsets, self.modal[2], mode == 2, False, 1, (0, 0, 0))
            origin = self.programmed_start
            new_direction = None
        moves = []
        mid = points[0]
        if not self.entry and math.dist(start, mid) > 1e-7:
            cross = (start[u] - origin[u]) * (mid[v] - origin[v]) - (start[v] - origin[v]) * (
                mid[u] - origin[u]
            )
            if cross * self.cutter > 1e-6:
                if not self.direction:
                    raise Unsupported("Trimming an earlier compensated arc requires LinuxCNC")
                # Intersect the preceding offset line with this line/circle.
                du, dv = self.direction
                if mode in (2, 3):
                    cx, cy = self.center
                    radius = math.hypot(mid[u] - cx, mid[v] - cy)
                    x, y = start[u] - cx, start[v] - cy
                    discriminant = radius**2 - (x * dv - y * du) ** 2
                    if discriminant < -1e-8:
                        raise ValueError(
                            "Arc move in concave corner cannot be reached by the tool without gouging"
                        )
                    t = -(x * du + y * dv) + math.copysign(
                        math.sqrt(max(0, discriminant)), self.cutter * (1 if mode == 3 else -1)
                    )
                else:
                    ex, ey = new_direction
                    t = ((mid[u] - start[u]) * ey - (mid[v] - start[v]) * ex) / (du * ey - dv * ex)
                corner = list(start)
                corner[u] += t * du
                corner[v] += t * dv
                self.trim = start = tuple(corner)
                if mode in (2, 3):
                    offsets = {"IJK"[u]: cx - start[u], "IJK"[v]: cy - start[v], "P": self.turns}
                    points = arc(start, end, offsets, self.modal[2], mode == 2, False, 1, (0, 0, 0))
            elif mode:
                offsets = {"IJK"[i]: origin[i] - start[i] for i in (u, v)}
                cw = self.cutter > 0
                moves.append(
                    (
                        2 if cw else 3,
                        arc(start, mid, offsets, self.modal[2], cw, False, 1, (0, 0, 0)),
                    )
                )
            else:
                moves.append((0, (start, mid)))
            if self.trim is None:
                start = mid
        self.direction = new_direction
        self.entry = False
        self.actual = points[-1]
        moves.append((mode, (start, *points[1:])))
        return moves

    def trim_previous(self, moves):
        # LinuxCNC interp_queue.cc moves the endpoint of the last planar
        # segment and the matching ends of any intervening axial moves.
        from dataclasses import replace

        u, v, _ = PLANES[self.modal[2]]

        def adjusted(p):
            pt = list(p)
            pt[u], pt[v] = self.trim[u], self.trim[v]
            return tuple(pt)

        for i in range(len(moves) - 1, -1, -1):
            m = moves[i]
            a, b = m.points[0], m.points[-1]
            axial = a[u] == b[u] and a[v] == b[v]
            moves[i] = replace(m, points=(adjusted(a) if axial else a, adjusted(b)))
            if not axial:
                break
        self.trim = None

    def drill(self, mode, previous, words, relative):
        # interp_cycles.cc uses (a,b,c) = XY/Z, ZX/Y or YZ/X.
        plane = self.modal[2]
        a, b, c = PLANES[plane]
        axis = "XYZ"[c]
        name = {17: "XY", 18: "XZ", 19: "YZ"}[plane]
        if self.cutter:
            raise Unsupported("Cycle with active compensation requires LinuxCNC")
        if previous != mode:
            self.cycle = {"initial": self.position[c]}
        sticky = self.cycle
        sticky.update({k: words[k] for k in ("R", axis, "Q", "P") if k in words})
        if "R" not in sticky:
            raise ValueError(ERROR["R_CLEARANCE_PLANE_UNSPECIFIED_IN_CYCLE"])
        if axis not in sticky:
            raise ValueError(ERROR[f"{axis}_VALUE_UNSPECIFIED_IN_{name}_PLANE_CANNED_CYCLE"])
        r = sticky["R"] * self.unit + (sticky["initial"] if relative else self.offset[c])
        bottom = sticky[axis] * self.unit + (r if relative else self.offset[c])
        if bottom > r:
            raise ValueError(ERROR[f"R_LESS_THAN_{axis}_IN_CYCLE_IN_{name}_PLANE"])
        if mode in (82, 89) and "P" not in sticky:
            raise ValueError(ERROR[f"DWELL_TIME_P_WORD_MISSING_WITH_G{mode}"])
        if mode in (73, 83):
            if "Q" not in sticky:
                raise ValueError(ERROR[f"Q_WORD_MISSING_WITH_G{mode}"])
            delta = sticky["Q"] * self.unit
            if delta <= 0:
                raise ValueError(ERROR["NEGATIVE_OR_ZERO_Q_VALUE_USED"])
        repeats = words.get("L", 1)
        if repeats < 1 or int(repeats) != repeats:
            raise ValueError("Expected a positive integer cycle count")
        clear = max(sticky["initial"], r) if self.modal.get(10) == 98 else r
        moves = []
        pos = list(self.position)

        def move(m, z):
            if len(moves) >= 50000:
                raise Unsupported("Preview cycle limit reached")
            pos[c] = z
            self.actual = self.position = tuple(pos)
            moves.append((m, (moves[-1][1][-1] if moves else start, self.actual)))

        start = self.position
        if sticky["initial"] < r:
            move(0, r)
        for _ in range(int(repeats)):
            if "@" in words or "^" in words:
                pos[:2] = self.polar(pos, words, relative)
            for i in (a, b):
                if "XYZ"[i] in words:
                    pos[i] = finite(
                        words["XYZ"[i]] * self.unit + (pos[i] if relative else self.offset[i])
                    )
            move(0, pos[c])
            if pos[c] > r:
                move(0, r)
            if mode in (73, 83):
                depth = r - delta
                while depth > bottom:
                    move(1, depth)
                    if mode == 83:
                        move(0, r)
                    move(0, depth + 0.254)
                    depth -= delta
            move(1, bottom)
            if mode == 85:
                move(1, r)
            move(int(mode == 89), clear)
        return moves
