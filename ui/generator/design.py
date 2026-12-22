"""The drawing behind a generated type: a short list of slots, pockets and holes.

Lengths are mm. `along` runs down the door from the X line, `across` runs away from the machined
face for hinges and locks, or towards the lock edge for barrels, from the Z or Y line.
Those lines are where the door template starts the profile.
"""

from dataclasses import asdict, dataclass, field, fields, replace
import math
import re

SHAPES = ("slot", "pocket", "hole")
THROUGH = 1.0  # how far a through cut goes past the back of the door


@dataclass
class Cut:
    name: str
    shape: str = "slot"
    length: float = 100.0
    width: float = 20.0
    radius: float = 8.0
    depth: float = 10.0
    through: bool = False
    drill: bool = False
    inside: str = ""  # name of the earlier cut it is centred on
    along: float = 0.0
    across: float = 0.0
    from_top: bool = True  # `along` is the top end, not the middle
    from_edge: bool = True  # `across` is the edge nearest the face, not the middle

    def size(self):
        return (self.length, self.length) if self.shape == "hole" else (self.length, self.width)

    def corner(self):
        length, width = self.size()
        half = min(length, width) / 2
        return min(self.radius, half) if self.shape == "pocket" else half


@dataclass
class Design:
    kind: str
    cuts: list = field(default_factory=list)
    tool: float = 15.0
    feed: float = 1500.0
    plunge: float = 500.0
    step: float = 5.0
    adjustable: bool = True  # sizes become fields of every profile

    def cut(self, name):
        return next((c for c in self.cuts if c.name == name), None)

    def center(self, cut):
        """Middle of a cut, measured from the start lines."""
        length, width = cut.size()
        host = self.cut(cut.inside) if cut.inside else None
        if host:
            a, b = self.center(host)
            return a + cut.along, b + cut.across
        return (
            cut.along + (length / 2 if cut.from_top else 0),
            cut.across + (width / 2 if cut.from_edge else 0),
        )

    def hosts(self, cut):
        """Cuts that `cut` can be centred on. Only earlier ones, so there is never a loop."""
        return self.cuts[: self.cuts.index(cut)]

    def free_name(self, name):
        base, n = name, 2
        while self.cut(name):
            name, n = f"{base} {n}", n + 1
        return name

    def rename(self, cut, name):
        name = re.sub(r"[^\w .-]", "", name).strip()[:30]
        if not name or name == cut.name:
            return
        old, cut.name = cut.name, ""
        cut.name = self.free_name(name)
        for other in self.cuts:
            if other.inside == old:
                other.inside = cut.name

    def detach(self, cut):
        """Give a centred cut its own position, without moving it."""
        a, b = self.center(cut)
        length, width = cut.size()
        cut.inside = ""
        cut.along = round(a - (length / 2 if cut.from_top else 0), 3)
        cut.across = round(b - (width / 2 if cut.from_edge else 0), 3)

    def remove(self, cut):
        for other in self.cuts:
            if other.inside == cut.name:
                self.detach(other)
        self.cuts.remove(cut)

    def move(self, cut, step):
        """Change the milling order. A cut never goes before the one it is centred on."""
        old = self.cuts.index(cut)
        new = max(0, min(len(self.cuts) - 1, old + step))
        self.cuts.insert(new, self.cuts.pop(old))
        for index, other in enumerate(self.cuts):
            if other.inside and self.cuts.index(self.cut(other.inside)) > index:
                self.detach(other)

    def errors(self):
        """(cut or None, message) for everything that would give wrong or refused G-code."""
        found = []
        if not self.cuts:
            found.append((None, "Add a slot, a pocket or a hole to start"))
        for value, name in (
            (self.tool, "tool diameter"), (self.feed, "cut feed"),
            (self.plunge, "plunge feed"), (self.step, "depth per pass"),
        ):
            if not math.isfinite(value) or value <= 0:
                found.append((None, f"The {name} must be more than 0"))
        for cut in self.cuts:
            length, width = cut.size()
            if min(length, width) + 1e-6 < self.tool:
                found.append((cut, f"{cut.name}: a {self.tool:g} mm tool does not fit in {min(length, width):g} mm"))
            if cut.shape == "slot" and length < width:
                found.append((cut, f"{cut.name}: a slot must be longer than it is wide"))
            if not cut.through and cut.depth <= 0:
                found.append((cut, f"{cut.name}: the depth must be more than 0"))
        return found

    def warnings(self, thickness=None, line=None):
        """Things worth a look. `line` is how far the Z line sits below the face, when known."""
        found = []
        for cut in self.cuts:
            if cut.shape == "pocket" and cut.radius + 1e-6 < self.tool / 2:
                found.append((cut, f"{cut.name}: corners come out at R{self.tool / 2:g}, the radius of the tool"))
            if self.kind != "barrel" and thickness and line is not None:
                b, half = self.center(cut)[1] + line, cut.size()[1] / 2
                if b - half < -1e-6:
                    found.append((cut, f"{cut.name}: cuts out through the door face"))
                if b + half > thickness + 1e-6:
                    found.append((cut, f"{cut.name}: cuts out through the back of the door"))
        return found

    def to_dict(self):
        return {"version": 1, **asdict(self)}

    @classmethod
    def from_dict(cls, data):
        """Read a saved drawing. Raises ValueError when it is not one."""
        try:
            known = {f.name for f in fields(Cut)}
            cuts = [Cut(**{k: v for k, v in c.items() if k in known}) for c in data["cuts"]]
            own = {f.name for f in fields(cls)} - {"cuts"}
            design = cls(cuts=cuts, **{k: v for k, v in data.items() if k in own})
            for cut in cuts:
                numbers = (cut.length, cut.width, cut.radius, cut.depth, cut.along, cut.across)
                if cut.shape not in SHAPES or not all(math.isfinite(n) for n in numbers):
                    raise ValueError("Unknown cut in the drawing")
                if cut.inside and cut.inside not in [c.name for c in design.hosts(cut)]:
                    cut.inside = ""
        except (AttributeError, KeyError, TypeError) as exc:
            raise ValueError("Not a generator drawing") from exc
        return design

    def copy(self):
        return replace(self, cuts=[replace(c) for c in self.cuts])


def new_cut(design, shape):
    """A cut that fits the tool, centred in the first one when there already is one."""
    d = max(design.tool, 1)
    host = design.cuts[0].name if design.cuts else ""
    middle = bool(host) or design.kind != "hinge"
    sizes = {"slot": (6 * d, 1.4 * d), "pocket": (6 * d, 2 * d), "hole": (1.6 * d, 1.6 * d)}
    length, width = (round(v) for v in sizes[shape])
    return Cut(
        design.free_name(shape.capitalize()), shape, length, width, radius=round(d / 2 + 0.5, 1),
        through=design.kind == "barrel", inside=host,
        from_top=not middle, from_edge=not middle,
    )


def presets(kind):
    """Ready made drawings, sized like the example templates."""
    if kind == "hinge":
        return {
            "Concealed hinge": Design(kind, [
                Cut("Plate", length=111, width=23.5, depth=7),
                Cut("Body", length=77.5, width=23.5, depth=37, inside="Plate"),
            ]),
            "Leaf hinge": Design(kind, [
                Cut("Leaf", "pocket", length=100, width=30, radius=8, depth=3),
            ]),
        }
    if kind == "lock":
        return {
            "Mortise lock": Design(kind, [
                Cut("Faceplate", length=235, width=22, depth=3, along=-80, from_edge=False),
                Cut("Lock body", length=160, width=18, depth=83, drill=True, inside="Faceplate"),
            ], step=6),
            "Latch": Design(kind, [
                Cut("Faceplate", length=60, width=25, depth=3, from_top=False, from_edge=False),
                Cut("Latch hole", "hole", length=24, depth=70, inside="Faceplate"),
            ]),
        }
    middle = {"from_top": False, "from_edge": False, "through": True}
    return {
        "Handle and euro cylinder": Design(kind, [
            Cut("Handle", "hole", length=20, **middle),
            Cut("Cylinder", "hole", length=17.5, along=72, **middle),
            Cut("Cylinder body", length=22, width=10.5, along=83, **middle),
        ], tool=8, step=4),
        "Round barrel": Design(kind, [Cut("Barrel", "hole", length=30, **middle)], tool=8, step=4),
    }
