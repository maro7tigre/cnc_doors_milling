"""Settings for the simulated machine, and the guard against active code in programs."""

from dataclasses import dataclass
import math
import re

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

    def ini(self):
        return (
            f"[TRAJ]\nSPINDLES = {self.spindles}\nCOORDINATES = {self.axes}\n"
            f"LINEAR_UNITS = {self.units}\n[RS274NGC]\nPARAMETER_FILE = sim.var\n"
            "SUBROUTINE_PATH = ./subs\n"
        )


DEFAULT = MachineConfig()


def with_tools(diameters):
    """Simulated machine whose tool table holds only numbers and diameters."""
    return MachineConfig(
        tools=tuple((n, *(0.0,) * 9, d, 0.0, 0.0, 0) for n, d in sorted(diameters.items()))
    )


def tool_table(text):
    """Read numbers, diameters and remarks from a LinuxCNC .tbl file."""
    rows = []
    for line in text.splitlines():
        row, _, remark = line.partition(";")
        row = row.strip().upper()
        if not row:
            continue
        if not re.fullmatch(r"(?:[TPXYZABCUVWDIJQ][+-]?(?:\d*\.)?\d+\s*)+", row):
            raise ValueError(f"Unsupported tool entry: {row[:50]}")
        fields = dict(re.findall(r"([A-Z])([^A-Z\s]+)", row))
        if "T" not in fields:
            raise ValueError(f"No T word in: {row[:50]}")
        diameter = float(fields.get("D", 0))
        if not math.isfinite(diameter):
            raise ValueError(f"Invalid diameter in: {row[:50]}")
        rows.append({"number": int(fields["T"]), "diameter": diameter, "name": remark.strip()})
    if not rows:
        raise ValueError("The tool table is empty")
    return rows
