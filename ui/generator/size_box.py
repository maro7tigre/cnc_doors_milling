"""A size in the generator: a fixed number, or a variable with its default."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLineEdit

from ..widgets.icons import icon
from .design import parse_size

FIXED, ADJUSTABLE = "#6f779a", "#86ead4"


class SizeBox(QLineEdit):
    committed = Signal(str, object)  # variable or "", value or None to keep it
    stepped = Signal(float)  # new value from the wheel or the arrow keys, the variable stays
    switched = Signal()
    refused = Signal(str)

    def __init__(self, title, step=1.0, unit="mm", low=0.1):
        super().__init__()
        self.step, self.unit, self.low = step, unit, low
        self.name, self.value, self.shown = "", 0.0, ""
        self.setAccessibleName(title)
        self.setToolTip(f"{title}\n111 stays fixed. L1:111 can change in every profile, 111 is its default.")
        self.switch = self.addAction(icon("fixed", FIXED), QLineEdit.TrailingPosition)
        self.switch.triggered.connect(self.change_kind)
        self.editingFinished.connect(self.commit)

    def show_size(self, name, value):
        self.name, self.value = name, value
        number = f"{value:.3f}".rstrip("0").rstrip(".")
        self.shown = f"{name}:{number} {self.unit}" if name else f"{number} {self.unit}"
        self.setText(self.shown)
        self.setCursorPosition(0)
        self.switch.setIcon(icon("adjustable", ADJUSTABLE) if name else icon("fixed", FIXED))
        self.switch.setToolTip(
            "Profiles can change this size. Click to fix it." if name
            else "This size is fixed. Click to let profiles change it.")
        color = ADJUSTABLE if name else "#ffffff"
        self.setStyleSheet(f"QLineEdit {{color: {color};}}")

    def commit(self):
        if self.text() == self.shown:
            return
        try:
            name, value = parse_size(self.text())
        except ValueError as exc:
            self.setText(self.shown)
            self.refused.emit(str(exc))
            return
        self.committed.emit(name, value)

    def change_kind(self):
        self.commit()
        self.switched.emit()

    def nudge(self, steps):
        self.commit()
        self.stepped.emit(round(max(self.low, self.value + steps * self.step), 3))

    def wheelEvent(self, event):
        # Without the focus, the wheel scrolls the panel.
        if self.hasFocus() and event.angleDelta().y():
            self.nudge(1 if event.angleDelta().y() > 0 else -1)
            event.accept()
        else:
            event.ignore()

    def keyPressEvent(self, event):
        steps = {Qt.Key_Up: 1, Qt.Key_Down: -1, Qt.Key_PageUp: 10, Qt.Key_PageDown: -10}.get(event.key())
        if steps:
            self.nudge(steps)
        elif event.key() == Qt.Key_Escape and self.text() != self.shown:
            self.setText(self.shown)
        else:
            super().keyPressEvent(event)
