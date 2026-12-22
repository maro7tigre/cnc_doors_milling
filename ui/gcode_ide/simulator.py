"""Interactive orthographic preview of source-indexed toolpaths."""

import math
from .program import DEFAULT_DIAMETER
from .door_model import Door, door_scene, profile_scene
from .door_view import DoorView
from PySide6.QtCore import QPointF, Qt, Signal, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF, QTransform, QIcon, QPixmap
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QToolButton,
    QComboBox,
    QDoubleSpinBox,
    QLabel,
    QSlider,
    QStackedWidget,
    QTabBar,
)

VIEWS = {"Iso": (45, -35.26438968), "XY": (0, 90), "XZ": (0, 0), "YZ": (-90, 0)}


def projection(angles):
    """Orthographic camera basis shared by rendering and picking."""
    yaw, pitch = map(math.radians, angles)
    c, s = math.cos(yaw), math.sin(yaw)
    u, v = math.sin(pitch), math.cos(pitch)

    def project(point):
        x, y, z = point
        return QPointF(c * x - s * y, -u * (s * x + c * y) - v * z)

    return project


def distance(p, a, b):
    dx, dy = b.x() - a.x(), b.y() - a.y()
    t = ((p.x() - a.x()) * dx + (p.y() - a.y()) * dy) / (dx * dx + dy * dy or 1)
    return (p - (a + (b - a) * max(0, min(1, t)))).manhattanLength()


class Canvas(QWidget):
    picked = Signal(int)
    rotated = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setMinimumSize(130, 100)
        self.moves = []
        self.paths = []
        self.selected = set()
        self.angles = VIEWS["Iso"]
        self.orbit = None
        self.zoom = 1
        self.pan = QPointF()
        self.drag = None
        self.limit = 0
        self.last_pick = None
        self.rapid = True
        self.diameter = DEFAULT_DIAMETER
        self.snapshot = False

    def rebuild(self):
        project = projection(self.angles)
        self.paths = [QPolygonF([project(p) for p in m.points]) for m in self.moves]
        if self.paths:
            bounds = [p.boundingRect() for p in self.paths]
            self.left = min(b.left() for b in bounds)
            self.top = min(b.top() for b in bounds)
            self.w = max(b.right() for b in bounds) - self.left
            self.h = max(b.bottom() for b in bounds) - self.top
        self.last_pick = None
        self.update()

    def fit(self):
        self.zoom = 1
        self.pan = QPointF()
        self.update()

    def transform(self):
        tr = QTransform()
        tr.translate(self.width() / 2 + self.pan.x(), self.height() / 2 + self.pan.y())
        scale = self.zoom * min(
            (self.width() - 46) / (self.w + self.diameter),
            (self.height() - 52) / (self.h + self.diameter),
        )
        tr.scale(scale, scale)
        tr.translate(-self.left - self.w / 2, -self.top - self.h / 2)
        return tr

    def visible(self):
        for n in range(self.limit):
            move = self.moves[n]
            active = move.line in self.selected or bool(self.selected.intersection(move.calls))
            if move.mode or self.rapid or active:
                yield move, self.paths[n], active

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#141821"))
        p.setRenderHint(QPainter.Antialiasing)
        if not self.paths:
            p.setPen(QColor("#adb9d1"))
            p.drawText(self.rect(), Qt.AlignCenter, "No motion to display")
            return
        tr = self.transform()
        step = 10 ** math.ceil(math.log10(32 / tr.m11()))
        origin = tr.map(QPointF())
        pitch = step * tr.m11()
        p.setPen(QPen(QColor("#252d3d"), 1))
        for start, extent, vertical in [
            (origin.x(), self.width(), True),
            (origin.y(), self.height(), False),
        ]:
            pos = start % pitch
            while pos < extent:
                if vertical:
                    p.drawLine(int(pos), 0, int(pos), self.height())
                else:
                    p.drawLine(0, int(pos), self.width(), int(pos))
                pos += pitch
        # A screen-space width guide, independent of cutter compensation.
        width = min(4096, self.diameter * tr.m11())
        if width > 2:
            p.setPen(QPen(QColor("#1c3c43"), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            for move, path, _ in self.visible():
                if move.mode:
                    poly = tr.map(path)
                    if poly.boundingRect().isNull():
                        p.drawPoint(poly.first())
                    else:
                        p.drawPolyline(poly)
        active_paths = []
        for move, path, active in self.visible():
            if active:
                active_paths.append(path)
                continue
            pen = QPen(
                QColor(("#e79b64", "#64d8bf", "#78baff", "#78baff")[move.mode]),
                3.5 if self.snapshot else 1.6,
            )
            if not move.mode:
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            poly = tr.map(path)
            if poly.boundingRect().isNull():
                p.drawEllipse(poly.first(), 2, 2)
            else:
                p.drawPolyline(poly)
        p.setPen(QPen(QColor("#ffe260"), 3))
        for path in active_paths:
            poly = tr.map(path)
            p.drawPolyline(poly)
            p.drawEllipse(poly.last(), 4, 4)
        if self.snapshot:
            return
        if self.limit:
            p.setPen(QPen(QColor("#ffffff"), 2))
            p.drawEllipse(tr.map(self.paths[self.limit - 1].last()), 5, 5)
        p.setPen(QColor("#afbdd2"))
        p.drawText(12, self.height() - 10, f"Grid  {step:g} mm")

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self.orbit = (event.position(), self.angles)
            self.setCursor(Qt.ClosedHandCursor)
        elif event.button() == Qt.LeftButton:
            self.drag = event.position()
            self.anchor = self.pan

    def mouseMoveEvent(self, event):
        if self.orbit is not None:
            start, (yaw, pitch) = self.orbit
            delta = event.position() - start
            self.angles = (yaw + delta.x() * 0.5, pitch + delta.y() * 0.5)
            self.rebuild()
            self.rotated.emit()
        elif self.drag is not None:
            self.pan = self.anchor + event.position() - self.drag
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.RightButton:
            self.orbit = None
            self.unsetCursor()
            return
        if self.drag is None:
            return
        pos = event.position()
        delta = (pos - self.drag).manhattanLength()
        self.drag = None
        if delta > 4 or not self.paths:
            return
        tr = self.transform()
        hits = {}
        for move, path, _ in self.visible():
            poly = tr.map(path)
            if not poly.boundingRect().adjusted(-8, -8, 8, 8).contains(pos):
                continue
            d = min(distance(pos, poly[n - 1], poly[n]) for n in range(1, len(poly)))
            if d <= 8:
                hits[move.line] = min(hits.get(move.line, 9), d)
        if hits:
            lines = sorted(hits, key=hits.get)
            index = 0
            if (
                self.last_pick
                and (pos - self.last_pick[0]).manhattanLength() < 4
                and self.last_pick[1] in lines
            ):
                index = (lines.index(self.last_pick[1]) + 1) % len(lines)
            self.last_pick = (pos, lines[index])
            self.picked.emit(lines[index])

    def wheelEvent(self, event):
        old = self.zoom
        self.zoom = min(500, max(0.05, old * 1.2 ** (event.angleDelta().y() / 120)))
        q = event.position() - QPointF(self.width() / 2, self.height() / 2)
        self.pan = q - (q - self.pan) * (self.zoom / old)
        self.update()


class Simulator(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet("""
            QWidget {background:#202635;color:#dbe5f7;font:12px sans-serif;}
            QDoubleSpinBox {background:#141821;color:#86ead4;padding:5px;border:0;border-radius:4px;}
            QToolButton,QComboBox {padding:5px 6px;border:0;border-radius:5px;background:#30394c;}
            QToolButton:checked {background:#244840; color:#89ead3;}
            QToolButton:hover,QComboBox:hover {background:#394966;}
            QSlider::groove:horizontal {background:#39445b;height:4px;border-radius:2px;}
            QSlider::sub-page:horizontal {background:#60cbb6;border-radius:2px;}
            QSlider::handle:horizontal {background:#bcfff0;width:10px;margin:-3px 0;border-radius:5px;}
            QLabel {color:#b2bfd4;}
            QTabBar::tab {background:transparent;color:#b2bfd4;padding:6px 14px;border-bottom:2px solid transparent;}
            QTabBar::tab:selected {color:#89ead3;border-bottom:2px solid #60cbb6;}
            QTabBar::tab:hover {color:#ffffff;}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 7, 8, 7)
        layout.setSpacing(7)
        self.tabs = QTabBar()
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.addTab("Toolpath")
        self.tabs.addTab("3D cut" if editor.fragment else "3D door")
        self.tabs.setTabToolTip(1, "Watch the program cut the wood")
        self.tabs.setStyleSheet("QTabBar::tab {padding:4px 14px; margin:0;}")
        layout.addWidget(self.tabs)
        tools = QHBoxLayout()
        layout.addLayout(tools)
        self.by_line = {}
        self.door = DoorView(self)
        self.scene = None
        self.own_diameter = True
        self.scene_moves = None
        self.canvas = Canvas(self)
        self.canvas.picked.connect(editor.reveal)
        self.view = QComboBox()
        self.home = QToolButton(self.canvas)
        icon = QPixmap(32, 32)
        icon.fill(Qt.transparent)
        with QPainter(icon) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(QColor("#cfecf2"), 2.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPolyline(
                QPolygonF(
                    [
                        QPointF(x, y)
                        for x, y in (
                            (2, 15),
                            (16, 3),
                            (30, 15),
                            (26, 12),
                            (26, 28),
                            (19, 28),
                            (19, 19),
                            (13, 19),
                            (13, 28),
                            (6, 28),
                            (6, 12),
                        )
                    ]
                )
            )
        self.home.setIcon(QIcon(icon))
        self.home.setFixedSize(28, 28)
        self.home.move(8, 8)
        self.home.setToolTip("Reset to isometric view and fit")
        self.home.setAccessibleName("Reset view")
        self.home.clicked.connect(self.reset_view)
        self.view.addItems(list(VIEWS))
        self.view.setPlaceholderText("Free")
        self.canvas.rotated.connect(lambda: self.view.setCurrentIndex(-1))
        self.view.currentTextChanged.connect(self.change_view)
        self.view.setToolTip("View projection")
        self.tool_label = QLabel("Tool Ø")
        self.diameter = QDoubleSpinBox()
        self.diameter.setRange(0.01, 1000)
        self.diameter.setValue(DEFAULT_DIAMETER)
        self.diameter.setSuffix(" mm")
        self.diameter.setKeyboardTracking(False)
        self.diameter.setMinimumWidth(78)
        self.diameter.setAccessibleName("Simulated tool diameter in millimeters")
        self.diameter.setToolTip("Sets #5410 and the shaded feed width. Preview only.")
        self.diameter.valueChanged.connect(self.change_diameter)
        tools.addWidget(self.tool_label)
        tools.addWidget(self.diameter)
        tools.addStretch()
        tools.addWidget(self.view)
        self.place = QComboBox()
        self.place.setToolTip("Move the camera to one cut")
        self.place.setAccessibleName("Cut to look at")
        self.place.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.place.activated.connect(lambda _: self.look())
        tools.addWidget(self.place)
        fit = QToolButton()
        fit.setText("Fit")
        fit.clicked.connect(self.fit)
        tools.addWidget(fit)
        self.rapid_button = rapid = QToolButton()
        rapid.setText("Rapids")
        rapid.setCheckable(True)
        rapid.setChecked(True)
        rapid.toggled.connect(self.toggle_rapid)
        rapid.setToolTip("Show dashed rapid travel moves")
        tools.addWidget(rapid)
        self.path_button = QToolButton()
        self.path_button.setText("Path")
        self.path_button.setCheckable(True)
        self.path_button.setToolTip("Draw the toolpath over the 3D door")
        self.path_button.toggled.connect(lambda on: self.door.call("showPath", on))
        tools.addWidget(self.path_button)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.canvas)
        self.stack.addWidget(self.door)
        layout.addWidget(self.stack, 1)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:#efbe79;")
        self.note.hide()
        layout.addWidget(self.note)
        self.door.setToolTip(
            "Left-drag to turn the door, right-drag to pan, scroll to zoom."
        )
        self.canvas.setToolTip(
            "Orange dashes show rapids, green lines show feeds, blue curves show arcs.\n"
            "Yellow marks the selected source line. Click again to cycle overlaps.\n"
            "Left-drag to pan, right-drag to rotate, scroll to zoom. Shading illustrates tool width."
        )
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.play = QToolButton()
        self.play.setText("Play")
        self.play.setCheckable(True)
        self.play.setToolTip("Replay one programmed move per step. Timing is illustrative.")
        self.play.toggled.connect(self.playback)
        controls.addWidget(self.play)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.valueChanged.connect(self.seek)
        controls.addWidget(self.slider)
        self.status = QLabel()
        controls.addWidget(self.status)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.advance)
        self.tabs.currentChanged.connect(self.change_tab)
        self.change_tab(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = self.width() < 350
        if self.diameter.isVisibleTo(self):
            self.tool_label.setText("Ø" if compact else "Tool Ø")
        self.diameter.setMaximumWidth(84 if compact else 110)
        self.rapid_button.setText("G0" if compact else "Rapids")

    def change_diameter(self, value):
        self.canvas.diameter = value
        self.editor.schedule_analysis()

    def lock_diameter(self):
        """Leave the tool to the window around the simulator."""
        self.own_diameter = False
        self.show_diameter()

    def in_3d(self):
        return self.tabs.currentIndex() == 1

    def change_tab(self, index):
        solid = index == 1
        for widget in (self.view, self.rapid_button):
            widget.setVisible(not solid)
        self.path_button.setVisible(solid)
        self.place.setVisible(solid and not self.editor.fragment)
        self.stack.setCurrentIndex(index)
        if solid:
            self.load_door()
        else:
            self.note.hide()
        self.show_diameter()

    def show_diameter(self):
        """A door is cut by several tools, so 3D takes each one from its profile type."""
        saved = {} if self.editor.fragment else self.editor.tool_diameters
        own = self.in_3d() and bool(saved)
        self.diameter.setVisible(self.own_diameter and not own)
        self.tool_label.setVisible(self.own_diameter)
        self.tool_label.setText("Tool Ø from profiles" if own else "Tool Ø")
        self.tool_label.setToolTip(
            "\n".join(f"{kind.capitalize()}: {d:g} mm" for kind, d in saved.items()) if own else ""
        )

    def load_door(self):
        """Hand the current moves to the 3D view, once per program."""
        moves = self.canvas.moves
        if self.scene_moves is moves:
            self.show_notes()
            self.seek_door()
            return
        self.scene_moves = moves
        editor, diameter = self.editor, self.diameter.value()
        if editor.fragment:
            sign = -1 if editor.dollar_variables_info.get("orientation") == "left" else 1
            text = editor.toPlainText().upper()
            # Either way of working from the point where the door program leaves the tool.
            relative = "G91" in text or "#<_Z>" in text
            self.scene = profile_scene(moves, editor.fragment, diameter, sign, relative)
        else:
            door = Door.read(editor.door_variables or editor.dollar_variables_info)
            self.scene = door and door_scene(moves, door, diameter, editor.tool_diameters)
        chosen = self.place.currentText()
        names = sorted({op["name"] for op in self.scene["operations"]}) if self.scene else []
        self.place.clear()
        self.place.addItems(["Whole door", *names])
        self.place.setCurrentIndex(max(0, self.place.findText(chosen)))
        self.door.call("load", self.scene, self.canvas.limit)
        self.look()
        self.pick_door()
        self.show_notes()

    def show_notes(self):
        notes = self.scene["notes"] if self.scene else []
        if not self.scene and not self.editor.fragment and self.scene_moves:
            notes = ["No cut reaches the door. Check the door size in Door Setup."]
        self.note.setText("\n".join(notes))
        self.note.setVisible(bool(notes))

    def seek_door(self):
        if self.door.ready:
            self.door.call("seek", self.canvas.limit, self.play.isChecked())
        elif self.scene_moves is not None:
            self.door.call("load", self.scene, self.canvas.limit)

    def pick_door(self):
        selected = self.canvas.selected
        moves = self.canvas.moves
        self.door.call("pick", [
            i for i, move in enumerate(moves)
            if move.line in selected or selected.intersection(move.calls)
        ])

    def look(self):
        """Aim at the chosen cut. A profile on its own is always seen up close."""
        name = self.place.currentText() if self.place.currentIndex() > 0 else ""
        if self.editor.fragment and self.scene:
            name = self.scene["operations"][0]["name"]
        self.door.call("look", name)

    def fit(self):
        if self.in_3d():
            self.look()
        else:
            self.canvas.fit()

    def reset_view(self):
        if self.view.currentText() == "Iso":
            self.change_view("Iso")
        else:
            self.view.setCurrentText("Iso")

    def change_view(self, name):
        if name not in VIEWS:
            return
        self.canvas.angles = VIEWS[name]
        self.canvas.rebuild()
        self.canvas.fit()

    def toggle_rapid(self, show):
        self.canvas.rapid = show
        self.canvas.update()

    def playback(self, playing):
        if playing:
            if self.slider.value() == self.slider.maximum():
                self.slider.setValue(0)
            self.timer.start(160)
        else:
            self.timer.stop()
        self.play.setText("Pause" if playing else "Play")

    def advance(self):
        self.slider.setValue(self.slider.value() + 1)
        if self.slider.value() == self.slider.maximum():
            self.play.setChecked(False)

    def seek(self, n):
        self.canvas.limit = n
        if n:
            self.editor.reveal(self.canvas.moves[n - 1].line, playback=True)
        self.canvas.update()
        if self.in_3d():
            self.seek_door()
        self.info()

    def info(self):
        n = self.canvas.limit
        suffix = "" if self.editor.program.complete else " · Partial"
        line = self.editor.textCursor().blockNumber() + 1
        matches = self.by_line.get(line, [])
        detail = ""
        if matches:
            if len(matches) > 1 and n == len(self.canvas.moves):
                detail = f" · {len(matches)} moves on this line"
            else:
                move = self.canvas.moves[n - 1] if n and n < len(self.canvas.moves) else matches[0]
                x, y, z = move.points[-1]
                detail = f" · G{move.mode}  X{x:.3f}  Y{y:.3f}  Z{z:.3f}"
        self.status.setText(f"{n} / {len(self.canvas.moves)}")
        self.status.setToolTip(f"Move {n} of {len(self.canvas.moves)} · L{line}{suffix}{detail}")
        self.slider.setToolTip(self.status.toolTip())

    def load(self, moves):
        self.play.setChecked(False)
        self.play.setEnabled(bool(moves))
        self.by_line = {}
        for move in moves:
            self.by_line.setdefault(move.line, []).append(move)
        self.canvas.moves = moves
        self.canvas.limit = len(moves)
        self.canvas.rebuild()
        self.slider.blockSignals(True)
        self.slider.setRange(0, len(moves))
        self.slider.setValue(len(moves))
        self.slider.blockSignals(False)
        # While an edit is being checked there are no moves. The last cut stays up until there are.
        if self.in_3d() and (moves or not self.editor.analysis_timer.isActive()):
            self.load_door()
        self.sync()

    def sync(self):
        self.canvas.selected = set(self.editor.getHighlightedLines())
        self.canvas.update()
        if self.in_3d():
            self.pick_door()
        self.info()
