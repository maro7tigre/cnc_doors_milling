"""Icons drawn for this app, each a picture of what the button does.

`C` in a drawing is the colour of the control and `W` a faint fill for the wood being cut.
Every icon-only control goes through `use_icon`, which also gives it a tooltip and a name.
"""

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QLabel, QPushButton

GREY = "#6f779a"
TOOL, TOOL_ON = "#ccd6eb", "#86ead4"  # toolbars of the G-code editor
_PLUS = '<path d="M19 2v6M16 5h6"/>'
_DOOR = '<path d="M4 3h9v18H4z" fill="W"/><path d="M10.5 12v.5"/>'
_SHAPES = '<rect x="2" y="4" width="12" height="5" rx="2.5" fill="W"/><circle cx="5" cy="16" r="3" fill="W"/><rect x="10" y="13" width="5" height="6" rx="1" fill="W"/>'
_DOWN = '<path d="M19 4v13M15.5 13.500L19 17l3.5-3.500M15.5 21h7"/>'
_UP = '<path d="M19 17V4M15.5 7.500L19 4l3.5 3.500M15.5 21h7"/>'
_SHEET = '<path d="M3 4h13v15H3zM3 9h13M3 14h13M8 4v15"/>'

DRAWINGS = {
    # Cuts
    "slot": '<rect x="2" y="7.5" width="20" height="9" rx="4.5" fill="W"/>',
    "pocket": '<rect x="3" y="6" width="18" height="12" rx="2.5" fill="W"/>',
    "hole": '<circle cx="12" cy="12" r="7.5" fill="W"/><path d="M12 10v4M10 12h4"/>',
    "add_slot": '<rect x="1.5" y="12" width="19" height="8" rx="4" fill="W"/>' + _PLUS,
    "add_pocket": '<rect x="2" y="10" width="16" height="11" rx="2" fill="W"/>' + _PLUS,
    "add_hole": '<circle cx="9" cy="14.5" r="6.5" fill="W"/>' + _PLUS,
    "ready_made": '<path d="M2 3h13v18H2z"/><rect x="5" y="6" width="7" height="3.5" rx="1.7" fill="W"/><circle cx="8.5" cy="15" r="2.8" fill="W"/><path d="M18 10l2.5 3 2.5-3"/>',
    "drill": '<path d="M9 2h6v5H9zM10 7v10l2 4 2-4V7M10 10l4 2M10 13.500l4 2"/>',
    "through": '<path d="M2 9h6v7H2zM16 9h6v7h-6z" fill="W"/><path d="M12 2v19M9 18l3 3 3-3"/>',
    # What a type is for
    "hinge": '<path d="M12 3v18"/><path d="M3 5h9v14H3zM12 5h9v14h-9z" fill="W"/><path d="M7.5 9v.1M7.5 15v.1M16.5 9v.1M16.5 15v.1"/>',
    "lock": '<path d="M5 2h4v20H5z" fill="W"/><path d="M9 6h10v12H9M5 9H2v3h3M14 10.5v3"/>',
    "barrel": '<path d="M12 2a5 5 0 0 1 3 9v8a3 3 0 0 1-6 0v-8a5 5 0 0 1 3-9z" fill="W"/><path d="M12 5.5v3"/>',
    # Sizes
    "length": '<rect x="3" y="4" width="18" height="7" rx="3.5" fill="W"/><path d="M3 18h18M6 15l-3 3 3 3M18 15l3 3-3 3"/>',
    "width": '<rect x="2" y="5" width="13" height="14" rx="3" fill="W"/><path d="M20 5v14M17 8l3-3 3 3M17 16l3 3 3-3"/>',
    "depth": '<path d="M1.5 5H6v12h9V5h1.500M1.5 5v16.500h15" fill="W"/><path d="M21 5v12M18.5 14.500L21 17l2.5-2.500M18.5 5h5"/>',
    "radius": '<path d="M4 21V12a8 8 0 0 1 8-8h9"/><path d="M13 13L6.5 6.500M6.5 10V6.500H10"/>',
    "diameter": '<circle cx="12" cy="12" r="8" fill="W"/><path d="M4 20L20 4M15.5 4H20v4.500M4 15.500V20h4.5"/>',
    # Position
    "along": '<path d="M4 2v20" stroke-dasharray="3 2"/><rect x="13" y="7" width="9" height="10" rx="2" fill="W"/><path d="M4 12h9M10 9l3 3-3 3"/>',
    "across": '<path d="M2 4h20" stroke-dasharray="3 2"/><rect x="7" y="13" width="10" height="9" rx="2" fill="W"/><path d="M12 4v9M9 10l3 3 3-3"/>',
    "to_end": '<path d="M4 2v20"/><rect x="4" y="8" width="17" height="8" rx="4" fill="W"/>',
    "to_middle": '<rect x="2" y="8" width="20" height="8" rx="4" fill="W"/><path d="M12 2v20"/>',
    "to_edge": '<path d="M2 4h20"/><rect x="8" y="4" width="8" height="16" rx="4" fill="W"/>',
    "to_center": '<rect x="8" y="2" width="8" height="20" rx="4" fill="W"/><path d="M2 12h20"/>',
    "position": '<path d="M12 2v20M2 12h20M9 5l3-3 3 3M9 19l3 3 3-3M5 9l-3 3 3 3M19 9l3 3-3 3"/>',
    # Machining
    "tool": '<path d="M8 2h8v13H8z" fill="W"/><path d="M8 6l8 4M8 10l8 4M8 20h8M8 18v4M16 18v4"/>',
    "feed": '<path d="M4 3h6v9H4z" fill="W"/><path d="M2 16h20M12 7.500h10M19 4.500l3 3-3 3M5 20h2M10 20h2M15 20h2"/>',
    "plunge": '<path d="M9 2h6v7H9z" fill="W"/><path d="M12 9v9M9 15l3 3 3-3M2 14h4v7h12v-7h4"/>',
    "step": '<path d="M2 5h5v4h4v4h4v4h7" /><path d="M2 5v16h20v-4" fill="W" stroke="none"/><path d="M19 5v8M17 7l2-2 2 2M17 11l2 2 2-2"/>',
    "adjustable": '<path d="M3 6h9M18 6h3M3 12h2M11 12h10M3 18h10M19 18h2"/><circle cx="15" cy="6" r="2.5"/><circle cx="8" cy="12" r="2.5"/><circle cx="16" cy="18" r="2.5"/>',
    "fixed": '<rect x="5" y="11" width="14" height="10" rx="2" fill="W"/><path d="M8 11V7a4 4 0 0 1 8 0v4M12 15v2"/>',
    # Simulator and editor
    "home": '<path d="M2 12L12 3l10 9M5 10v11h5v-6h4v6h5V10"/>',
    "toolpath": '<path d="M3 20h13a3.5 3.5 0 0 0 0-7H8a3.5 3.5 0 0 1 0-7h9"/><circle cx="19" cy="6" r="2"/>',
    "solid": '<path d="M12 2l9 5v10l-9 5-9-5V7z" fill="W"/><path d="M3 7l9 5 9-5M12 12v10"/>',
    "simulator": '<rect x="2" y="3" width="20" height="18" rx="2"/><path d="M9 8v8l7-4z" fill="C"/>',
    "fit": '<path d="M3 8V3h5M16 3h5v5M21 16v5h-5M8 21H3v-5"/><rect x="8" y="8" width="8" height="8" rx="1" fill="W"/>',
    "rapids": '<path d="M2 19L18 5" stroke-dasharray="3.5 3"/><path d="M12 4h7v7"/>',
    "play": '<path d="M7 4v16l13-8z" fill="C"/>',
    "pause": '<path d="M8 4v16M16 4v16" stroke-width="4"/>',
    "file": '<path d="M2 20V5h7l2 3h11v12z" fill="W"/>',
    "variables": '<path d="M8 3H6a2 2 0 0 0-2 2v5l-2 2 2 2v5a2 2 0 0 0 2 2h2M16 3h2a2 2 0 0 1 2 2v5l2 2-2 2v5a2 2 0 0 1-2 2h-2M15 9.500C14 8 9.5 8 9.5 10.200c0 2.5 5.5 1.300 5.5 3.800 0 2.200-4.700 2.100-6 .5M12 7v10"/>',
    "gcode": '<path d="M4 2h11l5 5v15H4zM8 12h8M8 16h5M8 8h3"/>',
    "draw": '<rect x="1.5" y="13" width="16" height="8" rx="4" fill="W"/><path d="M12 10l8-8 3 3-8 8-3.5.500z"/>',
    "dimension": '<path d="M3 4v16M21 4v16M3 12h18M6.5 8.500L3 12l3.5 3.500M17.5 8.500L21 12l-3.5 3.5"/>',
    # Files and moving around
    "undo": '<path d="M8 4L3 9l5 5M3 9h11a6 6 0 0 1 0 12H8"/>',
    "redo": '<path d="M16 4l5 5-5 5M21 9H10a6 6 0 0 0 0 12h6"/>',
    "up": '<path d="M12 20V4M5 11l7-7 7 7"/>',
    "down": '<path d="M12 4v16M5 13l7 7 7-7"/>',
    "next": '<path d="M3 12h18M14 5l7 7-7 7"/>',
    "back": '<path d="M21 12H3M10 5l-7 7 7 7"/>',
    "delete": '<path d="M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7"/>',
    "edit": '<path d="M3 21l1-5L16 4l4 4L8 20zM13.5 6.500l4 4"/>',
    "save_project": _DOOR + _DOWN,
    "load_project": _DOOR + _UP,
    "save_set": _SHAPES + _DOWN,
    "load_set": _SHAPES + _UP,
    "folder": '<path d="M2 20V5h7l2 3h11v12z" fill="W"/>',
    "open_sheet": _SHEET + '<path d="M20 20v-8M17.5 14.500L20 12l2.5 2.5"/>',
    "new_sheet": _SHEET + '<path d="M20.5 9v6M17.5 12h6"/>',
    "pick_row": '<path d="M7 4h15v16H7zM7 9.300h15M7 14.700h15"/><path d="M7 9.300h15v5.400H7z" fill="C" fill-opacity=".45"/><path d="M1 9l3 3-3 3"/>',
    "generate": '<path d="M3 3h8v18H3z" fill="W"/><path d="M13 12h4M15 9.500l2.5 2.500L15 14.500M20 6h3M20 10h3M20 14h3M20 18h3"/>',
    "export": '<path d="M13 21H4V2h8l4 4v4M8 10h4M8 14h3M14 16h8M19 13l3 3-3 3"/>',
}


@lru_cache(maxsize=None)
def _pixmap(name, color, size):
    body = DRAWINGS[name].replace('"W"', f'"{color}" fill-opacity=".22"').replace('"C"', f'"{color}"')
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
        f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    with QPainter(pixmap) as painter:
        QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, size, size))
    return pixmap


def icon(name, color="#ffffff", checked=None):
    result = QIcon()
    for size in (16, 24, 32, 48, 64):
        result.addPixmap(_pixmap(name, color, size))
        result.addPixmap(_pixmap(name, GREY, size), QIcon.Disabled)
        result.addPixmap(_pixmap(name, "#1d1f28", size), QIcon.Selected)
        if checked:
            result.addPixmap(_pixmap(name, checked, size), QIcon.Normal, QIcon.On)
    return result


def use_icon(button, name, tip, color="#ffffff", size=22, checked=None):
    """Show a picture instead of text. The words stay in the tooltip and for screen readers."""
    button.setText("")
    button.setIcon(icon(name, color, checked))
    button.setIconSize(QSize(size, size))
    button.setToolTip(tip)
    button.setAccessibleName(tip.split("\n")[0])
    if isinstance(button, QPushButton):
        button.setStyleSheet(button.styleSheet() + "QPushButton {min-width: 34px; padding: 5px 10px;}")
    return button


def icon_label(name, tip, color="#dbe5f7", size=24):
    label = QLabel()
    label.setPixmap(icon(name, color).pixmap(QSize(size, size)))
    label.setToolTip(tip)
    label.setAccessibleName(tip)
    return label
