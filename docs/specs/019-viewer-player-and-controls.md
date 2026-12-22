# 019: Viewer: video endings, media controls, files opened together

Status: in-progress
Blocked by: None
Milestone: M8
Goals: G2, G3

## Problem
The owner hit several viewer bugs on beslintu. A review on 2026-12-22 (the real window driven with
real files, with and without a sound device, X11 and Wayland) found 14 problems.

## Scope
- [x] A finished video keeps its last picture and can be scrubbed; dragging to the end and back works.
- [x] The mini player goes away at the end; a broken file says so; a paused file goes on where it was.
- [x] The screen stays on while a video plays.
- [x] Several files opened at once are one list, also from different folders.
- [x] A closed viewer opens the same file again; the mouse's back button keeps working.
- [x] No "Opening…" flash between pictures; a zoomed picture stays in view.
- [x] Big folders open fast; the list keeps its place when a file appears.
- [x] Full screen shows only the file; PDF keys scroll; volume 0 and maximised are kept; odd digits sort.
- [x] Controls: skip, frame step, speed, mute, repeat, full screen; zoom, fit, 1:1, turn, GIF pause.

## Acceptance
- [ ] Released and checked on beslintu.
