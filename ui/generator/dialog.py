"""The generator window: cuts and sizes on the left, the drawing, and what it cuts on the right."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
    QListWidgetItem, QMenu, QMessageBox, QScrollArea, QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

from ..gcode_ide import GCodeEditor
from ..widgets.themed_widgets import (
    GreenButton, PurpleButton, ThemedCheckBox, ThemedGroupBox, ThemedLabel, ThemedLineEdit,
    ThemedListWidget, ThemedSplitter,
)
from .board import Board
from .design import Design, new_cut, presets
from .gcode import generate

STYLE = """
    GeneratorDialog, QScrollArea, QWidget#fields {background-color: #282a36; color: #ffffff;}
    QDoubleSpinBox, QComboBox {background-color: #1d1f28; color: #ffffff; border: 1px solid #6f779a;
        border-radius: 4px; padding: 4px; min-height: 18px;}
    QDoubleSpinBox:focus, QComboBox:focus {border: 1px solid #BB86FC;}
    QDoubleSpinBox:disabled, QComboBox:disabled {background-color: #0d0f18; color: #6f779a;}
    QComboBox QAbstractItemView {background-color: #1d1f28; color: #ffffff; selection-background-color: #44475c;}
    QToolButton {color: #ffffff; background: #44475c; border: 0; border-radius: 4px; padding: 6px 10px;}
    QToolButton:hover {background: #6f779a;}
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
            button = PurpleButton(f"+ {shape.capitalize()}")
            button.setAutoDefault(False)
            button.clicked.connect(lambda _, s=shape: self.add(s))
            row.addWidget(button)
        start = QToolButton()
        start.setText("Start from ▾")
        start.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(start)
        for name in presets(self.kind):
            menu.addAction(name, lambda n=name: self.start_from(n))
        start.setMenu(menu)
        row.addWidget(start)
        row.addStretch()
        self.undo_button, self.redo_button = QToolButton(), QToolButton()
        for button, text, action, keys in (
            (self.undo_button, "Undo", self.undo, QKeySequence.Undo),
            (self.redo_button, "Redo", self.redo, QKeySequence.Redo),
        ):
            button.setText(text)
            button.clicked.connect(action)
            QShortcut(keys, self).activated.connect(action)
            row.addWidget(button)
        return row

    def number(self, key, low, high, step=1.0, suffix=" mm", decimals=2, owner=None):
        spin = QDoubleSpinBox()
        spin.setRange(low, high)
        spin.setDecimals(decimals)
        spin.setSingleStep(step)
        spin.setSuffix(suffix)
        spin.setKeyboardTracking(False)
        spin.valueChanged.connect(lambda value: self.edit(key, value, owner))
        return spin

    def create_fields(self):
        panel = QWidget(objectName="fields")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 8, 0)

        box = ThemedGroupBox("Cuts, in milling order")
        inside = QVBoxLayout(box)
        self.list = ThemedListWidget()
        self.list.setFixedHeight(118)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.currentRowChanged.connect(self.pick_row)
        inside.addWidget(self.list)
        row = QHBoxLayout()
        self.up, self.down, self.delete = QToolButton(), QToolButton(), QToolButton()
        for button, text, action in (
            (self.up, "↑ Up", lambda: self.move(-1)), (self.down, "↓ Down", lambda: self.move(1)),
            (self.delete, "Delete", self.remove),
        ):
            button.setText(text)
            button.clicked.connect(action)
            row.addWidget(button)
        row.insertStretch(2)
        inside.addLayout(row)
        layout.addWidget(box)

        self.cut_box = ThemedGroupBox("Selected cut")
        self.cut_form = form = QFormLayout(self.cut_box)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.name = ThemedLineEdit()
        self.name.editingFinished.connect(self.rename)
        self.length = self.number("length", 0.1, 3000)
        self.width_field = self.number("width", 0.1, 3000)
        self.radius = self.number("radius", 0, 500, 0.5)
        self.depth = self.number("depth", 0, 500)
        self.through = ThemedCheckBox("Through the door")
        self.drill = ThemedCheckBox("Drill it out first")
        self.drill.setToolTip("A row of plunges before the passes. Good for deep lock bodies.")
        self.position = QComboBox()
        self.along = self.number("along", -3000, 3000)
        self.across = self.number("across", -3000, 3000)
        self.from_top, self.from_edge = QComboBox(), QComboBox()
        side = "Y line" if self.kind == "barrel" else "Z line"
        self.from_top.addItems(["to its top end", "to its middle"])
        self.from_edge.addItems(["to its near edge", "to its middle"])
        self.length_label, self.along_label = ThemedLabel("Length"), ThemedLabel("From X line")
        self.across_label = ThemedLabel(f"From {side}")
        for label, field in (
            ("Name", self.name), (self.length_label, self.length), ("Width", self.width_field),
            ("Corner radius", self.radius), ("Depth", self.depth), ("", self.through), ("", self.drill),
            ("Position", self.position), (self.along_label, self.along), ("", self.from_top),
            (self.across_label, self.across), ("", self.from_edge),
        ):
            form.addRow(ThemedLabel(label) if isinstance(label, str) else label, field)
        self.through.toggled.connect(lambda on: self.edit("through", on))
        self.drill.toggled.connect(lambda on: self.edit("drill", on))
        self.position.activated.connect(self.place)
        self.from_top.activated.connect(lambda i: self.measure("from_top", i == 0))
        self.from_edge.activated.connect(lambda i: self.measure("from_edge", i == 0))
        layout.addWidget(self.cut_box)

        box = ThemedGroupBox("Tool and feeds")
        form = QFormLayout(box)
        self.tool = self.number("tool", 0.1, 200, owner="design")
        self.tool.setToolTip("The real diameter of the cutter. The path is worked out from it.")
        self.feed = self.number("feed", 1, 30000, 100, " mm/min", 0, "design")
        self.plunge = self.number("plunge", 1, 30000, 100, " mm/min", 0, "design")
        self.step = self.number("step", 0.1, 200, 0.5, owner="design")
        for label, field in (("Tool Ø", self.tool), ("Cut feed", self.feed),
                             ("Plunge feed", self.plunge), ("Depth per pass", self.step)):
            form.addRow(ThemedLabel(label), field)
        self.adjustable = ThemedCheckBox("Profiles can change the sizes")
        self.adjustable.setToolTip("Every size becomes a field when you make a profile of this type.")
        self.adjustable.toggled.connect(lambda on: self.edit("adjustable", on, "design"))
        form.addRow(self.adjustable)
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
        self.tabs.addTab(self.editor, "G-code")
        self.editor.attach_simulation_tab(self.tabs)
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

    def remember(self):
        self.past.append((self.design.copy(), self.index()))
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

    def edit(self, key, value, owner=None):
        target = self.design if owner else self.current
        if self.loading or target is None or getattr(target, key) == value:
            return
        self.remember()
        setattr(target, key, value)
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
        else:
            self.design.detach(self.current)
        self.show_design()

    def measure(self, key, first):
        """Change what a position is measured to, without moving the cut."""
        if self.current is None or getattr(self.current, key) == first:
            return
        self.remember()
        a, b = self.design.center(self.current)
        setattr(self.current, key, first)
        moved = self.design.center(self.current)
        self.current.along = round(self.current.along + a - moved[0], 3)
        self.current.across = round(self.current.across + b - moved[1], 3)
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
        design, cut = self.design, self.current
        self.list.clear()
        for c in design.cuts:
            length, width = c.size()
            size = f"Ø{length:g}" if c.shape == "hole" else f"{length:g} × {width:g}"
            deep = "through" if c.through else f"{c.depth:g} deep"
            self.list.addItem(QListWidgetItem(f"{c.name}   {size}, {deep}"))
        self.list.setCurrentRow(self.index())
        index = self.index()
        self.up.setEnabled(index > 0)
        self.down.setEnabled(0 <= index < len(design.cuts) - 1)
        self.delete.setEnabled(index >= 0)
        self.cut_box.setVisible(cut is not None)
        if cut:
            self.name.setText(cut.name)
            for key, field in (("length", self.length), ("width", self.width_field), ("radius", self.radius),
                               ("depth", self.depth), ("along", self.along), ("across", self.across)):
                field.setValue(getattr(cut, key))
            self.through.setChecked(cut.through)
            self.drill.setChecked(cut.drill)
            self.length_label.setText("Diameter" if cut.shape == "hole" else "Length")
            self.position.clear()
            self.position.addItem("On its own", "")
            for host in design.hosts(cut):
                self.position.addItem(f"Centred in {host.name}", host.name)
            self.position.setCurrentIndex(max(0, self.position.findData(cut.inside)))
            self.from_top.setCurrentIndex(0 if cut.from_top else 1)
            self.from_edge.setCurrentIndex(0 if cut.from_edge else 1)
            self.along_label.setText("Shift along" if cut.inside else "From X line")
            self.across_label.setText("Shift across" if cut.inside else f"From {'Y' if self.kind == 'barrel' else 'Z'} line")
            form = self.cut_form
            form.setRowVisible(self.width_field, cut.shape != "hole")
            form.setRowVisible(self.radius, cut.shape == "pocket")
            form.setRowVisible(self.through, self.kind == "barrel")
            form.setRowVisible(self.depth, not cut.through)
            form.setRowVisible(self.from_top, not cut.inside)
            form.setRowVisible(self.from_edge, not cut.inside)
        for key in ("tool", "feed", "plunge", "step"):
            getattr(self, key).setValue(getattr(design, key))
        self.adjustable.setChecked(design.adjustable)
        self.undo_button.setEnabled(bool(self.past))
        self.redo_button.setEnabled(bool(self.future))
        self.board.design, self.board.current = design, cut
        self.board.update()
        self.loading = False
        self.report()
        if rebuild:
            self.timer.start()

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
        if errors:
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
        if self.design.errors():
            self.report()
            return
        super().accept()

    def reject(self):
        if self.past and QMessageBox.question(
            self, "Leave the generator?", "The drawing has changes that are not used yet. Leave without them?",
        ) != QMessageBox.Yes:
            return
        super().reject()
