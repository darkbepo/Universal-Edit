# 01: 3D view fails on Ubuntu 26.04

Status: done
Blocked by: None
Milestone: M8
Goals: G3, G4

The viewer says "The 3D view needs OpenGL, which isn't working here", while
other apps get OpenGL fine in the same session. Qt logs "EGL not available".

Cause: the package carries the build machine's `libstdc++.so.6` (up to
GLIBCXX_3.4.30), which is loaded before the system's. The system's graphics
driver then can't load. Starting the app with
`LD_PRELOAD=/usr/lib/x86_64-linux-gnu/libstdc++.so.6` makes the viewer and the
3D editor work.

Likely fix: leave `libstdc++.so.6` (and `libgcc_s.so.1`) out of
`a.binaries` in `packaging/umc.spec` on Linux and have the .deb depend on
`libstdc++6` and `libgcc-s1`. Check the other bundled system libraries the
driver shares (libexpat, libzstd, libxcb) in the same go.

- [x] A 3D file shows on Ubuntu 26.04, and still on Debian 12.
- [x] The packaged self-test or install test fails if OpenGL can't start.

## Comments
- 2026-12-13: Fixed in 1.2.3: `libstdc++` and `libgcc_s` are left out of the Linux build and
  come from the system. The install tests now run `universal-edit --test-opengl` under Xvfb,
  with ubuntu:26.04 added. Tried on Beslintu's AMD laptop: model shown in viewer and editor.
  Also held vtracer below 1.0 and manifold3d below 4: their new major versions broke tracing
  and logo merging.
