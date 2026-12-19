"""
Type Editor Dialog

Type editor that calls main_window methods directly with clear UI/functionality separation.
Now with relative path support for images within the profiles directory.
"""

from PySide6.QtWidgets import QDialog, QWidget, QTabWidget, QScrollArea, QVBoxLayout, QHBoxLayout, QToolButton, QFileDialog, QMessageBox, QDialogButtonBox
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
import os

from ..widgets.themed_widgets import ThemedLabel, ThemedLineEdit, ThemedSplitter
from ..widgets.simple_widgets import ClickableImageLabel, PlaceholderPixmap
from ..gcode_ide import GCodeEditor
from ..gcode_ide.program import DEFAULT_DIAMETER
from ..gcode_ide.snapshots import snapshot, thumbnail, uploaded, show_warning
from ..mortise import MortiseStudio, fingerprint
from .dimensions import DimensionDialog, annotated_image


class TypeEditor(QDialog):
    """Type editor with clear separation of UI and functionality"""
    
    def __init__(self, profile_type, type_data=None, parent=None):
        super().__init__(parent)
        
        # MARK: - Properties
        self.profile_type = profile_type  # "hinge" or "lock"
        self.type_data = type_data or {}
        self.main_window = self.find_main_window(parent)
        self.image_path = type_data.get("image") if type_data else None
        self.preview_path = type_data.get("preview") if type_data else None
        self.dimensions = self.type_data.get("dimensions")
        self.studio = self.type_data.get("mortise_studio") or {}
        if not isinstance(self.studio, dict):
            self.studio = {}
        self.is_editing = bool(type_data)
        self.original_name = type_data.get("name") if type_data else None
        
        # Setup profiles images directory
        self.profiles_images_dir = os.path.join("profiles", "images")
        os.makedirs(self.profiles_images_dir, exist_ok=True)
        
        # MARK: - UI Setup
        self.setup_ui()
        self.connect_signals()
        self.load_data()
    
    # MARK: - UI Setup
    def setup_ui(self):
        """Setup dialog UI"""
        self.setWindowTitle(f"{'Edit' if self.is_editing else 'New'} {self.profile_type.capitalize()} Type")
        self.setModal(True)
        self.resize(1100, 700)
        
        # Enable maximize/minimize buttons
        self.setWindowFlags(Qt.Dialog | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | 
                           Qt.WindowMinimizeButtonHint | Qt.WindowMaximizeButtonHint | 
                           Qt.WindowCloseButtonHint)
        
        self.setStyleSheet("""
            TypeEditor {
                background-color: #282a36;
                color: #ffffff;
            }
        """)
        
        layout = QVBoxLayout(self)
        
        # Main content split
        content_split = ThemedSplitter(Qt.Horizontal)
        layout.addWidget(content_split, 1)
        
        content_split.setChildrenCollapsible(False)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setMinimumWidth(270)
        self.tabs.tabBar().setExpanding(True)
        self.tabs.setStyleSheet("""
            QTabWidget::pane {border: 0; background: #202635;}
            QTabBar::tab {background: #242a39; color: #b7c1d6;
                border-bottom: 2px solid #343b50; height: 40px; padding: 0 14px;}
            QTabBar::tab:hover {color: white;}
            QTabBar::tab:selected {background: #202635; color: #82e4cd;
                border-bottom: 2px solid #64d8bf;}
        """)
        profile = QScrollArea()
        profile.setWidgetResizable(True)
        profile.setFrameShape(QScrollArea.NoFrame)
        profile.setWidget(self.create_left_section())
        self.tabs.addTab(profile, "Profile")
        content_split.addWidget(self.tabs)
        content_split.addWidget(self.create_right_section())
        self.gcode_edit.attach_simulation_tab(self.tabs)
        content_split.setSizes([420, 660])

        # Dialog buttons
        buttons = self.create_dialog_buttons()
        layout.addWidget(buttons)
    
    def create_left_section(self):
        """Create left section with images and name"""
        left_widget = QWidget()
        left_widget.setStyleSheet("QWidget {background-color: #202635;}")
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(18, 18, 18, 18)
        left_layout.setSpacing(8)
        
        # Type name
        left_layout.addWidget(ThemedLabel("Type Name:"))
        self.name_edit = ThemedLineEdit()
        left_layout.addWidget(self.name_edit)
        if self.profile_type in ("hinge", "lock"):
            self.studio_button = QToolButton()
            self.studio_button.setText("Design in Mortise Studio…")
            self.studio_button.setToolTip("Draw pockets, slots, holes and grooves to generate a type")
            self.studio_button.setStyleSheet(
                "QToolButton {color:#ddc2ff; background:#403153; border:1px solid #bb86fc;"
                "border-radius:4px; padding:7px 12px;} QToolButton:hover {background:#55406e;}"
            )
            self.studio_button.clicked.connect(self.open_studio)
            left_layout.addWidget(self.studio_button)
        
        left_layout.addSpacing(20)
        
        # Type image
        left_layout.addWidget(ThemedLabel("Type Image:"))
        self.image_label = ClickableImageLabel((150, 150))
        self.image_label.clicked.connect(self.select_image)
        self.set_placeholder_image()
        left_layout.addWidget(self.image_label, alignment=Qt.AlignCenter)
        
        left_layout.addSpacing(20)
        
        # Preview image
        header = QHBoxLayout()
        header.addWidget(ThemedLabel("Dimension preview"))
        header.addStretch()
        self.set_button = QToolButton()
        self.set_button.setText("Set…")
        self.set_button.setStyleSheet("QToolButton {color:#86ead4; padding:4px 12px; background:#284943; border-radius:4px;}")
        self.set_button.setToolTip("Draw labeled arrows on a simulation snapshot")
        self.set_button.clicked.connect(self.set_dimensions)
        header.addWidget(self.set_button)
        left_layout.addLayout(header)
        self.preview_label = ClickableImageLabel((200, 200))
        self.preview_label.clicked.connect(self.select_preview)
        self.preview_label.setToolTip("Click to load an image or use Set to draw dimensions")
        self.image_label.setToolTip("Click to choose a custom image")
        self.set_placeholder_preview()
        left_layout.addWidget(self.preview_label, alignment=Qt.AlignCenter)
        
        left_layout.addStretch()
        
        return left_widget
    
    def create_right_section(self):
        """Create right section with GCode editor"""
        # G-code editor with $ variables support from main_window
        self.gcode_edit = GCodeEditor(self, fragment=True)
        self.gcode_edit.simulator.diameter.setValue(self.type_data.get("tool_diameter",DEFAULT_DIAMETER))
        self.gcode_edit.program_changed.connect(self.refresh_images)
        if self.main_window:
            dollar_vars = self.main_window.get_dollar_variable()
            self.gcode_edit.set_dollar_variables_info(dollar_vars)
        
        self.gcode_edit.setPlaceholderText(
            "Enter G-code with variables:\n"
            "L variables: {L1}, {L2:default}\n"
            "Custom variables: {custom_var:default}\n"
            "$ variables: {$door_height}, {$lock_x_position}, etc.\n\n"
            "Click Variables to see all available $ variables."
        )
        
        # Connect to variable changes
        self.gcode_edit.variables_changed.connect(self.on_variables_changed)
        
        self.gcode_edit.add_file_menu(self.upload_gcode, self.save_gcode)
        return self.gcode_edit
    
    def create_dialog_buttons(self):
        """Create dialog buttons"""
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.setStyleSheet("""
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
        return buttons
    
    def connect_signals(self):
        """Connect UI signals"""
        # Dialog buttons
        buttons = self.findChild(QDialogButtonBox)
        if buttons:
            buttons.accepted.connect(self.accept_type)
            buttons.rejected.connect(self.reject)
    
    # MARK: - Data Loading
    def load_data(self):
        """Load existing type data"""
        if self.type_data:
            self.name_edit.setText(self.type_data.get("name", ""))
            self.gcode_edit.setPlainText(self.type_data.get("gcode", ""))
            
            self.refresh_images(self.gcode_edit.program)

            # Load existing data if editing
            if self.type_data.get("gcode"):
                # Trigger variable detection
                self.on_variables_changed(self.gcode_edit.getVariables())
    
    # MARK: - Event Handlers
    def on_variables_changed(self, variables):
        """Handle variables detected in G-code"""
        if variables:
            var_names = [f"{{{name}{':' + default if default else ''}}}" for name, default in variables]
    
    def refresh_images(self, program):
        sim = self.gcode_edit.simulator
        show_warning(self.image_label,program)
        show_warning(self.preview_label,program)
        image = uploaded(self.image_path)
        preview = annotated_image(self.dimensions) if self.dimensions else uploaded(self.preview_path)
        if image.isNull():
            image = snapshot(program,sim.diameter.value(),size=320)
        if preview.isNull():
            preview = snapshot(program,sim.diameter.value())
        if image.isNull():
            self.set_placeholder_image()
        else:
            thumbnail(self.image_label,image)
        if preview.isNull():
            self.set_placeholder_preview()
        else:
            thumbnail(self.preview_label,preview)

    def open_studio(self):
        try:
            dialog = MortiseStudio(
                self, self.profile_type, self.name_edit.text().strip(),
                self.gcode_edit.simulator.diameter.value(), self.studio.get("drawing")
            )
        except ImportError as exc:
            QMessageBox.warning(self, "Mortise Studio requires Qt WebEngine",
                                f"Install the full PySide6 package in this environment.\n{exc}")
            return
        try:
            dialog.confirm_source = self.confirm_source
            if dialog.exec() != QDialog.Accepted:
                return False
            self.apply_design(dialog.result_data)
            return True
        finally:
            dialog.deleteLater()

    def confirm_source(self, source):
        current = self.gcode_edit.toPlainText()
        if current.strip() and current != source:
            manual = self.studio.get("source_sha256") != fingerprint(current)
            warning = ("The drawing does not include manual G-code edits. "
                       if manual else "")
            warning += ("Replace the editor contents with this drawing? "
                        "Check existing profiles before machining. Reordered cuts can change "
                        "the meaning of saved L values. Review any dimension images too.")
            return QMessageBox.question(
                self, "Replace type G-code?", warning,
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No
            ) == QMessageBox.Yes
        return True

    def apply_design(self, result):
        current = self.gcode_edit.toPlainText()
        source = result["source"]
        drawing = result["drawing"]
        design = drawing["design"]
        self.studio = {"drawing": drawing, "source_sha256": fingerprint(source)}
        self.name_edit.setText(design["name"].strip())
        self.gcode_edit.simulator.diameter.setValue(design["dia"])
        if current != source:
            cursor = self.gcode_edit.textCursor()
            cursor.select(cursor.SelectionType.Document)
            cursor.insertText(source)
            self.gcode_edit.reveal(1)
        self.tabs.setCurrentWidget(self.gcode_edit.simulator)

    def set_dimensions(self):
        sim = self.gcode_edit.simulator
        base = snapshot(self.gcode_edit.program,sim.diameter.value(),sim.canvas)
        if base.isNull() and not self.dimensions:
            QMessageBox.information(self,"No simulation available",
                                    "Wait for analysis or check the code for a complete toolpath.")
            return
        dialog = DimensionDialog(base,self.dimensions,self,program=self.gcode_edit.program,diameter=sim.diameter.value(),kind=self.profile_type)
        if dialog.exec() == QDialog.Accepted:
            self.dimensions = dialog.drawing()
            self.preview_path = None
            self.refresh_images(self.gcode_edit.program)
        dialog.deleteLater()

    def select_image(self):
        """Select type image with profiles/images as default directory"""
        filename, _ = QFileDialog.getOpenFileName(
            self, "Select Type Image", self.profiles_images_dir, 
            "Images (*.png *.jpg *.jpeg *.bmp *.gif *.tiff);;All Files (*)"
        )
        if filename:
            self.image_path = filename
            pixmap = QPixmap(filename)
            self.image_label.setPixmap(pixmap.scaled(150, 150, Qt.KeepAspectRatio))
    
    def select_preview(self):
        """Select preview image with profiles/images as default directory"""
        filename, _ = QFileDialog.getOpenFileName(
            self, "Select Preview Image", self.profiles_images_dir,
            "Images (*.png *.jpg *.jpeg *.bmp *.gif *.tiff);;All Files (*)"
        )
        if filename:
            self.dimensions = None
            self.preview_path = filename
            pixmap = QPixmap(filename)
            self.preview_label.setPixmap(pixmap.scaled(200, 200, Qt.KeepAspectRatio))
    
    def upload_gcode(self):
        """Upload G-code from file"""
        filename, _ = QFileDialog.getOpenFileName(
            self, "Upload G-Code", "", "G-Code Files (*.gcode *.nc *.txt);;All Files (*)"
        )
        if filename:
            try:
                with open(filename, 'r', encoding='utf-8') as f:
                    self.gcode_edit.setPlainText(f.read())
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to load file: {str(e)}")
    
    def save_gcode(self):
        """Save G-code to file"""
        filename, _ = QFileDialog.getSaveFileName(
            self, "Save G-Code", "", "G-Code Files (*.gcode);;Text Files (*.txt);;All Files (*)"
        )
        if filename:
            try:
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(self.gcode_edit.toPlainText())
                QMessageBox.information(self, "Success", "G-code saved successfully!")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to save file: {str(e)}")
    
    def accept_type(self):
        """Validate and save type"""
        # Validate type name
        name = self.name_edit.text().strip()
        if not name:
            self.tabs.setCurrentIndex(0)
            QMessageBox.warning(self, "Missing Name", 
                              "Please enter a type name before saving.")
            self.name_edit.setFocus()
            return
        
        # Check for name conflicts
        if self.main_window:
            if self.profile_type == "hinge":
                existing_types = self.main_window.hinges_types
            elif self.profile_type == "lock":
                existing_types = self.main_window.locks_types
            else:
                existing_types = self.main_window.barrels_types
            
            # Allow same name if editing the same type
            if name in existing_types and (not self.is_editing or name != self.original_name):
                self.tabs.setCurrentIndex(0)
                self.name_edit.setFocus()
                QMessageBox.warning(self, "Name Exists", 
                                  f"A type named '{name}' already exists.")
                return
        
        # Save type to main_window
        self.save_to_main_window(name)
        
        # Close dialog
        super().accept()
    
    # MARK: - Main Window Integration
    def save_to_main_window(self, name):
        """Save type data to main_window"""
        if not self.main_window:
            return
        
        type_data = {
            "name": name,
            "gcode": self.gcode_edit.toPlainText(),
            "image": self.image_path,
            "preview": self.preview_path,
            "dimensions": self.dimensions,
            "tool_diameter": self.gcode_edit.simulator.diameter.value(),
            "variables": self.gcode_edit.getVariables()
        }
        
        if self.studio:
            type_data["mortise_studio"] = self.studio

        # Remove old type if name changed
        if self.is_editing and self.original_name and self.original_name != name:
            if self.profile_type == "hinge":
                self.main_window.update_hinge_type(self.original_name, None)
            elif self.profile_type == "lock":
                self.main_window.update_lock_type(self.original_name, None)
            else:
                self.main_window.update_barrel_type(self.original_name, None)

        # Save new/updated type
        if self.profile_type == "hinge":
            self.main_window.update_hinge_type(name, type_data)
        elif self.profile_type == "lock":
            self.main_window.update_lock_type(name, type_data)
        else:
            self.main_window.update_barrel_type(name, type_data)
    
    def find_main_window(self, parent):
        """Find main_window from parent hierarchy"""
        current = parent
        while current:
            if hasattr(current, 'main_window'):
                return current.main_window
            elif hasattr(current, 'parent') and callable(current.parent):
                current = current.parent()
            else:
                break
        return None
    
    def set_placeholder_image(self):
        """Set placeholder for type image"""
        pixmap = PlaceholderPixmap.create((150, 150), "Type Image")
        self.image_label.setPixmap(pixmap)
    
    def set_placeholder_preview(self):
        """Set placeholder for preview image"""
        pixmap = PlaceholderPixmap.create((200, 200), "Preview")
        self.preview_label.setPixmap(pixmap)