"""Library, machine and jobs as JSON files in one folder."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import threading
import time

from . import presets
from .model import Hardware, Job, Machine, ModelError, dump

DEFAULT_FOLDER = "~/CNC/DoorWizard"


def folder():
    return Path(os.environ.get("CNC_DOORS_DATA", DEFAULT_FOLDER)).expanduser()


class Store:
    def __init__(self, root=None):
        self.root = Path(root) if root else folder()
        self.jobs_dir = self.root / "jobs"
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        if not (self.root / "library.json").exists():
            self.save_library(presets.library())
        if not (self.root / "machine.json").exists():
            self.save_machine(presets.machine())

    def _write(self, path, data):
        # Replace in one step, so a crash or power cut leaves the old file intact.
        with self.lock:
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(data, indent=1), encoding="utf-8")
            os.replace(temporary, path)

    def _read(self, path):
        try:
            with self.lock:
                return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ModelError(f"{path} could not be read ({exc}). Fix or move the file") from None

    def library(self):
        return [Hardware.load(h) for h in self._read(self.root / "library.json")]

    def save_library(self, items):
        self._write(self.root / "library.json", [dump(h) for h in items])

    def save_hardware(self, hardware):
        with self.lock:
            items = self.library()
            for i, h in enumerate(items):
                if h.id == hardware.id:
                    items[i] = hardware
                    break
            else:
                items.append(hardware)
            self.save_library(items)

    def delete_hardware(self, ident):
        with self.lock:
            self.save_library([h for h in self.library() if h.id != ident])

    def machine(self):
        return Machine.load(self._read(self.root / "machine.json"))

    def save_machine(self, machine):
        self._write(self.root / "machine.json", dump(machine))

    def _job_path(self, ident):
        if not re.fullmatch(r"\w{1,40}", ident):
            raise ModelError("Unknown job")
        return self.jobs_dir / f"{ident}.json"

    def job(self, ident):
        path = self._job_path(ident)
        if not path.exists():
            raise ModelError("This job no longer exists")
        return Job.load(self._read(path))

    def save_job(self, job):
        self._write(self._job_path(job.id), dump(job))

    def delete_job(self, ident):
        """Move the job to the trash folder rather than erasing it."""
        path = self._job_path(ident)
        if path.exists():
            trash = self.root / "trash"
            trash.mkdir(exist_ok=True)
            os.replace(path, trash / f"{int(time.time())}-{path.name}")

    def jobs(self):
        result = []
        for path in self.jobs_dir.glob("*.json"):
            try:
                data = self._read(path)
                doors = data.get("doors", [])
                result.append(
                    dict(
                        id=data["id"],
                        name=data["name"],
                        doors=sum(int(d.get("qty", 1)) for d in doors),
                        done=sum(int(d.get("qty", 1)) for d in doors if d.get("done")),
                        updated=path.stat().st_mtime,
                    )
                )
            except (ModelError, KeyError, TypeError, ValueError, AttributeError):
                result.append(
                    dict(id=path.stem, name=f"Unreadable: {path.name}", doors=0, done=0,
                         updated=0, broken=True)
                )
        return sorted(result, key=lambda j: -j["updated"])
