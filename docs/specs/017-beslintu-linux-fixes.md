# 017: Fix what works badly on beslintu (Ubuntu 26.04, GNOME 50 Wayland, Danish)

Status: ready-for-agent
Blocked by: None
Milestone: M8
Goals: G3, G4

## Problem
A full audit on 2026-12-19 (beslintu's log, the desktop test suite on Linux and a
read-through of every part of the app) found problems that only show on Ubuntu
26.04 with GNOME on Wayland and a Danish locale, plus a few general ones.

## Tickets
01 update check, 02 Wayland windows, 03 Danish locale, 04 editor fonts and
screen scaling, 05 converters, 06 GNOME file dialog, 07 dragging big files out
of archives, 08 large temporary files off RAM.

## Acceptance
- [ ] All tickets done and released.
