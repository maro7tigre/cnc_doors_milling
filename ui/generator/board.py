"""The drawing in the generator: the surface being cut above, a section through it below."""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from .design import THROUGH

WOOD, WOOD_LINE = QColor("#8b5a2b"), QColor("#c08a4e")
CUT, ACTIVE, LINE = QColor("#1d1f28"), QColor("#BB86FC"), QColor("#86ead4")
TEXT, MUTED = QColor("#ffffff"), QColor("#9aa3bd")
SNAP = 0.5
HANDLE = 6


class Board(QWidget):
    selected = Signal(object)
    begun = Signal()  # before a drag changes the design, for undo
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(320, 300)
        self.setMouseTracking(True)
        self.design = None
        self.current = None
        self.thickness = 40.0
        self.line = None  # Z line below the face, from Door Setup
        self.frame = None
        self.drag = None
        self.setToolTip("Drag a cut to move it. Drag a square to change a size. Hold Shift for 0.1 mm steps.")

    # Geometry. Both views share the scale along the door.

    def extent(self):
        a, b, deep = ([0.0] if self.design.cuts else [0.0, 160.0]), [0.0], self.thickness if self.design.kind == "barrel" else 30.0
        for cut in self.design.cuts:
            (x, y), (length, width) = self.design.center(cut), cut.size()
            a += [x - length / 2, x + length / 2]
            b += [y - width / 2, y + width / 2]
            deep = max(deep, self.depth(cut))
        if self.design.kind != "barrel" and self.line is not None:
            b += [-self.line, self.thickness - self.line]
        else:
            b += [min(b) - 12, max(b) + 12]
        return min(a), max(a), min(b), max(b), deep

    def depth(self, cut):
        return self.thickness + THROUGH if cut.through else cut.depth

    def layout_views(self):
        a0, a1, b0, b1, deep = self.extent()
        pad = max(20.0, (a1 - a0) * 0.12)
        a0, a1 = a0 - pad, a1 + pad
        width, height = self.width() - 24, self.height() - 128
        scale = min(width / (a1 - a0), height / (b1 - b0 + deep + 8))
        left = 12 + (width - (a1 - a0) * scale) / 2
        spare = max(0, height - (b1 - b0 + deep + 8) * scale)
        top = 42 + spare * 0.3
        below = top + (b1 - b0) * scale + 58 + spare * 0.2
        return {"a0": a0, "a1": a1, "b0": b0, "b1": b1, "deep": deep + 8, "scale": scale,
                "left": left, "top": top, "below": below}

    def view(self):
        # The scale holds still during a drag, or the drawing would run from the mouse.
        return self.frame or self.layout_views()

    def x(self, a):
        v = self.view()
        return v["left"] + (a - v["a0"]) * v["scale"]

    def y(self, b):
        v = self.view()
        return v["top"] + (b - v["b0"]) * v["scale"]

    def section_y(self, d):
        v = self.view()
        return v["below"] + d * v["scale"]

    def plan_path(self, cut):
        (a, b), (length, width) = self.design.center(cut), cut.size()
        path, r = QPainterPath(), cut.corner() * self.view()["scale"]
        path.addRoundedRect(
            QRectF(QPointF(self.x(a - length / 2), self.y(b - width / 2)),
                   QPointF(self.x(a + length / 2), self.y(b + width / 2))), r, r)
        return path

    def section_rect(self, cut):
        a, length = self.design.center(cut)[0], cut.size()[0]
        bottom = min(self.depth(cut), self.view()["deep"] + 20)
        return QRectF(QPointF(self.x(a - length / 2), self.section_y(0)),
                      QPointF(self.x(a + length / 2), self.section_y(bottom)))

    def handles(self):
        cut = self.current
        if cut is None or cut not in self.design.cuts:
            return {}
        (a, b), (length, width) = self.design.center(cut), cut.size()
        found = {"length": QPointF(self.x(a + length / 2), self.y(b))}
        if cut.shape != "hole":
            found["width"] = QPointF(self.x(a), self.y(b + width / 2))
        if not cut.through:
            found["depth"] = QPointF(self.x(a), self.section_y(cut.depth))
        return found

    # Mouse

    def hit(self, pos):
        for name, point in self.handles().items():
            if (point - pos).manhattanLength() < 2.4 * HANDLE:
                return name, self.current
        inside = [c for c in self.design.cuts
                  if self.plan_path(c).contains(pos) or self.section_rect(c).contains(pos)]
        if not inside:
            return None, None
        # The smallest one is on top, unless the chosen cut is under the mouse too.
        cut = self.current if self.current in inside else min(inside, key=lambda c: c.size()[0] * c.size()[1])
        return "move", cut

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton or not self.design:
            return
        action, cut = self.hit(event.position())
        inside = [c for c in self.design.cuts if self.plan_path(c).contains(event.position())]
        if cut is not None:
            self.current = cut
            self.selected.emit(cut)
        self.drag = action and {
            "action": action, "from": event.position(), "moved": False, "inside": inside,
            "cut": (cut.length, cut.width, cut.depth, cut.along, cut.across),
        }
        self.update()

    def mouseMoveEvent(self, event):
        if not self.design:
            return
        if not self.drag:
            action, _ = self.hit(event.position())
            self.setCursor({"length": Qt.SizeHorCursor, "width": Qt.SizeVerCursor, "depth": Qt.SizeVerCursor,
                            "move": Qt.SizeAllCursor}.get(action, Qt.ArrowCursor))
            return
        delta = event.position() - self.drag["from"]
        if not self.drag["moved"]:
            if delta.manhattanLength() < 4:
                return
            self.frame = self.layout_views()
            self.drag["moved"] = True
            self.begun.emit()
        snap = 0.1 if event.modifiers() & Qt.ShiftModifier else SNAP
        scale, cut, action = self.view()["scale"], self.current, self.drag["action"]
        length, width, depth, along, across = self.drag["cut"]

        def rounded(value):
            return round(round(value / snap) * snap, 3)

        if action == "move":
            self.design.set(cut, "along", rounded(along + delta.x() / scale))
            self.design.set(cut, "across", rounded(across + delta.y() / scale))
        elif action == "depth":
            self.design.set(cut, "depth", max(snap, rounded(depth + delta.y() / scale)))
        else:
            # The far side holds still when the position is measured to it.
            fixed = not cut.inside and (cut.from_top if action == "length" else cut.from_edge)
            reach = (delta.x() if action == "length" else delta.y()) / scale * (1 if fixed else 2)
            value = max(1.0, rounded((length if action == "length" else width) + reach))
            self.design.set(cut, action, value)
        self.changed.emit()
        self.update()

    def mouseReleaseEvent(self, event):
        if self.drag and not self.drag["moved"] and len(self.drag["inside"]) > 1 and self.drag["action"] == "move":
            cuts = self.drag["inside"]
            self.drag = None
            if self.clicked_again:
                self.current = cuts[(cuts.index(self.current) + 1) % len(cuts)] if self.current in cuts else cuts[0]
                self.selected.emit(self.current)
            self.clicked_again = True
        elif self.drag and self.drag["moved"]:
            self.clicked_again = False
        self.drag = self.frame = None
        self.update()

    clicked_again = False

    # Painting

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#141821"))
        if not self.design:
            return
        font = p.font()
        font.setPixelSize(12)
        p.setFont(font)
        v, barrel = self.view(), self.design.kind == "barrel"
        edges = QRectF(QPointF(self.x(v["a0"]), self.y(v["b0"])), QPointF(self.x(v["a1"]), self.y(v["b1"])))
        block = QRectF(QPointF(self.x(v["a0"]), self.section_y(0)),
                       QPointF(self.x(v["a1"]), self.section_y(self.thickness if barrel else v["deep"])))
        if not barrel and self.line is not None:
            edges.setTop(self.y(-self.line))
            edges.setBottom(self.y(self.thickness - self.line))
        p.setPen(Qt.NoPen)
        p.fillRect(edges, WOOD)
        p.fillRect(block, WOOD)
        p.setPen(QPen(WOOD_LINE, 1.5))
        known = not barrel and self.line is not None
        if known:
            p.drawLine(edges.topLeft(), edges.topRight())
            p.drawLine(edges.bottomLeft(), edges.bottomRight())
        p.drawLine(block.topLeft(), block.topRight())
        if barrel:
            p.drawLine(block.bottomLeft(), block.bottomRight())

        p.setPen(MUTED)
        p.drawText(QPointF(12, 18), "Door face, seen from above" if barrel else
                   f"{self.design.kind.capitalize()} edge, door face at the top")
        p.drawText(QPointF(12, self.section_y(0) - 8), "Section")
        p.drawText(QRectF(12, self.height() - 22, self.width() - 24, 18), Qt.AlignLeft, "← top of the door")
        if barrel:
            p.drawText(QRectF(12, 4, self.width() - 24, 18), Qt.AlignRight, "lock edge ↓")

        for cut in sorted(self.design.cuts, key=lambda c: -c.size()[0] * c.size()[1]):
            shade = max(0.3, 1 - self.depth(cut) / (v["deep"] + 10))
            fill = QColor.fromRgbF(0.36 * shade, 0.24 * shade, 0.12 * shade)
            chosen = cut is self.current
            p.setPen(QPen(ACTIVE if chosen else CUT, 2 if chosen else 1.4))
            p.setBrush(fill)
            p.drawPath(self.plan_path(cut))
        p.setBrush(QColor("#141821"))
        for cut in sorted(self.design.cuts, key=lambda c: self.depth(c) if c.size()[0] else 0):
            p.setPen(Qt.NoPen)
            p.drawRect(self.section_rect(cut))
        p.setBrush(Qt.NoBrush)
        for cut in self.design.cuts:
            if cut is not self.current:
                p.setPen(QPen(WOOD_LINE, 1.2))
                p.drawRect(self.section_rect(cut))
        self.draw_lines(p, v)
        if not self.design.cuts:
            p.setPen(TEXT)
            p.drawText(edges, Qt.AlignCenter, "Add a slot, a pocket or a hole,\nor open the ready made ones next to them")
        if self.current in self.design.cuts:
            p.setPen(QPen(ACTIVE, 2))
            p.drawRect(self.section_rect(self.current))
            self.draw_sizes(p, self.current)
            p.setPen(QPen(ACTIVE, 1.5))
            p.setBrush(QColor("#ffffff"))
            for point in self.handles().values():
                p.drawRect(QRectF(point.x() - HANDLE / 2 - 1, point.y() - HANDLE / 2 - 1, HANDLE + 2, HANDLE + 2))

    def draw_lines(self, p, v):
        """Where the door program starts the profile."""
        p.setPen(QPen(LINE, 1.2, Qt.DashLine))
        x, y = self.x(0), self.y(0)
        p.drawLine(QPointF(x, self.y(v["b0"]) - 8), QPointF(x, self.y(v["b1"]) + 4))
        p.drawLine(QPointF(self.x(v["a0"]), y), QPointF(self.x(v["a1"]), y))
        p.drawText(QPointF(x + 4, self.y(v["b0"]) - 4), "X")
        p.drawText(QPointF(self.x(v["a1"]) - 12, y - 4), "Y" if self.design.kind == "barrel" else "Z")

    def draw_sizes(self, p, cut):
        def text(key):
            name = cut.names.get(key)
            return f"{name}:{getattr(cut, key):g}" if name else f"{getattr(cut, key):g}"

        (a, b), (length, width) = self.design.center(cut), cut.size()
        y = self.y(self.view()["b1"]) + 18
        x0, x1 = self.x(a - length / 2), self.x(a + length / 2)
        self.arrow(p, QPointF(x0, y), QPointF(x1, y), ("Ø " if cut.shape == "hole" else "") + text("length"))
        if cut.shape != "hole":
            x = x1 + 16
            self.arrow(p, QPointF(x, self.y(b - width / 2)), QPointF(x, self.y(b + width / 2)), text("width"))
        box = self.section_rect(cut)
        x = box.right() + 16
        self.arrow(p, QPointF(x, box.top()), QPointF(x, box.bottom()), "through" if cut.through else text("depth"))

    @staticmethod
    def arrow(p, a, b, text):
        p.setPen(QPen(TEXT, 1.2))
        p.drawLine(a, b)
        flat = abs(a.y() - b.y()) < abs(a.x() - b.x())
        if (b - a).manhattanLength() > 14:
            for end, way in ((a, 1), (b, -1)):
                for side in (-3, 3):
                    p.drawLine(end, end + (QPointF(way * 6, side) if flat else QPointF(side, way * 6)))
        middle = (a + b) / 2
        width = p.fontMetrics().horizontalAdvance(text) + 8
        box = QRectF(middle.x() - width / 2, middle.y() - 8, width, 16) if flat else QRectF(middle.x() + 5, middle.y() - 8, width, 16)
        box.moveRight(min(box.right(), p.window().right() - 2))
        p.fillRect(box, QColor(20, 24, 33, 215))
        p.drawText(box, Qt.AlignCenter, text)
