"""Draw a hinge, lock or barrel and get its G-code template."""

from .design import Cut, Design, presets
from .gcode import generate

__all__ = ["Cut", "Design", "generate", "presets"]
