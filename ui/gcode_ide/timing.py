"""Machining time of each move, following the trajectory planner of LinuxCNC 2.9.

The limits come from the machine INI. Spindle start and hand tool changes are not counted.
"""

from dataclasses import replace
import math

from .motion import PLANES

# Shares of the acceleration limit the planner leaves for turning and for speeding up in curves.
TURNING, ALONG = math.sqrt(0.75), 0.5
# Largest share of the acceleration limit a corner may ask for and still be passed without slowing.
KINK = 0.1
REVERSAL = math.cos(math.radians(178))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def unit(v):
    length = math.sqrt(dot(v, v))
    return tuple(x / length for x in v)


class Segment:
    """A move with its speed limit, acceleration, and direction at both ends."""

    def __init__(self, move, machine):
        self.rapid = not move.mode
        self.arc = move.mode in (2, 3) and len(move.points) > 3
        self.tolerance = move.tolerance
        start, end = move.points[0], move.points[-1]
        across = tuple(b - a for a, b in zip(start, end))
        feed = move.feed / 60 if move.feed and move.mode else math.inf
        if self.arc:
            self.curve(move, across, machine)
        else:
            self.length = math.sqrt(dot(across, across))
            if self.length < 1e-6:
                return
            self.speed = self.length / slowest(across, machine.velocity)
            self.acceleration = self.length / slowest(across, machine.acceleration)
            self.head = self.tail = unit(across)
        self.speed = min(self.speed, feed, machine.max_velocity, self.length / machine.cycle)

    def curve(self, move, across, machine):
        u, v, w = PLANES[move.plane]
        flat = [(p[u], p[v]) for p in move.points[:200]]
        cx, cy, radius = circle(flat[0], flat[len(flat) // 3], flat[2 * len(flat) // 3])
        turn = -1 if move.mode == 2 else 1
        around = sum(math.hypot(b[u] - a[u], b[v] - a[v]) for a, b in zip(move.points, move.points[1:]))
        rise = across[w]
        self.length = math.hypot(around, rise)
        straight = slowest(across, machine.velocity)
        limit = min(machine.acceleration[u], machine.acceleration[v])
        flat_speed = min(machine.velocity[u], machine.velocity[v], math.sqrt(limit * TURNING * radius))
        self.speed = self.length / max(straight, around / flat_speed)
        self.acceleration = self.length / max(slowest(across, machine.acceleration), around / limit)
        effective = radius * (self.length / around) ** 2
        fastest = math.sqrt(TURNING * self.acceleration * effective)
        pull = min(self.speed, move.feed / 60 or math.inf) ** 2 / effective / self.acceleration
        self.speed = min(self.speed, fastest)
        self.along = math.sqrt(1 - pull**2) if pull < TURNING else ALONG

        def heading(point):
            out = [0.0] * 3
            out[u], out[v] = -turn * (point[v] - cy) / radius, turn * (point[u] - cx) / radius
            out[w] = rise / around
            return unit(out)

        self.head, self.tail = heading(move.points[0]), heading(move.points[-1])


def slowest(across, limits):
    return max(abs(d) / limit for d, limit in zip(across, limits))


def circle(a, b, c):
    """Centre and radius of the circle through three points."""
    bx, by, cx, cy = b[0] - a[0], b[1] - a[1], c[0] - a[0], c[1] - a[1]
    d = 2 * (bx * cy - by * cx)
    if abs(d) < 1e-12:
        return a[0], a[1], 1e6
    x = (cy * (bx * bx + by * by) - by * (cx * cx + cy * cy)) / d
    y = (bx * (cx * cx + cy * cy) - cx * (bx * bx + by * by)) / d
    return a[0] + x, a[1] + y, math.hypot(x, y)


def corner(a, b, machine):
    """How the planner passes from one move into the next.

    Returns the speed, the share left of both accelerations, the length the rounding cuts
    from each move and the seconds the rounding takes.
    """
    cosine = max(-1.0, min(1.0, dot(a.tail, b.head)))
    if a.tolerance < 0 or a.rapid != b.rapid or cosine < REVERSAL:
        return 0.0, 1.0, 0.0, 0.0
    top = min(a.speed * (1 if a.rapid else machine.override), b.speed * (1 if b.rapid else machine.override))
    jolt = top / machine.cycle + b.acceleration
    share = max(abs(p - q) * jolt / limit for p, q, limit in zip(a.tail, b.head, machine.acceleration))
    if a.arc or b.arc:
        share /= ALONG
    through = min(a.speed, b.speed)
    if share < KINK:
        return through, 1 - share, 0.0, 0.0
    slow = min(through, top * KINK / share)
    if a.arc or b.arc:
        # Curves rarely get a rounding, the planner overlaps both moves at half the acceleration.
        return slow, 0.5, 0.0, 0.0
    # The corner is rounded by a small arc that stays within the G64 tolerance.
    half = (math.pi - math.acos(cosine)) / 2
    reach = min(a.length, b.length) / 2
    tolerance = min(x.tolerance or x.length / 4 for x in (a, b))
    cut = min(reach, tolerance * math.cos(half) / (1 - math.sin(half)))
    limit = min(a.acceleration, b.acceleration)
    rounded = min(through, math.sqrt(TURNING * limit * cut * math.tan(half)))
    if slow > rounded:
        return slow, 1 - KINK, 0.0, 0.0
    radius = rounded**2 / (TURNING * limit)
    return rounded, 1.0, radius / math.tan(half), math.acos(cosine) * radius / rounded


def ride(length, start, end, speed, acceleration):
    """Seconds to cover a length, speeding up to the limit if there is room."""
    peak = min(speed, math.sqrt(acceleration * length + (start**2 + end**2) / 2))
    peak = max(peak, start, end)
    ramps = (2 * peak**2 - start**2 - end**2) / (2 * acceleration)
    return (2 * peak - start - end) / acceleration + max(0.0, length - ramps) / peak


def timed(moves, machine):
    """The same moves with their `seconds`, rests before them included."""
    seconds = [move.rest or 0.0 for move in moves]
    run = []

    def finish():
        if run:
            for (index, _), t in zip(run, plan([s for _, s in run], machine)):
                seconds[index] += t
            run.clear()

    for index, move in enumerate(moves):
        segment = Segment(move, machine)
        if move.rest is not None:
            finish()
        if segment.length >= 1e-6:
            run.append((index, segment))
    finish()
    return [replace(move, seconds=s) for move, s in zip(moves, seconds)]


def plan(segments, machine):
    still = (0.0, 1.0, 0.0, 0.0)
    joints = [still, *(corner(a, b, machine) for a, b in zip(segments, segments[1:])), still]
    speeds = [joint[0] for joint in joints]
    lengths, pace = [], []
    for s, before, after in zip(segments, joints, joints[1:]):
        lengths.append(max(0.0, s.length - before[2] - after[2]))
        pace.append(s.acceleration * min(before[1], after[1]) * (s.along if s.arc else 1))
    # The planner halves the acceleration of a move it may still have to blend into another.
    if segments[-1].tolerance >= 0:
        pace[-1] /= 2
    for i in range(len(segments) - 1, -1, -1):
        speeds[i] = min(speeds[i], math.sqrt(speeds[i + 1] ** 2 + 2 * pace[i] * lengths[i]))
    for i, length in enumerate(lengths):
        speeds[i + 1] = min(speeds[i + 1], math.sqrt(speeds[i] ** 2 + 2 * pace[i] * length))
    return [
        ride(lengths[i], speeds[i], speeds[i + 1], s.speed, pace[i])
        + (joints[i][3] + joints[i + 1][3]) / 2
        for i, s in enumerate(segments)
    ]


def clock(seconds):
    """Minutes and seconds, with hours once there are any."""
    minutes, rest = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{rest:02}" if hours else f"{minutes}:{rest:02}"
