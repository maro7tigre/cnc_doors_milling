"""
Profile GCode Dialog

Simplified G-code editor dialog that gets $ variables from main_window.
"""

from PySide6.QtWidgets import QDialog, QVBoxLayout, QDialogButtonBox, QFileDialog, QMessageBox
from PySide6.QtCore import Qt

from ..widgets.screen_size import resize_to_screen
from ..gcode_ide import GCodeEditor


class ProfileGCodeDialog(QDialog):
    """Simplified G-code editor dialog with $ variables support from main_window"""
    
    def __init__(self, profile_name, gcode_content="", parent=None):
        super().__init__(parent)
        self.profile_name = profile_name
        self.original_gcode = gcode_content
        self.main_window = parent.main_window if hasattr(parent, 'main_window') else parent
        
        self.setWindowTitle(f"Edit G-Code: {profile_name}")
        self.setModal(True)
        resize_to_screen(self, 1000, 700)
        
        # Enable maximize/minimize buttons
        self.setWindowFlags(Qt.Dialog | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | 
                           Qt.WindowMinimizeButtonHint | Qt.WindowMaximizeButtonHint | 
                           Qt.WindowCloseButtonHint)
        
        self.setup_ui()
        self.apply_styling()
        self.load_gcode()
    
    def setup_ui(self):
        """Setup UI components"""
        layout = QVBoxLayout(self)
        
        # G-code editor with $ variable support from main_window
        self.gcode_editor = GCodeEditor(self)
        self.gcode_editor.add_file_menu(self.upload_gcode, self.save_gcode_to_file)
        dollar_vars = self.main_window.get_dollar_variable() if self.main_window else {}
        self.gcode_editor.set_dollar_variables_info(dollar_vars)
        self.gcode_editor.set_door(self.main_window)
        
        if not self.original_gcode:
            self.gcode_editor.setPlaceholderText(
                "Enter G-code with $ variables:\n"
                "{$door_height}, {$lock_x_position}, {$hinge1_x_position}, etc.\n\n"
                "Click {$} to see all available $ variables."
            )
        layout.addWidget(self.gcode_editor, 1)
        
        # Dialog buttons
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
    
    def apply_styling(self):
        """Apply dark theme styling"""
        self.setStyleSheet("""
            ProfileGCodeDialog {
                background-color: #282a36;
                color: #ffffff;
            }
            QDialogButtonBox QPushButton {
                background-color: #1d1f28;
                color: #23c87b;
                border: 2px solid #23c87b;
                border-radius: 4px;
                padding: 6px 12px;
                min-width: 80px;
            }
            QDialogButtonBox QPushButton:hover {
                background-color: #000000;
                color: #1a945b;
                border: 2px solid #1a945b;
            }
            QDialogButtonBox QPushButton:pressed {
                background-color: #23c87b;
                color: #1d1f28;
            }
        """)
    
    def load_gcode(self):
        """Load G-code content into editor"""
        if self.original_gcode:
            self.gcode_editor.setPlainText(self.original_gcode)
    
    def get_gcode(self):
        """Get edited G-code content"""
        return self.gcode_editor.toPlainText()
    
    def upload_gcode(self):
        """Upload G-code from file"""
        filename, _ = QFileDialog.getOpenFileName(
            self, "Upload G-Code", "", "G-Code Files (*.gcode *.nc *.txt);;All Files (*)"
        )
        if filename:
            try:
                with open(filename, 'r', encoding='utf-8') as f:
                    content = f.read()
                self.gcode_editor.setPlainText(content)
                QMessageBox.information(self, "Success", "G-code loaded successfully!")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to load file: {str(e)}")
    
    def save_gcode_to_file(self):
        """Save G-code to file"""
        filename, _ = QFileDialog.getSaveFileName(
            self, "Save G-Code", f"{self.profile_name}.gcode", 
            "G-Code Files (*.gcode);;Text Files (*.txt);;All Files (*)"
        )
        if filename:
            try:
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(self.gcode_editor.toPlainText())
                QMessageBox.information(self, "Success", "G-code saved successfully!")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to save file: {str(e)}")