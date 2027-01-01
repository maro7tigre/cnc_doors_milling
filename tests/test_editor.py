import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QEventLoop, QTimer, QPointF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from ui.gcode_ide import GCodeEditor
from ui.dialogs.preview_dialog import PreviewDialog
from ui.dialogs.type_editor import TypeEditor
from ui.dialogs.gcode_dialog import ProfileGCodeDialog
from ui.generate.widgets.generated_file_item import GCodeEditDialog, GeneratedFileItem
from ui.door.widgets.frame_preview import FramePreview


def wait(ms=350):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class EditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.editor = GCodeEditor()
        self.editor.resize(800, 550)
        self.editor.show()
        self.editor.setPlainText("N70 G0 X10\nG1 Y10 F100\nX0\nM2 ; done")
        self.editor.sim_button.click()
        self.sim = self.editor.simulator
        self.canvas = self.sim.canvas
        self.sim.view.setCurrentText("XY")
        wait()

    def tearDown(self):
        self.editor.close()
        self.editor.deleteLater()

    def click(self, x, y):
        pos = self.canvas.transform().map(QPointF(x, -y)).toPoint()
        QTest.mouseClick(self.canvas, Qt.LeftButton, pos=pos)

    def test_type_tabs_keep_editor_and_selection(self):
        source = "G0 X10\nG1 Y20 F100"
        with patch("ui.dialogs.type_editor.os.makedirs"):
            dialog = TypeEditor("hinge", {"name": "Inset", "gcode": source})
        self.addCleanup(dialog.close)
        dialog.resize(780, 520)
        dialog.show()
        wait()
        editor = dialog.gcode_edit
        canvas = editor.simulator.canvas
        editor.reveal(2)
        rect = editor.viewport().geometry()
        self.assertTrue(dialog.name_edit.isVisible())
        tabs = dialog.tabs
        QTest.mouseClick(tabs.tabBar(), Qt.LeftButton, pos=tabs.tabBar().tabRect(1).center())
        self.app.processEvents()
        self.assertTrue(canvas.isVisible())
        self.assertFalse(dialog.name_edit.isVisible())
        self.assertEqual(rect, editor.viewport().geometry())
        self.assertEqual(canvas.selected, {2})
        editor.simulator.view.setCurrentText("XY")
        pos = canvas.transform().map(QPointF(5, 0)).toPoint()
        QTest.mouseClick(canvas, Qt.LeftButton, pos=pos)
        self.assertEqual(editor.textCursor().blockNumber(), 0)
        canvas.zoom = 1.25
        QTest.keyClick(editor, Qt.Key_P, Qt.ControlModifier | Qt.ShiftModifier)
        self.assertEqual(tabs.currentIndex(), 0)
        self.assertTrue(editor.isVisible())
        self.assertEqual(dialog.name_edit.text(), "Inset")
        editor.setPlainText("G0 X30")
        wait()
        tabs.setCurrentIndex(1)
        self.assertEqual(canvas.zoom, 1.25)
        self.assertEqual(canvas.moves[0].points[-1], (30, 0, 0))
        self.assertEqual(editor.toPlainText(), "G0 X30")

    def test_running_shows_a_trail_instead_of_the_selection(self):
        self.editor.setPlainText("G1 X10 F100\nG1 Y10\nG1 X20\nG1 Y20\nG1 X30")
        wait()
        self.editor.reveal(1)
        marked = lambda: [move.line for move, _, active in self.canvas.visible() if active]
        self.assertEqual(marked(), [1])
        self.sim.slider.setValue(4)
        self.assertEqual(marked(), [2, 3, 4])
        self.sim.slider.setValue(1)
        self.assertEqual(marked(), [1])
        self.sim.slider.setValue(5)
        self.assertEqual(marked(), [])
        self.sim.slider.setValue(3)
        self.sim.pick_line(3)
        self.assertEqual((marked(), self.canvas.limit), ([3], 5))

    def test_narrow_simulator_stacks(self):
        self.editor.resize(445, 540)
        self.app.processEvents()
        self.assertGreater(self.sim.y(), self.editor.viewport().geometry().bottom())
        self.assertGreater(self.canvas.width(), 350)
        self.assertGreater(self.editor.viewport().width(), 350)
        self.assertFalse(self.editor.problems.isVisible())
        self.editor.setPlainText("G0 X1\nG90 G91")
        wait()
        self.assertTrue(self.editor.problems.isVisible())
        self.editor.issue_menu.actions()[0].trigger()
        self.assertEqual(self.editor.textCursor().blockNumber(), 1)

    def test_machine_menu_reload(self):
        from ui.gcode_ide import machine_config

        if self.editor.program.engine == "Estimate":
            self.skipTest("Machine import requires LinuxCNC")
        self.addCleanup(GCodeEditor.set_machine, machine_config.DEFAULT)
        self.editor.machine_actions()
        self.assertIn("Load machine INI…", [a.text() for a in self.editor.machine_menu.actions()])
        self.editor.set_machine(machine_config.MachineConfig(name="test.ini", axes="XZ"))
        wait()
        self.assertIn("test.ini", self.editor.backend.toolTip())
        self.assertIn("Bad character 'y'", self.editor.program.issues[0].message)
        self.editor.machine_actions()
        self.editor.machine_menu.actions()[-1].trigger()
        wait()
        self.assertEqual(len(self.canvas.moves), 3)
        self.assertFalse(self.editor.program.issues)

    def test_native_cycle_selection(self):
        if self.editor.program.engine == "Estimate":
            self.skipTest("LinuxCNC preview unavailable")
        self.editor.setPlainText("G90\nG81 X5 Z-2 R1 F100\nG80\nM2")
        wait()
        self.assertIn("LinuxCNC", self.editor.backend.text())
        self.assertEqual([m.line for m in self.canvas.moves], [2] * 4)
        self.editor.reveal(2)
        self.assertEqual(self.canvas.selected, {2})
        self.editor.reveal(1)
        self.click(2.5, 0)
        self.assertEqual(self.editor.textCursor().blockNumber(), 1)

    def test_bidirectional(self):
        e = self.editor
        self.assertEqual(len(self.canvas.moves), 3)
        e.reveal(2)
        self.assertEqual(self.canvas.selected, {2})
        self.click(5, 10)
        self.assertEqual(e.textCursor().blockNumber(), 2)
        e.setReadOnly(True)
        self.click(5, 0)
        self.assertEqual(e.textCursor().blockNumber(), 0)
        self.assertEqual(self.canvas.selected, {1})
        self.sim.slider.setValue(2)
        self.assertEqual(e.textCursor().blockNumber(), 1)
        self.assertEqual(self.canvas.limit, 2)

    def test_edit_recovery_and_hidden(self):
        e = self.editor
        e.setPlainText("G1 X2 X3\nG90 G91")
        self.assertFalse(self.canvas.moves)
        wait()
        if e.program.engine != "Estimate":
            self.assertEqual(set(e.errors), {1})
            self.assertEqual(e.program.issues[0].message, "Multiple x words on one line")
            e.setPlainText("G0 X2\nG90 G91")
            wait()
            self.assertEqual(set(e.errors), {2})
            e.go_to_issue(1)
        else:
            self.assertEqual(set(e.errors), {1, 2})
            e.go_to_issue(2)
        self.assertEqual(e.textCursor().blockNumber(), 1)
        e.sim_button.click()
        e.setPlainText("; inserted\nG0 X20\nM2")
        wait()
        e.sim_button.click()
        self.assertTrue(self.sim.isVisible())
        self.assertEqual(e.errors, {})
        self.click(10, 0)
        self.assertEqual(e.textCursor().blockNumber(), 1)
        self.assertEqual(self.canvas.moves[0].points[-1][0], 20)

    def test_overlap_and_points(self):
        self.editor.setPlainText("G0 X10\nX0\nZ5\nM2")
        wait()
        self.click(5, 0)
        self.click(5, 0)
        self.assertEqual(self.canvas.selected, {2})
        self.click(0, 0)
        self.click(0, 0)
        self.click(0, 0)
        self.assertEqual(self.canvas.selected, {3})

    def test_dialogs(self):
        source = "G0 X5\nM30"
        d = GCodeEditDialog("Test", source)
        p = PreviewDialog("test", source)
        item = GeneratedFileItem("Test", "door", "right")
        item.update_content(source)
        item._preview.sim_button.click()
        d.editor.sim_button.click()
        wait()
        for editor in (p.editor, item._preview, d.editor):
            self.assertEqual(len(editor.simulator.canvas.moves), 1)
        self.assertEqual(d.get_content(), source)
        self.assertTrue(p.editor.isReadOnly())
        self.assertTrue(item._preview.isReadOnly())

    def test_real_edit_undo_and_stale_results(self):
        e = self.editor
        old = e.program
        revision = e.revision_id
        original = e.toPlainText()
        e.reveal(1)
        QTest.keyClick(e, Qt.Key_Return)
        e.apply_program(revision, old)
        self.assertEqual(self.canvas.moves, [])
        wait()
        self.assertEqual(self.canvas.moves[0].line, 2)
        e.undo()
        wait()
        self.assertEqual(e.toPlainText(), original)
        self.assertEqual(self.canvas.moves[0].line, 1)

    def test_playback_and_zoom(self):
        self.sim.play.click()
        self.sim.advance()
        self.assertEqual(self.canvas.limit, 1)
        self.sim.advance()
        self.assertEqual(self.editor.textCursor().blockNumber(), 1)
        self.sim.advance()
        self.assertFalse(self.sim.timer.isActive())
        self.canvas.zoom = 1.05
        self.canvas.pan = QPointF(10, 5)
        self.click(10, 5)
        self.assertEqual(self.canvas.selected, {2})
        self.canvas.fit()
        self.assertEqual(self.canvas.zoom, 1)

    def test_profile_round_trip(self):
        source = "G0 X{$door_width}\nM2"
        d = ProfileGCodeDialog("door", source)
        d.gcode_editor.set_dollar_variables_info({"door_width": 900})
        d.gcode_editor.sim_button.click()
        wait()
        self.assertEqual(d.get_gcode(), source)
        self.assertEqual(d.gcode_editor.program.moves[0].points[-1][0], 900)

    def test_frame(self):
        f = FramePreview()
        f.resize(500, 750)
        f.update_config(
            dict(
                hinge_active=[True],
                hinge_x_positions=[200],
                profiles={
                    "hinge": "G91 G1 X20 Z-10 F10\nX-20",
                    "lock": "G81 X10",
                    "barrel": "G2 I5 F10",
                },
            )
        )
        self.assertFalse(f.grab().isNull())
        self.assertEqual(f.profile_cache["hinge"][1].boundingRect().height(), 20)
        self.assertIsNone(f.profile_cache["lock"][1])
        self.assertIsNotNone(f.profile_cache["barrel"][1])
