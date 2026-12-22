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

### Native LinuxCNC preview

The editor, profile snapshots and door drawing share `ui/gcode_ide/program.py::simulate`. The native path runs LinuxCNC’s own interpreter in a disposable worker using the same extension as AXIS. The reference build uses [LinuxCNC 2.9.10](https://github.com/LinuxCNC/linuxcnc/tree/86cdca76fa2a36274c432caa21952b23c267989a/src/emc/rs274ngc). The packaged Debian 2.9.4 extension also passed the native fixtures.

| Upstream source | Role |
| --- | --- |
| `src/emc/rs274ngc/Submakefile`, `rs274ngc_pre.cc` | Interpreter build, initialization, read and execute loop, error storage and retrieval |
| `interp_read.cc`, `interp_array.cc`, `interp_check.cc`, `interp_namedparams.cc` | Words, expressions, modal groups, parameter lookup and block checks |
| `interp_o_word.cc`, `interp_execute.cc` | Loop and branch control, subroutines and execution order |
| `interp_convert.cc`, `interp_arc.cc`, `interp_cycles.cc`, `interp_queue.cc` | Canonical motion, compensation, arcs and canned cycles |
| `interp_internal.hh`, `rs274ngc_return.hh` and the interpreter call sites | Error macros, return codes, fixed and dynamically formatted messages |
| `gcodemodule.cc`, `lib/python/rs274/interpret.py`, `src/emc/usr_intf/axis/scripts/axis.py` | Preview callbacks, offsets, rotation, arc sampling, error threshold and `gcode.strerror` |
| `src/emc/sai/driver.cc`, `src/emc/tooldata/tooldata_mmap.cc` | Standalone tool table initialization in a private home directory |

### Interpretation and limits

- Only the preview copy receives template values. Each expanded line maps back to its original editor block. The worker uses physical sequence numbers from `next_line`, including repeated moves and cycles. AXIS does not supply a caller stack. Selecting a subroutine body highlights its executed motions.
- The worker reports the first error returned above `gcode.MIN_ERROR` using `gcode.strerror` verbatim. It retains prior geometry. Branches skipped by LinuxCNC receive no extra static diagnostics. App warnings and resource limits are separate. Syntax colors still come from Qt.
- The default preview uses metric XYZ, three spindles, zero initial offsets, block deletion off and a private parameter file. Simulated tools 1–99 all use the selected diameter and zero length offset. Standalone profiles receive `#<_x_sign>` and a trailing M2 unless percent-delimited. Full programs use their own termination. AXIS coordinates are converted from inches to mm.
- M66 uses simulated input. Branch choices, probe results and tool data can differ on the controller. A selected INI supplies only a filtered session snapshot of supported settings, tool data and subroutines. The worker has no live machine connection, HAL or remap setup. Embedded Python, log writes and machine parameter references are blocked. Use trusted input. Process isolation and resource limits do not constitute a security sandbox.
- Each worker has a temporary directory, two CPU seconds, four wall seconds, 512 MiB address space and a 24 MiB per-file limit. The drawing allows 50,000 moves (10,000 for door strips), 250,000 sampled endpoints and 100 turns per arc. The editor debounces edits and discards stale results.
- The first automatic choice is a compatible installed AXIS extension. The next choices are the virtual environment build and the project bundle. A user-specified trusted path may precede discovery. An isolated smoke test checks tool changes, a metric feed and an invalid block. Failures on actual editor text never trigger fallback.

### Portable Estimate engine

Regenerate `ui/gcode_ide/linuxcnc_reference.py` with `python tools/extract_linuxcnc.py ../linuxcnc` against the pinned source. The generator reads the actual G and M arrays in `interp_array.cc`, all 198 named NCE messages in `rs274ngc_return.hh` and 11 word-consumer predicates in `interp_check.cc`. These messages are a vocabulary. Decisions about when to emit them also depend on runtime state, inline errors and interpreter version.

The Python implementation covers modal XYZ motion, polar coordinates, plane-dependent arcs, splines, selected drilling and boring cycles, synchronized feeds, work and local offsets, cutter compensation, expressions, branches and in-file calls. It tracks the programmed path separately from the compensated cutter center. Offline probes follow the requested endpoint and M66 uses a simulated value. Unsupported operations such as G70–G72 lathe cycles, G76 threading cycles and some compensated intersections stop the estimate. Static diagnostics can also flag blocks outside the executed path. A clean estimate cannot establish controller acceptance.

### Verification

Run `QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -v` after [installing the interpreter](README.md#enable-linuxcnc-validation). The native fixtures cover read and execution errors, do/while with M66, cycles, three arc planes, program endings, tool changes, source mapping and both door orientations. The widget suite exercises selection, undo, stale results, snapshots and playback.

With the reference build, upstream `nc_files/3dtest.ngc`, `arcspiral.ngc` and `3D_Chips.ngc` produced 50, 1,005 and 4,684 moves. The five-axis `cone.ngc` stopped on line 25 at the unsupported B axis. Verify final files with the intended controller configuration before cutting. Imported XYZ limits provide approximate warnings only. The display cannot establish collision clearance or safe execution.


Run `python tools/compare_linuxcnc.py ../linuxcnc/nc_files` with the native extension available to compare every top-level NGC file. In the 2.9.10 checkout with default settings, 17 of 57 files stopped in the native preview or its offline guard. Of the 40 completed files, 38 matched the estimate on move count, physical lines, modes, planes and endpoints within 0.001 mm. The two differences were `lathe_g7x_face_boring.ngc` and `lathe_g7x_quadrants.ngc`. This comparison does not test every intermediate point, diagnostic, speed or controller condition.
