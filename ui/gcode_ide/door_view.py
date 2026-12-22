"""The door being cut in 3D, drawn by the bundled page in `door3d`."""

import json
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QLabel, QStackedLayout, QWidget

PAGE = Path(__file__).with_name("door3d") / "index.html"


class DoorView(QWidget):
    """Starts the web view the first time it is shown, so the toolpath tab stays light."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(130, 100)
        self.stack = QStackedLayout(self)
        self.message = QLabel("Starting the 3D view…")
        self.message.setAlignment(Qt.AlignCenter)
        self.message.setWordWrap(True)
        self.message.setStyleSheet("background:#141821;color:#adb9d1;")
        self.stack.addWidget(self.message)
        self.page = None
        self.ready = False
        self.waiting = {}

    def showEvent(self, event):
        super().showEvent(event)
        if self.page is None:
            self.start()

    def start(self):
        try:
            from PySide6.QtWebEngineCore import QWebEngineSettings
            from PySide6.QtWebEngineWidgets import QWebEngineView
        except ImportError:
            self.message.setText("The 3D view needs the full PySide6 package:\npip install PySide6")
            return
        view = QWebEngineView(self)
        view.setContextMenuPolicy(Qt.NoContextMenu)
        view.setAcceptDrops(False)
        self.page = view.page()
        self.page.setBackgroundColor(QColor("#141821"))
        # The page is split into modules, which Chromium blocks between local files by default.
        self.page.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        self.page.titleChanged.connect(self.started)
        self.stack.addWidget(view)
        self.stack.setCurrentWidget(view)
        view.load(QUrl.fromLocalFile(str(PAGE.resolve())))

    def started(self, title):
        if title == "ready" and not self.ready:
            self.ready = True
            for name in ("load", "look", "showPath", "pick"):
                if name in self.waiting:
                    self.call(name, *self.waiting[name])
            self.waiting.clear()
        elif title == "no-webgl":
            self.message.setText("This computer cannot show 3D. The toolpath tab still works.")
            self.stack.setCurrentWidget(self.message)

    def call(self, name, *args):
        """Run a function of the page. Before it has loaded, only the last call of each counts."""
        if self.ready:
            self.page.runJavaScript(f"door.{name}(...{json.dumps(args)})")
        else:
            self.waiting[name] = args
