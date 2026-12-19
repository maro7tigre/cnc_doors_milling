"""Studio integration. Run the WebEngine test in a separate desktop process."""

import json
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QElapsedTimer, QEvent, QThreadPool
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from ui.dialogs.type_editor import TypeEditor
from ui.profile.widgets.type_selector import TypeSelector


class StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not QApplication.instance():
            QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self):
        self.app.sendPostedEvents(None, QEvent.DeferredDelete)
        self.assertTrue(QThreadPool.globalInstance().waitForDone(10000))

    def test_access_and_manual_source(self):
        for family in ("hinge", "lock", "barrel"):
            selector = TypeSelector(family)
            editor = TypeEditor(family)
            self.assertEqual(hasattr(selector, "new_design"), family != "barrel")
            self.assertEqual(hasattr(editor, "studio_button"), family != "barrel")
            editor.gcode_edit.setPlainText("G1 X{L1:-12.5}")
            self.assertIn(("L1", "-12.5"), editor.gcode_edit.getVariables())
            with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
                self.assertFalse(editor.confirm_source("G1 Y1"))
                self.assertEqual(editor.gcode_edit.toPlainText(), "G1 X{L1:-12.5}")
            editor.deleteLater()
            selector.deleteLater()

    def wait_for(self, predicate):
        timer = QElapsedTimer()
        timer.start()
        while not predicate() and timer.elapsed() < 8000:
            QTest.qWait(30)
        self.assertTrue(predicate())

    @unittest.skipUnless(os.getenv("TEST_STUDIO_WEBENGINE"), "requires Qt WebEngine desktop")
    def test_drawing_roundtrip_and_door_motion(self):
        from ui.main_window import MainWindow
        from ui.mortise import MortiseStudio
        from ui.widgets.custom_editor import CustomEditor
        from ui.widgets.variable_editor import VariableEditor
        from ui.gcode_ide.program import simulate

        def js(script):
            values = []
            studio.view.page().runJavaScript(script, values.append)
            self.wait_for(lambda: bool(values))
            return values[0]

        parts = []
        for family in ("hinge", "lock"):
            editor = TypeEditor(family)
            studio = MortiseStudio(editor, family, "Plate", 6)
            studio.show()
            self.wait_for(studio.buttons.isEnabled)
            self.assertIn("first cut", json.loads(js("studioResult(true)"))["error"])
            js("""
                insert({...freshCut('slot'),l:70,w:16});
                document.querySelector('[data-tool=drill]').click();
                for (const x of [-60,60]) {
                  const r=svg.getBoundingClientRect();
                  svg.dispatchEvent(new PointerEvent('pointerdown',{
                    clientX:r.left+transform.x+x*transform.k, clientY:r.top+transform.z
                  }));
                }
            """)
            self.assertEqual(js("s.ops.length"), 3)
            js("""
                depthView.setPointerCapture=()=>{};
                depthView.querySelector('[data-active]').dispatchEvent(
                    new PointerEvent('pointerdown',{bubbles:true,clientY:10}));
                depthView.dispatchEvent(new PointerEvent('pointermove',{clientY:10+5*depthScale}));
                depthView.dispatchEvent(new PointerEvent('pointerup'));
            """)
            self.assertEqual(js("current().d"), 9)
            self.assertEqual(js("$('undo').click();current().d"), 4)
            self.assertEqual(js("$('redo').click();current().d"), 9)
            self.assertIn("hinge" if family == "lock" else "lock",
                          js("restoreDesign({version:1,design:{family:1-family}})"))
            studio.apply.click()
            self.wait_for(lambda: studio.result_data is not None)
            editor.apply_design(studio.result_data)
            self.assertEqual(editor.tabs.currentWidget(), editor.gcode_edit.simulator)
            self.assertEqual(editor.gcode_edit.simulator.diameter.value(), 6)
            with patch.object(editor, "main_window") as window:
                editor.save_to_main_window("Plate")
                update = getattr(window, f"update_{family}_type")
                data = json.loads(json.dumps(update.call_args[0][1]))
            studio.deleteLater()
            studio = MortiseStudio(editor, family, "Plate", 6, data["mortise_studio"]["drawing"])
            studio.show()
            self.wait_for(studio.buttons.isEnabled)
            self.assertEqual(js("template()"), data["gcode"])
            studio.reject()
            self.assertIsNone(studio.result_data)
            studio.deleteLater()
            editor.deleteLater()

            variables, customs = VariableEditor(), CustomEditor()
            variables.update_variables(data["gcode"])
            customs.update_customs(data["gcode"])
            code = MainWindow.replace_profile_variables(
                None, data["gcode"], variables.get_variable_values(), customs.get_custom_values()
            )
            self.assertNotIn("{", code)
            parts.append(code)
            variables.deleteLater()
            customs.deleteLater()

        for sign in (-1, 1):
            source = (
                f"o100 sub\n{parts[0]}\no100 endsub\n"
                f"o200 sub\n{parts[1]}\no200 endsub\n"
                "o100 call\no100 call\no200 call"
            )
            program = simulate(source, sign=sign, diameter=6, fragment=True)
            self.assertTrue(program.complete, program.issues)
            ends = [m.points[-1] for m in program.moves]
            self.assertIn((-60 * sign, 24, 0), ends)
            self.assertIn((60 * sign, -29, 0), ends)
            self.assertEqual(ends[-1], (0, 0, 0))
