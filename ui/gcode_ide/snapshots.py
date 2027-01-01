"""Render simulation images without changing selection or playback in a live editor."""

from functools import lru_cache
from PySide6.QtCore import Qt, QPointF, QBuffer, QIODevice, QByteArray
from PySide6.QtGui import QPixmap, QPainter, QPen, QColor, QPolygonF
from PySide6.QtWidgets import QLabel
from .program import simulate, DEFAULT_DIAMETER
from .simulator import Canvas, VIEWS

SIZE = 800


def snapshot(program, diameter=DEFAULT_DIAMETER, view=None, size=SIZE):
    if not program.complete or not program.moves:
        return QPixmap()
    canvas = Canvas(None)
    canvas.resize(size, size)
    canvas.snapshot = True
    canvas.diameter = diameter
    canvas.moves = program.moves
    canvas.limit = len(program.moves)
    canvas.angles = view.angles if view else VIEWS["Iso"]
    canvas.rebuild()
    if view:
        canvas.rapid = view.rapid
        canvas.zoom = view.zoom
        canvas.pan = QPointF(
            view.pan.x() * size / view.width(), view.pan.y() * size / view.height()
        )
    if size == SIZE:
        canvas.zoom *= 0.83  # reserve space around the contour for labels
    pixmap = QPixmap(size, size)
    canvas.render(pixmap)
    return pixmap


@lru_cache(maxsize=24)
def _cached_program(source, sign, diameter):
    return simulate(source, fragment=True, sign=sign, diameter=diameter)


def profile_program(main, type_data, profile=None):
    source = type_data.get("gcode") or ""
    diameter = type_data.get("tool_diameter", DEFAULT_DIAMETER)
    sign = 1
    if main:
        if profile:
            source = main.replace_profile_variables(
                source, profile.get("l_variables"), profile.get("custom_variables")
            )
        source = main.replace_dollar_variables(source)
        if main.get_dollar_variable("orientation") == "left":
            sign = -1
    return _cached_program(source, sign, diameter)


def uploaded(path):
    return QPixmap(str(path)) if path else QPixmap()


def thumbnail(label, image):
    label.setScaledContents(False)
    label.setPixmap(image.scaled(label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))


def encode_image(image):
    # Freeze the annotation background so later geometry changes cannot move it
    # underneath the user's arrows. Keep the set portable without sidecar files.
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data().toBase64()).decode("ascii")


def decode_image(data):
    image = QPixmap()
    if data and data.get("png"):
        image.loadFromData(QByteArray.fromBase64(data["png"].encode("ascii")), "PNG")
    return image


def show_warning(label, program, missing=""):
    """Overlay warnings independently of a supplied or generated image."""
    if not hasattr(label, "issue_icon"):
        icon = QLabel(label)
        icon.setFixedSize(24, 24)
        icon.move(4, 4)
        icon.setStyleSheet("QLabel {background:transparent;border:none;padding:0;}")
        pix = QPixmap(24, 24)
        pix.fill(Qt.transparent)
        with QPainter(pix) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setBrush(QColor("#ffda45"))
            p.setPen(QPen(QColor("#302610"), 1.5))
            p.drawPolygon(QPolygonF([QPointF(12, 1), QPointF(23, 22), QPointF(1, 22)]))
            p.setPen(QPen(QColor("#231d0a"), 2.5, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(12, 8, 12, 14)
            p.drawPoint(12, 18)
        icon.setPixmap(pix)
        icon.setAccessibleName("G-code warning")
        label.issue_icon = icon
    messages = [
        f"Line {issue.line} — {issue.message}" for issue in program.issues if not issue.warning
    ]
    if not program.complete and not messages:
        messages = [f"Line {issue.line} — {issue.message}" for issue in reversed(program.issues)]
    if missing:
        messages.insert(0, missing)
    label.issue_icon.setToolTip("\n".join(messages[:5]))
    label.issue_icon.setVisible(bool(messages))
    label.issue_icon.raise_()


def update_card(label, main, type_data, profile=None):
    label._preview_card_data = (main, type_data, profile)
    program = profile_program(main, type_data, profile)
    data = profile if profile is not None else type_data
    if uploaded(data.get("image")).isNull():
        image = snapshot(program, type_data.get("tool_diameter", DEFAULT_DIAMETER), size=320)
        if not image.isNull():
            thumbnail(label, image)
        elif label.pixmap() and not label.pixmap().isNull():
            label.clear()
    show_warning(label, program, "Profile type is missing" if not type_data else "")
