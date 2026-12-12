# 02: Edit on a 3D file leaves no window when OpenGL is missing

Status: done
Blocked by: None
Milestone: M8
Goals: G3, G4

Seen with ticket 01's fault present: the viewer closes, the app keeps running,
but no window appears within 5 s. Expected: the 3D page with its "needs OpenGL"
text and the measurements.

- [x] Without OpenGL, Edit shows the 3D page with that text.

## Comments
- 2026-12-13: Fixed in 1.2.3: without OpenGL the 3D view isn't put in the window (Qt can't
  show a window holding an OpenGL widget then). Tried with OpenGL broken on purpose.
