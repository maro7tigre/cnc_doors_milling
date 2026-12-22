"""Toolpaths for one feature, in side coordinates.

(a, b) lie in the surface being cut and d is the depth into it, negative above the wood.
Slots, pockets and round holes are all rounded rectangles, so one ring clearing routine
covers them: shrink the outline towards its middle, then cut the rings from the inside out.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

from .model import ModelError, size

EPS = 1e-6
# Steepest ramp into the wood, as depth per length of path. About 6 degrees.
RAMP = 0.105


@dataclass(frozen=True)
class Shape:
    """Rounded rectangle: centre, half sizes and corner radius."""

    a: float
    b: float
    ha: float
    hb: float
    r: float

    def inset(self, by):
        return Shape(self.a, self.b, self.ha - by, self.hb - by, max(self.r - by, 0))

    def distance(self, a, b):
        """Signed distance to the outline, negative inside."""
        qa = abs(a - self.a) - self.ha + self.r
        qb = abs(b - self.b) - self.hb + self.r
        return math.hypot(max(qa, 0), max(qb, 0)) + min(max(qa, qb), 0) - self.r

    def bounds(self):
        return (self.a - self.ha, self.a + self.ha, self.b - self.hb, self.b + self.hb)


@dataclass(frozen=True)
class Track:
    """Groove centre line with the cutter's radius."""

    points: tuple
    radius: float

    def distance(self, a, b):
        best = math.inf
        for (a0, b0), (a1, b1) in zip(self.points, self.points[1:]):
            da, db = a1 - a0, b1 - b0
            t = max(0, min(1, ((a - a0) * da + (b - b0) * db) / (da * da + db * db)))
            best = min(best, math.hypot(a - a0 - t * da, b - b0 - t * db))
        return best - self.radius

    def bounds(self):
        r = self.radius
        aa, bb = zip(*self.points)
        return min(aa) - r, max(aa) + r, min(bb) - r, max(bb) + r


@dataclass
class Cut:
    """A feature placed on a side of the door, ready to be cut with one tool."""

    feature: object
    region: object
    top: float
    depth: float
    tool: object


@dataclass(frozen=True)
class Step:
    """One move to `end`. Arcs carry their centre and direction in (a, b)."""

    rapid: bool
    end: tuple
    center: tuple | None = None
    ccw: bool = False
    feed: float = 0


def region(feature, a0, b0, tool, limit_open=True):
    """Outline of a feature once its drawing origin sits at (a0, b0)."""
    a, b = a0 + feature.u, b0 + feature.v
    radius = tool.diameter / 2
    if feature.shape == "groove":
        points = [(a0 + u, b0 + v) for u, v in feature.points]
        if feature.closed and points[0] != points[-1]:
            points.append(points[0])
        return Track(tuple(points), radius)
    ha, hb = feature.length / 2, feature.width / 2
    if feature.shape == "pocket":
        r = min(max(feature.radius, radius), ha, hb)
    else:
        r = min(ha, hb)
    if feature.open and limit_open:
        # Run the pocket out over the machined face, far enough to leave no corner behind.
        low, high = min(b - hb, -(r + 1)), b + hb
        b, hb = (low + high) / 2, (high - low) / 2
    return Shape(a, b, ha, hb, r)


def ring(shape):
    """Closed outline as (end, centre, ccw) pieces, from the middle of the high-b side."""
    a, b, ha, hb, r = shape.a, shape.b, shape.ha, shape.hb, shape.r
    r = min(r, ha, hb)
    corners = [(-1, 1), (-1, -1), (1, -1), (1, 1)]
    pieces = []
    here = (a, b + hb)

    def to(end, center=None):
        nonlocal here
        if math.dist(here, end) > EPS:
            pieces.append((end, center, True))
            here = end

    start = here
    for i, (sa, sb) in enumerate(corners):
        ca, cb = a + sa * (ha - r), b + sb * (hb - r)
        before, after = ((ca, cb + sb * r), (ca + sa * r, cb))
        if i % 2:
            before, after = after, before
        to(before)
        if r > EPS:
            to(after, (ca, cb))
    to(start)
    return start, pieces


def reverse(start, pieces):
    ends = [start] + [p[0] for p in pieces]
    flipped = [
        (ends[i], pieces[i][1], not pieces[i][2]) for i in range(len(pieces) - 1, -1, -1)
    ]
    return ends[-1], flipped


def piece_length(here, piece):
    end, center, ccw = piece
    if center is None:
        return math.dist(here, end)
    r = math.dist(here, center)
    a0 = math.atan2(here[1] - center[1], here[0] - center[0])
    a1 = math.atan2(end[1] - center[1], end[0] - center[0])
    return r * ((a1 - a0 if ccw else a0 - a1) % math.tau)


def levels(top, depth, step):
    count = max(1, math.ceil((depth - top) / step - EPS))
    return [top + (depth - top) * i / count for i in range(1, count + 1)]


class Path:
    def __init__(self, tool, hop):
        self.tool = tool
        self.hop = hop
        self.steps = []
        self.at = (0.0, 0.0, 0.0)

    def add(self, rapid, end, feed=0.0, center=None, ccw=False):
        end = tuple(round(v, 6) for v in end)
        if self.steps and math.dist(self.at, end) < EPS:
            return
        self.steps.append(Step(rapid, end, center, ccw, feed))
        self.at = end

    def approach(self, point, top):
        self.add(True, (*point, -self.hop))
        # Rapid stays above the original surface. Anything lower goes at cutting feed.
        self.add(True, (*point, -min(2.0, self.hop)))
        if top > 0:
            self.add(False, (*point, top), self.tool.feed)

    def lift(self):
        self.add(True, (self.at[0], self.at[1], -self.hop))

    def follow(self, pieces, depth, feed):
        for end, center, ccw in pieces:
            self.add(False, (*end, depth), feed, center, ccw)

    def ramp(self, start, pieces, top, depth):
        """Wind down along a closed path instead of plunging.

        RAMP keeps the vertical part of the motion far below any plunge feed.
        """
        lengths, here = [], start
        for piece in pieces:
            lengths.append(piece_length(here, piece))
            here = piece[0]
        total = sum(lengths)
        if total < 2:
            self.add(False, (*start, depth), self.tool.plunge)
            return
        laps = max(1, math.ceil((depth - top) / (total * RAMP)))
        done = 0.0
        for _ in range(laps):
            for piece, length in zip(pieces, lengths):
                done += length
                d = top + (depth - top) * done / (total * laps)
                self.add(False, (*piece[0], d), self.tool.feed, piece[1], piece[2])

    def peck(self, point, top, depth, step):
        """Plunge in steps, clearing chips above the surface between them."""
        self.approach(point, 0)
        previous = 0.0
        if top > 0:
            self.add(False, (*point, top), self.tool.feed)
            previous = top
        for d in levels(top, depth, step):
            if previous > top:
                self.add(True, (*point, -min(2.0, self.hop)))
                self.add(True, (*point, previous - 1 if previous > 1 else 0))
            self.add(False, (*point, d), self.tool.plunge)
            previous = d
        self.lift()


def fits(cut):
    tool, shape = cut.tool, cut.region
    if isinstance(shape, Track):
        return True
    return min(shape.ha, shape.hb) * 2 >= tool.diameter - 1e-3


def toolpath(cut, ccw, hop):
    """Steps for one cut. `ccw` is the climb cutting direction as seen in (a, b)."""
    tool, shape = cut.tool, cut.region
    name = cut.feature.name or cut.feature.shape.capitalize()
    path = Path(tool, hop)
    radius = tool.diameter / 2
    if isinstance(shape, Track):
        return groove(cut, path)
    if not fits(cut):
        narrow = 2 * min(shape.ha, shape.hb)
        raise ModelError(
            f"{name} is {size(narrow)} mm wide, but T{tool.number} is {size(tool.diameter)} mm. "
            "Pick a smaller tool or widen the cut"
        )
    half = min(shape.ha, shape.hb)
    gap = max(half - radius, 0)
    core = Shape(shape.a, shape.b, shape.ha - half, shape.hb - half, 0)
    long = max(core.ha, core.hb)
    count = math.ceil(gap / (tool.diameter * tool.stepover / 100) - EPS) if gap > EPS else 0
    rings = [shape.inset(half - gap * i / count) for i in range(1, count + 1)]
    if long < 0.005 and not rings:
        path.peck((shape.a, shape.b), cut.top, cut.depth, tool.step)
        return path.steps
    # A ring this close to the middle clears everything inside it, so nothing smaller is needed.
    covered = [i for i, r in enumerate(rings) if min(r.ha, r.hb) <= radius * 0.95]
    first = covered[-1] if covered else -1
    inner, outer = (ring(rings[first]), rings[first + 1 :]) if first >= 0 else (ring(core), rings)
    if cut.feature.entry == "plunge" and long >= 0.5:
        spots = max(1, math.ceil(2 * long / (tool.diameter * 0.7)))
        for i in range(spots + 1):
            shift = -long + 2 * long * i / spots
            point = (
                (shape.a + shift, shape.b) if core.ha >= core.hb else (shape.a, shape.b + shift)
            )
            path.peck(point, cut.top, cut.depth, tool.diameter)
    outlines = [ring(r) for r in outer]
    if not ccw:
        inner, outlines = reverse(*inner), [reverse(*o) for o in outlines]
    path.approach(inner[0], cut.top)
    top = cut.top
    for depth in levels(cut.top, cut.depth, tool.step):
        if outlines:
            path.add(False, (*inner[0], top), tool.feed)
        path.ramp(*inner, top, depth)
        # A lone ring keeps winding down and only needs one flat lap at the bottom.
        if outlines or depth > cut.depth - EPS:
            path.follow(inner[1], depth, tool.feed)
        for start, pieces in outlines:
            path.add(False, (*start, depth), tool.feed)
            path.follow(pieces, depth, tool.feed)
        top = depth
        if outlines and depth < cut.depth - EPS:
            path.add(False, (*inner[0], depth), tool.feed)
    if rings:
        # Step off the wall before lifting out, so the tool leaves no mark on it.
        a, b, d = path.at
        path.add(False, (a, b - min(0.5, gap / 2), d), tool.feed)
    path.lift()
    return path.steps


def groove(cut, path):
    points = list(cut.region.points)
    if not cut.feature.closed:
        points += points[-2::-1]
    start, pieces = points[0], [(p, None, True) for p in points[1:]]
    path.approach(start, cut.top)
    top = cut.top
    for depth in levels(cut.top, cut.depth, cut.tool.step):
        path.ramp(start, pieces, top, depth)
        path.follow(pieces, depth, cut.tool.feed)
        top = depth
    path.lift()
    return path.steps


def floor_above(shape, earlier):
    """Depth already cleared everywhere under `shape` by one earlier cut."""
    if isinstance(shape, Track):
        samples = [
            (p[0] + shape.radius * math.cos(t), p[1] + shape.radius * math.sin(t))
            for p in shape.points
            for t in [i * math.pi / 8 for i in range(16)]
        ]
    else:
        start, pieces = ring(shape)
        samples = [start]
        here = start
        for piece in pieces:
            samples.extend(points_on(here, piece, 8))
            here = piece[0]
    best = 0.0
    for cut in earlier:
        if isinstance(cut.region, Shape) and all(
            cut.region.distance(a, b) < 1e-3 for a, b in samples
        ):
            best = max(best, cut.depth)
    return best


def points_on(here, piece, count):
    end, center, ccw = piece
    if center is None:
        return [
            tuple(h + (e - h) * i / count for h, e in zip(here, end)) for i in range(1, count + 1)
        ]
    r = math.dist(here, center)
    a0 = math.atan2(here[1] - center[1], here[0] - center[0])
    sweep = piece_length(here, piece) / r * (1 if ccw else -1)
    return [
        (center[0] + r * math.cos(a0 + sweep * i / count), center[1] + r * math.sin(a0 + sweep * i / count))
        for i in range(1, count + 1)
    ]
