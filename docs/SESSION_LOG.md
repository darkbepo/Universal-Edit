# Session log

## 2026-12-19: Linux fixes for beslintu (spec 017)
- By: Claude Code · cloud · 2026-12-19 13:00
- Done: Audited the app for Ubuntu 26.04 / GNOME 50 Wayland / Danish locale (beslintu's log, Linux test run, read-through) and fixed all eight tickets: update check (rate limits, .deb-only updates, restart), Wayland window raising + portal file dialogs + Wayland plugins, archive drag-out, Danish locale (RAR dates, LibreOffice CSV, number boxes, code font, decimal-comma sort), editor fonts (.ttc / variable) and fractional-scaling smoothing, converter fixes (loudnorm rate, Opus/MP3/AC-3 rates, missing FFmpeg, snap/flatpak LibreOffice and Calibre), big temp files off tmpfs.
- Next: Release (bump to 1.2.4, tag) and check on beslintu: window comes forward on a second Open with, GNOME file dialog, real drag out of an archive, update check message.
- Blockers: None
- Spec status: 017 tickets 01-08 done; spec waits for the release.

## 2026-12-13: 3D view works on Ubuntu 26.04 (1.2.3)
- By: Claude Code · manly-nvme
- Done: The Linux package uses the system's C++ library, so 3D models show on Ubuntu 26.04; Edit on a 3D file without OpenGL shows the 3D page instead of no window. Held vtracer and manifold3d at the major versions the code was written for. Released 1.2.3.
- Next: Spec 016 ticket 03, the Windows build's one failing test (name centring in the top bar).
- Blockers: None
- Spec status: 016 tickets 01 and 02 done, 03 open.

## 2026-12-04: Plans moved into docs/ for the progress board
- Done: Wrote docs/GOALS.md, MILESTONES.md, specs and BACKLOG.md from the roadmap in CLAUDE.md.
- Next: pick the next milestone with the owner; keep ticket and milestone status current while working.
- Blockers: None
- Spec status: 14 of 15 specs done.
