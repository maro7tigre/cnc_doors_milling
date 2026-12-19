# CNC Door Wizard

A PySide6 desktop application for generating CNC G-code files for **door manufacturing**. Select hinge, lock, and barrel profiles, configure door dimensions, then generate customized right/left G-code files through an automatic variable replacement pipeline.

![License](https://img.shields.io/badge/license-GPLv3-blue.svg)
![Python](https://img.shields.io/badge/python-3.8%2B-blue)
![PySide6](https://img.shields.io/badge/PySide6-6.0%2B-green)

## Preview

![CNC Door Milling Preview](preview/cnc%20door%20milling.gif)

## Features

- **Profiles** — create reusable hinge, lock, and barrel *types* (a G-code template with variable placeholders) and *profiles* (named instances with specific values for those placeholders)
- **Door setup** — configure door dimensions, up to 10 hinges, and lock/barrel positions, each manual or auto-calculated; live visual preview as you edit
- **Spreadsheet import** — pull dimensions and positions from an existing spreadsheet, or create one from a template and edit it in-app
- **G-code editor** — LinuxCNC-aware syntax highlighting, template variable highlighting, and inline error detection with a built-in $-variable reference
- **Two-pass generation** — profile G-codes are resolved first, then embedded into the right/left door templates to produce the final output files
- **Projects** — save/load full projects and profile sets so you can pick up where you left off

## Installation

### Prerequisites

- Python 3.8 or higher

### Setup

1. Clone the repository:

   ```bash
   git clone https://github.com/maro7tigre/cnc_doors_milling
   cd cnc_doors_milling
   ```

1. Create a virtual environment (recommended):

   ```bash
   python -m venv .venv

   # On Windows
   .venv\Scripts\activate

   # On Linux/Mac
   source .venv/bin/activate
   ```

1. Install dependencies:

   ```bash
   pip install PySide6
   ```

1. Run the application:

   ```bash
   python main.py
   ```

## Usage

### Workflow

1. **Profile Selection tab**
   - Create hinge, lock, and barrel types with G-code templates and variable definitions
   - Create profiles under each type with specific values
   - Select one active profile per component category — at least one is required before the Door Setup tab enables

1. **Door Setup tab**
   - Enter door dimensions manually, or import them from a spreadsheet
   - Enable/disable hinges and configure lock/barrel positions (manual or auto)
   - Choose left/right orientation
   - Edit the right and left G-code templates, embedding component G-code with `{$hinges_gcode}`, `{$lock_gcode}`, `{$barrel_gcode}`

1. **Generate Files tab**
   - Review the processed right/left G-code output
   - Edit directly if needed — a sync indicator flags stale output
   - Export both files to `~/CNC/Output/` (or a custom directory)

### Enable LinuxCNC validation

On Debian with LinuxCNC 2.9 packages, install the system preview interpreter and restart the app. Keep using your usual Python virtual environment for the UI.

```bash
sudo apt install linuxcnc-uspace
/usr/bin/python3 -c 'import gcode, rs274.interpret; print(gcode.__file__)'
```

The toolbar shows **LinuxCNC** when the editor uses the AXIS interpreter. **Estimate** means LinuxCNC was unavailable and the app is using a limited Python approximation. Its errors and paths can differ. A failed native run reports a partial preview and never switches parsers to clear an error.

For the tested **2.9.10** source build, run these commands from the project root on Debian with a `.venv`. The build helper compiles the upstream interpreter and AXIS extension locally. It requires LinuxCNC 2.9 support libraries and the system Python development files.

```bash
sudo apt install g++ linuxcnc-uspace linuxcnc-uspace-dev libboost-python-dev python3-dev
git clone --depth 1 --branch v2.9.10 https://github.com/LinuxCNC/linuxcnc.git ../linuxcnc
tools/build_linuxcnc_preview.sh ../linuxcnc
.venv/bin/python -m unittest discover -s tests -p test_linuxcnc.py -v
```

The app looks in `.venv/lib/linuxcnc-preview` before the system packages. Set `CNC_LINUXCNC_DIR` to override this with a trusted build directory containing the extension, supporting libraries and `rs274` package. The native tests should run without skips.

### Editing and simulating G-code

In the type editor, switch between **Profile** (name and images) and **Simulation** on the left. Drag the divider to adjust the width. The G-code stays on the right. Use **File** to open or save a G-code file and **Variables** to insert a placeholder.

In other editors, click **Simulator** to show or hide the path. **Ctrl+Shift+P** toggles the simulator in either layout. The preview updates as you edit. Select a line or range to highlight its moves in yellow. Click a path to jump back to its source. Repeated clicks cycle through overlapping lines. In a door template, inserted profile paths point to the placeholder line. In generated files, they point to the expanded lines.

- Use **Iso**, **XY**, **XZ** or **YZ** to change the projection. Scroll to zoom, left-drag to pan and right-drag to rotate. **Fit** keeps the angle. The home icon restores the default isometric view. **Rapids** switches dashed travel moves on or off.
- Set **Tool Ø** in millimeters (default 15). The shading illustrates the cutter width. The simulator uses this diameter for LinuxCNC parameter `#5410`. Saving a type remembers its diameter for its previews. The setting does not edit the G-code or the machine tool table.
- Use **Play** or drag the slider to step through motion in execution order. Playback advances one move at a time, independent of feed rate.
- Click the error or warning count and choose an issue or click a colored line number for details. Red marks errors and amber marks warnings. **Partial** means the preview stopped early.
- Door Setup draws the programmed profile feeds on the side strips and face. Solid markers remain where contour data is unavailable.

LinuxCNC stops at the first interpreter error on the executed path. Fix it to reveal any subsequent errors. The editor displays LinuxCNC’s English message. Template expansion, offline restrictions and simulated input warnings come from Door Wizard. Standalone type previews supply an end block and the selected X direction. Door templates and generated files use their own program endings.

The offline preview starts at XYZ zero in millimeters. It assumes coincident work and machine origins and omits tool offsets. Check the final file in LinuxCNC with the intended machine configuration before machining. See [supported operations and limits](GCODE_PLAN.md#implementation-notes).

### Images and dimension previews

Missing type and profile images use a simulation snapshot. A profile uses its own L and custom values. Uploaded images take priority. Hover over a yellow triangle in the top-left corner for errors or incomplete simulations.

Click **Set…** beside **Dimension preview** in the type or profile editor. A type drawing is shared by its profiles until a profile saves its own drawing.

- **Cut views** estimates the material swept by a flat end mill in three orthographic views. Choose the direction into the stock and the surface coordinate in mm, then click **Rebuild**. The defaults for G18 hinge and lock profiles assume the example templates' 20 mm approach. Confirm these settings for your setup. Feed segments below the surface contribute to the estimate. Rapids, tool compensation, actual stock edges, fixtures and spindle state are excluded. The drawing cannot verify the finished part.
- **Simulation** starts with the toolpath snapshot. In the type editor, rotate the simulator before opening **Set…** to choose the angle.
- Drag between endpoints and type a label. Hold Shift to constrain the arrow to horizontal or vertical. Select a line in the list to rename or delete it. Undo restores a removed arrow or the previous background.
- **Save** uses the active view. Confirm the outer dialog to keep the drawing in the profile set. Its snapshot and labels stay fixed when values change. Rebuild or use the current simulation to replace the background and redraw the arrows. Labels are manual, not calculated measurements.

### Variable System

Templates use two kinds of placeholders:

- **`{L1}`, `{L2:default}`, `{feed_rate:1000}`** — resolved from whichever profile is active for that component. These live inside a type's template; the placeholders you write there define the input fields shown when creating a profile of that type.
- **`{$door_height}`, `{$lock_x_position}`, ...** — door-wide values set once in the Door Setup tab and shared across every template. `{$hinges_gcode}`, `{$lock_gcode}`, `{$barrel_gcode}` are a special case: they embed the resolved G-code of the active hinge/lock/barrel profile.

Click the **`?`** button in the G-code editor for the full list of available `$` variables.

### Example Templates

`examples/linuxcnc/` contains a working set of starter templates for a LinuxCNC-based door router, showing how types, profiles, and `{$...}` / `{L1:default}` placeholders fit together in practice.

> [!WARNING]
> These are a starting point, not a plug-and-play solution — they were written for one specific machine (tool numbers, spindle selects, feeds, work offsets, axis directions). Read through them, adapt them to your own machine, and confirm the resulting toolpath before it touches material.

### Parameter Preview Images

Drop an image into `parameter_images/`, named after a `$variable` (e.g. `door_height.png`). When that field is focused in the Door Setup tab, the app shows the matching image as a preview.

## Project Structure

```text
cnc_doors_milling/
├── main.py
├── theme_manager.py
│
├── examples/linuxcnc/      # Starter G-code templates (see Usage above)
├── parameter_images/       # Context-sensitive parameter preview images
├── profiles/               # Saved profile sets and profile/type images
├── projects/               # Full project saves ($ variables + generated G-codes)
├── preview/                # App screenshots / demo media
├── themes/                 # dark / light / purple theme definitions
│
└── ui/
    ├── main_window.py      # App root: event handling, gcode pipeline, save/load
    ├── profile/            # Profile Selection tab
    ├── door/                # Door Setup tab (dimensions, hinges, lock, barrel, live preview)
    ├── generate/            # Generate Files tab
    ├── gcode_ide/           # LinuxCNC-aware G-code editor
    ├── dialogs/             # Profile/type editors, $variable reference, spreadsheet picker, etc.
    └── widgets/             # Shared/themed UI components
```

Output files are exported to `~/CNC/Output/` by default.

## License

This project is licensed under the GNU General Public License v3.0.

## Acknowledgments

- Built with [PySide6](https://doc.qt.io/qtforpython/) — Qt for Python
- Adapted from [cnc_frames_milling](https://github.com/maro7tigre/cnc_frames_milling)
- Developed with [Claude](https://claude.ai) (Anthropic) — some parts vibe-coded and experimented with to see what sticks, other parts precisely directed with specific instructions and close supervision over changes

---

**Note**: Always verify generated G-code before running on actual CNC equipment. The authors are not responsible for any damage resulting from the use of generated code.
