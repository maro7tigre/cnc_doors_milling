"""
Preview Dialog

Simplified dialog for previewing G-code files.
"""

from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout
from ..widgets.screen_size import resize_to_screen
from ..gcode_ide import GCodeEditor
from PySide6.QtGui import QFont

from ..widgets.themed_widgets import PurpleButton


class PreviewDialog(QDialog):
    """Simplified dialog for previewing G-code files"""
    
    def __init__(self, filename, gcode_content, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Preview: {filename}")
        self.setModal(True)
        resize_to_screen(self, 900, 600)
        
        # Apply styling
        self.setStyleSheet("""
            PreviewDialog {
                background-color: #282a36;
                color: #ffffff;
            }
            QPlainTextEdit {
                background-color: #1d1f28;
                color: #ffffff;
                border: 1px solid #6f779a;
                border-radius: 4px;
            }
        """)
        
        # Main layout
        layout = QVBoxLayout(self)
        
        self.editor = GCodeEditor(self)
        self.editor.setReadOnly(True)
        self.editor.setFont(QFont("Consolas", 10))
        self.editor.setPlainText(gcode_content)
        self.editor.sim_button.setChecked(True)
        layout.addWidget(self.editor)
        button_layout = QHBoxLayout()
        layout.addLayout(button_layout)
        button_layout.addStretch()

        # Close button
        close_button = PurpleButton("Close")
        close_button.clicked.connect(self.accept)
        button_layout.addWidget(close_button)