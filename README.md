# CNC Door Wizard 2.2

From an order sheet to checked LinuxCNC programs, without writing G-code.

![License](https://img.shields.io/badge/license-GPLv3-blue.svg)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)

![A job with six doors and the open door in 3D](docs/job.png)

## Start

Python 3.9 or newer and nothing to install with pip. It works offline.

```bash
python main.py
```

It opens in its own window with Chrome or Edge, otherwise in your default browser (`--browser` always uses a tab).

## Use it

**1. Bring in the doors.** Paste rows from Excel, or drop an `.xlsx`, `.ods` or `.csv`. French headers and D/G work.

![Pasted rows with their columns recognized](docs/sheet.png)

**2. Check each door.** The 3D door is carved from the finished G-code, so what you see is what the program cuts. Play it, or drag the slider to any line.

![A lock mortise halfway through the program](docs/cut.png)

**3. Draw your hardware once.** Drag shapes, type sizes, and see the section, the plan and the cut together. Fields take sums such as `235/2 + 10`.

![The hardware editor](docs/hardware.png)

**4. Print the drawing, export the programs.** Files go to `~/CNC/Output/<job>/`. A door with a problem is skipped, with the reason.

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

The name at the top right says who read the program. On a PC with LinuxCNC 2.9 it is the real interpreter. Elsewhere it is an estimate built from the LinuxCNC 2.9.10 rules.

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

Open **Hardware**, then **Import**, and pick your profile set (`profiles/current.json` is offered by itself).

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
