"""Editable dimension annotations in a fixed snapshot coordinate system."""

from PySide6.QtCore import Qt, QPointF, QRectF, Signal, QLineF
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QWidget,
    QListWidget,
    QLineEdit,
    QPushButton,
    QDialogButtonBox,
    QTabBar,
    QComboBox,
    QDoubleSpinBox,
)
from ..widgets.screen_size import resize_to_screen
from ..widgets.icons import use_icon
from ..gcode_ide.cut_views import defaults, cut_sheet
from ..gcode_ide.snapshots import SIZE, encode_image, decode_image


def draw_arrow(painter, arrow, selected=False):
    x1, y1, x2, y2, label = arrow
    a, b = QPointF(x1, y1), QPointF(x2, y2)
    length = QLineF(a, b).length()
    if length < 1:
        return
    color = QColor("#ffffff" if selected else "#ffd36a")
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(color, 3))
    painter.setBrush(color)
    painter.drawLine(a, b)
    unit = (b - a) / length
    normal = QPointF(-unit.y(), unit.x())
    head = min(17, length / 3)
    for point, direction in ((a, 1), (b, -1)):
        base = point + unit * (direction * head)
        painter.drawPolygon(
            QPolygonF([point, base + normal * (head * 0.32), base - normal * (head * 0.32)])
        )
    if not label:
        return
    font = painter.font()
    font.setPixelSize(28)
    font.setBold(True)
    painter.setFont(font)
    width = min(SIZE - 12, painter.fontMetrics().horizontalAdvance(label) + 24)
    center = (a + b) / 2
    if width + 2 * head > length or abs(unit.y()) > 0.65:
        center += normal * (width / 2 + 14 if abs(unit.y()) > 0.65 else 32)
    rect = QRectF(
        max(6, min(SIZE - width - 6, center.x() - width / 2)),
        max(6, min(SIZE - 50, center.y() - 22)),
        width,
        44,
    )
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#111721"))
    painter.drawRoundedRect(rect, 8, 8)
    painter.setPen(color)
    painter.drawText(rect, Qt.AlignCenter, label)


def annotated_image(data):
    image = decode_image(data)
    if not image.isNull():
        with QPainter(image) as painter:
            for arrow in data["arrows"]:
                draw_arrow(painter, arrow)
    return image


class DimensionCanvas(QWidget):
    drawn = Signal(object)

    def __init__(self, background, arrows):
        super().__init__()
        self.setMinimumSize(280, 280)
        self.setCursor(Qt.CrossCursor)
        self.background = background
        self.arrows = arrows
        self.selected = -1
        self.start = self.end = None

    def image_rect(self):
        side = min(self.width(), self.height())
        return QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)

    def position(self, event):
        rect = self.image_rect()
        p = (event.position() - rect.topLeft()) * (SIZE / rect.width())
        p = QPointF(max(0, min(SIZE, p.x())), max(0, min(SIZE, p.y())))
        if self.start is not None and event.modifiers() & Qt.ShiftModifier:
            delta = p - self.start
            if abs(delta.x()) > abs(delta.y()):
                p.setY(self.start.y())
            else:
                p.setX(self.start.x())
        return p

    def paintEvent(self, event):
        with QPainter(self) as p:
            rect = self.image_rect()
            p.translate(rect.topLeft())
            p.scale(rect.width() / SIZE, rect.width() / SIZE)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            if self.background.isNull():
                p.setPen(QColor("#dbe5f7"))
                p.drawText(
                    QRectF(0, 0, SIZE, SIZE),
                    Qt.AlignCenter,
                    "No cut to show. Check the toolpath, direction and surface,\nthen click Rebuild or switch views.",
                )
                return
            p.drawPixmap(0, 0, self.background)
            for i, arrow in enumerate(self.arrows):
                draw_arrow(p, arrow, i == self.selected)
            if self.start is not None:
                draw_arrow(p, [self.start.x(), self.start.y(), self.end.x(), self.end.y(), ""])

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.image_rect().contains(event.position()):
            self.start = self.end = self.position(event)

    def mouseMoveEvent(self, event):
        if self.start is not None:
            self.end = self.position(event)
            self.update()

    def mouseReleaseEvent(self, event):
        if self.start is None or event.button() != Qt.LeftButton:
            return
        a, b = self.start, self.position(event)
        self.start = None
        if QLineF(a, b).length() >= 12:
            self.drawn.emit([a.x(), a.y(), b.x(), b.y(), ""])
        self.update()


class DimensionDialog(QDialog):
    def __init__(self, snapshot, existing=None, parent=None, *, program, diameter, kind):
        super().__init__(parent)
        self.setWindowTitle("Set dimension preview")
        resize_to_screen(self, 980, 760)
        self.setStyleSheet("""
            QDialog {background:#202635;}
            QTabBar::tab {color:#bac7dd;background:#293246;padding:8px 16px;border-bottom:2px solid #394258;}
            QTabBar::tab:selected {color:#87e8d4;background:#24423f;border-bottom-color:#64d8bf;}
            QDoubleSpinBox,QComboBox {color:white;background:#30394c;padding:5px;border-radius:4px;}
            QLabel {color:#cdd7eb;}
            QListWidget,QLineEdit {background:#141821;color:#ffda80;border:1px solid #414c64;
                border-radius:5px;padding:7px;}
            QListWidget::item {padding:7px;}
            QListWidget::item:selected {background:#305252;color:white;}
            QPushButton {background:#334158;color:white;border:0;border-radius:5px;padding:8px 12px;}
            QPushButton:hover {background:#45607a;}
            QPushButton:disabled {color:#8391a6;}
            QPushButton#apply {background:#236953;color:white;}
        """)
        self.snapshot = snapshot
        self.program = program
        self.diameter = diameter
        self.settings = defaults(program, kind)
        self.mode = 0
        self.drafts = {}
        background = decode_image(existing)
        if not background.isNull():
            self.mode = existing.get("mode", 1)
            self.settings = tuple(existing.get("stock", self.settings))
        elif program.complete:
            background = cut_sheet(program, diameter, *self.settings)
            if background.isNull():
                self.mode = 1
        arrows = [list(a) for a in existing["arrows"]] if existing else []
        self.canvas = DimensionCanvas(snapshot if background.isNull() else background, arrows)
        self.history = []
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.tabs = QTabBar()
        self.tabs.addTab("Cut views")
        self.tabs.addTab("Simulation")
        self.tabs.setCurrentIndex(self.mode)
        bar.addWidget(self.tabs)
        bar.addStretch()
        self.stock = QWidget()
        stock_bar = QHBoxLayout(self.stock)
        stock_bar.setContentsMargins(0, 0, 0, 0)
        stock_bar.addWidget(QLabel("Into stock"))
        self.direction = QComboBox()
        self.direction.addItems(["-Z", "+Z", "-Y", "+Y", "-X", "+X"])
        stock_bar.addWidget(self.direction)
        stock_bar.addWidget(QLabel("Surface"))
        self.surface = QDoubleSpinBox()
        self.surface.setRange(-1000000, 1000000)
        self.surface.setSuffix(" mm")
        stock_bar.addWidget(self.surface)
        self.apply_stock = QPushButton("Rebuild")
        self.apply_stock.setToolTip(
            "Use these settings on the current code. Clears arrows on this view. Undo restores them."
        )
        self.apply_stock.clicked.connect(self.rebuild_cut)
        stock_bar.addWidget(self.apply_stock)
        bar.addWidget(self.stock)
        self.tabs.currentChanged.connect(self.change_mode)
        layout.addWidget(
            QLabel(
                "Drag between two points, then type a label. Hold Shift for a horizontal or vertical line."
            )
        )
        row = QHBoxLayout()
        layout.addLayout(row, 1)
        row.addWidget(self.canvas, 1)
        panel = QWidget()
        panel.setFixedWidth(220)
        row.addWidget(panel)
        tools = QVBoxLayout(panel)
        tools.addWidget(QLabel("Dimensions"))
        self.items = QListWidget()
        tools.addWidget(self.items, 1)
        self.label = QLineEdit()
        self.label.setMaxLength(24)
        self.label.setPlaceholderText("e.g. L1 or 110 mm")
        tools.addWidget(self.label)
        hint = QLabel("Labels are entered manually. The drawing does not measure the part.")
        hint.setWordWrap(True)
        tools.addWidget(hint)
        actions = QHBoxLayout()
        tools.addLayout(actions)
        self.undo = use_icon(QPushButton(), "undo", "Undo")
        self.remove = use_icon(QPushButton(), "delete", "Delete the selected arrow")
        actions.addWidget(self.undo)
        actions.addWidget(self.remove)
        self.refresh = QPushButton("Use current simulation")
        self.refresh.setToolTip(
            "Replace the background and clear arrows. Undo restores the drawing."
        )
        self.refresh.setEnabled(not snapshot.isNull())
        tools.addWidget(self.refresh)
        self.buttons = buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setObjectName("apply")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.items.currentRowChanged.connect(self.select)
        self.label.textEdited.connect(self.rename)
        self.label.returnPressed.connect(self.canvas.setFocus)
        self.canvas.drawn.connect(self.add)
        self.remove.clicked.connect(self.delete)
        self.undo.clicked.connect(self.restore)
        self.refresh.clicked.connect(self.reset)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
            button.setDefault(False)
        self.reload(len(arrows) - 1)

    def change_mode(self, index):
        self.drafts[self.mode] = (
            self.canvas.background,
            self.canvas.arrows,
            self.history,
            self.canvas.selected,
        )
        self.mode = index
        if index not in self.drafts:
            bg = self.snapshot if index else cut_sheet(self.program, self.diameter, *self.settings)
            self.drafts[index] = (bg, [], [], -1)
        self.canvas.background, self.canvas.arrows, self.history, selection = self.drafts[index]
        self.reload(selection)

    def rebuild_cut(self):
        self.remember()
        self.settings = (self.direction.currentText(), self.surface.value())
        self.canvas.background = cut_sheet(self.program, self.diameter, *self.settings)
        self.canvas.arrows = []
        self.reload(-1)

    def reload(self, index):
        self.stock.setVisible(self.mode == 0)
        self.refresh.setVisible(self.mode == 1)
        self.direction.setCurrentText(self.settings[0])
        self.surface.setValue(self.settings[1])
        valid = not self.canvas.background.isNull()
        self.buttons.button(QDialogButtonBox.Save).setEnabled(valid)
        self.canvas.setEnabled(valid)
        self.items.clear()
        for n, arrow in enumerate(self.canvas.arrows):
            self.items.addItem(arrow[-1] or f"Arrow {n+1}")
        self.items.setCurrentRow(index)
        self.select(index)
        self.undo.setEnabled(bool(self.history))

    def select(self, index):
        self.canvas.selected = index
        self.remove.setEnabled(index >= 0)
        self.label.setEnabled(index >= 0)
        self.label.setText(self.canvas.arrows[index][-1] if index >= 0 else "")
        self.canvas.update()

    def remember(self):
        self.history = self.history[-19:]
        self.history.append(
            (
                self.canvas.background,
                [a.copy() for a in self.canvas.arrows],
                self.canvas.selected,
                self.settings,
            )
        )
        self.undo.setEnabled(True)

    def add(self, arrow):
        self.remember()
        self.canvas.arrows.append(arrow)
        self.reload(len(self.canvas.arrows) - 1)
        self.label.setFocus()

    def rename(self, text):
        index = self.canvas.selected
        if index >= 0:
            self.canvas.arrows[index][-1] = text
            self.items.item(index).setText(text or f"Arrow {index+1}")
            self.canvas.update()

    def delete(self):
        self.remember()
        self.canvas.arrows.pop(self.canvas.selected)
        self.reload(len(self.canvas.arrows) - 1)

    def reset(self):
        self.remember()
        self.canvas.background = self.snapshot
        self.canvas.arrows = []
        self.reload(-1)

    def restore(self):
        self.canvas.background, self.canvas.arrows, index, settings = self.history.pop()
        if self.mode == 0:
            self.settings = settings
        self.reload(index)

    def drawing(self):
        return {
            "mode": self.mode,
            "stock": list(self.settings),
            "png": encode_image(self.canvas.background),
            "arrows": self.canvas.arrows,
        }
