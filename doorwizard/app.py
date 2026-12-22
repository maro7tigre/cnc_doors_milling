"""What the interface can ask for. Every method takes and returns plain JSON values."""

from __future__ import annotations

import base64
from collections import OrderedDict
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading

from . import __version__, legacy, readback, sheet
from .layout import hinge_positions, lock_height
from .linuxcnc.machine_config import tool_table
from .linuxcnc.native import runtime
from .model import Door, Hardware, Job, Machine, ModelError, dump, new_id, size
from .post import macro_params
from .store import Store

MADE_BY = "(Made by CNC Door Wizard"
OLD_LIBRARY = Path(__file__).resolve().parents[1] / "profiles" / "current.json"


class App:
    def __init__(self, store: Store):
        self.store = store
        self.cache = OrderedDict()
        self.cache_lock = threading.Lock()

    def state(self):
        backend = runtime()
        return dict(
            version=__version__,
            library=[self.with_params(h) for h in self.store.library()],
            machine=dump(self.store.machine()),
            jobs=self.store.jobs(),
            engine=backend[1] if backend else "",
            folder=str(self.store.root),
            old_library=str(OLD_LIBRARY) if OLD_LIBRARY.exists() else "",
        )

    @staticmethod
    def with_params(hardware):
        """Add the placeholders found in a macro, so the editor can list them."""
        data = dump(hardware)
        data["placeholders"] = macro_params(hardware.gcode) if hardware.macro else []
        return data

    # Programs

    def program(self, door, hardware=None):
        """Check one door. `hardware` overrides a library item that is still being edited."""
        door = Door.load(door)
        library = {h.id: h for h in self.store.library()}
        if hardware:
            item = Hardware.load(hardware)
            library[item.id] = item
        return self.inspect(door, library, self.store.machine())

    def inspect(self, door, library, machine, title=""):
        used = [dump(library[i]) for i in (door.hinge, door.lock, door.handle) if i in library]
        plain = dump(door)
        for key in ("id", "qty", "done"):
            plain.pop(key)
        engine = runtime()
        key = hashlib.sha256(
            json.dumps([plain, used, dump(machine), title, bool(engine)], sort_keys=True).encode()
        ).hexdigest()
        with self.cache_lock:
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key]
        try:
            result = readback.inspect(door, library, machine, title)
        except ModelError as exc:
            result = dict(
                gcode="", engine="", moves=[], operations=[], placements=[], tools=[], minutes=0,
                sides={}, ok=False,
                checks=[dict(level="error", text=str(exc), line=0, key="")],
            )
        result["auto"] = dict(
            hinges=hinge_positions(door.hinge_count, door.height, machine),
            lock=lock_height(Door(height=door.height), machine),
        )
        with self.cache_lock:
            self.cache[key] = result
            while len(self.cache) > 150:
                self.cache.popitem(last=False)
        return result

    def summary(self, door):
        result = self.program(door)
        levels = [c["level"] for c in result["checks"]]
        return dict(
            ok=result["ok"],
            minutes=result["minutes"],
            errors=levels.count("error"),
            warnings=levels.count("warning"),
            first=result["checks"][0]["text"] if result["checks"] else "",
        )

    def coupon(self, hardware):
        """Cut a piece of hardware on a sample door that is large enough to hold it."""
        item = Hardware.load(hardware)
        reach = max(
            [abs(f.u) + f.length for f in item.features]
            + [abs(p[0]) for f in item.features for p in f.points]
            + [300]
        )
        height = round(max(1000, 2 * reach + 400))
        door = Door(id="coupon", ref="", height=min(height, 4000), width=900, thickness=40)
        if item.kind == "hinge":
            door.hinge, door.hinge_positions = item.id, [height / 2]
        elif item.kind == "lock":
            door.lock, door.lock_height = item.id, height / 2
        else:
            door.handle, door.handle_height = item.id, height / 2
        result = self.inspect(door, {item.id: item}, self.store.machine())
        return dict(result, door=dump(door))

    # Library

    def save_hardware(self, hardware):
        item = Hardware.load(hardware)
        self.store.save_hardware(item)
        return self.with_params(item)

    def delete_hardware(self, id):
        self.store.delete_hardware(id)
        return dict(ok=True)

    def import_library(self, text=None, old=False):
        try:
            if old:
                text = OLD_LIBRARY.read_text(encoding="utf-8")
            data = json.loads(text)
        except (OSError, ValueError):
            raise ModelError("This file is not a Door Wizard profile set") from None
        if isinstance(data, list):
            items, notes = [Hardware.load(h) for h in data], []
            for h in items:
                h.id = new_id()
        else:
            items, notes = legacy.convert(data)
        for item in items:
            self.store.save_hardware(item)
        return dict(added=[self.with_params(i) for i in items], notes=notes)

    # Machine

    def save_machine(self, machine):
        item = Machine.load(machine)
        self.store.save_machine(item)
        return dump(item)

    def read_tool_table(self, text):
        try:
            return tool_table(text)
        except ValueError as exc:
            raise ModelError(str(exc)) from None

    # Jobs

    def job(self, id):
        return dump(self.store.job(id))

    def save_job(self, job):
        item = Job.load(job)
        self.store.save_job(item)
        return dump(item)

    def delete_job(self, id):
        self.store.delete_job(id)
        return dict(ok=True)

    def read_sheet(self, name="", data="", text=None):
        """Rows of a file (base64) or of pasted text, with a guess at the columns."""
        if text is not None:
            rows = sheet.clean(sheet.read_text(text))
        else:
            try:
                raw = base64.b64decode(data, validate=True)
            except ValueError:
                raise ModelError("The file did not arrive complete. Try again") from None
            rows = sheet.read(name, raw)
        if not rows:
            raise ModelError("There are no rows in there")
        mapping, header = sheet.guess(rows)
        return dict(rows=rows, mapping=mapping, header=header, fields=list(sheet.COLUMNS))

    def sheet_doors(self, rows, mapping, header, defaults=None):
        items, problems = sheet.doors(rows, mapping, header, self.store.library())
        result = []
        for item in items:
            try:
                result.append(dump(Door.load({**(defaults or {}), **item, "id": new_id()})))
            except ModelError as exc:
                label = item.get("ref") or f"{size(item['height'])} x {size(item['width'])}"
                problems.append(f"{label}: {exc}")
        return dict(doors=result, problems=problems)

    def export(self, id, doors=None):
        """Write programs for a job. Doors with a failed check are skipped and reported."""
        job, machine = self.store.job(id), self.store.machine()
        if not machine.confirmed:
            raise ModelError("Confirm your machine setup before the first export")
        library = {h.id: h for h in self.store.library()}
        target = Path(machine.output).expanduser() / file_name(job.name, "job")
        files, skipped = [], []
        programs = [
            (index, replace(door, hand=hand))
            for index, door in enumerate(job.doors, 1)
            if doors is None or door.id in doors
            for hand in (("right", "left") if job.both else (door.hand,))
        ]
        for index, door in programs:
            label = door.ref or f"Door {index}"
            if job.both:
                label += f" ({door.hand})"
            result = self.inspect(door, library, machine, job.name)
            if not result["ok"]:
                skipped.append(dict(door=door.id, label=label, why=result["checks"][0]["text"]))
                continue
            name = "_".join(
                x
                for x in (
                    f"{index:02d}",
                    file_name(door.ref, ""),
                    f"{size(door.height)}x{size(door.width)}x{size(door.thickness)}",
                    door.hand,
                )
                if x
            )
            path = target / f"{name}.{machine.extension}"
            try:
                target.mkdir(parents=True, exist_ok=True)
                if path.exists() and MADE_BY not in path.read_text(errors="replace")[:2000]:
                    why = f"{path.name} exists and was not made by this app"
                    skipped.append(dict(door=door.id, label=label, why=why))
                    continue
                path.write_text(result["gcode"], encoding="ascii", newline="\n")
            except OSError as exc:
                raise ModelError(f"Could not write to {target} ({exc.strerror})") from None
            files.append(dict(door=door.id, label=label, name=path.name))
        return dict(folder=str(target), files=files, skipped=skipped)

    def open_folder(self, folder):
        """Show an output folder in the file manager. Only folders under the output folder."""
        base = Path(self.store.machine().output).expanduser().resolve()
        path = Path(folder).expanduser().resolve()
        if path != base and base not in path.parents or not path.is_dir():
            raise ModelError("That folder is not there any more")
        try:
            if sys.platform == "win32":
                os.startfile(path)
            else:
                command = "open" if sys.platform == "darwin" else "xdg-open"
                subprocess.Popen([command, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            raise ModelError(f"Open {path} yourself, no file manager answered") from None
        return dict(ok=True)


def file_name(text, default):
    return re.sub(r"[^A-Za-z0-9.-]+", "-", str(text)).strip("-.")[:50] or default
