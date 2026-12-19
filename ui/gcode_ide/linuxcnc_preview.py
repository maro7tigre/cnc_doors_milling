"""Bridge from expanded Door Wizard templates to the LinuxCNC AXIS parser."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from .program import Issue, Move, Program, Unsupported, expand

WORKER = Path(__file__).with_name("linuxcnc_worker.py").resolve()
SYSTEM = Path("/usr/lib/python3/dist-packages")
INI = """[TRAJ]
SPINDLES = 3
COORDINATES = X Y Z
LINEAR_UNITS = mm
[RS274NGC]
PARAMETER_FILE = sim.var
"""


def runtime():
    override = os.environ.get("CNC_LINUXCNC_DIR")
    if override:
        return Path(override).resolve()
    private = Path(sys.prefix) / "lib/linuxcnc-preview"
    if (private / "gcode.so").is_file():
        return private
    if any(SYSTEM.glob("gcode*.so")):
        return SYSTEM


def run(directory, lines, diameter, budget, sign):
    with tempfile.TemporaryDirectory(prefix="door-preview-") as tmp:
        root = Path(tmp)
        (root / "program.ngc").write_text("\n".join(lines) + "\n", encoding="utf8")
        (root / "machine.ini").write_text(INI)
        (root / "sim.var").touch()
        env = dict(HOME=tmp, INI_FILE_NAME=str(root / "machine.ini"), LC_ALL="C.UTF-8")
        if directory != SYSTEM:
            env["LD_LIBRARY_PATH"] = str(directory)
        subprocess.run(
            [
                "/usr/bin/python3",
                "-I",
                "-S",
                "-B",
                str(WORKER),
                str(directory),
                str(float(diameter)),
                str(int(budget)),
                str(sign) if sign else "",
            ],
            cwd=tmp,
            env=env,
            check=True,
            timeout=4,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return json.loads((root / "result.json").read_text())


def preview(directory, source, variables, sign, diameter, budget, fragment):
    program = Program(engine="LinuxCNC")
    lines, origins = [], []
    line = 1

    def stop(message):
        program.complete = False
        program.issues.append(Issue(line, message))
        return program

    try:
        version = directory / "VERSION"
        if directory != SYSTEM and version.is_file():
            program.engine += " " + version.read_text().strip()
        warned = False
        for line, raw in expand(source, variables):
            compact = "".join(raw.lower().split())
            if (
                "\0" in raw
                or re.search(r"[(;](?:py,|pyrun,|pyreload|log(?:open|append)?,)", compact)
                or re.search(r"o<[^>]*(?:/|\.\.)|#<_(?:hal|ini)\[", compact)
            ):
                return stop("Offline preview blocks scripts, file access and machine parameters")
            if not warned and re.search(r"m0*66(?![\d.])", re.sub(r"\([^)]*\)|;.*", "", compact)):
                program.issues.append(
                    Issue(line, "M66 uses simulated input. #5399 may differ on the machine.", True)
                )
                warned = True
            lines.append(raw)
            origins.append(line)
            if len(lines) > 100000:
                return stop("Preview line limit reached")
        if fragment and not "\n".join(lines).lstrip().startswith("%"):
            lines.append("M2")
            origins.append(line)
        result = run(directory, lines, diameter, budget, sign if fragment else None)
    except Unsupported as exc:
        return stop(str(exc))
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as exc:
        if getattr(exc, "returncode", None) in (None, -9, -24):
            return stop("LinuxCNC preview exceeded its execution limit")
        return stop(
            "LinuxCNC preview failed to run. Check the system Python and LinuxCNC libraries."
        )
    except (OSError, ValueError) as exc:
        return stop(f"LinuxCNC preview unavailable ({exc})")

    def original(sequence):
        return origins[max(0, min(sequence - 1, len(origins) - 1))]

    program.moves = [
        Move(original(seq), mode, tuple(map(tuple, points)), plane=plane)
        for seq, mode, points, plane in result["moves"]
    ]
    if result["error"] is not None:
        line = original(result["line"])
        return stop(result["error"])
    return program
