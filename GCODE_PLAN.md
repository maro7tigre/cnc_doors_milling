# LinuxCNC editor and simulation plan

## 1. Establish the baseline before changing behavior
- Inventory editable and read-only G-code surfaces, generated and imported text, persistence, transformations, preview entry points and dependencies. Record which text is actually exported. Preserve the existing file format, undo history, shortcuts, theme and save/cancel behavior.
- Pin the local LinuxCNC revision. Read its overview, G/M code tables, interpreter readers, checks and motion conversion. Cross-check representative project programs against those rules. Identify machine assumptions (starting position, units, offsets, tools, optional blocks). Never send programs to hardware or execute embedded commands.
- Separate syntax errors from unsupported semantics and missing machine data. Document the supported subset and any differences from LinuxCNC. Prefer a usable local interpreter if available and safe for untrusted input.

## 2. Build one source of geometry and diagnostics
- Tokenize original lines with character spans for comments, sequence numbers, words, parameters, expressions and invalid input. Keep physical source lines distinct from N numbers. Handle case, whitespace, adjacent words and incomplete edits.
- Track modal state in execution order. Check duplicate words, conflicting groups, missing values and invalid geometry. Cover unit changes, absolute/incremental motion, plane and center modes, inherited moves, rapids, feeds, arcs, helices and termination. Check project usage of cycles, compensation, variables and control flow. Mark unresolved motion explicitly and prevent invented downstream paths.
- Emit source-indexed motions with start, end, type and sampled geometry in consistent units. Bound tessellation error and work. Retain vertical moves. Give diagnostics line, range, severity and a useful correction. Test independently of the UI.

## 3. Integrate the editor and simulator
- Reuse a shared editor component at each entry point. Add line numbers, token colors, active-line feedback, visible diagnostics and navigation. Preserve plain text exactly. Adapt colors to the current theme.
- Provide a discoverable show/hide button in each editor. Fit the initial view, distinguish rapid, cutting and selected paths, expose zoom and pan. Keep editing possible while open. Preserve position and zoom across updates where practical.
- Debounce edits and invalidate stale mappings. Map cursor movement to all moves on that physical line. Clear selection on non-motion lines. Hit-test in screen pixels, handle overlapping and point paths, reveal the corresponding source line and avoid event loops. Check hide, edit, reopen and separate documents.
- Reuse geometry in the existing 2D preview, retaining project placement, scale, orientation, overlays and visibility settings. Check bounds at arc extrema and avoid drawing connections across discontinuities.

## 4. Verification and handoff
- Test valid and malformed blocks, comments, modal transitions, CW/CCW minor/major and full circles, source mapping, unsupported features and representative project files. Compare with LinuxCNC examples and run existing checks.
- Exercise real widgets headlessly where possible. Verify both selection directions, live edits including line insertions, diagnostic recovery, toggle state, pan/zoom, save round trips and preview integration. Check responsiveness on a large file.
- Review the diff for unintended changes. Record exact coverage, assumptions, tests and remaining limitations. A geometric preview cannot certify safe machining, collision clearance or controller acceptance.

## Implementation notes

### LinuxCNC reference and interpretation

Reviewed LinuxCNC 2.9.10 at `86cdca76fa2a36274c432caa21952b23c267989a`. The checkout contains source and examples. No installed standalone rs274 interpreter was available. This implementation is a bounded Python preview with a numeric expression reader. It does not invoke LinuxCNC, user M-code programs, Python comments or hardware.

| Reference in LinuxCNC | Consequence for this editor |
| --- | --- |
| `docs/src/gcode/overview.adoc`, `src/emc/rs274ngc/interp_read.cc` | Case and spacing are insignificant outside comments. Block values use the old parameters before assignments take effect. Operators follow LinuxCNC precedence. |
| `interp_array.cc`, `interp_check.cc`, overview order of execution | Reject duplicate addresses and conflicting modal codes. Apply units, plane and distance modes before motion regardless of word order. Restrict G53 to absolute rapid or linear motion. Apply M2/M30 after motion. |
| `docs/src/gcode/g-code.adoc`, `interp_convert.cc`, `interp_arc.cc`, `interp_internal.hh` | Plane order is XY, ZX, YZ. Center modes are independent of endpoint distance mode. Negative R selects the major arc. P adds turns. Use default center-radius tolerances and sample helices with linear third-axis travel. |
| `docs/src/gcode/o-code.adoc`, `m-code.adoc` | Keep caller-local parameters and global assignments separate. Map repeated and called moves to physical lines. The wizard examples call subroutines declared after M30, so the preview indexes definitions first. Check definition order on the target controller. |

The shared editor serves type, profile and door templates, generated edit dialogs and read-only generated cards. The file preview dialog now uses it too. Template defaults and the application's dollar-variable snapshot are expanded for analysis only. Text generation, saving and exporting use the original pipeline.

### Scope and assumptions

- Starts in G0 G17 G21 G90 G91.1 G94 with block deletion off. Tracks modal G0–G3, G80 cancellation, G20/G21, G17–G19, G90/G91, G90.1/G91.1, G52 and G53. XYZ coordinates are displayed in mm. The first move may start somewhere different on a real machine.
- Handles numbered and named parameters, arithmetic, comparisons, logic, common math functions, IF/ELSE, WHILE, REPEAT and in-file SUB/CALL with up to 30 arguments. Standalone profiles assume the selected X direction (right by default). Tool diameter #5410 defaults to 15 mm and follows the simulator diameter field. The lock example uses this value to determine its pass count. No tool table, fixture database or INI overrides are loaded.
- The static check covers delimiters, comments, control structure and literal blocks. Dynamic values and geometry are checked along the executed path. Partial and incomplete templates are allowed. A clean result does not certify LinuxCNC acceptance. Indirect parameters, some functions, advanced O-word constructs, external calls, probing, cycles, splines, threading, rotary/auxiliary axes, reference returns and other unsupported operations can stop the preview.
- Limits include 50,000 executed blocks, 150,000 sampled points, 12,000 segments per arc and 10 call levels. The editor debounces analysis for 160 ms and discards superseded revisions. Diagnostics navigation and underlines cover the first 300 issues. The gutter also identifies later affected lines.
- The door drawing uses profile-local feed geometry anchored at the configured positions, clipped to each panel. A 10,000-block budget applies per profile. This view omits inter-profile travel and material removal. Tool compensation, collisions, acceleration, spindle state, axis limits and machine-specific behavior need separate checks.

### Verification

Run `python -m unittest discover -s tests -v` with the application's dependencies. The widget suite uses Qt's offscreen platform. The fixtures cover both door orientations, all three profile examples, source mapping, modal changes, arc geometry, error recovery, playback, read-only selection, undo, stale results and door rendering.

Also exercised LinuxCNC's `nc_files/3dtest.ngc`, `arcspiral.ngc` and `3D_Chips.ngc` (50, 1,005 and 4,684 moves). The five-axis `cone.ngc` stopped at G28. These are input smoke tests. No machine execution or numerical comparison against a running controller was performed.
