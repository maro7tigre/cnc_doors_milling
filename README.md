# CNC Door Wizard

A PySide6 desktop application for generating CNC G-code files for **door manufacturing**. Select hinge, lock, and barrel profiles, configure door dimensions, then generate customized right/left G-code files through an automatic variable replacement pipeline.

![License](https://img.shields.io/badge/license-GPLv3-blue.svg)
![Python](https://img.shields.io/badge/python-3.8%2B-blue)
![PySide6](https://img.shields.io/badge/PySide6-6.0%2B-green)

## Preview

![CNC Door Milling Preview](preview/cnc%20door%20milling.gif)

The simulator has two tabs, the toolpath and the door being cut.

![Toolpath tab](preview/toolpath.png)

![3D door tab, halfway through the lock](preview/3d_door.png)

## Features

- **Profiles** — create reusable hinge, lock, and barrel *types* (a G-code template with variable placeholders) and *profiles* (named instances with specific values for those placeholders)
- **Door setup** — configure door dimensions, up to 10 hinges, and lock/barrel positions, each manual or auto-calculated; live visual preview as you edit
- **Spreadsheet import** — pull dimensions and positions from an existing spreadsheet, or create one from a template and edit it in-app
- **G-code editor** — LinuxCNC-aware syntax highlighting, template variable highlighting, and inline error detection with a built-in $-variable reference
- **G-code generator** — draw a hinge, lock or barrel from slots, pockets and holes, and get a type whose sizes every profile can change
- **3D door** — watch the program cut the door, move by move, next to its G-code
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

The buttons are pictures of what they do. Hold the mouse over one to read its name.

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

The editor checks for a working interpreter on first use. It tests a tool change, motion callbacks and a known invalid block before selecting a backend. Restart the app after changing installations.

| Toolbar | Interpreter |
| --- | --- |
| **LinuxCNC · System** | The system AXIS extension is the first automatic choice. The version appears when available. |
| **LinuxCNC · Bundled** | A compatible local preview build is available under the virtual environment or project. |
| **Estimate** | The portable Python engine uses reference tables extracted from LinuxCNC 2.9.10. It can differ from a controller. |

An interpreter error in your program stays visible. Only a failed compatibility check during discovery causes the app to try another backend. The native worker currently runs on Linux using system Python 3. Windows and macOS use Estimate.

**Without installing LinuxCNC system-wide**, Debian users with compatible packages in their APT repositories can assemble the preview bundle from the project root. This downloads distribution packages and extracts the required libraries into `runtime/linuxcnc-preview`. The repository contains the helper and portable engine. Platform-specific libraries are built or extracted locally.

```bash
tools/bundle_linuxcnc_preview.sh
```

For the tested **2.9.10** source build, run these commands from the project root on Debian with a `.venv`. The build helper compiles the upstream interpreter and AXIS extension locally. It requires LinuxCNC 2.9 support libraries and the system Python development files.

```bash
sudo apt install g++ linuxcnc-uspace linuxcnc-uspace-dev libboost-python-dev python3-dev
git clone --depth 1 --branch v2.9.10 https://github.com/LinuxCNC/linuxcnc.git ../linuxcnc
tools/build_linuxcnc_preview.sh ../linuxcnc
.venv/bin/python -m unittest discover -s tests -p test_linuxcnc.py -v
```

To explicitly prefer a trusted build, set `CNC_LINUXCNC_DIR` to its directory (for example `export CNC_LINUXCNC_DIR="$PWD/.venv/lib/linuxcnc-preview"`). It appears as **Custom** if the probe succeeds. A compatible system interpreter otherwise takes priority over either local build. Tested versions are 2.9.4 and 2.9.10. Other versions may have incompatible Python or tool table interfaces.

### Use machine settings in the preview

Open the interpreter button in any G-code editor and choose **Load machine INI…**. Select a trusted LinuxCNC configuration. The app uses an offline snapshot for all open editors and previews until you choose **Reset to simulated machine** or exit. An asterisk identifies a loaded configuration. Reimport after changing files.

The snapshot includes coordinates, spindle count, inch or metric units, simple numeric startup words, fixed tool tables and plain named `.ngc` files in `SUBROUTINE_PATH`. The editor warns when sampled XYZ coordinates cross imported axis limits. These checks use the displayed path, without full machine kinematics, homing, tool clearance or collision checks. The view always draws XYZ. Source selection inside external files can be approximate.

INI includes, HAL, remaps, live parameter files, random tool changers and tool databases are outside the offline model. The app never starts a controller. Machine import requires a working native backend.

### Editing and simulating G-code

In the type editor, switch between **Profile** (name and images) and **Simulation** on the left. Drag the divider to adjust the width. The G-code stays on the right. Use the folder button to open or save a G-code file and the **{$}** button to insert a placeholder.

In other editors, the button at the left end of the toolbar shows or hides the simulator. **Ctrl+Shift+P** toggles the simulator in either layout. The preview updates as you edit. Select a line or range to highlight its moves in yellow. Click a path to jump back to its source. Repeated clicks cycle through overlapping lines. In a door template, inserted profile paths point to the placeholder line. In generated files, they point to the expanded lines.

- Use **Iso**, **XY**, **XZ** or **YZ** to change the projection. Scroll to zoom, left-drag to pan and right-drag to rotate. The frame button fits the view and keeps the angle. The home button restores the default isometric view. The dashed arrow switches rapid travel moves on or off.
- Set the tool diameter, beside the cutter picture, in millimeters (default 15). The shading illustrates the cutter width. The simulator uses this diameter for LinuxCNC parameter `#5410` with simulated tools. Imported tools supply their own interpreter values. The drawing width still follows the diameter control. Saving a type remembers its diameter for its previews. The setting does not edit the G-code or the machine tool table.
- Press play or drag the slider to step through motion in execution order. Playback advances one move at a time, independent of feed rate.
- Click the error or warning count and choose an issue or click a colored line number for details. Red marks errors and amber marks warnings. **Partial** means the preview stopped early.
- Door Setup draws the programmed profile feeds on the side strips and face. Solid markers remain where contour data is unavailable.

### Generate the G-code from a drawing

Create or edit a profile and click the pencil button beside the types. For an existing type, use the same button under its name.

![G-code generator](preview/generator.png)

1. Add a slot, a pocket or a hole with the first three buttons, or pick a ready made drawing with the fourth.
1. Drag it on the drawing, or type its sizes. The position list can centre a cut in an earlier one, so it stays centred when sizes change.
1. Set the tool, feeds and depth per pass, and check the 3D cut. The line at the bottom says what to fix.
1. Click **Use this G-code**, name the type and press **OK**.

- Type `111` for a fixed size, or `L1:111` for a size that every profile can change, with 111 as its default. The lock or sliders inside each box switch between the two, and the two buttons under the cut do it for the whole drawing. The tool, the feeds and the depth per pass work the same way.
- Use the same variable in several boxes to keep them equal, such as `L2` for the width of both the plate and the body. Changing one changes them all. Type just `L2` to take the value it already has.
- The profile editor shows what each variable is for. Profiles saved before a variable was added use its default.

![Profile editor](preview/profile.png)

- The dashed **X** and **Z** (or **Y**) lines are the positions set in Door Setup.
- The tool diameter must be the real diameter of the cutter. The path is computed from it, without G41/G42 and without reading the tool table.
- Each cut ramps in along its middle, clears outwards and finishes on the wall, climb milling on both hands with a clockwise spindle. The drill button adds a row of plunges for deep lock bodies.
- A size that cannot be cut, such as a slot narrower than the tool, stops the program with an error before that cut starts.
- The drawing is saved with the type. Changes made by hand in the G-code are not read back into it.

The code expects a door program like the examples. It starts 20 mm off the surface at the position to cut, with the spindle running and `#<_x_sign>` set, and returns there.

### Watch the door being cut

Open the **3D door** tab in the simulator. The play button and the slider work as in the toolpath, and the G-code line follows.

- Choose a hinge, the lock or the barrel from the list to look at it up close. The frame button resets the view and the path button draws the toolpath over the wood.
- Left-drag to turn, right-drag to pan, scroll to zoom.
- Each cut uses the tool diameter saved with its profile type, or the one the profile sets. In the type editor the tab is called **3D cut** and shows the profile on an offcut.
- Yellow notes report cuts that do not land where Door Setup draws them. In the example door templates the lock starts above the door face and the barrel is measured from the hinge edge. The 3D view cannot see tool offsets, so check these on the machine.
- Travel between cuts is only shown in the toolpath tab.

The door size comes from Door Setup. The view assumes the axes of the example templates, X along the height, Y from the hinge edge and Z up. It needs the full `PySide6` package, which includes Qt WebEngine, and works offline.

LinuxCNC stops at the first interpreter error on the executed path. Fix it to reveal any subsequent errors. The editor displays LinuxCNC’s English message. Template expansion, offline restrictions and simulated input warnings come from Door Wizard. Standalone type previews supply an end block and the selected X direction. Door templates and generated files use their own program endings.

The default preview starts at XYZ zero in millimeters with coincident work and machine origins and zero tool offsets. Check the final file in LinuxCNC with the intended machine configuration before machining. See [supported operations and limits](GCODE_PLAN.md#implementation-notes).

### Images and dimension previews

Missing type and profile images use a simulation snapshot. A profile uses its own L and custom values. Uploaded images take priority. Hover over a yellow triangle in the top-left corner for errors or incomplete simulations.

Click the arrow button beside **Dimension preview** in the type or profile editor. A type drawing is shared by its profiles until a profile saves its own drawing.

- **Cut views** estimates the material swept by a flat end mill in three orthographic views. Choose the direction into the stock and the surface coordinate in mm, then click **Rebuild**. The defaults for G18 hinge and lock profiles assume the example templates' 20 mm approach. Confirm these settings for your setup. Feed segments below the surface contribute to the estimate. Rapids, tool compensation, actual stock edges, fixtures and spindle state are excluded. The drawing cannot verify the finished part.
- **Simulation** starts with the toolpath snapshot. In the type editor, rotate the simulator before opening it to choose the angle.
- Drag between endpoints and type a label. Hold Shift to constrain the arrow to horizontal or vertical. Select a line in the list to rename or delete it. Undo restores a removed arrow or the previous background.
- **Save** uses the active view. Confirm the outer dialog to keep the drawing in the profile set. Its snapshot and labels stay fixed when values change. Rebuild or use the current simulation to replace the background and redraw the arrows. Labels are manual, not calculated measurements.

### Variable System

Templates use two kinds of placeholders:

- **`{L1}`, `{L2:default}`, `{feed_rate:1000}`** — resolved from whichever profile is active for that component. These live inside a type's template; the placeholders you write there define the input fields shown when creating a profile of that type.
- **`{$door_height}`, `{$lock_x_position}`, ...** — door-wide values set once in the Door Setup tab and shared across every template. `{$hinges_gcode}`, `{$lock_gcode}`, `{$barrel_gcode}` are a special case: they embed the resolved G-code of the active hinge/lock/barrel profile.

Click the **{$}** button in the G-code editor for the full list of available `$` variables.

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
    ├── generator/           # Drawing to G-code
    ├── gcode_ide/           # LinuxCNC-aware G-code editor
    ├── dialogs/             # Profile/type editors, $variable reference, spreadsheet picker, etc.
    └── widgets/             # Shared/themed UI components, icons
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
