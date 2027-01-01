"""Read a session-only snapshot of supported LinuxCNC settings, never the live INI."""

from dataclasses import dataclass
import math
from pathlib import Path
import re

AXES = "XYZABCUVW"
ACTIVE = re.compile(
    r"[(;](?:py,|pyrun,|pyreload|log(?:open|append)?,)|o<[^>]*(?:/|\.\.)|#<_(?:hal|ini)\["
)


def blocked(raw):
    return "\0" in raw or ACTIVE.search("".join(raw.lower().split()))


@dataclass(frozen=True)
class MachineConfig:
    name: str = ""
    axes: str = "XYZ"
    spindles: int = 3
    units: str = "mm"
    startup: str = ""
    tools: tuple = ()
    limits: tuple = ()
    subs: tuple = ()
    # Motion of the SCM door machine, from its scm_cnc.ini. In mm and seconds.
    velocity: tuple = (380, 450, 320)
    acceleration: tuple = (350, 350, 180)
    max_velocity: float = 450
    override: float = 1.2
    cycle: float = 0.004
    tolerance: float = 0.025

    def ini(self):
        return (
            f"[TRAJ]\nSPINDLES = {self.spindles}\nCOORDINATES = {self.axes}\n"
            f"LINEAR_UNITS = {self.units}\n[RS274NGC]\nPARAMETER_FILE = sim.var\n"
            "SUBROUTINE_PATH = ./subs\n"
        )


DEFAULT = MachineConfig()
current = DEFAULT


def read_text(path, limit=1048576):
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f"Missing or oversized preview file {path.name}")
    return path.read_text(encoding="utf-8-sig")


def tool_rows(path):
    # Rebuild plain numeric rows. No commands, paths or database hooks are passed through.
    rows = []
    for line in read_text(path).splitlines():
        row = line.split(";")[0].strip().upper()
        if not row:
            continue
        if not re.fullmatch(r"(?:[TPXYZABCUVWDIJQ][+-]?(?:\d*\.)?\d+\s*)+", row):
            raise ValueError(f"Unsupported tool entry {row[:50]}")
        fields = dict(re.findall(r"([A-Z])([^A-Z\s]+)", row))
        if not {"T", "P"} <= fields.keys() or len(rows) >= 999:
            raise ValueError("Expected T and P in each tool row, up to 999 tools")
        values = (
            int(fields["T"]),
            *(float(fields.get(k, 0)) for k in AXES + "DIJ"),
            int(fields.get("Q", 0)),
        )
        if not all(math.isfinite(v) and abs(v) < 1e8 for v in values):
            raise ValueError("Invalid tool data")
        rows.append(values)
    if not rows:
        raise ValueError("Empty tool table")
    return tuple(rows)


def start_tolerance(startup, scale):
    """Corner tolerance in mm that the startup code sets, -1 when it asks for exact stops."""
    words = "".join(startup.upper().split())
    if re.search(r"G0*61(?!\d)", words):
        return -1
    given = re.search(r"G0*64.*?P(\d*\.?\d+)", words)
    return float(given[1]) * (25.4 if "G20" in words else scale if "G21" not in words else 1) if given else 0


def load(path):
    path = Path(path)
    section = ""
    data = {}
    for raw in read_text(path).splitlines():
        line = re.split("[;#]", raw, 1)[0].strip()
        if line.startswith("["):
            section = line.strip("[]").upper()
        elif "=" in line:
            key, value = line.split("=", 1)
            data[section, key.strip().upper()] = value.strip()

    def field(section, key, default=""):
        return data.get((section, key), default)

    axes = "".join(field("TRAJ", "COORDINATES", "XYZ").upper().split())
    units = field("TRAJ", "LINEAR_UNITS", "mm").lower()
    spindles = int(field("TRAJ", "SPINDLES", "1"))
    if not axes or set(axes) - set(AXES) or len(axes) > 9 or not 1 <= spindles <= 8:
        raise ValueError("Check TRAJ coordinates and spindle count")
    if units not in ("mm", "inch", "in"):
        raise ValueError("Only mm and inch machine units are supported")
    scale = 1 if units == "mm" else 25.4
    limits = []
    for i, a in enumerate("XYZ"):
        for key in ("MIN_LIMIT", "MAX_LIMIT"):
            val = field("AXIS_" + a, key)
            if val:
                number = float(val) * scale
                if not math.isfinite(number):
                    raise ValueError("Invalid axis limit")
                limits.append((i, key, number))
    def positive(section, key, default, factor=1):
        number = float(field(section, key, "0")) * factor
        return number if math.isfinite(number) and number > 0 else default

    def motion(key, defaults):
        return tuple(
            positive("AXIS_" + a, key, positive(f"JOINT_{i}", key, default, scale), scale)
            for i, (a, default) in enumerate(zip("XYZ", defaults))
        )

    startup = field("RS274NGC", "RS274NGC_STARTUP_CODE")
    if blocked(startup) or not re.fullmatch(r"[a-zA-Z0-9.+\-\s]*", startup):
        raise ValueError("Only plain startup words with numeric values are supported")
    table = field("EMCIO", "TOOL_TABLE")
    if field("EMCIO", "RANDOM_TOOLCHANGER", "0") != "0" or field("EMCIO", "DB_PROGRAM"):
        raise ValueError("Random changers and external tool databases require a controller")
    tools = tool_rows(path.parent / Path(table).expanduser()) if table else ()
    subs = {}
    for folder in field("RS274NGC", "SUBROUTINE_PATH").split(":"):
        if not folder.strip():
            continue
        directory = path.parent / Path(folder.strip()).expanduser()
        for file in directory.glob("*.ngc"):
            if file.is_symlink() or not re.fullmatch(r"[\w-]+\.ngc", file.name):
                continue
            text = read_text(file)
            if (
                blocked(text)
                or len(subs) >= 128
                or sum(map(len, subs.values())) + len(text) > 3000000
            ):
                raise ValueError(f"Blocked or oversized subroutine library at {file.name}")
            subs.setdefault(file.name, text)
    return MachineConfig(
        path.name,
        axes,
        spindles,
        "mm" if scale == 1 else "inch",
        startup,
        tools,
        tuple(limits),
        tuple(subs.items()),
        motion("MAX_VELOCITY", DEFAULT.velocity),
        motion("MAX_ACCELERATION", DEFAULT.acceleration),
        positive("TRAJ", "MAX_LINEAR_VELOCITY", DEFAULT.max_velocity, scale),
        max(1.0, positive("DISPLAY", "MAX_FEED_OVERRIDE", 1.0)),
        positive("EMCMOT", "SERVO_PERIOD", DEFAULT.cycle, 1e-9),
        start_tolerance(startup, scale),
    )
