"""The drawing behind a generated type: a short list of slots, pockets and holes.

Lengths are mm. `along` runs down the door from the X line, `across` runs away from the machined
face for hinges and locks, or towards the lock edge for barrels, from the Z or Y line.
Those lines are where the door template starts the profile.

A size is a fixed number, or the default of a variable that every profile can change. `names`
holds the variable of each such size, so {"length": "L1"} with a length of 111 becomes `{L1:111}`.
Sizes with the same variable always have the same value.
"""

from dataclasses import asdict, dataclass, field, fields, replace
import math
import re

SHAPES = ("slot", "pocket", "hole")
SIZES = ("length", "width", "radius", "depth", "along", "across")
POSITIONS = ("along", "across")
EXTRAS = ("feed", "plunge", "step", "tool")
SPEEDS = ("feed", "plunge")
THROUGH = 1.0  # how far a through cut goes past the back of the door


def parse_size(text):
    """(variable, value) typed in a size box: `111`, `L1:111`, `{L1:111}` or just `L1`.

    The variable is "" for a fixed size, and the value is None when only a variable was typed.
    Raises ValueError with the reason when it is none of these.
    """
    text = text.replace("mm/min", "").replace("mm", "").strip().strip("{}").strip()
    amount = r"[-+]?(?:\d+(?:[.,]\d*)?|[.,]\d+)"
    if re.fullmatch(amount, text):
        return "", float(text.replace(",", "."))
    match = re.fullmatch(rf"([Ll]\d+)(?:\s*[:=\s]\s*({amount}))?", text) or re.fullmatch(
        rf"([^\W\d_][\w .-]*?)\s*(?:[:=]\s*({amount}))?", text)
    if not match:
        raise ValueError("Type a size like 111, or a variable with its default like L1:111")
    name, value = match.groups()
    if re.fullmatch(r"l\d+", name):
        name = name.upper()
    return name, float(value.replace(",", ".")) if value else None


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
    names: dict = field(default_factory=dict)

    def keys(self):
        """The sizes this shape really has."""
        unused = {"slot": ("radius",), "hole": ("width", "radius")}.get(self.shape, ())
        return [k for k in SIZES if k not in unused and not (k == "depth" and self.through)]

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
    names: dict = field(default_factory=dict)

    def cut(self, name):
        return next((c for c in self.cuts if c.name == name), None)

    def sizes(self):
        """(owner, key) of every size in the drawing."""
        return [(c, k) for c in self.cuts for k in c.keys()] + [(self, k) for k in EXTRAS]

    def users(self, name):
        return [(o, k) for o, k in self.sizes() if o.names.get(k) == name]

    def next_name(self):
        used = {o.names.get(k) for o, k in self.sizes()}
        return next(f"L{n}" for n in range(1, len(used) + 2) if f"L{n}" not in used)

    def set(self, owner, key, value):
        """Change a value, and with it every size that shares its variable."""
        name = owner.names.get(key)
        together = self.users(name) if name else [(owner, key)]
        if len(together) > 1 and any(k not in POSITIONS for _, k in together):
            value = max(value, 0.1)
        for other, k in together:
            setattr(other, k, value)

    def bind(self, owner, key, name, value=None):
        """Give a size its variable, or fix it when `name` is empty.

        Without a value it takes the one the variable already has. Raises ValueError when the
        variable cannot be shared.
        """
        others = [(o, k) for o, k in self.users(name) if (o, k) != (owner, key)] if name else []
        if any((k in SPEEDS) != (key in SPEEDS) for _, k in others):
            raise ValueError(f"{name} cannot be a size and a speed at once, use another variable")
        if value is None:
            value = getattr(others[0][0], others[0][1]) if others else getattr(owner, key)
        together = others + [(owner, key)]
        if value < 0 and any(k not in POSITIONS for _, k in together):
            raise ValueError(f"{name or 'This size'} must be more than 0")
        owner.names.pop(key, None)
        if name:
            owner.names[key] = name
        for other, k in together:
            setattr(other, k, value)

    def free_all(self):
        """Give every size of the cuts a variable of its own, except the ones that have one."""
        for cut in self.cuts:
            for key in cut.keys():
                if key not in cut.names and (key not in POSITIONS or getattr(cut, key)):
                    cut.names[key] = self.next_name()

    def fix_all(self):
        for owner in (self, *self.cuts):
            owner.names.clear()

    def shift(self, cut, key, value):
        """Move one cut. A position shared with other sizes becomes its own, so they stay."""
        if len(self.users(cut.names.get(key, ""))) > 1:
            del cut.names[key]
        setattr(cut, key, round(value, 3))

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
        self.shift(cut, "along", a - (length / 2 if cut.from_top else 0))
        self.shift(cut, "across", b - (width / 2 if cut.from_edge else 0))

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
        return {"version": 2, **asdict(self)}

    @classmethod
    def from_dict(cls, data):
        """Read a saved drawing. Raises ValueError when it is not one."""
        try:
            known = {f.name for f in fields(Cut)}
            cuts = [Cut(**{k: v for k, v in c.items() if k in known}) for c in data["cuts"]]
            own = {f.name for f in fields(cls)} - {"cuts"}
            design = cls(cuts=cuts, **{k: v for k, v in data.items() if k in own})
            if data.get("version", 1) < 2 and data.get("adjustable", True):
                design._name_like_version_1()
            for owner in (design, *cuts):
                for name in owner.names.values():
                    if not name or re.search(r"[{}:$]", name):
                        raise ValueError("Unknown variable in the drawing")
            for cut in cuts:
                numbers = (cut.length, cut.width, cut.radius, cut.depth, cut.along, cut.across)
                if cut.shape not in SHAPES or not all(math.isfinite(n) for n in numbers):
                    raise ValueError("Unknown cut in the drawing")
                if cut.inside and cut.inside not in [c.name for c in design.hosts(cut)]:
                    cut.inside = ""
        except (AttributeError, KeyError, TypeError) as exc:
            raise ValueError("Not a generator drawing") from exc
        return design

    def _name_like_version_1(self):
        """Version 1 named every size after its cut, and saved profiles use those names."""
        words = {"radius": "corner radius", "feed": "cut feed", "plunge": "plunge feed",
                 "step": "depth per pass", "tool": "tool diameter"}
        for owner, key in self.sizes():
            if owner is self:
                self.names[key] = words[key]
            elif key not in POSITIONS or getattr(owner, key):
                word = "diameter" if owner.shape == "hole" and key == "length" else words.get(key, key)
                owner.names[key] = f"{owner.name} {word}"

    def copy(self):
        cuts = [replace(c, names=dict(c.names)) for c in self.cuts]
        return replace(self, cuts=cuts, names=dict(self.names))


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
    """Ready made drawings, sized like the example templates, with a variable for each size."""
    found = _drawings(kind)
    for design in found.values():
        design.free_all()
    return found


def _drawings(kind):
    if kind == "hinge":
        return {
            "Concealed hinge": Design(kind, [
                Cut("Plate", length=111, width=23.5, depth=7, names={"width": "L2"}),
                Cut("Body", length=77.5, width=23.5, depth=37, inside="Plate", names={"width": "L2"}),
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
