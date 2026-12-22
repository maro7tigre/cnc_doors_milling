"""Bridge from expanded Door Wizard templates to the LinuxCNC AXIS parser."""

from functools import lru_cache
import json

import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from . import machine_config as config
from .program import Issue, Move, Program, Unsupported, expand

WORKER = Path(__file__).with_name("worker.py").resolve()
# The extension only loads in the Python it was compiled for.
PYTHON = os.environ.get("CNC_LINUXCNC_PYTHON", "/usr/bin/python3")
SYSTEM = Path("/usr/lib/python3/dist-packages")


def candidates():
    override = os.environ.get("CNC_LINUXCNC_DIR")
    if override:
        yield Path(override).resolve(), "Custom"
    yield SYSTEM, "System"
    for base in (Path("/usr/local/lib"), Path("/usr/lib")):
        for packages in sorted(base.glob("python3*/*-packages")):
            if packages != SYSTEM:
                yield packages, "System"
    yield Path(sys.prefix) / "lib/linuxcnc-preview", "Bundled"
    yield WORKER.parents[2] / "runtime/linuxcnc-preview", "Bundled"


def identity(directory, kind):
    version = ""
    if (directory / "VERSION").is_file():
        version = (directory / "VERSION").read_text().strip()
    elif kind == "System":
        script = directory.parents[2] / "bin/linuxcnc"
        if script.is_file():
            match = re.search(
                r'LINUXCNCVERSION=["\']?([0-9][\w.+~-]*)', script.read_text(errors="ignore")
            )
            if match:
                version = match[1]
    return "LinuxCNC" + (" " + version if version else "") + " · " + kind


@lru_cache(maxsize=1)
def runtime():
    # A successful import is insufficient. Exercise tooldata and canonical callbacks
    # in a disposable process before sending any editor text to the extension.
    for directory, kind in candidates():
        try:
            if not any(directory.glob("gcode*.so")):
                continue
            probe = run(directory, ["T1 M6", "G0 X1", "G1 Y2 F60", "M2"], 15, 10, None)
            if probe["error"] is not None or probe["moves"][-1][2][-1] != [1, 2, 0]:
                continue
            bad = run(directory, ["G0 X1 X2", "M2"], 15, 10, None)
            if bad["error"] and bad["line"] == 1:
                return directory, identity(directory, kind)
        except (OSError, ValueError, TypeError, KeyError, IndexError, subprocess.SubprocessError):
            continue


def run(directory, lines, diameter, budget, sign, machine=config.DEFAULT, division=128):
    with tempfile.TemporaryDirectory(prefix="door-preview-") as tmp:
        root = Path(tmp)
        (root / "program.ngc").write_text("\n".join(lines) + "\n", encoding="utf8")
        (root / "machine.ini").write_text(machine.ini())
        (root / "settings.json").write_text(
            json.dumps(
                dict(
                    axes=machine.axes,
                    units=machine.units,
                    startup=machine.startup,
                    tools=machine.tools,
                    division=division,
                )
            )
        )
        (root / "subs").mkdir()
        for name, text in machine.subs:
            (root / "subs" / name).write_text(text, encoding="utf8")
        (root / "sim.var").touch()
        env = dict(HOME=tmp, INI_FILE_NAME=str(root / "machine.ini"), LC_ALL="C.UTF-8")
        if directory != SYSTEM:
            env["LD_LIBRARY_PATH"] = str(directory)
        subprocess.run(
            [
                PYTHON,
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


def preview(
    backend, source, variables, sign, diameter, budget, fragment, tools=None, division=128
):
    directory, label = backend
    machine = config.with_tools(tools) if tools else config.DEFAULT
    program = Program(engine=label)
    lines, origins = [], []
    line = 1

    def stop(message):
        program.complete = False
        program.issues.append(Issue(line, message))
        return program

    try:
        warned = False
        for line, raw in expand(source, variables):
            compact = "".join(raw.lower().split())
            if config.blocked(raw):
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
        result = run(directory, lines, diameter, budget, sign if fragment else None, machine, division)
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
    for axis, key, limit in machine.limits:
        for move in program.moves:
            if any(
                (pt[axis] - limit) * (1 if key == "MAX_LIMIT" else -1) > 1e-6 for pt in move.points
            ):
                program.issues.append(
                    Issue(move.line, f"Preview crosses {'XYZ'[axis]} {key} ({limit:g} mm)", True)
                )
                break
    return program
