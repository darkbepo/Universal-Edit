# Session log

## 2026-12-22: Prepare release 1.2.6
- By: Claude Code · cloud · 2026-12-22 14:20
- Done: Version 1.2.6. Trial builds of the Windows and Linux packages pass; fixed one viewer test that assumed Linux (deleting a file still being read, Windows' grouping of files opened together).
- Next: Owner makes the v1.2.6 tag, then check the viewer on beslintu (screen staying on, several files from GNOME Files, full screen).
- Blockers: None
- Spec status: 019 in progress until checked on beslintu.

## 2026-12-22: Viewer round (spec 019)
- By: Claude Code · cloud · 2026-12-22 09:40
- Done: Reviewed the viewer with real files, fixed 14 problems (video endings, scrubbing, files opened together, reopening, full screen, big folders …) and added media and picture controls.
- Next: Owner's go-ahead for main, a release, then a check on beslintu (full screen, screen staying on, several files from GNOME Files). Ideas are in the backlog.
- Blockers: None
- Spec status: 019 in progress until released.

## 2026-12-19: Fixes from the big review (spec 018)
- By: Claude Code · cloud · 2026-12-19 16:30
- Done: Ran every conversion with defaults, the self-test and every editor with real files, and fixed what broke in four batches: images (16-bit and big pictures, EXIF / ICC, OCR of TIFF pages), converters (subtitle time shift, negative trim times, Pandoc metadata, archive paths, half-written outputs removed), editors (Excel row moves and formulas, YAML tags, multi-line SVG text, subtitle positions, files changed on disk, pasting audio at another rate) and the shell (Quick Convert messages, Properties renaming, status text, output folder problems).
- Next: Release 1.2.4 so beslintu gets specs 017 and 018, then check on beslintu. Still open: Excel merged cells / names keep old row numbers, web archive repack drops empty folders, web document editor's false header warning, web editors drop photo metadata.
- Blockers: None
- Spec status: 018 done (tickets 01-04).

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
