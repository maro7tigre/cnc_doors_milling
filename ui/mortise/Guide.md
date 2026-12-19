# Mortise Studio

In **Profile Selection**, open a hinge or lock profile and choose **New in Mortise Studio** beside the type strip. To reopen a drawing, edit a type and choose **Design in Mortise Studio** on its Profile tab. The type fixes the machining direction. Left and Right change the drawing preview. The assembled door determines the actual hand.

**Apply to Type** transfers the drawing, name, tool diameter and template into the Type Editor. Review the generated code and simulation. Click **OK** to store the type, then save the profile and use **Save Set** to persist your library. **Save drawing** and **Open drawing** exchange independent JSON drawings with the standalone demo. Cancel leaves the parent editor unchanged.

Manual code changes do not update the drawing. Applying a drawing replaces the source after confirmation. Duplicate a type before changing its geometry if existing profiles depend on it. Check dimension annotations and saved overrides after editing.

## Drill and set depth

Choose Drill and click once per hole. Press Esc to return to Select. Each subsequent hole inherits the previous drill depth. Set the shared tool diameter in Stock & machining. Changing it affects all operations. A drill plunges along Y at a fixed X and Z. Depth per pass sets the peck increment. The tool returns to the surface between pecks and retracts to clearance after the last one. Use a suitable plunge-capable tool.

Select any operation in the drawing or cut sequence. Drag the amber handle in Side view down to deepen the cut or up to make it shallower. Grid snap sets the increment. Enter Total depth for precise adjustments. Undo reverses a whole drag.

## Other ways to create a cut

* Draw a Slot or Pocket by dragging between opposite corners. For a Bore, drag from the center to the rim. Select a cut to drag its amber handles. The center moves the cut. The right and bottom handles resize it symmetrically.
* Use Add by dimensions for a measured part. X runs along the edge and Z across it. The stock center is (0, 0). The hand switch mirrors X. All depths are measured from the original surface.
* Use Free path to click successive cutter centers. Press Enter or Finish path. Drag individual points or enter their coordinates. An open groove retraces its route. A closed groove follows the perimeter only. Each segment is straight.

Combine up to 20 cuts. Each has its own name, position and depth. Inner cut creates a smaller independent cut at the same center. Duplicate copies the original in place. Move the copy or change its coordinates. Use the arrows to change machining order. Undo and redo work on the current session.

## Try a lock from an empty design

Open a lock type and set Drawing length to 300. Add a centered slot 231 × 21 with depth 3. Name it Faceplate. Add an inner cut and change it to 160 × 17 with depth 83. Name it Lock body. These dimensions come from the supplied lock example. This exercise assumes shared centers. Try shifting just the body along X, switching hands, and adding a third cut. Try a cutter larger than 17 mm and inspect the warning.

## Review

Toolpath plays moves in sequence. Timing is illustrative. The depth diagram projects each cut's full X extent. It does not simulate remaining material. Expand G-code and select a motion line in Fragment to locate it in Toolpath. Apply to Type creates an editable macro with L placeholders assigned in cut order. Changing the order can renumber those placeholders.

Both outputs are for review. They assume a positioned metric tool 20 mm from the surface, feed per minute and the correct work coordinates. The template expects the door program to substitute placeholders, supply #<_x_sign> and set the current tool diameter #5410. Check O-word numbers for collisions before combining fragments. Studio uses one cutter and direct plunges. It omits spindle control, machine interlocks, fixture checks, reach checks and custom entry moves. Recheck tool suitability, depth, clearances, feeds and the complete job in LinuxCNC before machining.
