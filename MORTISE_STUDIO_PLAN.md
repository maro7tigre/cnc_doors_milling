# Mortise Studio integration / V2.1

## Entry and workflow

1. Open Profiles, create or edit a hinge or lock profile, then choose **New in Mortise Studio** in the type strip. Also support + or editing an existing type. Put **Design in Mortise Studio** under Type Name on the Profile tab. Leave barrel types and the manual editor available as before.
2. Open a resizable, modal design surface. Keep the canvas, side view and cut list together, with room for the properties panel. Lock the machining direction to the parent family. Left and Right are preview controls. The door program supplies the actual hand through #<_x_sign>.
3. Start empty or load the type's drawing. Support the demo's JSON files, exact dimensions, drag handles, drill, nested cuts, free paths, depth dragging, undo and playback. Keep this offline using the PySide6 WebEngine supplied by the full PySide6 installation.
4. Apply validates geometry and returns name, diameter, design and parameterized template to the open Type Editor. Cancel discards the session. Warn before replacing hand edits or existing code. Open the existing Simulation tab for interpreter feedback. Preserve custom images and dimension annotations for review.
5. Only the Type Editor's OK saves the type. Store a versioned drawing and a fingerprint of the generated source alongside existing type fields. Keep manual edits intact when reopening. Existing profiles may override defaults by L number, so warn about reordering when regenerating a saved type. New type selection should flow directly into profile setup.

## Verification

- Exercise the actual Qt dialog, including a cold launch, cancel, invalid geometry, both families, side drag, multiple drills, saved drawings, edits and signed coordinate defaults.
- Resolve the resulting profile using the application's variable controls. Check both hands and both families using the installed LinuxCNC interpreter. Check repeated use and label collisions.
- Run existing regression tests and verify the remote V2.1 commit. Preserve V2.

## Machining assumptions

The design is a positioned fragment. Review the 20 mm clearance, mirrored X, hinge +Y or lock −Y, tool table diameter, plunge capability, feed mode, reach and fixture clearance in the complete door job. A drawing cannot reconstruct arbitrary manual G-code. Closed free paths trace the outline. There is no machine control in Studio.
