"""Where hardware lands on a door."""

from __future__ import annotations

from dataclasses import dataclass

from .model import Door, Hardware, Machine


def hinge_positions(count, height, machine):
    """Distances from the top of the door.

    Three and four hinges sit closer together near the top, where a hung door pulls hardest.
    """
    first = machine.hinge_first
    last = min(machine.hinge_last, height - machine.hinge_bottom)
    if count <= 0:
        return []
    if count == 1:
        return [round(height / 2, 1)]
    if count == 3:
        spots = [first, first + (last - first) / 2.5, last]
    elif count == 4:
        gap = (last - first) / 4.75
        spots = [first, first + gap, first + 2.5 * gap, last]
    else:
        spots = [first + i * (last - first) / (count - 1) for i in range(count)]
    return [round(p, 1) for p in spots]


@dataclass
class Placement:
    """Hardware on one side of the door.

    (a, b) is where the drawing's origin lands: a from the top of the door, b from the
    machined face on an edge or from the lock edge on the face.
    """

    key: str
    label: str
    side: str
    hardware: Hardware
    a: float
    b: float
    position: float


def lock_height(door, machine):
    if door.lock_height is not None:
        return door.lock_height
    if machine.lock_height is not None:
        return machine.lock_height
    return round(door.height / 2, 1)


def placements(door: Door, library: dict, machine: Machine):
    """All placements in cutting order, plus the ids of hardware that no longer exists."""
    result, missing = [], []

    def find(ident):
        if not ident:
            return None
        if ident not in library:
            missing.append(ident)
        return library.get(ident)

    def edge(key, label, hardware, position, offset):
        middle = (door.thickness / 2 if hardware.ref == "center" else 0) + hardware.offset
        result.append(
            Placement(
                key,
                label,
                hardware.kind,
                hardware,
                position - hardware.datum,
                middle if offset is None else offset,
                position,
            )
        )

    def face(key, label, hardware, height):
        position = door.height - height
        backset = hardware.backset if door.backset is None else door.backset
        result.append(
            Placement(key, label, "face", hardware, position - hardware.datum, backset, position)
        )

    hinge = find(door.hinge)
    if hinge:
        spots = door.hinge_positions
        if spots is None:
            spots = hinge_positions(door.hinge_count, door.height, machine)
        for i, p in enumerate(spots, 1):
            edge(f"hinge{i}", f"Hinge {i}", hinge, p, door.hinge_offset)
    height = lock_height(door, machine)
    lock = find(door.lock)
    if lock:
        if lock.macro or any(f.side == "edge" for f in lock.features):
            edge("lock", "Lock", lock, door.height - height, door.lock_offset)
        if not lock.macro and any(f.side == "face" for f in lock.features):
            face("lockface", "Lock, face", lock, height)
    handle = find(door.handle)
    if handle:
        face("handle", "Barrel", handle, height if door.handle_height is None else door.handle_height)

    rank = {key: i for i, key in enumerate(door.order)}
    result.sort(key=lambda p: rank.get(p.key, len(rank)))
    return result, missing
