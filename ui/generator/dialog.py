"""The generator window: cuts and sizes on the left, the drawing, and what it cuts on the right."""

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel,
    QListWidgetItem, QMenu, QMessageBox, QScrollArea, QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

from ..gcode_ide import GCodeEditor
from ..widgets.icons import icon, icon_label, use_icon
from ..widgets.themed_widgets import (
    GreenButton, PurpleButton, ThemedGroupBox, ThemedLineEdit, ThemedListWidget, ThemedSplitter,
)
from .board import Board
from .design import EXTRAS, SIZES, Design, new_cut, presets
from .gcode import generate
from .size_box import SizeBox

STYLE = """
    GeneratorDialog, QScrollArea, QWidget#fields {background-color: #282a36; color: #ffffff;}
    SizeBox, QComboBox {background-color: #1d1f28; color: #ffffff; border: 1px solid #6f779a;
        border-radius: 4px; padding: 4px; min-height: 18px;}
    SizeBox:focus, QComboBox:focus {border: 1px solid #BB86FC;}
    QComboBox QAbstractItemView {background-color: #1d1f28; color: #ffffff; selection-background-color: #44475c;}
    QToolButton {color: #ffffff; background: #44475c; border: 0; border-radius: 4px; padding: 6px 10px;}
    QToolButton:hover {background: #6f779a;}
    QToolButton:checked {background: #254940;}
    QToolButton:disabled {color: #6f779a; background: #33364a;}
    QToolButton::menu-indicator {image: none;}
    QMenu {background: #1d1f28; color: #ffffff; border: 1px solid #6f779a;}
    QMenu::item {padding: 7px 16px;}
    QMenu::item:selected {background: #44475c;}
"""
TABS = """
    QTabWidget::pane {border: 0; background: #202635;}
    QTabBar::tab {background: #242a39; color: #b7c1d6; border-bottom: 2px solid #343b50;
        height: 34px; padding: 0 16px;}
    QTabBar::tab:selected {background: #202635; color: #82e4cd; border-bottom: 2px solid #64d8bf;}
"""


class GeneratorDialog(QDialog):
    def __init__(self, kind, design=None, main_window=None, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.main_window = main_window
        self.design = design.copy() if design else Design(kind, tool=8 if kind == "barrel" else 15)
        self.current = self.design.cuts[0] if self.design.cuts else None
        self.past, self.future = [], []
        self.loading = False
        self.refusal = ""  # why the last typed size was not taken
        self.source = ""
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self.build)

        self.setWindowTitle(f"G-code generator, {kind}")
        self.setWindowFlags(Qt.Dialog | Qt.WindowTitleHint | Qt.WindowSystemMenuHint |
                            Qt.WindowMinimizeButtonHint | Qt.WindowMaximizeButtonHint | Qt.WindowCloseButtonHint)
        self.setStyleSheet(STYLE)
        bounds = self.screen().availableGeometry()
        self.resize(min(1400, bounds.width() - 40), min(850, bounds.height() - 60))
        layout = QVBoxLayout(self)
        layout.addLayout(self.create_toolbar())
        split = ThemedSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        split.addWidget(self.create_fields())
        self.board = Board()
        self.board.selected.connect(self.select)
        self.board.begun.connect(self.remember)
        self.board.changed.connect(self.dragged)
        split.addWidget(self.board)
        split.addWidget(self.create_result())
        split.setSizes([330, 560, 480])
        split.setStretchFactor(1, 1)
        split.setStretchFactor(2, 1)
        layout.addWidget(split, 1)
        layout.addLayout(self.create_footer())
        self.read_door()
        self.show_design()

    # Building the window

    def create_toolbar(self):
        row = QHBoxLayout()
        for shape in ("slot", "pocket", "hole"):
            button = use_icon(PurpleButton(), f"add_{shape}", f"Add a {shape}", "#BB86FC", 30)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _, s=shape: self.add(s))
            row.addWidget(button)
        start = use_icon(QToolButton(), "ready_made", "Start from a ready made drawing", size=30)
        start.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(start)
        for name in presets(self.kind):
            menu.addAction(icon(self.kind), name, lambda n=name: self.start_from(n))
        start.setMenu(menu)
        row.addWidget(start)
        row.addStretch()
        self.undo_button, self.redo_button = QToolButton(), QToolButton()
        for button, text, action, keys in (
            (self.undo_button, "Undo", self.undo, QKeySequence.Undo),
            (self.redo_button, "Redo", self.redo, QKeySequence.Redo),
        ):
            use_icon(button, text.lower(), f"{text} ({QKeySequence(keys).toString()})", size=26)
            button.clicked.connect(action)
            QShortcut(keys, self).activated.connect(action)
            row.addWidget(button)
        return row

    def size_box(self, key, title, step=1.0, unit="mm", low=0.1):
        box = SizeBox(title, step, unit, low)
        box.committed.connect(lambda name, value: self.bind(key, name, value))
        box.stepped.connect(lambda value: self.resize_to(key, value))
        box.switched.connect(lambda: self.switch(key))
        box.refused.connect(self.refuse)
        self.sizes[key] = box
        return box

    def choice(self, name, tip, action, checkable=True):
        button = use_icon(QToolButton(), name, tip, size=24, checked="#86ead4" if checkable else None)
        button.setCheckable(checkable)
        button.clicked.connect(action)
        return button

    def create_fields(self):
        panel = QWidget(objectName="fields")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 8, 0)

        box = ThemedGroupBox("Cuts, in milling order")
        inside = QVBoxLayout(box)
        self.list = ThemedListWidget()
        self.list.setIconSize(QSize(22, 22))
        self.list.setFixedHeight(118)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.currentRowChanged.connect(self.pick_row)
        inside.addWidget(self.list)
        row = QHBoxLayout()
        self.up, self.down, self.delete = QToolButton(), QToolButton(), QToolButton()
        for button, text, action in (
            (self.up, "up", lambda: self.move(-1)), (self.down, "down", lambda: self.move(1)),
            (self.delete, "delete", self.remove),
        ):
            use_icon(button, text, {"up": "Mill it earlier", "down": "Mill it later", "delete": "Delete this cut"}[text])
            button.clicked.connect(action)
            row.addWidget(button)
        row.insertStretch(2)
        inside.addLayout(row)
        layout.addWidget(box)

        self.cut_box = ThemedGroupBox("Selected cut")
        self.cut_form = form = QFormLayout(self.cut_box)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.setLabelAlignment(Qt.AlignCenter)
        self.sizes, self.pictures = {}, {}
        self.name = ThemedLineEdit()
        self.name.setToolTip("Name of the cut")
        self.name.setAccessibleName("Name of the cut")
        self.name.editingFinished.connect(self.rename)
        form.addRow(icon_label("edit", "Name"), self.name)
        for key, title in (("length", "Length"), ("width", "Width"), ("radius", "Corner radius"), ("depth", "Depth")):
            low = 0 if key == "radius" else 0.1
            self.pictures[key] = icon_label(key, title)
            form.addRow(self.pictures[key], self.size_box(key, title, 0.5 if key == "radius" else 1, low=low))
        self.through = self.choice("through", "Cut through the door", lambda on: self.edit("through", on))
        self.drill = self.choice(
            "drill", "Drill it out first\nA row of plunges before the passes. Good for deep lock bodies.",
            lambda on: self.edit("drill", on))
        ways = QHBoxLayout()
        ways.addWidget(self.drill)
        ways.addWidget(self.through)
        ways.addStretch()
        form.addRow("", ways)
        self.position = QComboBox()
        self.position.setToolTip("On its own, or centred in an earlier cut")
        self.position.setAccessibleName("Position")
        self.position.activated.connect(self.place)
        form.addRow(icon_label("position", "Position"), self.position)
        self.references = {}
        side = "Y" if self.kind == "barrel" else "Z"
        for key, line, reference, near, tip in (
            ("along", "X", "from_top", "to_end", "top end"), ("across", side, "from_edge", "to_edge", "near edge"),
        ):
            title = f"Distance from the {line} line"
            box_, row = self.size_box(key, title, low=-3000), QHBoxLayout()
            row.addWidget(box_, 1)
            first = self.choice(near, f"Measured to its {tip}", lambda _, r=reference: self.measure(r, True))
            middle = self.choice("to_middle" if key == "along" else "to_center", "Measured to its middle",
                                 lambda _, r=reference: self.measure(r, False))
            row.addWidget(first)
            row.addWidget(middle)
            self.references[reference] = first, middle
            self.pictures[key] = icon_label(key, title)
            form.addRow(self.pictures[key], row)
        hint = QLabel("111 is fixed. <span style='color:#86ead4'>L1:111</span> can change in every profile.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #9aa3bd;")
        row = QHBoxLayout()
        row.addWidget(hint, 1)
        row.addWidget(self.choice("fixed", "Fix every size of the drawing", lambda: self.change_all(False), False))
        row.addWidget(self.choice("adjustable", "Give every size of the cuts an L variable",
                                  lambda: self.change_all(True), False))
        form.addRow(row)
        layout.addWidget(self.cut_box)

        box = ThemedGroupBox("Tool and feeds")
        form = QFormLayout(box)
        form.setLabelAlignment(Qt.AlignCenter)
        for key, title, step, unit in (
            ("tool", "Real diameter of the cutter", 1, "mm"), ("feed", "Cut feed", 100, "mm/min"),
            ("plunge", "Plunge feed", 100, "mm/min"), ("step", "Depth per pass", 0.5, "mm"),
        ):
            form.addRow(icon_label(key, title), self.size_box(key, title, step, unit))
        layout.addWidget(box)
        layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(310)
        scroll.setWidget(panel)
        return scroll

    def create_result(self):
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setStyleSheet(TABS)
        self.tabs.setMinimumWidth(330)
        self.tabs.tabBar().setDrawBase(False)
        self.editor = GCodeEditor(self, fragment=self.kind)
        self.editor.setReadOnly(True)
        if self.main_window:
            self.editor.set_dollar_variables_info(self.main_window.get_dollar_variable())
        self.editor.program_changed.connect(lambda _: self.report())
        self.tabs.addTab(self.editor, icon("gcode"), "G-code")
        self.editor.attach_simulation_tab(self.tabs)
        self.tabs.setTabIcon(1, icon("simulator"))
        simulator = self.editor.simulator
        # The tool is chosen on the left. A second field for it here could disagree.
        simulator.lock_diameter()
        simulator.tabs.setCurrentIndex(1)
        self.tabs.setCurrentWidget(simulator)
        return self.tabs

    def create_footer(self):
        row = QHBoxLayout()
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row.addWidget(self.message, 1)
        cancel = PurpleButton("Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        self.use = GreenButton("Use this G-code")
        self.use.setAutoDefault(False)
        self.use.clicked.connect(self.accept)
        row.addWidget(self.use)
        return row

    def read_door(self):
        """Place the door faces in the drawing with the current Door Setup."""
        value = self.main_window.get_dollar_variable if self.main_window else lambda name: None

        def read(name):
            try:
                return float(value(name))
            except (TypeError, ValueError):
                return None

        self.board.thickness = read("door_depth") or 40.0
        self.board.line = read({"hinge": "hinge_z_position", "lock": "lock_z_position"}.get(self.kind, ""))

    # Changing the design

    def remember(self, state=None):
        self.past.append(state or (self.design.copy(), self.index()))
        del self.past[:-100]
        self.future.clear()

    def index(self):
        return self.design.cuts.index(self.current) if self.current in self.design.cuts else -1

    def travel(self, source, target):
        if source:
            target.append((self.design.copy(), self.index()))
            self.design, index = source.pop()
            self.current = self.design.cuts[index] if 0 <= index < len(self.design.cuts) else None
            self.show_design()

    def undo(self):
        self.travel(self.past, self.future)

    def redo(self):
        self.travel(self.future, self.past)

    def edit(self, key, value):
        if self.loading or self.current is None or getattr(self.current, key) == value:
            return
        self.remember()
        setattr(self.current, key, value)
        if key == "through":
            self.current.names.pop("depth", None)
        self.show_design()

    def owner(self, key):
        return self.design if key in EXTRAS else self.current

    def refuse(self, reason):
        self.refusal = reason
        self.report()

    def bind(self, key, name, value):
        """Take what was typed in a size box."""
        before = self.design.copy(), self.index()
        try:
            self.design.bind(self.owner(key), key, name, value)
        except ValueError as exc:
            self.show_design(rebuild=False)
            self.refuse(str(exc))
            return
        if before[0] != self.design:
            self.remember(before)
        self.show_design()

    def resize_to(self, key, value):
        self.remember()
        self.design.set(self.owner(key), key, value)
        self.show_design()

    def switch(self, key):
        self.bind(key, "" if key in self.owner(key).names else self.design.next_name(), None)

    def change_all(self, adjustable):
        self.remember()
        self.design.free_all() if adjustable else self.design.fix_all()
        self.show_design()

    def rename(self):
        if not self.loading and self.current and self.name.text().strip() != self.current.name:
            self.remember()
            self.design.rename(self.current, self.name.text())
            self.show_design()

    def place(self, index):
        if self.current is None or self.position.itemData(index) == self.current.inside:
            return
        self.remember()
        host = self.position.itemData(index)
        if host:
            self.current.inside, self.current.along, self.current.across = host, 0.0, 0.0
            self.current.names.pop("along", None)
            self.current.names.pop("across", None)
        else:
            self.design.detach(self.current)
        self.show_design()

    def measure(self, key, first):
        """Change what a position is measured to, without moving the cut."""
        if self.current is None or getattr(self.current, key) == first:
            self.show_design(rebuild=False)
            return
        self.remember()
        a, b = self.design.center(self.current)
        setattr(self.current, key, first)
        moved = self.design.center(self.current)
        self.design.shift(self.current, "along" if key == "from_top" else "across",
                          self.current.along + a - moved[0] if key == "from_top" else self.current.across + b - moved[1])
        self.show_design()

    def add(self, shape):
        self.remember()
        self.current = new_cut(self.design, shape)
        self.design.cuts.append(self.current)
        self.show_design()

    def start_from(self, name):
        self.remember()
        self.design = presets(self.kind)[name]
        self.current = self.design.cuts[0]
        self.show_design()

    def remove(self):
        if self.current:
            self.remember()
            index = self.index()
            self.design.remove(self.current)
            self.current = self.design.cuts[min(index, len(self.design.cuts) - 1)] if self.design.cuts else None
            self.show_design()

    def move(self, step):
        if self.current:
            self.remember()
            self.design.move(self.current, step)
            self.show_design()

    # Showing it

    def pick_row(self, row):
        if not self.loading and 0 <= row < len(self.design.cuts):
            self.select(self.design.cuts[row])

    def select(self, cut):
        self.current = cut
        self.show_design(rebuild=False)

    def dragged(self):
        self.show_design()

    def show_design(self, rebuild=True):
        self.loading = True
        self.refusal = ""
        design, cut = self.design, self.current
        self.list.clear()
        for c in design.cuts:
            length, width = c.size()
            size = f"Ø{length:g}" if c.shape == "hole" else f"{length:g} × {width:g}"
            deep = "through" if c.through else f"{c.depth:g} deep"
            self.list.addItem(QListWidgetItem(icon(c.shape, "#BB86FC"), f"{c.name}   {size}, {deep}"))
        self.list.setCurrentRow(self.index())
        index = self.index()
        self.up.setEnabled(index > 0)
        self.down.setEnabled(0 <= index < len(design.cuts) - 1)
        self.delete.setEnabled(index >= 0)
        self.cut_box.setVisible(cut is not None)
        if cut:
            self.name.setText(cut.name)
            for key in SIZES:
                self.sizes[key].show_size(cut.names.get(key, ""), getattr(cut, key))
            self.through.setChecked(cut.through)
            self.drill.setChecked(cut.drill)
            round_ = cut.shape == "hole"
            self.describe("length", "diameter" if round_ else "length", "Diameter" if round_ else "Length")
            self.position.clear()
            self.position.addItem("On its own", "")
            for host in design.hosts(cut):
                self.position.addItem(f"Centred in {host.name}", host.name)
            self.position.setCurrentIndex(max(0, self.position.findData(cut.inside)))
            for key, buttons in self.references.items():
                for button, first in zip(buttons, (True, False)):
                    button.setChecked(getattr(cut, key) == first)
                    button.setVisible(not cut.inside)
            side = "Y" if self.kind == "barrel" else "Z"
            for key, line in (("along", "X"), ("across", side)):
                self.describe(key, key, f"Shift {key} the door from {cut.inside}" if cut.inside
                              else f"Distance from the {line} line")
            form = self.cut_form
            for key in ("width", "radius", "depth"):
                form.setRowVisible(self.sizes[key], key in cut.keys())
            self.through.setVisible(self.kind == "barrel")
        for key in EXTRAS:
            self.sizes[key].show_size(design.names.get(key, ""), getattr(design, key))
        self.undo_button.setEnabled(bool(self.past))
        self.redo_button.setEnabled(bool(self.future))
        self.board.design, self.board.current = design, cut
        self.board.update()
        self.loading = False
        self.report()
        if rebuild:
            self.timer.start()

    def describe(self, key, picture, title):
        label = self.pictures[key]
        label.setPixmap(icon(picture, "#dbe5f7").pixmap(QSize(24, 24)))
        label.setToolTip(title)
        label.setAccessibleName(title)
        self.sizes[key].setAccessibleName(title)

    def build(self):
        self.timer.stop()
        source = "" if self.design.errors() else generate(self.design)
        self.source = source
        self.editor.simulator.diameter.setValue(self.design.tool)
        if source != self.editor.toPlainText():
            self.editor.setPlainText(source)

    def report(self):
        """One line on what to fix, and no way to use a drawing that cannot be cut."""
        errors = [text for _, text in self.design.errors()]
        program = self.editor.program
        if not errors and self.source and not program.complete:
            errors = [i.message for i in program.issues if not i.warning] or ["The preview could not finish"]
        notes = [text for _, text in self.design.warnings(self.board.thickness, self.board.line)]
        self.use.setEnabled(not errors)
        if self.refusal:
            color, text = "#ff8999", self.refusal
        elif errors:
            color, text = "#ff8999" if self.design.cuts else "#9aa3bd", errors[0]
        elif notes:
            color, text = "#efbe79", "\n".join(notes[:3])
        else:
            color, text = "#85d9ac", "Ready to use" if self.source and program.moves else "Checking…"
        self.message.setStyleSheet(f"color: {color};")
        self.message.setText(text)

    def accept(self):
        # A size still being typed counts, and may turn out to be wrong.
        self.setFocus()
        self.build()
        if self.refusal or self.design.errors():
            self.report()
            return
        super().accept()

    def reject(self):
        if self.past and QMessageBox.question(
            self, "Leave the generator?", "The drawing has changes that are not used yet. Leave without them?",
        ) != QMessageBox.Yes:
            return
        super().reject()
