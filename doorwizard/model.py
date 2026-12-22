"""Doors, hardware and machine as plain records that round-trip through JSON.

Lengths are millimetres. Hardware drawings use (u, v): u runs along the door height towards
the bottom, v runs away from the machined face on an edge, or away from the lock edge on the
face. Depth is always positive into the wood.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
import math
import re
import uuid


class ModelError(ValueError):
    """A value the user can fix, phrased for them."""


def new_id():
    return uuid.uuid4().hex[:10]


def number(value, label, low=None, high=None):
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ModelError(f"{label} needs a number") from None
    if not math.isfinite(result):
        raise ModelError(f"{label} needs a number")
    if low is not None and result < low:
        raise ModelError(f"{label} must be at least {low:g}")
    if high is not None and result > high:
        raise ModelError(f"{label} must be at most {high:g}")
    return result


def optional(value, label, low=None, high=None):
    return None if value in (None, "") else number(value, label, low, high)


def choice(value, label, allowed):
    if value not in allowed:
        raise ModelError(f"{label} must be one of {', '.join(allowed)}")
    return value


def comment(text):
    """Text that is safe inside a G-code comment on any controller."""
    text = str(text).replace("(", "[").replace(")", "]").replace(";", ",")
    text = text.encode("ascii", "replace").decode()
    # LinuxCNC runs comments that start with these words, so keep names from starting one.
    return re.sub(r"(?i)^\s*(msg|debug|print|log\w*|probe\w*|abort|py\w*)\s*,", r"\1 ", text).strip()


def known(cls, data):
    if not isinstance(data, dict):
        raise ModelError(f"Expected {cls.__name__.lower()} data")
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in data.items() if k in names}


SHAPES = ("slot", "pocket", "hole", "groove")
KINDS = ("hinge", "lock", "handle")


@dataclass
class Feature:
    """One cut. `side` is the edge the hardware sits on, or the face of the door."""

    id: str = field(default_factory=new_id)
    shape: str = "slot"
    name: str = ""
    side: str = "edge"
    u: float = 0
    v: float = 0
    length: float = 100
    width: float = 20
    radius: float = 8
    depth: float = 4
    through: bool = False
    open: bool = False
    entry: str = "layers"
    points: list = field(default_factory=list)
    closed: bool = False
    tool: str = ""

    @classmethod
    def load(cls, data):
        f = cls(**known(cls, data))
        tag = f.name or f.shape
        choice(f.shape, "Shape", SHAPES)
        choice(f.side, "Side", ("edge", "face"))
        choice(f.entry, "Entry", ("layers", "plunge"))
        f.u = number(f.u, f"{tag}: position along", -3000, 3000)
        f.v = number(f.v, f"{tag}: position across", -3000, 3000)
        f.length = number(f.length, f"{tag}: length", 0.5, 3000)
        f.width = number(f.width, f"{tag}: width", 0.5, 2000)
        f.radius = number(f.radius, f"{tag}: corner radius", 0, 1000)
        f.depth = number(f.depth, f"{tag}: depth", 0.05, 400)
        f.through, f.open, f.closed = bool(f.through), bool(f.open), bool(f.closed)
        if f.shape == "hole":
            f.length = f.width
        if f.shape == "groove":
            if not isinstance(f.points, list) or not 2 <= len(f.points) <= 200:
                raise ModelError(f"{tag}: a groove needs 2 to 200 points")
            try:
                f.points = [
                    [number(u, f"{tag}: point", -3000, 3000), number(v, f"{tag}: point", -3000, 3000)]
                    for u, v in f.points
                ]
            except (TypeError, ValueError) as exc:
                raise ModelError(str(exc) or f"{tag}: check the points") from None
            if any(a == b for a, b in zip(f.points, f.points[1:])):
                raise ModelError(f"{tag}: remove the repeated point")
        else:
            f.points = []
        return f


@dataclass
class Hardware:
    """A hinge, lock or handle, drawn as features or carried over as a G-code macro.

    `datum` is the u of the point that door positions are measured to. `ref` says whether v = 0
    sits on the middle of the edge or on the machined face. `offset` shifts a macro across the
    edge, since its G-code has no drawing to move.
    """

    id: str = field(default_factory=new_id)
    kind: str = "hinge"
    name: str = "New hinge"
    notes: str = ""
    ref: str = "center"
    datum: float = 0
    backset: float = 50
    offset: float = 0
    features: list = field(default_factory=list)
    gcode: str = ""
    params: dict = field(default_factory=dict)

    @classmethod
    def load(cls, data):
        h = cls(**known(cls, data))
        h.name = str(h.name).strip()[:80]
        if not h.name:
            raise ModelError("Give the hardware a name")
        choice(h.kind, "Kind", KINDS)
        choice(h.ref, "Reference", ("center", "face"))
        h.datum = number(h.datum, "Measuring point", -3000, 3000)
        h.backset = number(h.backset, "Backset", 0, 2000)
        h.offset = number(h.offset, "Offset", -500, 500)
        h.features = [Feature.load(f) for f in h.features]
        h.gcode = str(h.gcode or "")
        if not isinstance(h.params, dict):
            raise ModelError("Macro values must be a list of names and values")
        h.params = {str(k): str(v) for k, v in h.params.items()}
        for f in h.features:
            if h.kind == "handle":
                f.side = "face"
            elif h.kind == "hinge":
                f.side = "edge"
        return h

    @property
    def macro(self):
        return bool(self.gcode.strip())

    def side(self, feature_side):
        return "face" if feature_side == "face" or self.kind == "handle" else self.kind


@dataclass
class Tool:
    id: str = field(default_factory=new_id)
    name: str = "End mill"
    side: str = "hinge"
    number: int = 1
    diameter: float = 15
    spindle: int = 0
    rpm: float = 3000
    feed: float = 1500
    plunge: float = 1000
    step: float = 5
    stepover: float = 45
    reach: float = 50

    @classmethod
    def load(cls, data):
        t = cls(**known(cls, data))
        t.name = str(t.name).strip()[:60] or "Tool"
        tag = f"T{t.number}"
        choice(t.side, f"{tag}: side", ("hinge", "lock", "face"))
        t.number = int(number(t.number, "Tool number", 1, 99))
        t.diameter = number(t.diameter, f"{tag}: diameter", 0.5, 200)
        t.spindle = int(number(t.spindle, f"{tag}: spindle", 0, 7))
        t.rpm = number(t.rpm, f"{tag}: speed", 1, 60000)
        t.feed = number(t.feed, f"{tag}: feed", 1, 60000)
        t.plunge = number(t.plunge, f"{tag}: plunge feed", 1, 60000)
        t.step = number(t.step, f"{tag}: depth per pass", 0.1, 200)
        t.stepover = number(t.stepover, f"{tag}: stepover", 5, 90)
        t.reach = number(t.reach, f"{tag}: reach", 1, 500)
        return t


@dataclass
class Hand:
    offset: str = "G54"
    direction: int = 1

    @classmethod
    def load(cls, data):
        h = cls(**known(cls, data))
        choice(h.offset, "Work offset", OFFSETS)
        h.direction = -1 if number(h.direction, "X direction") < 0 else 1
        return h


OFFSETS = ("G54", "G55", "G56", "G57", "G58", "G59", "G59.1", "G59.2", "G59.3")


@dataclass
class Machine:
    name: str = "Door router"
    right: Hand = field(default_factory=lambda: Hand("G54", 1))
    left: Hand = field(default_factory=lambda: Hand("G55", -1))
    zero: str = "table"
    spindles: int = 3
    clearance: float = 20
    hop: float = 5
    overcut: float = 0
    safe: str = "G53 G0 Z0"
    start: str = ""
    end: str = "G53 G0 X0 Y0"
    tool_change: float = 15
    rapid: float = 15000
    tools: list = field(default_factory=list)
    # Hinge and lock placement rules, in mm from the top or bottom of the door.
    hinge_first: float = 150
    hinge_last: float = 1800
    hinge_bottom: float = 200
    lock_height: float | None = None
    output: str = "~/CNC/Output"
    extension: str = "ngc"
    confirmed: bool = False

    @classmethod
    def load(cls, data):
        data = known(cls, data)
        m = cls(**{k: v for k, v in data.items() if k not in ("right", "left", "tools")})
        m.right = Hand.load(data.get("right", {}))
        m.left = Hand.load(data.get("left", {"offset": "G55", "direction": -1}))
        m.tools = [Tool.load(t) for t in data.get("tools", [])]
        numbers = [t.number for t in m.tools]
        for n in numbers:
            if numbers.count(n) > 1:
                raise ModelError(f"T{n} is listed twice. Give each tool its own number")
        choice(m.zero, "Z zero", ("table", "top"))
        m.spindles = int(number(m.spindles, "Spindle count", 1, 8))
        for t in m.tools:
            if t.spindle >= m.spindles:
                raise ModelError(f"T{t.number} uses spindle ${t.spindle}, but the machine has {m.spindles}")
        m.clearance = number(m.clearance, "Clearance", 1, 300)
        m.hop = number(m.hop, "Hop height", 0.5, 100)
        m.overcut = number(m.overcut, "Through overcut", 0, 20)
        m.tool_change = number(m.tool_change, "Tool change time", 0, 600)
        m.rapid = number(m.rapid, "Rapid speed", 100, 200000)
        m.hinge_first = number(m.hinge_first, "First hinge", 0, 3000)
        m.hinge_last = number(m.hinge_last, "Last hinge", 0, 5000)
        m.hinge_bottom = number(m.hinge_bottom, "Last hinge from bottom", 0, 3000)
        m.lock_height = optional(m.lock_height, "Lock height", 0, 3000)
        m.safe, m.start, m.end = (str(x or "").strip() for x in (m.safe, m.start, m.end))
        if not m.safe:
            raise ModelError("The safe height move cannot be empty")
        m.extension = re.sub(r"\W", "", str(m.extension)) or "ngc"
        m.output = str(m.output).strip() or "~/CNC/Output"
        return m

    def tool_for(self, side, wanted=""):
        options = [t for t in self.tools if t.side == side]
        for t in options:
            if t.id == wanted:
                return t
        return options[0] if options else None


@dataclass
class Door:
    """One door of a job. None in a position means: follow the machine's placement rules."""

    id: str = field(default_factory=new_id)
    ref: str = ""
    height: float = 2100
    width: float = 900
    thickness: float = 40
    hand: str = "right"
    qty: int = 1
    hinge: str = ""
    hinge_count: int = 3
    hinge_positions: list | None = None
    hinge_offset: float | None = None
    lock: str = ""
    lock_height: float | None = None
    lock_offset: float | None = None
    handle: str = ""
    handle_height: float | None = None
    backset: float | None = None
    order: list = field(default_factory=list)
    done: bool = False

    @classmethod
    def load(cls, data):
        d = cls(**known(cls, data))
        d.ref = str(d.ref or "").strip()[:40]
        d.height = number(d.height, "Door height", 300, 4000)
        d.width = number(d.width, "Door width", 100, 2500)
        d.thickness = number(d.thickness, "Door thickness", 10, 200)
        choice(d.hand, "Hand", ("right", "left"))
        d.qty = int(number(d.qty, "Quantity", 1, 9999))
        d.hinge_count = int(number(d.hinge_count, "Hinge count", 0, 10))
        if d.hinge_positions is not None:
            if not isinstance(d.hinge_positions, list) or len(d.hinge_positions) > 10:
                raise ModelError("A door takes up to 10 hinges")
            d.hinge_positions = [
                number(p, f"Hinge {i}", 0, 4000) for i, p in enumerate(d.hinge_positions, 1)
            ]
            d.hinge_count = len(d.hinge_positions)
        d.hinge_offset = optional(d.hinge_offset, "Hinge distance from face", -200, 200)
        d.lock_height = optional(d.lock_height, "Lock height", 0, 4000)
        d.lock_offset = optional(d.lock_offset, "Lock distance from face", -200, 200)
        d.handle_height = optional(d.handle_height, "Barrel height", 0, 4000)
        d.backset = optional(d.backset, "Backset", 0, 2500)
        d.order = [str(k) for k in (d.order or [])]
        d.done = bool(d.done)
        return d


@dataclass
class Job:
    id: str = field(default_factory=new_id)
    name: str = "New job"
    doors: list = field(default_factory=list)
    # Export a right and a left program for every door, whatever its own hand is.
    both: bool = False

    @classmethod
    def load(cls, data):
        j = cls(**known(cls, data))
        j.name = str(j.name).strip()[:80] or "New job"
        j.doors = [Door.load(d) for d in j.doors]
        j.both = bool(j.both)
        return j


def dump(record):
    return asdict(record)


def size(value):
    """Shortest text for a length, for names and messages."""
    return f"{value:.2f}".rstrip("0").rstrip(".")
