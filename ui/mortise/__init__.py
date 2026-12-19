"""Offline drawing editor for hinge and lock type templates."""

import hashlib
import json
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from shiboken6 import isValid
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QMessageBox, QVBoxLayout,
)


def fingerprint(source):
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


class MortiseStudio(QDialog):
    """Keep the drawing isolated until the operator applies it to a type."""

    def __init__(self, parent, family, name, diameter, drawing=None):
        from PySide6.QtWebEngineWidgets import QWebEngineView

        super().__init__(parent)
        self.setWindowTitle(f"Mortise Studio · {family.capitalize()} type")
        self.setWindowFlag(Qt.WindowMaximizeButtonHint)
        bounds = self.screen().availableGeometry()
        self.resize(min(1300, bounds.width() - 40), min(900, bounds.height() - 60))
        self.result_data = None
        self.confirm_source = None
        self.view = QWebEngineView(self)
        self.view.setContextMenuPolicy(Qt.NoContextMenu)
        self.view.setAcceptDrops(False)
        self.view.page().setBackgroundColor(self.palette().window().color())
        self.buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        for label, action in [
            ("New", self.new_design),
            ("Open drawing…", self.open_design),
            ("Save drawing…", lambda: self.request(False)),
        ]:
            self.buttons.addButton(label, QDialogButtonBox.ActionRole).clicked.connect(action)
        self.apply = self.buttons.addButton("Apply to Type", QDialogButtonBox.AcceptRole)
        for button in self.buttons.buttons():
            button.setAutoDefault(False)
        self.buttons.accepted.connect(lambda: self.request(True))
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.buttons)
        self.buttons.setEnabled(False)
        args = [int(family == "lock"), name, diameter, drawing]
        self.view.loadFinished.connect(lambda ok: self.initialize(ok, args))
        self.view.load(QUrl.fromLocalFile(str(Path(__file__).with_name("index.html").resolve())))

    def initialize(self, ok, args):
        if not ok:
            self.loaded(None)
            return
        self.view.page().runJavaScript(
            f"initialize(...{json.dumps(args, allow_nan=False)})", self.loaded
        )

    def loaded(self, error):
        if not isValid(self) or not self.isVisible():
            return
        if error != "":
            QMessageBox.warning(self, "Cannot open Studio", error or "Studio failed to load.")
            self.reject()
            return
        self.buttons.setEnabled(True)

    def new_design(self):
        self.view.page().runJavaScript("loadDesign(blank())")

    def open_design(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open drawing", "", "Drawing (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as stream:
                data = json.loads(stream.read(500001))
            payload = json.dumps(data, allow_nan=False)
        except (OSError, ValueError, RecursionError) as exc:
            QMessageBox.warning(self, "Invalid drawing", str(exc))
            return

        def opened(error):
            if isValid(self) and self.isVisible() and error:
                QMessageBox.warning(self, "Cannot import drawing", error)

        self.view.page().runJavaScript(f"restoreDesign({payload})", opened)

    def request(self, apply):
        self.buttons.setEnabled(False)
        self.view.page().runJavaScript(
            f"studioResult({json.dumps(apply)})", lambda raw: self.receive(raw, apply)
        )

    def receive(self, raw, apply):
        if not isValid(self) or not self.isVisible():
            return
        self.buttons.setEnabled(True)
        result = json.loads(raw or "{}")
        if "drawing" not in result:
            QMessageBox.warning(self, "Check drawing", result.get("error", "No drawing received."))
            return
        if apply:
            if self.confirm_source and not self.confirm_source(result["source"]):
                return
            self.result_data = result
            self.accept()
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save drawing", "Design.mortise.json", "Drawing (*.json)"
        )
        if path:
            try:
                Path(path).write_text(json.dumps(result["drawing"], indent=2), encoding="utf-8")
            except OSError as exc:
                QMessageBox.warning(self, "Cannot save drawing", str(exc))
