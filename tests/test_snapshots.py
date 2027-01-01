import json
import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEventLoop, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QPixmap, QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLabel

from ui.dialogs.dimensions import DimensionDialog, annotated_image
from ui.dialogs.type_editor import TypeEditor
from ui.gcode_ide.cut_views import segments, defaults, cut_sheet
from ui.gcode_ide.program import simulate
from ui.gcode_ide.snapshots import snapshot, update_card, profile_program
from ui.gcode_ide.simulator import VIEWS
from ui.gcode_ide import GCodeEditor
from ui.main_window import MainWindow

SOURCE = "G0 Z5\nG1 Z-3 F120\nX55\nY15\nG0 Z5"


def wait():
    loop = QEventLoop()
    QTimer.singleShot(375, loop.quit)
    loop.exec()


class PreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_clipping_and_direction(self):
        program = simulate("G0 X10 Z5\nG1 X20 Z-5 F30\nG0 Z-10")
        self.assertEqual(list(segments(program, "-Z", 0)), [((15, 0, 0), (20, 0, 5))])
        self.assertTrue(cut_sheet(program, 15, "-Z", -8).isNull())
        program = simulate("G18 G1 Y25 F30")
        self.assertEqual(defaults(program, "hinge"), ("+Y", 20))
        self.assertEqual(defaults(program, "lock"), ("-Y", -20))
        self.assertEqual(list(segments(program, "+Y", 20))[0][1][2], 5)

    def test_change_diameter_rotate_pick_reset(self):
        editor = GCodeEditor()
        editor.resize(950, 600)
        editor.setPlainText("G0 X#5410\nG1 Y25 F10")
        editor.show()
        self.addCleanup(editor.close)
        editor.sim_button.click()
        sim = editor.simulator
        canvas = sim.canvas
        wait()
        self.assertEqual(sim.diameter.value(), 15)
        self.assertEqual(canvas.moves[0].points[-1][0], 15)
        sim.diameter.setValue(8.5)
        wait()
        self.assertEqual(canvas.moves[0].points[-1][0], 8.5)
        QTest.mousePress(canvas, Qt.RightButton, pos=QPoint(70, 80))
        QTest.mouseMove(canvas, QPoint(180, 110))
        QTest.mouseRelease(canvas, Qt.RightButton, pos=QPoint(180, 110))
        self.assertNotEqual(canvas.angles, VIEWS["Iso"])
        poly = canvas.transform().map(canvas.paths[1])
        QTest.mouseClick(canvas, Qt.LeftButton, pos=((poly.first() + poly.last()) / 2).toPoint())
        self.assertEqual(editor.textCursor().blockNumber(), 1)
        canvas.zoom = 2
        canvas.pan = QPointF(4, 5)
        sim.home.click()
        self.assertEqual(canvas.angles, VIEWS["Iso"])
        self.assertEqual(canvas.zoom, 1)
        self.assertEqual(canvas.pan, QPointF())

    def test_set_and_reopen(self):
        program = simulate(SOURCE, fragment=True)
        image = snapshot(program)
        d = DimensionDialog(image, program=program, diameter=15, kind="barrel")
        self.addCleanup(d.close)
        d.show()
        self.app.processEvents()
        self.assertEqual(d.mode, 0)
        c = d.canvas
        QTest.mousePress(c, Qt.LeftButton, pos=QPoint(100, 120))
        QTest.mouseRelease(c, Qt.LeftButton, Qt.ShiftModifier, pos=QPoint(350, 150))
        QTest.keyClicks(d.label, "55 mm")
        self.assertEqual(c.arrows[0][1], c.arrows[0][3])
        self.assertEqual(c.arrows[0][-1], "55 mm")
        d.tabs.setCurrentIndex(1)
        self.assertEqual(c.arrows, [])
        d.add([20, 50, 220, 90, "L1"])
        d.remove.click()
        d.undo.click()
        self.assertEqual(c.arrows[0][-1], "L1")
        d.tabs.setCurrentIndex(0)
        self.assertEqual(c.arrows[0][-1], "55 mm")
        d.surface.setValue(-10)
        d.apply_stock.click()
        self.assertFalse(d.buttons.button(QDialogButtonBox.Save).isEnabled())
        d.undo.click()
        saved = json.loads(json.dumps(d.drawing()))
        self.assertFalse(annotated_image(saved).isNull())
        reopened = DimensionDialog(image, saved, program=program, diameter=15, kind="barrel")
        self.addCleanup(reopened.close)
        reopened.rename("changed")
        self.assertEqual(saved["arrows"][0][-1], "55 mm")
        self.assertEqual(reopened.settings, ("-Z", 0.0))

    def test_error_badge_and_image_priority(self):
        label = QLabel()
        label.resize(80, 80)
        label.show()
        self.addCleanup(label.close)
        update_card(label, None, {"gcode": SOURCE})
        self.assertFalse(label.pixmap().isNull())
        self.assertTrue(label.issue_icon.isHidden())
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "user.png")
            custom = QPixmap(50, 50)
            custom.fill(QColor("red"))
            custom.save(path)
            label.setPixmap(custom)
            update_card(label, None, {"image": path, "gcode": "G1 X1 X3"})
            self.assertTrue(label.issue_icon.isVisible())
            self.assertIn("Line 1", label.issue_icon.toolTip())
            self.assertEqual(label.pixmap().toImage().pixelColor(10, 10), QColor("red"))
        update_card(label, None, {"gcode": "G81 Z-5"})
        self.assertTrue(label.issue_icon.isVisible())
        update_card(label, None, {"gcode": SOURCE})
        self.assertTrue(label.issue_icon.isHidden())

    def test_resolved_profile(self):
        class App:
            replace_profile_variables = MainWindow.replace_profile_variables
            replace_dollar_variables = MainWindow.replace_dollar_variables
            get_dollar_variable = MainWindow.get_dollar_variable
            dollar_variables = {"door_depth": 42}

        p = profile_program(
            App(),
            {"gcode": "G1 X{L1:5} Y{$door_depth} Z#5410 F100", "tool_diameter": 7},
            {"l_variables": {"L1": "83"}},
        )
        self.assertEqual(p.moves[0].points[-1], (83, 42, 7))

    def test_type_editor_save_and_cancel(self):
        with patch("ui.dialogs.type_editor.os.makedirs"):
            t = TypeEditor("hinge", {"name": "test", "gcode": SOURCE})
        self.addCleanup(t.close)
        t.show()
        wait()
        self.assertFalse(t.image_label.pixmap().isNull())

        def save():
            d = self.app.activeModalWidget()
            d.add([100, 50, 320, 50, "L1"])
            d.accept()

        QTimer.singleShot(10, save)
        t.set_button.click()
        self.assertEqual(t.dimensions["arrows"][0][-1], "L1")
        original = t.dimensions

        def cancel():
            d = self.app.activeModalWidget()
            d.rename("Discard")
            d.reject()

        QTimer.singleShot(10, cancel)
        t.set_button.click()
        self.assertIs(original, t.dimensions)
        self.assertEqual(t.dimensions["arrows"][0][-1], "L1")
