# 016: Good enough to be every PC's file viewer

Status: in-progress
Blocked by: None
Claimed by: Claude Code · manly-nvme · 2026-12-13 00:04
Milestone: M8
Goals: G3, G4

## Problem
Beslintu (Ubuntu 26.04) now opens pictures, video, music, PDFs, text and 3D
files in Universal Edit. Version 1.2.2 was tried there on 2026-12-12, one file
of each kind, in a hidden GNOME 50 session on an AMD laptop.

## What was found
- Works: photo, PNG, PDF, text, MP4, MP3, CSV, SVG, SRT and Markdown open, and
  Edit opens the right editor for each (PDF has none).
- Broken: 3D files show no model (ticket 01), and Edit on one leaves no window
  (ticket 02).
- Speed: window on screen 0.6 to 1.1 s after a cold start, settled after about
  1.4 s (12 MP photo 2.3 s the first time), 0.3 to 0.5 s when the app is
  already open. Memory 125 to 205 MB.

## Acceptance
- [ ] All tickets done and released.
