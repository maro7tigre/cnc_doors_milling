# CNC Door Wizard 2.2

From an order sheet to checked LinuxCNC programs, without writing G-code.

![License](https://img.shields.io/badge/license-GPLv3-blue.svg)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)

![Door Setup, with the door in the middle](docs/setup.png)

## Start

Python 3.9 or newer and nothing to install with pip. It works offline.

```bash
python main.py
```

It opens in its own window with Chrome or Edge, otherwise in your default browser (`--browser` always uses a tab).

## Use it

Three tabs, with Back and Next.

**1. Profile Selection.** Click the hinge, lock and barrel. With several doors, choose for all of them or only one.

![Hinges, locks and barrels as cards](docs/profiles.png)

**Edit** opens the drawing. Drag shapes, type sizes, and see the section, the plan and the cut together. Fields take sums such as `235/2 + 10`.

![The hardware editor](docs/hardware.png)

**2. Door Setup.** Door, lock and barrel on the left, hinges and milling order on the right. Drag a hinge or the lock on the door, or click a size to type it.

**From Excel** takes pasted rows, or an `.xlsx`, `.ods` or `.csv`. French headers and D/G work.

![Pasted rows with their columns recognized](docs/sheet.png)

**3. Generate Files.** The 3D door is carved from the finished G-code, so what you see is what the program cuts. **Fix it** takes you to the door that has a problem.

![Programs ready to export](docs/files.png)

Play the cut, or drag the slider to any line.

![A lock mortise halfway through the program](docs/cut.png)

Print the drawing, then export. Tick **Right and left file for every door** to get both hands. Files go to `~/CNC/Output/<job>/`, and a door with a problem is left out.

![Printable door drawing](docs/drawing.png)

## Before you cut

> [!WARNING]
> The starting values come from the example programs in `examples/linuxcnc/`. Set your own on the **Machine** page. The app asks you to confirm them before the first export.

- Tool diameters and reach are placeholders. Type yours, or read diameters from `tool.tbl`.
- Run the first right door and the first left door in the air, and watch which edge the hinges land on.
- "Handle and euro cylinder" is a generic example. Measure yours.

![Machine page](docs/machine.png)

## What gets checked

Every program is read back before you can export it.

| Stops the export | Warns |
| --- | --- |
| LinuxCNC refuses a line | Less than 3 mm of wood beside a deep cut |
| Rapid move through the door | Old G-code cuts out through a face |
| Cut leaves its drawn shape, or misses its size or depth | |
| Cut breaks out, runs past the door or overlaps another | |
| Deeper than the tool reaches | |

It does not know your clamps, fixtures or axis limits.

The line under the simulation says who read the program. On a PC with LinuxCNC 2.9 it is the real interpreter. Elsewhere it is an estimate built from the LinuxCNC 2.9.10 rules.

```bash
sudo apt install linuxcnc-uspace
```

<details>
<summary>Use the real interpreter without installing LinuxCNC</summary>

On Debian with the LinuxCNC packages available, this extracts them into `runtime/linuxcnc-preview`:

```bash
tools/bundle_linuxcnc_preview.sh
```

`tools/build_linuxcnc_preview.sh` builds it from source instead. `CNC_LINUXCNC_DIR` points to a build elsewhere, and `CNC_LINUXCNC_PYTHON` to the Python it was built for.

</details>

## Coming from V2 or V2.1

In **Profile Selection**, click **Load a profile set** and pick yours (`profiles/current.json` is offered by itself).

- Mortise Studio drawings become editable drawings.
- Other types keep their G-code. Set each start point once.
- Door templates are not imported. The Machine page replaces them.

## Code

```text
main.py               starts the server and the window
doorwizard/
  model.py            doors, hardware, tools, machine
  layout.py           where hardware lands on a door
  cam.py              toolpaths for one cut
  post.py             LinuxCNC program
  readback.py         reads the program back and checks it
  legacy.py sheet.py  old profile sets and spreadsheets
  store.py            JSON files in ~/CNC/DoorWizard
  app.py server.py    what the interface can ask for
  linuxcnc/           interpreter bridge and the estimate
  web/                interface, no build step
tests/
```

```bash
python -m unittest
```

## License

GNU General Public License v3.0. Third-party files are listed in `doorwizard/web/vendor/README.md`.

Developed with [Claude](https://claude.ai). Always verify generated G-code before running it. The authors are not responsible for damage resulting from its use.
