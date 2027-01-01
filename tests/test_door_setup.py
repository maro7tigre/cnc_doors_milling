import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialog

from ui.door.widgets.frame_preview import FramePreview
from ui.gcode_ide.program import simulate
from ui.main_window import MainWindow
from ui.widgets.custom_editor import CustomEditor
from ui.widgets.screen_size import resize_to_screen


class DoorSetup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_program_path_over_the_door(self):
        """X runs down from the top on both hands, Y from the hinge edge, which changes side."""
        for hand, sign in (("right", 1), ("left", -1)):
            preview = FramePreview()
            preview.update_config({"orientation": hand})
            moves = simulate(f"G90 G17\nG0 X{sign * 500} Y100\nG1 X{sign * 700} Y300 F100\nM30").moves
            preview.set_program(moves)
            travel, cuts = (path.boundingRect() for path in preview.program_paths)
            self.assertEqual((cuts.top(), cuts.bottom()), (500, 700), hand)
            across = (cuts.left(), cuts.right())
            self.assertEqual(across, (-300, -100) if hand == "right" else (100, 300))
            self.assertEqual(travel.top(), 0)
            preview.set_program([])
            self.assertIsNone(preview.program_paths)

    def test_dialogs_never_outgrow_the_screen(self):
        dialog = QDialog()
        resize_to_screen(dialog, 9000, 9000)
        area = dialog.screen().availableGeometry()
        self.assertLess(dialog.width(), area.width())
        self.assertLess(dialog.height(), area.height())
        resize_to_screen(dialog, 300, 200)
        self.assertEqual(dialog.size().toTuple(), (300, 200))


class Variables(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_older_profiles_use_the_default_of_a_new_variable(self):
        fill = MainWindow.replace_profile_variables
        self.assertEqual(fill(None, "{L1:7} {L2:-3} {Slow feed:9} {L3} {$door_depth}", {"L1": "8", "L2": ""}, {}),
                         "8 -3 9 {L3} {$door_depth}")

    def test_names_that_start_with_l_are_custom_fields(self):
        fields = CustomEditor()
        fields.update_customs("{L1:7} {L12} {$door_depth} {Lock:3} {slow feed:10}")
        self.assertEqual(sorted(fields.customs), ["Lock", "slow feed"])


if __name__ == "__main__":
    unittest.main()
