"""Imports profile sets saved by V1, V2 and V2.1.

A type drawn in Mortise Studio becomes a native drawing as long as nobody edited its G-code
afterwards. Every other type keeps its G-code and runs as a macro.
"""

from __future__ import annotations

import hashlib

from .model import Feature, Hardware, ModelError
from .post import macro_params

SECTIONS = {"hinges": "hinge", "locks": "lock", "barrels": "handle"}


def is_profile_set(data):
    return isinstance(data, dict) and any(
        isinstance(data.get(s), dict) and "types" in data[s] for s in SECTIONS
    )


def convert(data):
    """Return (hardware, notes)."""
    if not is_profile_set(data):
        raise ModelError("This is not a profile set from an earlier Door Wizard")
    result, notes = [], []
    for section, kind in SECTIONS.items():
        block = data.get(section) or {}
        types = block.get("types") or {}
        profiles = block.get("profiles") or {}
        used = set()
        for name, profile in profiles.items():
            source = types.get(profile.get("type"))
            if not source or not str(source.get("gcode") or "").strip():
                notes.append(f"{name}: skipped, its type has no G-code")
                continue
            used.add(profile["type"])
            values = {**(profile.get("l_variables") or {}), **(profile.get("custom_variables") or {})}
            result.append(build(kind, name, source, values, notes))
        for name, source in types.items():
            if name not in used and str(source.get("gcode") or "").strip():
                result.append(build(kind, name, source, {}, notes))
    macros = [h.name for h in result if h.macro]
    if macros:
        notes.append(
            f"{', '.join(macros)}: kept as G-code. The old hinge Z and lock Z were set per door, "
            "so set each start point once here"
        )
    if (data.get("door_gcode") or data.get("frame_gcode") or {}).get("right_gcode"):
        notes.append(
            "Your right and left door templates were not imported. "
            "The Machine page holds tools, spindles and offsets now"
        )
    return result, notes


def build(kind, name, source, values, notes):
    values = {k: str(v) for k, v in values.items() if v is not None and str(v).strip()}
    drawing = studio_drawing(source)
    if drawing and kind != "handle":
        try:
            return Hardware.load(
                dict(kind=kind, name=name, features=studio_features(drawing, values))
            )
        except (ModelError, KeyError, TypeError, ValueError) as exc:
            notes.append(f"{name}: drawing kept as a macro ({exc})")
    params = {n: values.get(n, default) for n, default in macro_params(source["gcode"])}
    return Hardware.load(
        dict(
            kind=kind,
            name=name,
            gcode=source["gcode"],
            params=params,
            ref="face" if kind == "hinge" else "center",
            notes="Imported G-code. Check where it starts before cutting.",
        )
    )


def studio_drawing(source):
    studio = source.get("mortise_studio")
    if not isinstance(studio, dict):
        return None
    if studio.get("source_sha256") != hashlib.sha256(source["gcode"].encode()).hexdigest():
        return None
    design = (studio.get("drawing") or {}).get("design")
    return design if isinstance(design, dict) and design.get("ops") else None


def studio_features(design, values):
    """Mortise Studio numbers its L values in cut order. Its Z points up, v points down."""
    counter = 0

    def take(default):
        nonlocal counter
        counter += 1
        return float(values.get(f"L{counter}", default))

    result = []
    shapes = {"slot": "slot", "box": "pocket", "bore": "hole", "drill": "hole", "path": "groove"}
    for op in design["ops"]:
        kind = op["kind"]
        item = dict(shape=shapes[kind], name=str(op.get("label") or ""))
        if kind == "path":
            item["points"] = [[take(x), -take(z)] for x, z in op["pts"]]
            item["closed"] = bool(op.get("closed"))
        elif kind == "drill":
            item["u"], item["v"] = take(op["x"]), -take(op["z"])
            item["width"] = item["length"] = float(design["dia"])
        else:
            if kind != "bore":
                item["length"] = take(op["l"])
            item["width"] = take(op["w"])
            item["u"], item["v"] = take(op["x"]), -take(op["z"])
            item["radius"] = float(design["dia"]) / 2
        item["depth"] = take(op["d"])
        result.append(Feature.load(item).__dict__)
    return result
