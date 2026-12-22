# CLAUDE.md — Universal Edit

Guidance for Claude (and humans) working in this repository.

## Start here: every session works in its own worktree

Several Claude sessions work on this project at the same time, so **never edit files in the main
checkout** (`G:\Claude\Universal-Media-Converter`). It only holds `main`, for merging and pushing.
If your session starts there, do this before anything else:

1. Pick a short name for the task (letters, digits, dashes, e.g. `video-timeline`) and create a
   worktree + branch from the current local `main`, then set it up:
   ```powershell
   git -C G:\Claude\Universal-Media-Converter worktree add -b <name> .claude\worktrees\<name> main
   powershell -ExecutionPolicy Bypass -File G:\Claude\Universal-Media-Converter\scripts\setup_worktree.ps1 -Worktree G:\Claude\Universal-Media-Converter\.claude\worktrees\<name>
   ```
   The script gives the worktree its own `.venv` (an editable install of *that* worktree's code;
   a shared venv would silently run another checkout's code), `web/node_modules`, and copies the
   git-ignored `packaging/bin`, `tessdata` and `fonts` from the main checkout.
2. Switch the session into it (EnterWorktree with `path` = the worktree folder). Edit and test only
   there, with its `.venv`.
3. Check `git worktree list` for the other sessions' branches. If your task touches files another
   one is clearly changing, tell the owner before starting.

When a task is finished and verified, land it on `main` and push:
```powershell
git rebase main                                                   # in your worktree
git -C G:\Claude\Universal-Media-Converter merge --ff-only <name>
git -C G:\Claude\Universal-Media-Converter push origin main
```
If the fast-forward fails because `main` moved, rebase again and retry. Never force-push, never
commit in the main checkout, never use a bare `git stash` (the stash is shared by all worktrees).
Keep the worktree for the next task on the same topic; remove it when the work is done
(`git worktree remove .claude\worktrees\<name>` from the main checkout, then delete the branch).

## Project overview

Universal Edit (called Universal Media Converter until Nov 2026) is a **desktop application
shipped as a standalone executable**.

**Naming:** the shown name is `branding.APP_NAME` ("Universal Edit"; folders / exe
`UniversalEdit`, repo + site `Universal-Edit`). The Python package stays `umc` and web
localStorage keys stay `umc-*` (internal, renaming would lose users' state). Old data is moved on
first start: `core/paths.migrated_dir` (app-data / log folder, incl. installed tools) and
`gui/branding.migrate_settings` (QSettings). The logo's only source is `src/umc/gui/logo.svg`
(a U made of scissors); `python scripts/make_icon.py` regenerates `packaging/icon.ico/png` and
`web/public/icon.svg/png` (`tests/test_branding.py` checks the copy). The window / taskbar icon
needs `app.setWindowIcon` + the Windows AppUserModelID (`branding.set_windows_app_id`).
The user drops in (or picks) one or more source files, chooses an output format, tweaks
optional settings, and converts. It covers three media families:

| Source family | Convert to same family | Cross-family conversions |
|---|---|---|
| **Documents** (pdf, docx, doc, odt, rtf, txt, md, html, epub, …) | Any document ↔ any document | Document → images (one image per page) |
| **Images** (png, jpg/jpeg, webp, bmp, tiff, gif, ico, heic, avif, …) | Any image ↔ any image | Multiple images → video (slideshow) |
| **Videos** (mp4, mkv, mov, avi, webm, flv, wmv, m4v, …) | Any video ↔ any video | Video → image sequence, Video → GIF |

**Guiding principle:** expose as many useful settings as possible for whatever the user
imports, but keep the defaults sensible so a user can convert with zero configuration.

## UI / UX requirements

- **Modern and minimalistic** ("calm & refined", redesigned Nov 2026 — spec
  `docs/superpowers/specs/2026-11-10-convert-redesign-design.md`). One wide window, no menus.
- Flow: **input → output format → (optional) settings → Convert**. Same layout in both apps:
  1. Top bar: logo + name centred (3-column grid), **Convert | Edit | Properties** switch on the
     right (Edit disabled unless the files can be edited; Properties whenever files are added —
     it swaps the right column for "About this file" and hides Convert in the bottom bar). The web puts the "never leave your device" badge left.
  2. Left column: drop zone (most of the window while empty, with the editor tiles below it; a
     slim "Add more files" bar after),
     then **Results** (after a run) and the **Queue** — one row per file with thumbnail, size and
     its own progress (`file_fractions` / `fileFractions`: converters report equal slices per file).
  3. Right column, two sideways tabs: **Convert to** (foldable category cards with icon tiles, all
     open; folds remembered) and **Settings** (opened by the cog; "Convert to" then shrinks to a
     strip showing the chosen format). Only formats valid for the detected inputs are shown.
  4. Bottom bar: summary/status, save-to (desktop), overall progress, Convert / Cancel.
  Below 900 px wide everything stacks in one column.
- Dark/light theme: follows the OS unless the user picks one with the sun / moon button in the
  top bar (System → Light → Dark; desktop next to the cog, also in Settings; web beside the badge).
  Desktop: `theme.set_choice` (QSettings `appearance/theme`, also tells Qt via
  `styleHints().setColorScheme`), `theme.load_choice()` in `app.py` before the first window;
  repaint on `theme.notifier().changed` (fires only when light ↔ dark really changes), never on
  `colorSchemeChanged` directly. Before it fires, `icons.retint` redraws in every open window the
  icons / pixmaps made by `icons.icon` / `icons.pixmap` and swaps palette hexes in widget
  stylesheets, so pages that tint once when built (editors, viewer) follow without own code.
  Connect window slots as bound methods (a lambda keeps a deleted window connected). Web: `ui/theme.ts` sets `<html data-theme>` + localStorage
  `umc-theme`; an inline script in `index.html` applies it before the first paint; `styles.css`
  has the dark tokens twice (OS dark + `[data-theme="dark"]`, `tests/theme.test.ts` checks they
  match each other and `theme.py`). Same tokens in `gui/theme.py` and `web/src/styles.css`.
  Icons: Tabler line icons (MIT) in `gui/icon_data.py` / `web/src/ui/icon_data.ts` (same set).
- Never block the UI thread — all conversions run in a worker thread with progress/cancel.
- Errors are shown inline in plain language (no raw stack traces in the UI; log them instead).

## Settings per conversion (minimum set)

**Images → video (slideshow)**
- Seconds per image (slider, e.g. 0.1 s – 10 s, default 2 s)
- Output resolution (match first image / 720p / 1080p / 4K / custom), fit mode (letterbox / crop / stretch)
- Frame rate, codec, quality (CRF), image order (as selected / by name / by date)
- Optional transition (none / crossfade) and transition duration

**Video → images**
- Frames to keep **per 30 frames** (slider 1–30; e.g. 10 = keep every 3rd frame)
- Output image format, quality, resolution/scale, start/end time trim

**Video → GIF**
- FPS, width (keep aspect), start/end trim, loop count, palette optimisation on/off, dithering

**Video → video**
- Container, video codec, audio codec, resolution, frame rate, bitrate / CRF quality, preset,
  trim, remove audio, rotate

**Image → image**
- Quality/compression, resize (px or %), keep/strip metadata, background colour for transparency
  when target has no alpha (e.g. PNG → JPG)

**Document → document / image**
- DPI and image format for document → images, page range, single multi-page TIFF option
- Page size / orientation / margins for PDF output (pages are re-placed onto the chosen paper)

**Document → split (several PDFs)**
- Every page into its own document, every N pages, or custom ranges (`1-3, 4-10, 11-`)
- File naming (`name_pages_1-3.pdf` / `name_part_01.pdf`), optional subfolder

## Web companion (`web/`)

A browser version that runs entirely on the visitor's device — **a companion, not a
replacement**: the desktop app stays for legacy Office files (DOC/XLS/PPT/ODS/ODP, which need
LibreOffice) and huge files.
See `web/README.md` for commands and deployment.

- **Stack:** TypeScript + Vite, no UI framework. Engines are WebAssembly, loaded lazily inside one
  long-lived module Worker (`src/worker/jobWorker.ts`): ffmpeg.wasm (`@ffmpeg/core`, multi-threaded
  `core-mt` when cross-origin isolated), ImageMagick (`@imagemagick/magick-wasm`), MuPDF (`mupdf`), three.js + occt-import-js (3D), tesseract.js (OCR), libarchive.js (archives), HarfBuzz hb-subset + woff2-encoder (fonts), resvg + vectortracer (vector), dxf (CAD),
  Pandoc (official `pandoc-wasm`, ~16 MB gz; wired via `pandoc-wasm-core` / `pandoc-wasm-binary`
  aliases in `vite.config.ts` because the package only exports a browser entry Vite can't bundle).
- **Documents:** `converters/docroute.ts` is a port of the desktop route planner (pandoc edges +
  mupdf edges). Pandoc-wasm can't write PDF (no PDF engine), so → PDF goes via HTML laid out by
  MuPDF (`htmlToPdf`, which injects CSS to undo Pandoc's `table{display:block}` — otherwise tables
  collapse). TXT → PDF wraps the text in `<pre>` HTML (UTF-8, falling back to Windows-1252).
- **Same architecture as the desktop app:** `core/` (detect, options schema → auto form, registry,
  types — no DOM/WASM), `converters/` (declare options + targets; `run()` imports engines dynamically
  so the page bundle stays around ~100 KB), `engines/`, `ui/` (`app.ts` page, `queue.ts` queue
  rows, `icons.ts`, `settings.ts` auto form). Target ids match the desktop ones. Test hooks the
  e2e suite relies on: `.pill[data-target]` (format tiles), `.status`, `.results li` /
  `a.fname`, `.results-head`, `.queue li[data-state]`, `.files-head` (queue only), `.note`,
  `.form`, buttons "Convert", "Cancel", "Clear", "Settings" (cog), "Convert to" (strip), "Edit".
  Start screen: `.editor-hub`, `.editor-tile[data-editor]` (their accessible names contain
  "editor", so match "Edit" with `exact: true`), `dialog.new-picture` (`#np-size/-width/-height`).
  Properties: button "Properties" (exact), `.properties-pane`, `.prop-file` (file picker),
  `.prop-card[data-title]` with `dt` / `dd` rows. Drop zone badges: `.drop canvas.orbit`
  (`data-moving`). A real `drop` event on the empty page waits `burstMs` (650 ms) before the
  files are added (the burst); `setInputFiles` and reduce-motion add at once.
  Tiles are hidden while Settings is open: tests choose formats with the `pick()` helper (strip →
  tile → cog again if Settings was open), never by clicking a tile directly.
  Playwright's own Chromium isn't always installed locally; `npx playwright test -c
  playwright.edge.local.config.ts` (in `web/`) or the matrix script's `--channel msedge` use Edge instead.
  The image editor is `editor/` (model, no DOM) + `ui/editor/` (page), imported on demand.
  The document editor is `doceditor/` (reader / writers / subset, DOM APIs but no UI) +
  `ui/doceditor/` (ProseMirror page, `window.__doceditor` with `?e2e`), imported on demand.
- **Phones (≤ 560 px, `isPhone()` in `ui/back.ts`):** check new UI at 375 px wide. Editor top bars
  show "← Back" (`backLabel`, `.back-long` hidden) and put secondary buttons in `.top-tools`
  (`display: contents` on wide screens, a second row on phones; `.desk-only` hides). Image editor
  windows become one bottom sheet at a time (`FloatingHost.onlyOnPhone`, tool options start
  minimised); the document format bar is one sideways-scrolling row (its Table menu is
  `position: fixed`). The 3D viewer takes pinch / two-finger pan (`TOUCH_HINT`).
- **Cancel** = terminate the worker (kills FFmpeg's nested worker too); a new worker starts next run.
- **Must be cross-origin isolated** (COOP/COEP): headers in `vite.config.ts` / `public/_headers`;
  where a host can't send them (GitHub Pages) `coi-serviceworker.js` (emitted by a plugin in
  `vite.config.ts`, loaded first in `index.html`) adds them and reloads the first visit once.
- **Local test version:** `npm run package:local` → zip with `app/` + `Start Universal Edit.bat`
  / `serve.ps1` (Windows) and `serve.py`, all localhost-only. Keep `.bat` files CRLF.
- **Keep `build.assetsInlineLimit: 0`** — an inlined (data:) FFmpeg thread worker can't load the
  engine and every video conversion crashes.
- **Thread limits (`engines/threads.ts`):** every `Engine.run` gets explicit `-threads` /
  `-filter_threads` (decoder ≤ 4 and filters ≤ 4 with one input, both 1 with 2+ inputs; encoder
  ≤ 4). `core-mt` has a fixed pool of 32 workers and FFmpeg's automatic counts scale with the CPU,
  so on a 12-core PC an H.264 re-encode hung at 0 % (CI runners have few cores and never showed
  it). Encoder 6 crashed a 1080×1920 encode (wasm memory). Crossfade slideshows (one input per
  picture) hung after frame 1 until decoders and filters were single-threaded, and still hung
  above ~25 pictures (one reader thread per input). `slideshow.ts` now renders them in groups of
  `XFADE_GROUP` (12) into near-lossless clips (x264 CRF 12) and crossfades the clips together,
  level by level; `xfadeGraph` keeps the timing identical to a single pass. Video-type
  targets show a "desktop app is much faster" note (`SLOW_IN_BROWSER` in `ui/app.ts`).
- **Codecs:** ffmpeg.wasm encodes H.264, VP8 and MPEG-4 only (in @ffmpeg/core 0.12.10
  libvpx-vp9 crashes the tab, libx265 hangs, no AV1 encoder). VP9 / AV1 / H.265 go through the
  browser's WebCodecs encoders via Mediabunny (`engines/webcodecs.ts`, `WEBCODECS_VIDEO` in
  `codecs.ts`): resize, fps, quality, target size, rotate, flip, trim; no speed/volume. Inputs
  Mediabunny can't read (AVI/FLV/WMV) get a near-lossless FFmpeg intermediate first. H.265 needs
  a hardware encoder (not in headless Linux Chromium, so it has no e2e test).
  **H.264 tries WebCodecs first too** (`tryBrowserH264` in `converters/video.ts`): 15 s 1080×1920
  phone clip 21 s → 4.7 s. Falls back to ffmpeg.wasm for speed/volume, target size (needs
  two-pass), a chosen audio codec, AVI/FLV output, unreadable inputs or no H.264/AAC encoder.
- **Word → HTML / PDF** use mammoth.js (`docroute.ts` engine "mammoth", BSD-2) instead of Pandoc, so
  the commonest document job doesn't download Pandoc (~16 MB gz). Other DOCX targets use Pandoc.
- ImageMagick enum: pass the format *value* (`"JPEG"`), not `MagickFormat["JPEG"]` (keys are
  PascalCase, so that lookup is undefined and silently keeps the input format).
- ImageMagick can't recognise ICO / CUR / TGA from bytes (it uses the file name, which it never
  sees): `formatHint()` in `engines/magick.ts` passes the format, and icons keep their largest size.
- libopus in @ffmpeg/core 0.12.10 hangs after the first packet: Opus uses FFmpeg's own `opus`
  encoder (`audioEncoderArgs()` adds `-strict -2`). Plain TAR is written as TAR.GZ + gunzip
  (libarchive.js passes the unknown filter name "none" and writes 0 bytes).
- Pandoc's XLSX/PPTX/DOCX readers fail on absolute part paths (openpyxl/pandas write
  `Target="/xl/…"`): `engines/officezip.ts` makes them relative first.
- **Only offer what can work:** videos get `tracks` at detect time (`core/tracks.ts`: Mediabunny for
  audio, the MP4 `moov` / MKV `Tracks` list for text subtitles; `null` = unknown → still offered).
  "Audio only" / "Extract subtitles" are hidden when a file is known to lack them. Desktop does the
  same with one cached ffprobe per file (`ffmpeg.stream_summary`).
- **Tests:** `npm test` (vitest, logic) and `npm run e2e` (Playwright: real conversions through the
  UI in headless Chromium; fixtures generated in `e2e/global-setup.ts`). CI: `.github/workflows/web.yml`.

## Tech stack

- **Language:** Python 3.11+
- **GUI:** PySide6-Essentials (Qt 6) + PySide6-Addons (only Qt Multimedia, for the viewer and the video editor's sound) — Fusion style + `gui/style.qss` with `@token` colours filled from `gui/theme.py`
- **Images:** Pillow (+ `pillow-heif` for HEIC; AVIF is native in Pillow ≥ 11.3)
  - Never change `img.getexif()` in place before `ImageOps.exif_transpose(img)` (it reads the
    same cached object: the photo stayed sideways) — edit a copy (`Image.Exif().load(…tobytes())`).
  - Pillow's `convert` clips 16-bit / I / F pictures to white: go through `imaging.to_8bit`
    (`flatten` does); only PNG (I;16) and TIFF (I;16 / I / F) targets keep them deep.
  - "Keep metadata" off must also pop `exif` / `icc_profile` / `xmp` from the frames' `info`
    (PNG / TIFF / AVIF / pillow-heif fall back to it) and pass HEIC `exif=None, xmp=None`.
  - Compressed TIFF (libtiff) can't write EXIF / GPS sub-IFDs and refuses the save: `SUB_IFDS`
    are dropped there.
  - `imaging.OPEN_MAX_PIXELS` (250 MP) sets Pillow's bomb limit (refused above 500 MP, with
    `imaging.TOO_LARGE`), so everything the image editor accepts opens.
  - OCR: `tools/pdf.ocr_add_image` always makes an RGB pixmap (pdfocr reads nothing from
    csGRAY); `converters/ocr._pages` turns pages upright, 8-bit, and yields every TIFF page.
  - Image editor: `Document.icc_profile` / `exif` (first photo, orientation 1) go into the temp
    PNG `editor/save.py` hands the converter; `open_files(…, notes)` / `load_layers(…, Opened)`
    report "only the first frame / page" for GIF / WebP / APNG / AVIF / TIFF (the page shows it
    in the status line). The web editor doesn't keep metadata yet.
- **Video / GIF / slideshow / audio:** FFmpeg (bundled binary, invoked via `subprocess`; progress parsed from `-progress pipe:1`)
- **PDF:** PyMuPDF (`pymupdf`) for PDF → images/text, page ranges, EPUB/XPS → PDF, and future splitting.
  All PyMuPDF use is isolated in `tools/pdf.py` (it is AGPL — see Licensing).
- **Office documents:** LibreOffice in headless mode (`soffice --headless --convert-to`) — *not bundled; one-click install*
- **Text-ish formats:** Pandoc CLI (called directly via `subprocess`, no `pypandoc`) for md/html/epub/rst/tex ↔ docx etc. — *not bundled; one-click install*
- **Packaging:** PyInstaller one-folder build; FFmpeg bundled; LibreOffice/Pandoc installed on demand by the app
- **Tests:** pytest + pytest-qt (GUI tests run with `QT_QPA_PLATFORM=offscreen`) + pytest-timeout
  (300 s per test, `pyproject.toml`; a stuck test prints its stack and ends the run)
  `tests/conftest.py` ends the test process with `os._exit(pytest's code)` after the summary:
  Python + Qt's final clean-up crashed at random after green runs (Windows CI failed with all
  tests passed). Don't remove it; release Qt objects in tests anyway (close servers, wait for
  `file_list.thumbnails_pending()`). Clipboard data we made must go through
  `gui/clipboard_owner.release_clipboard` before quitting (app `aboutToQuit`), else exit crashes.
  (After quitting, the clip pastes as a plain picture: centred, no longer "in place".)
  Cyclic garbage collection runs only on the GUI thread (`gui/gc_guard.py`, installed in `app.py`
  and `tests/conftest.py`): a collection inside a worker thread freed PySide objects and crashed.
  `gui/videoedit/threads.py`: never connect `worker.deleteLater` to `QThread.finished` — it runs on
  the worker thread while the GUI thread drops the last Python reference (double delete).
  **Before writing or changing tests, read `tests/PITFALLS.md`** (mistakes earlier sessions made:
  hangs on "Save changes?", weak references, flaky e2e timing …).

Primary target platform is **Windows** (`.exe`); keep code cross-platform (macOS/Linux) where it costs nothing.

**Linux (Debian / Ubuntu, roadmap 14):** `.github/workflows/test-linux.yml` runs pytest + ruff on
ubuntu-latest with apt's FFmpeg / Pandoc / LibreOffice / Ghostscript / bsdtar; Qt needs `libegl1
libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3 libglib2.0-0 libpulse0` (else "libEGL.so.1" on
import). Things that differ there:
- Distro FFmpeg is old (Debian 12: 5.1, Ubuntu 24.04: 6.1): `-/filter_complex FILE` is FFmpeg 7+,
  so every command goes through `ffmpeg._compat` (→ `-filter_complex_script`). Use those helpers.
- lxml's Linux wheels carry libxml2 2.14, the Windows ones an older one. 2.14 reads raw text
  tags (`<xmp>`, `<iframe>` …) as HTML5 does, keeps control characters and drops content nested
  past ~2048. `html_subset` probes which it has (`_libxml_reads_raw_text`) and evens the rest out
  (`_clean_controls`, `without_deep_tags`); the writers parse through `subset_fragment`. Test
  doc-editor changes with both: `pip install "lxml==5.3.0"` in a spare venv gives libxml2 2.12.
- A backslash is a file-name character on Linux: path checks must refuse Windows roots
  (`PureWindowsPath(...).anchor`) explicitly. `process._kill` uses `kill()` (SIGTERM made FFmpeg
  hang writing into a pipe no one reads).
- Qt keeps the name of a font that isn't installed (Windows shows a substitute).
- **The built Linux app must not leak its own libraries to programs it starts:** PyInstaller sets
  `LD_LIBRARY_PATH` (bundled libstdc++ → the system FFmpeg failed "GLIBCXX_3.4.32 not found" on
  Debian 13 / Ubuntu 24.04) and `QT_PLUGIN_PATH` / `QML2_IMPORT_PATH`; `app.restore_child_library_path`
  (first thing in `main`) and `app.forget_bundled_qt_paths` (right after the QApplication) undo it.
- File dialogs: `gui/linux_qt.use_portal_dialogs` sets `QT_QPA_PLATFORMTHEME=xdgdesktopportal`
  before the QApplication (on a screen, portal service installed, user hasn't chosen a theme),
  so GNOME / KDE show their own pickers (Qt's own when the portal has no file chooser); the spec
  bundles `LINUX_QT_PLUGINS` (Wayland platform / decorations / shell + that theme), checked by
  `--self-test`.
- **The .deb must not carry `libstdc++` / `libgcc_s`** (`SYSTEM_LIBS` in `umc.spec`): the
  system's graphics driver loads into the app and needs the newer system copy, else no OpenGL
  (Ubuntu 26.04). `universal-edit --test-opengl` checks it; the install tests run it under Xvfb.
- Old distro tools: Pandoc < 2.19 (Debian 12) has `--self-contained`, not `--embed-resources`
  (`pandoc.embed_option`); FFmpeg 4 has `-vsync`, not `-fps_mode` (`ffmpeg._compat`); test
  videos are rotated with `tests/conftest.rotated_copy_args` (`-display_rotation` is FFmpeg 6+).
- `linux_mime.json` also lists each type's older names (shared-mime-info `aliases`, plus
  `LEGACY_TYPES`) so Debian 12 still matches (it calls AVI video/x-msvideo), and records its
  source version (`_shared-mime-info`): the agreement test is strict only on a database at least
  that new. Desktop files are `Version=1.4` (Debian 12's validator knows nothing newer).
- Types shared-mime-info doesn't know (some camera RAW, STEP / PLY / OFF, LRC, .vue, .ini …)
  are `linux_desktop.OWN_TYPES`: the .deb installs them as `/usr/share/mime/packages/
  universal-edit.xml` (glob weight 40, so a newer system's own type wins; text ones subclass
  text/plain). `known_mime()` = the system table (`system_mime()`, linux_mime.json) + these.
  A viewer extension with no type can't be linked to the app (`test_own_types_fill_the_gaps`).
- First start of the installed Linux app asks once "Open your files with Universal Edit?"
  (`gui/default_viewer_prompt.py`, QSettings `linux/asked_default_viewer`; Yes =
  `linux_integration.set_default_viewer`). Archives, fonts and scripts are never made default.
- Inno Setup `[Code]` comments are `{ … }`: a brace inside one (`{tmp}`) ends it early.
- ubuntu-latest is Ubuntu 26.04 (FFmpeg 8): its mjpeg encoder refuses limited-range frames, so
  video-editor thumbnails are PNG. Check new FFmpeg JPEG output against it.
- LibreOffice follows the system locale for CSV: import passes language 1033 (`document._CSV_TOKENS`),
  export runs soffice with `LC_CTYPE=C.UTF-8` (`libreoffice.csv_env`), else Danish writes "3,14".
- Missing tools: `tools/linux_packages.py` (tool → apt package; LibreDWG isn't packaged) — the tool
  dialog shows `sudo apt install …` + "Copy command" where `has_apt()`.
- Snap / flatpak LibreOffice and flatpak Calibre (`tools/sandbox.py`): found via `/snap/bin` and the
  flatpak export launchers (Calibre runs `flatpak run --command=ebook-convert`). Their sandbox has
  its own /tmp and a snap can't see hidden home folders, so input copy, output and the kept
  LibreOffice profile go in `~/snap/<name>/common` / `~/.var/app/<id>/cache` (`sandbox.work_dir`).
- `/tmp` is tmpfs (RAM) on Ubuntu 26.04: `paths.use_disk_temp()` (start of `app.main`) points
  `tempfile` at `~/.cache/UniversalEdit/tmp` unless TMPDIR is set; programs we start keep their
  own TMPDIR. `cleanup.temp_dirs()` sweeps it, the old /tmp and the sandbox folders. Use
  `tempfile`, never a hard-coded "/tmp".
- Audio: loudnorm hands on 192 kHz, so normalising pins the source rate (`audio.output_rate`);
  Opus / MP3 / AC-3 only take some rates (`ALLOWED_RATES`). `ffmpeg.encoders()` raises
  ToolMissingError when FFmpeg is missing and never caches a failure.
- **Packaging (`build-linux.yml`, Actions → "Build Linux package"):** built in a
  `python:3.12-bookworm` container (Debian 12: glibc 2.36, FFmpeg 5.1 — the oldest supported;
  Ubuntu 22.04 was dropped, its FFmpeg 4.4 has no `-fps_mode` and writes rotations backwards),
  so the .deb needs `ffmpeg (>= 7:5.1)` and `libc6 (>= 2.36)`; then installed + `--self-test`ed +
  removed on clean debian:12 / 13 and ubuntu:24.04 / 26.04 containers. `test-linux.yml`'s
  `test-oldest` job runs pytest on Debian 12 too (ubuntu-latest has the newest FFmpeg). On Linux `packaging/umc.spec` bundles every
  editor (no add-ons) and writes the `editors_bundled` marker: `addons.bundled()` /
  `from_source()` then treat them as present. `scripts/build_deb.py` → `/opt/universal-edit`,
  `/usr/bin/universal-edit`; its `DEPENDS` list came from ldd + `dpkg -S` on the build (re-check
  after a Qt / PySide6 upgrade: a missing xcb library stops Qt's xcb platform from loading).
  Desktop files come from `tools/linux_desktop.py` (`Exec=universal-edit --view %F`; the hidden
  "Convert with" entry `universal-edit_convert.desktop` (`--convert %F`) must sort *after* the
  main one — with no default set a double-click opens the first listed; same extension rules as
  Windows: no runnable scripts, no Convert for code). Linux desktops match MIME types:
  `tools/linux_mime.json` is generated from shared-mime-info (`python -m
  umc.tools.linux_desktop --refresh-mime`), keeping every top-weight type of the right kind
  (`KIND_TYPES`: `.otf` → font/otf, not the ODF formula template); `app.py` calls
  `setDesktopFileName` (Linux only) so windows get the menu icon. LibreOffice is only Suggested
  (~1 GB; the tool dialog shows the apt command).
- **apt repository:** `scripts/build_apt_repo.py` makes a signed *flat* repo (Packages, Release,
  InRelease, Release.gpg, public keyring) that the publish job uploads, with the newest .deb, to
  a release of its own: tag `apt`, a pre-release (never "latest"), updated only after the
  install tests pass, so users (`releases/download/apt ./`) never see a half-published version.
  Signing needs the repo secret `APT_SIGNING_KEY` (armored private key, no passphrase); without
  it the apt release stays at the previous version. The publish job runs one at a time
  (`concurrency: apt-publish`) and never replaces a newer version (`dpkg --compare-versions`).
  Known limit: assets are swapped one by one, so an `apt update` in those seconds can fail once
  (retrying works). MIME limit: `.ts` / `.tsx` TypeScript files get no Open with (Linux only
  knows them as MPEG-TS video / Tiled tilesets). Never change that key once users have
  it (they'd have to reinstall the keyring). Make one with `gpg --quick-gen-key "Universal Edit
  apt <…>" ed25519 sign never` then `gpg --armor --export-secret-keys <fingerprint>`.
  Local test: gpg needs `/run/user/<uid>` for its socket (`gpgconf --create-socketdir`).

## Architecture

```
src/umc/
  app.py                 # entry point: logging, QApplication, theme, main window
  gui/                   # the ONLY package that imports Qt
    main_window.py       # top bar, left column (drop zone, results, queue), right tabs, bottom bar
    worker.py            # runs a ConversionJob on a QThread, reports via signals
    tool_dialog.py       # "LibreOffice/Pandoc needed" → Install it for me (+ manual fallbacks)
    theme.py, style.qss  # light/dark palettes + stylesheet (follows the OS colour scheme)
    icons.py, icon_data.py  # Tabler line icons rendered with QtSvg, tinted to the palette
    widgets/             # DropZone, FileQueue (painted rows, thumbnails off-thread),
                         #   FormatPicker (category cards + tiles), SideTabs (Convert to | Settings),
                         #   SettingsPanel (auto form), FlowLayout, FindBar (subtitle + data)
    editor/              # image editor view: EditorPage (top bar, shortcuts, saving on a QThread),
                         #   EditorCanvas (zoom/pan, cached composite), ToolBar, LayersPanel, dialogs
    doceditor/           # document editor view: DocEditorPage (top bar, saving on a QThread),
                         #   text_view (QTextEdit), format_bar, find_bar, formatting (merge/toggle
                         #   helpers), html_export (QTextDocument → HTML subset)
    videoedit/           # video editor view: VideoEditorPage (top bar, saving / export on threads),
                         #   timeline (painted rows), player + preview_view (frames + sound),
                         #   qt_audio_out (Qt Multimedia sink), threads (worker helper), dialogs
    editor3d/            # 3D viewer: ViewerPage (top bar, info panel, loads on a QThread), gl_view
    viewer/              # "Open with" viewer: ViewerWindow (nav bar, grouped side list), media
                         #   (Playback, MediaView, MiniPlayer, waveform), views, tasks
    audioeditor/         # audio editor: AudioEditorPage (tool row, open/save on a QThread),
                         #   WaveView (ruler, lanes, selection), Player (QAudioSink, pulls int16)
    codeeditor/          # code editor (add-on "code"): CodeEditorPage (tabs, open/save on a
                         #   QThread, status bar), CodeView, ChunkedHighlighter, FindBar, shortcuts
    subtitleeditor/      # subtitle editor (add-on "subtitle"): SubtitleEditorPage (table, edit box,
                         #   open/save on a QThread), CueModel, VideoPreview, dialogs
    dataeditor/          # data editor (add-on "data"): DataEditorPage (grid, cell box, sheet
                         #   tabs, open/save on a QThread), SheetModel, shortcuts
    vectoreditor/        # vector editor (add-on "vector"): VectorEditorPage, VectorCanvas
                         #   (QSvgRenderer + overlays), LayersPanel, AppearancePanel, shortcuts
    launcher.py          # AppController: converter windows + the viewer; single_instance.py
    quick_convert.py     # the right-click Quick Convert window (queue, format picker)
  editor3d/              # 3D viewer model — mesh.py (load + measurements), camera.py (orbit); no Qt
  viewer/                # viewer model — files.py (view kinds), browse.py (folders, groups,
                         #   history, address line), waveform.py, preview.py; no Qt
  audioedit/             # audio editor model (numpy, no Qt) — document.py (AudioDoc, splice
                         #   undo), ops.py, peaks.py (waveform columns), wav.py, io.py (open/save)
  dataedit/              # data editor model (no Qt) — cells.py, csvtext.py, jsontree.py,
                         #   xmltree.py, yamltree.py, xlsx.py, tree.py (table inside a tree),
                         #   table.py (Sheet, edits), history, io
  vectoredit/            # vector editor model (no Qt) — xmlsrc.py (source-keeping XML), geom.py,
                         #   pathdata.py, shapes.py, doc.py (VectorDoc + edits), history, io, export
  subedit/               # subtitle editor model (no Qt) — formats.py (Cue, SubDoc, parse /
                         #   write, markup), edits.py, checks.py, history.py, io.py (bytes ↔ doc)
  codeedit/              # code editor model (no Qt) — languages.py (language table → web
                         #   languages.json), textfile.py (byte-exact read / write), lexing.py
                         #   (Pygments, line by line), editing.py (indent / comments), search.py
  videoedit/             # video editor model (no Qt) — project.py (frozen dataclasses), edits.py
                         #   (pure edits), history.py (snapshot undo), projectfile.py (.umcvideo),
                         #   media.py (probe, new_project), render.py (one filter_complex),
                         #   window.py (360 p preview windows), export.py (groups of 16, GIF)
  doceditor/             # document editor model — pure Python, no Qt
    types.py             # SaveContent / OpenedDocument, "parts that will be lost" warnings, limits
    html_subset.py       # the small HTML the editor shows and saves (sanitise, picture names)
    html_scan.py         # pre-parse scan for html_subset (numeric refs, raw text, self-closing tags)
    docx_reader.py, docx_writer.py  # DOCX ↔ that HTML subset (own code, python-docx / XML)
    docx_package.py      # opening a DOCX: zip-bomb check, in-memory repair (mirrors web docx-package.ts)
    docx_styles.py       # paragraph styles and list kinds for docx_reader (mirrors web docx-styles.ts)
    routes.py            # other formats go through the document route planner (Pandoc/LibreOffice)
    io.py, save.py       # open_document(path) → OpenedDocument; save_document(content, dest, fmt)
  editor/                # image editor model — pure Python, no Qt
    document.py, layer.py  # Document (canvas size, layers bottom-first, selection), Layer (RGBA + x/y)
    history.py           # undo: PatchCommand (changed rect only), LayerList/DocumentState commands
    tools/               # Tool classes (press/move/release → Command); TOOLS = tool-bar order
    ops.py               # crop, resize, canvas size, rotate/flip, brightness/contrast, layer ops
    ora.py, io.py        # OpenRaster read/write; open_files(paths) → one layer per image
    save.py              # .ora, or composite → ImageConverter (all formats + their options)
  core/                  # pure Python, no Qt
    detect.py            # media family from extension, falling back to magic bytes
    registry.py          # Target dataclass + targets_for(files) across all converters
    options.py           # opt() field helper → OptionSpec metadata that drives the settings UI
    job.py               # ConversionJob (progress/cancel), unique_path()
    quickconvert.py      # Quick Convert menus per file type, jobs with default settings
    fileicons.py         # file-type icons per kind (SVG → packaging/fileicons/*.ico)
    errors.py            # ConversionError (user-facing msg), ToolMissingError, ConversionCancelled
    paths.py             # app data folder, private tools folder (UMC_TOOLS_DIR overrides)
  converters/
    base.py              # Converter ABC: family, options_cls, targets(files), run(job)
    image.py             # image ↔ image; images → PDF
    imaging.py           # shared Pillow helpers (open incl. HEIC, flatten, fit/letterbox)
    slideshow.py         # images → video (concat demuxer, or xfade transitions) / animated GIF
    video.py             # video ↔ video (codec, CRF/bitrate, resize, fps, trim, speed, rotate…)
    codecs.py            # codec → encoder fallback lists, container rules, rate-control args
    video_frames.py      # video → image sequence ("N frames per 30" select filter)
    gif.py               # video → GIF (palettegen/paletteuse)
    audio.py             # audio ↔ audio, and video → audio only (shared _AudioConverter)
    document.py          # document ↔ document via a cheapest-route planner over engine "edges"
    document_images.py   # document → images (via PDF, rendered with PyMuPDF)
    split.py             # document → several PDFs (every page / N pages / custom ranges)
    data.py              # JSON ↔ YAML ↔ XML ↔ CSV/TSV/XLSX
    pdf_tools.py         # PDF toolkit: merge, compress, rotate, organize, protect, unlock
    ocr.py               # images / scanned PDFs → searchable PDF or text (Tesseract in PyMuPDF)
    model3d.py           # 3D models: STL/3MF/OBJ/PLY/GLB, STEP/IGES via OpenCASCADE
    archive.py           # archives: extract / repack, and pack any files into ZIP/7Z/TAR.GZ
    subtitles.py         # subtitles ↔ subtitles, extract from video, burn in / add as track
    fonts.py             # fonts: TTF ↔ OTF ↔ WOFF ↔ WOFF2, subsetting (fontTools)
    vector.py            # SVG/EPS/PS/AI ↔ each other / PDF / images; PDF → SVG; image tracing
    cad.py               # CAD: DXF/DWG → PDF/SVG/PNG/JPG, DWG → DXF, DXF versions (ezdxf)
  tools/                 # wrappers around external programs/libraries
    process.py           # find_executable (bundled → PATH → known install dirs), cancellable run()
    installer.py         # one-click download + verify + install of LibreOffice / Pandoc (Windows)
    archive.py           # ZIP (pyzipper) / 7Z (py7zr) / TAR / RAR (bsdtar) read + write, safe extraction
    ghostscript.py       # EPS/PS via Ghostscript (-dSAFER), found or one-click installed
    nsis.py              # reads the files out of an NSIS installer (Ghostscript's can't run silently)
    calibre.py           # Kindle MOBI/AZW3 via Calibre's ebook-convert, found or one-click installed
    libredwg.py          # AutoCAD DWG → DXF via LibreDWG's dwg2dxf, found or one-click installed
    tessdata.py          # OCR language files: bundled English, pinned SHA-256 downloads
    winsign.py           # Authenticode check via WinVerifyTrust/crypt32 (PowerShell's module is unreliable)
    updater.py           # the Update button: app (installer / apt), editors, tools
    linux_filemanagers.py, linux_integration.py  # Linux Quick Convert menus, default viewer
    ffmpeg.py, libreoffice.py, pandoc.py, pdf.py
tests/                   # fixtures are generated in conftest.py — no binary files in git
packaging/
  umc.spec               # PyInstaller spec
  icon.ico / icon.png    # generated by scripts/make_icon.py
  bin/                   # bundled ffmpeg/ffprobe (git-ignored; scripts/fetch_ffmpeg.py)
scripts/                 # fetch_ffmpeg.py, fetch_tessdata.py, fetch_font.py, make_icon.py
.github/workflows/build-windows.yml    # builds the .exe zip on windows-latest (manual or v* tag)
.github/workflows/test-installers.yml  # real LibreOffice/Pandoc one-click install test (manual)
```

**Target ids** are unique per input set: plain ids for same-family conversions (`png`, `mp4`),
prefixed ids for cross-family ones (`slideshow:mp4`, `frames:png`, `video:gif`, `audio:mp3`,
`doc:pdf`, `pages:png`, `images:pdf`). An option can be limited to some targets with
`opt(..., targets=(...))` and made conditional with `show_if=lambda values: ...`.

**Document routing:** `converters/document.py` lists every conversion each engine can do as a
weighted edge (e.g. pandoc md→docx, libreoffice docx→pdf) and picks the cheapest path, so
`md → pdf` becomes `md →(pandoc) docx →(libreoffice) pdf`. Engines that aren't installed get a
+100 penalty, so working routes are preferred and a missing tool only triggers the download
prompt when there's no alternative. To support a new document format, add edges — not special cases.
Built-in edges (`tools/htmlpdf.py`: mammoth DOCX → HTML, markdown-it MD → HTML, PyMuPDF Story
HTML/TXT → PDF via `pdf.layout_html`) make Word / Markdown / HTML / TXT → PDF work with nothing
installed. They're priced above LibreOffice (simpler layout), so LibreOffice wins when present.
LibreOffice reuses one profile (`%LOCALAPPDATA%\UniversalEdit\libreoffice-profile`,
claimed per run so a second window falls back to a temporary one): ~20 s → ~7 s per document.

Key rules:
- **The GUI never calls libraries directly** — it builds a `ConversionJob` and hands it to the
  registry. Converters know nothing about Qt.
- **Option schemas drive the UI.** Adding a setting = adding a field to the converter's options
  dataclass (with label, range, default); the settings panel renders it automatically.
- Adding a new format should usually mean touching one converter + its tests, nothing else.
- External tools (ffmpeg, soffice, pandoc) are located through `tools/` helpers that check the
  bundled path first, then `PATH`, and raise a clear, user-facing error if missing.
- Never overwrite an existing output file silently — auto-suffix (`name (1).ext`) or ask.
  A failed / cancelled run removes its half-written output (file or folder), like
  `document_images._render`.
- Editors ask before Save overwrites a file another program changed since it was opened /
  saved: `core/filemode.disk_stamp` at open / save, `changed_on_disk` in `save()` (code, data,
  subtitle and vector editors), asked through the page's `ask` so tests answer it.
- An output folder that can't be made is a `ConversionError` (`job.output_dir_for`); the main
  window checks `job.folder_problem` before starting. `_set_status(…, keep=True)` ("Cancelled.")
  isn't replaced by the idle text until the files, format or mode change.
- Saving through `tempfile.mkstemp` + `os.replace` makes the file private (0600): call
  `core/filemode.match_mode(tmp, target)` first (keeps the old file's mode, or the usual one).
- Keep references to the worker and its QThread until `QThread.finished` (not the worker's
  `done` signal) — releasing the Python wrapper earlier crashes while `run()` unwinds.
- On Windows every subprocess uses `CREATE_NO_WINDOW` (handled in `tools/process.py`).

## Development commands

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python scripts/fetch_ffmpeg.py                      # Windows: download FFmpeg into packaging/bin
python -m umc                                       # run the app
pytest                                              # run tests (needs ffmpeg/pandoc/soffice for all; else skips)
ruff check . && ruff format .                       # lint + format
python scripts/build_addons.py                      # editor add-on zips (before PyInstaller)
pyinstaller packaging/umc.spec                      # build the executable into dist/
UniversalEdit.exe --self-test report.txt  # headless smoke test of a build (exit 0 = OK)
python scripts/convert_matrix.py --out matrix-out   # try EVERY conversion with defaults → report.md
node web/scripts/convert-matrix.mjs matrix-out/samples --channel msedge  # same for the website
python scripts/readme/make_samples.py S packaging/bin/ffmpeg.exe  # README screenshots: samples,
python scripts/readme/shoot_desktop.py S                         #   video editor shot, then (website
node scripts/readme/shoot.mjs S http://localhost:4173             #   preview running) → docs/images/*.jpg
```

The two matrix scripts are the broad safety net: one sample per input format, every target the
app offers, each output checked to open. Run them after anything that touches several converters;
"tool-missing" (Pandoc/Calibre/Ghostscript not installed) is not a failure.

Logs: `%LOCALAPPDATA%\UniversalEdit\umc.log` (Windows),
`~/.local/state/UniversalEdit/umc.log` (Linux), `~/Library/Logs/…` (macOS).

## Packaging

- PyInstaller one-folder build is the default (faster startup than one-file, easier to bundle binaries).
- FFmpeg/ffprobe are bundled under `bin/` (GPL build, includes x264/x265) together with its
  licence text (`FFMPEG-LICENSE.txt`). It's the BtbN **shared** build: two tiny exes + one set of
  FFmpeg DLLs = 194 MB, instead of two self-contained 162 MB exes (324 MB). `--static` restores those.
- LibreOffice (~1 GB installed) and Pandoc are **not bundled**. Lookup order: the app's private
  tools folder (`%LOCALAPPDATA%\UniversalEdit\tools`) → bundled → `PATH` → standard
  install locations (e.g. `C:\Program Files\LibreOffice\program\soffice.exe`).
- When a conversion needs a missing tool, the dialog's main button is **"Install it for me"**
  (Windows; `tools/installer.py`), with "Download … myself" and "I've installed it — check again"
  as fallbacks. After a successful install the conversion is retried automatically.
  - **LibreOffice:** newest version from `download.documentfoundation.org/libreoffice/stable/`,
    Windows x86-64 MSI. Must be a real MSI, trusted by `WinVerifyTrust` and signed by The
    Document Foundation (`tools/winsign.py` — don't switch back to PowerShell's
    Get-AuthenticodeSignature: its module fails to load in some environments). Unpacked with `msiexec /a` into the private folder (no admin, no file
    associations), then proven with a real txt → pdf conversion. If that copy won't run, fall
    back to `msiexec /i /passive` (Windows shows its permission prompt once; MS Office file
    associations are not taken over).
  - **Pandoc:** newest `pandoc-*-windows-x86_64.zip` from the GitHub release, verified against
    the SHA-256 digest GitHub publishes, extracted into the private folder (zip-slip checked).
  - Disk space is checked first; the MSI is deleted afterwards; msiexec's verbose log (~30 MB for
    LibreOffice) goes next to the tools and is deleted when the install succeeds.
- **Never fill the user's disk:** temporary folders are `tempfile.TemporaryDirectory(prefix="umc-…")`
  context managers. At startup `core/cleanup.py` (background thread) removes what crashed runs left:
  `umc-*` temp folders and `tools/downloads` files untouched for 2 days, installer logs after 7
  days. Installed tools are never touched.
- Conversions that don't need LibreOffice (images, video, PDF → images, Pandoc formats) must keep
  working when it is absent.
- **Antivirus false positives** (e.g. Defender `Trojan:Win32/Bearfoos.B!ml`, where `!ml` means a
  machine-learning guess): the prebuilt PyInstaller bootloader is shared with malware, so CI
  recompiles the bootloader from source (`PYINSTALLER_COMPILE_BOOTLOADER=1`), and the spec embeds
  Windows version info. Keep `upx=False` (UPX packing makes it worse). The real fix is code
  signing — not set up yet (needs the owner's decision; SignPath.io is free for open source).
- The installer is `packaging/installer.iss` (Inno Setup; roadmap 10.11), built and tested by the
  same workflow.
- Editors are add-ons (roadmap 10.12): `python scripts/build_addons.py` must run before
  `pyinstaller packaging/umc.spec`; a release needs a `v<version>` tag matching `umc.__version__`
  so the app finds its add-on downloads.
- The Windows build is produced by `.github/workflows/build-windows.yml` (Actions → "Build Windows
  executable" → Run workflow, or push a `v*` tag); download the zip from the run's artifacts.
- Windows pytest runs only in that build (no Windows CI on push): run it by hand before a `v*`
  tag — v1.1.0 shipped Linux-only because a test assumed Unix file modes (fixed in 1.1.1).

## Licensing (decided: personal use / free & open source)

- The app is for personal use or free open-source distribution — never closed-source or sold.
  Ask the owner before adding anything that would conflict with that.
- FFmpeg: **GPL build** (x264/x265 included). `codecs.py` still keeps encoder fallbacks in case
  an LGPL build (`scripts/fetch_ffmpeg.py --lgpl`) or a system FFmpeg is used.
- PyMuPDF is AGPL-3.0. Together with the GPL FFmpeg, the project is licensed
  **AGPL-3.0-or-later** (`LICENSE`, declared in `pyproject.toml`, shipped inside the .exe).
  Any public release must make its source available. New dependencies must be
  AGPL-3.0-compatible (no proprietary or GPL-2.0-only libraries).

## Coding conventions

- Type hints everywhere; `ruff` for lint/format; small, pure functions in `converters/`.
- Every converter has tests that run against `tests/fixtures/` and check the output opens/decodes.
- Long operations must report progress (0–100) and honour cancellation.
- Log to a rotating file in the user's app-data folder; the UI shows friendly messages.
- Commit messages: imperative mood, short subject line (`Add video to GIF converter`).
- Work in your own worktree/branch and land finished tasks on `main` (see "Start here"). Commits
  are authored as `darkbepo` with no co-author or session trailers (the owner asked for this).

## Roadmap

1. ✅ Project skeleton, GUI (drop zone, file list, format picker, auto settings, progress, cancel), image ↔ image.
2. ✅ Video ↔ video, video → GIF, video → images (frames-per-30 slider), video → audio.
3. ✅ Images → video slideshow (seconds-per-image slider, transitions, music), images → PDF.
4. ✅ Documents ↔ documents, documents → images.
5. ✅ Packaging: PyInstaller spec, icon, CI build on windows-latest with tests and an
   `--self-test` run of the built .exe. No installer yet.
6. ✅ Document splitting (every page / N pages / custom ranges) and PDF page size & margins.
7. ✅ One-click install of LibreOffice / Pandoc from inside the app.
8. ✅ Web companion (`web/`): images, video, PDF and documents (Pandoc). Live at
   https://darkbepo.github.io/Universal-Edit/ — `.github/workflows/pages.yml` publishes
   on every push to `main` that touches `web/` and then runs all browser tests against the live site.
   Next: PWA/offline.
9. **Converter parity with the big online converters** (owner wants all of these, in this order;
   each lands in BOTH apps where possible, and the README's "What it can do" fold-out tables must be
   updated in the same commit):
   1. ✅ Audio files as input (MP3/WAV/FLAC/M4A/OGG… ↔ each other) — `MediaFamily.AUDIO` / family "audio"
   2. ✅ Camera RAW + PSD input — desktop: rawpy/LibRaw in `imaging.open_image`; web: magick-wasm
      needs an explicit format hint for RAW (`engines/magick.ts` readImage/readFrames), and PSD
      layers must not become animation frames. Test samples: `umc/core/samples.py` (DNG + PSD
      written from scratch; the web e2e setup calls it via python3).
   3. ✅ PDF toolkit: merge, compress, rotate, protect/unlock, reorder/delete pages — desktop
      `converters/pdf_tools.py` + `tools/pdf.py`; web `converters/pdftools.ts` (no rewriteImages in
      mupdf.js, so images are recompressed by hand: loadImage → Pixmap.warp (corners clockwise) →
      asJPEG → writeRawStream). Protect: owner password defaults to a random secret, otherwise the
      permissions are ignored. Option kind "password" exists in both apps.
   4. ✅ Compress to a target size — `converters/sizing.py` / `sizing.ts`: video two-pass for
      libx264/libvpx(-vp9) (else ABR + maxrate), audio bitrate from duration, images binary-search
      quality then downscale, PDF compress walks a stronger-settings ladder (best effort).
      Copied audio counts at its probed bitrate (`MediaInfo.audio_kbps` / `audioKbpsOf`); lossless
      audio (FLAC / PCM) with a target size is refused. A speed change re-encodes "Copy" audio
      (atempo). Trim times go through `parse_time` / `parseTime`, which refuse negative times.
   5. ✅ Data formats: JSON ↔ CSV ↔ TSV ↔ XML ↔ YAML ↔ XLSX — desktop `converters/data.py`
      (openpyxl, PyYAML, ElementTree); web `converters/data.ts` (yaml, fast-xml-parser, and a
      hand-written XLSX reader/writer on fflate — SheetJS is only on its own CDN, npm copy is stale).
      Same conventions in both: XML attributes "@name", text "#text", nesting ↔ "a.b" columns.
      Group "Data" replaces doc:csv/doc:xlsx for data-readable inputs (no LibreOffice needed).
   6. ✅ 3D printing: STL, OBJ, 3MF, PLY, GLB, STEP/IGES — everything is normalised to mm.
      Desktop `converters/model3d.py` (trimesh; cascadio/OpenCASCADE for STEP/IGES — STEP comes
      back in metres, IGES in the file's own unit). Web `converters/model3d.ts`: three.js parsers
      for STL/OBJ/PLY, own GLB/3MF readers and PLY/GLB/3MF writers (three's 3MF/GLTF loaders and
      PLY/GLTF exporters need DOM APIs missing in workers), occt-import-js (LGPL) for STEP/IGES.
   7. ✅ OCR: images / scanned PDFs → searchable PDF (`ocr:pdf`) or text (`ocr:txt`). Desktop uses
      the Tesseract built into PyMuPDF (`Pixmap.pdfocr_tobytes`, all in `tools/pdf.py`) — only the
      language files are needed: `tools/tessdata.py` (tessdata_fast 4.1.0, SHA-256 pinned; English
      bundled via `scripts/fetch_tessdata.py`, others downloaded once). Web: tesseract.js in a nested
      worker (`engines/tesseract.ts`); verified files go into IndexedDB and it starts with
      cacheMethod "readOnly" (passing {code, data} is broken in tesseract.js 7.0.0). Both tables
      must match — `web/tests/ocr.test.ts` checks it.
   8. ✅ Archives: ZIP/7Z/RAR/TAR(.gz/.xz/.bz2) → extract (`archive:extract`) or repack; any files —
      also of mixed kinds — → `pack:zip|7z|tar.gz` (converters with `any_family` / `anyFamily`;
      mixed inputs now get only those instead of an error). Desktop `tools/archive.py`: pyzipper
      (AES zip), py7zr, tarfile; RAR via bsdtar (Windows' own System32\tar.exe, macOS tar,
      Linux `libarchive-tools`) — no unRAR code (licence). Extraction never writes outside the
      target (no `..`, absolute paths or links). Web: libarchive.js reads everything; ZIP is
      written with fflate, TAR flavours with libarchive.js (its worker + wasm are emitted by a
      vite plugin with a patched output-buffer size); no 7Z writing or encryption on the web.
   9. ✅ Subtitles (FFmpeg in both apps): SRT/VTT/ASS/SSA/SMI/LRC in → SRT/VTT/ASS/TTML/LRC out,
      with time shift and legacy-charset fallback (inputs are re-encoded to UTF-8 first);
      video → `subs:srt|vtt|ass` (text tracks only); one video + subtitle files (a mixed set, via
      `any_family`) → `burn:mp4` (libass `ass=` filter, run with cwd = temp dir so no path
      escaping; styled "Default" style; bundled DejaVu Sans via `fontsdir`) or
      `subtrack:mkv|mp4` (language from `name.da.srt` → ISO 639-2/B `dan`). Font: desktop
      `scripts/fetch_font.py` (npm tarball, SHA-256 pinned) → `packaging/fonts`; web imports
      `dejavu-fonts-ttf` with `?url` and writes it to /fonts in FFmpeg's file system.
      Time shift = `shift_text` / `shiftText` (subedit model: cues ending ≤ 0 dropped, starts
      clamped to 0), never `-itsoffset` (re-bases a negative shift to 0, writes negative ASS / LRC
      times); extracted tracks are shifted after FFmpeg.
   10. ✅ Fonts: TTF/OTF ↔ WOFF ↔ WOFF2 + subsetting (Latin / Latin-ext / Cyrillic / Greek ranges —
      the same strings in both apps, checked by `web/tests/fonts.test.ts` — or typed characters).
      Desktop `converters/fonts.py` (fontTools; TTF ↔ OTF via cu2qu / T2CharStringPen, variable
      fonts refused for outline changes). Web `engines/fonts.ts`: WOFF1 codec on fflate,
      woff2-encoder for WOFF2, HarfBuzz `harfbuzz-subset.wasm` driven through its C exports
      (keeps GSUB/GPOS) — fonteditor-core was rejected because it drops OpenType layout. No
      TTF ↔ OTF on the web (no JS CFF writer that keeps layout).
   11. ✅ Vector (family "vector": svg, eps, ps, ai): → `svg|eps|ps`, `vec:pdf|png|jpg|webp|tiff`;
      PDF → `pages:svg`; images → `trace:svg`. Desktop `converters/vector.py` goes through PDF:
      SVG / modern AI via PyMuPDF (`tools/pdf.py`), EPS / PS / old AI via Ghostscript
      (`tools/ghostscript.py`, always `-dSAFER`; one-click = the Artifex-signed NSIS installer
      unpacked by `tools/nsis.py`, not run — covered by `test-installers.yml`), tracing with vtracer (MIT).
      Web: MuPDF.js has no SVG reader, so SVG → images uses resvg-wasm (MPL-2.0, DejaVu font); AI and PDF via MuPDF
      (DocumentWriter "svg"/"pdf"); colour tracing = ImageMagick quantize + vectortracer's binary
      tracer per colour, stacked (vectortracer has no colour mode). EPS/PS, SVG → PDF/SVG desktop only.
   12. ✅ PDF → Word keeping layout (desktop): pdf2docx (MIT; builds on PyMuPDF, wrapped in
      `tools/pdf.py`) is a `pdf → docx` edge in the document route planner (cost 1, below
      LibreOffice's PDF import), so PDF → ODT/DOC/RTF also go via it. Scans without text are
      sent to OCR first. The web keeps its flowing-text route (MuPDF HTML → Pandoc).
   13. ✅ eBooks (desktop): Calibre's `ebook-convert` (GPL-3, separate program, `tools/calibre.py`)
      is a document-route engine: Kindle MOBI/AZW3 in and out, plus EPUB/FB2 (expensive edges, so
      Pandoc keeps those routes). One-click install = the signed Calibre MSI (Kovid Goyal) unpacked
      with `msiexec /a` like LibreOffice, then a test conversion. Title / author options. Web: —.
   14. ✅ CAD (family "cad": dxf, dwg) → `dxf` (DWG → DXF / DXF version change, R12 via ezdxf's
      r12export), `cad:pdf|svg|png|jpg`. Desktop `converters/cad.py`: ezdxf (MIT) with its PyMuPDF
      + SVG drawing backends (paper sizes, margins, colour modes, line thickness, model space or
      every paper layout); DWG via LibreDWG `dwg2dxf` (GPL-3 program, `tools/libredwg.py`, one-click
      win64 zip from GitHub, SHA-256 checked; live test makes a DWG with its `dxf2dwg`). Web
      `converters/cad.ts`: `dxf` package (MIT) → SVG, restyled (colours, 1.5 px lines) → resvg for
      PNG/JPG. No DWG / PDF / DXF writing on the web.
   15. ✅ / ⏸ Close web gaps. ✅ VP9 / AV1 / H.265 on the web via WebCodecs (see "Codecs" above).
      ⏸ LibreOffice-wasm for DOC/XLS/PPT: investigated, not shipped — `@matbee/libreoffice-converter`
      (MPL-2.0, headless LibreOffice wasm) works in principle but `soffice.wasm` is 147 MB plus a
      100 MB `soffice.data`: over GitHub Pages' and jsdelivr's per-file limits and a ~250 MB first
      download per visitor. Options when revisiting: host on Cloudflare R2/Pages (25 MB file limit
      → would need splitting) or a release asset with CORS, load only on demand behind an explicit
      "download 250 MB engine" button, cache in Cache Storage; keep `DESKTOP_ONLY_DOCUMENT_EXTS`
      until then.
10. **Editor** (only after 9 is done): image editor (paint/photoshop-like), video timeline
    (trim, join, mix video + images + music), text/document editing and saving.
   1. ✅ Shell (desktop): a Convert | Edit switch above the file list, shown when every added file
      is an image; Edit swaps the window (QStackedWidget) to the editor, each image a layer.
   2. ✅ Image editor, first version (desktop) — spec `docs/superpowers/specs/2026-11-10-image-editor-design.md`:
      layers (add, duplicate, delete, merge down, reorder, hide, opacity, rename), brush, eraser,
      fill (tolerance, sample all layers), colour picker, line / rectangle / ellipse, text (new
      layer), rectangle selection, crop, resize image / canvas, rotate / flip (image or layer),
      brightness / contrast, undo / redo (patches of the changed rect, 500 MB cap). Saves `.ora`
      (layers; also readable by the converter) or any image format through `ImageConverter`.
      Layer objects are replaced, never changed in place, so undo can share them (history.py).
      Not yet (then): lasso / magic wand, blend modes, filters, hue / saturation / curves — all
      since done; blend modes Nov 2026: `editor/blend.py` ↔ `blend.ts` (the 12 separable W3C
      modes; `Layer.blend`, "normal" = the old source-over; `composite`, merges and fx regions
      go through `blend_over` / `blendPixel`; ORA `composite-op="svg:…"`; `ops.set_blend_layers` /
      `setBlendLayers` = one undo step; "Blend" combo / select under the opacity slider;
      shared pixels `tests/fixtures/blend_cases.json`, `python scripts/make_blend_cases.py`, web
      within 1). Text / shape redraws keep a layer's blend.
   3. ✅ Image editor on the website — spec `docs/superpowers/specs/2026-11-11-web-image-editor-design.md`:
      same tools and shortcuts. Model in `web/src/editor/` (port of `src/umc/editor/`, RGBA
      `Uint8ClampedArray` layers; Canvas 2D only behind the `Rasterizer` / `PngCodec` interfaces in
      `raster.ts`, so vitest runs it in node with fakes); page in `web/src/ui/editor/`, loaded on
      demand from `ui/app.ts`. Pixels stay in the page; the conversion worker only decodes formats
      the browser can't (HEIC/TIFF/RAW/PSD → PNG) and encodes non-`.ora` saves. Save downloads;
      "Save to a file…" (Chrome/Edge) uses `showSaveFilePicker` and Ctrl+S overwrites it. The web
      image converter reads `.ora` via its `mergedimage.png`. e2e: `e2e/editor.spec.ts` (the page
      exposes `window.__editor` only with `?e2e` in the URL).
   4. Layers list and shortcuts (owner's request, Nov 2026), one task at a time, desktop first:
      a. ✅ desktop layers: `Document.selected` (+ `selected_indices`, always includes `active`,
         restored by undo through `LayerListCommand`); ops `select_layers`, `move_layers_to` (drag:
         a gap 0…n), `move_layers_by` (arrows), `duplicate_layers`, `delete_layers` (≥ 1 stays),
         `merge_layers` (hidden ones dropped, like Merge down), `set_opacity_layers`,
         `set_visible_layers`. `gui/editor/layers_panel.py`: `LayerList` (ExtendedSelection; ▲▼
         painted by `LayerDelegate`, clicks caught in `mousePressEvent`; drops reported as a gap and
         answered with `IgnoreAction`, so Qt never moves/deletes rows itself — the list is rebuilt
         from the model), right-click menu `build_menu`. The Up / Down buttons are gone (owner:
         arrows on the row are clearer). Offscreen Qt can't run a real drag, so the drop test
         calls `dropEvent` directly — check a real mouse drag on Windows.
      b. ✅ web layers: same ops in `web/src/editor/ops.ts` (`EditorDoc.selected?: number[]`,
         `selectedIndices(doc)` in `document.ts`; `web/tests/editor-layers.test.ts` mirrors
         `tests/test_editor_layers.py`). `ui/editor/panels.ts` `LayersPanel`: selection is updated
         by classes (`selected`, `active`, list `multi`) without a rebuild so double-click rename
         keeps working; dragging = pointer events with pointer capture on the list (gap shown as
         `drop-above` / `drop-below`, auto-scroll at the edges, the click after a drag is
         swallowed); right-click / Shift+F10 / menu key opens a fixed `.context-menu` (arrow keys,
         Esc). e2e in `e2e/editor.spec.ts` drags with the real mouse.
      c. ✅ Crop bar (both apps): `gui/editor/crop_bar.py` / `web/src/ui/editor/cropbar.ts` — same
         `place_bar` / `placeBar` rules (outside the rectangle next to the corner nearest the
         release point, flip, then inside; clamped), both tested with the same cases. The canvas
         owns it (`bar`, `bar_target()` / `barTarget()`), shown only with the pointer up, for the
         crop tool's pending rectangle ("Apply crop / Cancel") or the select tool's selection
         ("Crop to selection / Deselect"); placed after every repaint. The web side-panel crop
         block is gone; both apps show the hint in the status line.
      d. ✅ Clipboard, Move tool, shortcuts (both apps). Model: `editor/clipboard.py` / `clipboard.ts`
         (`Clip` = RGBA + the canvas x/y it came from; paste = new selected layer, in place or
         centred on the view), `tools/move.py` / `move.ts` (first in the tool bar), `ops.nudge_layers`.
         One shortcut table per app (`gui/editor/shortcuts.py`, `web/src/ui/editor/shortcuts.ts`)
         drives both the key bindings and the "?" window; tests check every id has an action and no
         key clashes. Desktop clipboard: Qt, with our x/y in a private mime type. Web: Ctrl+V is
         left to the browser's `paste` event (no permission prompt); copy writes a PNG with
         `navigator.clipboard.write` and keeps the clip in memory — browsers re-encode clipboard
         images, so "is this our copy?" compares pixels (`samePicture`). Chrome reserves
         Ctrl+Shift+N, so a new layer is Ctrl+Alt+N on the web.
   5. Next, in this order (owner, Nov 2026; one step at a time, both apps, ship gate each):
      1. ✅ Adjust menu (both apps): Quick fix / Levels / Curves windows with live preview and
         "hold to see the original"; brightness / contrast moved into Quick fix. Model
         `editor/adjust.py` / `adjust.ts` (line-by-line ports: per-channel steps folded into 256
         tables, then saturation / vibrance per pixel; curves = Fritsch–Carlson monotone cubic).
         `tests/fixtures/adjust_cases.json` holds expected pixels both test suites check (web
         within 1) — regenerate it from adjust.py only on purpose.
      2. ✅ Filters menu (both apps): Blur, Sharpen, Looks. `editor/effects.py` / `effects.ts` is
         the shared live-preview / apply code for every effect (adjustments too): an effect is
         `effect(image, scale)` + `identity`, optional `margin()` = extra pixels it reads around
         the selection (blur). Big previews run on a `reduce`d copy (`scale` < 1). Blur/sharpen on
         premultiplied colour (desktop Pillow GaussianBlur/UnsharpMask on "RGBa"; web a 3-pass box
         blur — close, not identical). Looks = lists of Adjust-menu settings in
         `web/src/editor/looks.json`; `filters.LOOKS` must match it (tested).
      3. ✅ Selections of any shape (both apps): `editor/selection.py` / `selection.ts`.
         `doc.selection` stays the bounding Rect (so rect-only code keeps working) and
         `doc.selection_mask` / `selectionMask` (0…255 over that rect, None = plain rectangle) holds
         the shape; always set both through `set_selection` / `combine` (normalises, one undo step;
         `SelectionCommand` stores masks). Every pixel change goes through `tools.base.restrict`
         (premultiplied mix with the original by the mask) or, for the brush, multiplies its
         coverage by `selection_weight`. Tools: rectangle / ellipse (M), lasso / polygon (Q, Enter
         or double-click closes), wand (W); Shift add, Alt subtract, both intersect; a letter
         shared by tools cycles them (`tool_groups` / `toolGroups`). Web: Ctrl+Shift+I is the
         browser's devtools, so invert is Shift+F7 / Ctrl+Alt+I and feather Ctrl+Alt+D (both apps
         accept those). `web/src/editor/flood.ts` exists to break an import cycle
         (tools/base → selection → fill → base).
      4. ✅ Masks and gradients (both apps). `Layer.mask` (desktop "L" the image's size; web RGBA
         layout, grey in R, so crop/resize/rotate/flip reuse the pixel routines); `composite`,
         merges, copy and ORA save use the masked pixels (`Layer.pixels()` / `layerPixels`; ORA has
         no masks, so they're baked in). Desktop transforms go through `ops._moved(op=…)`, which
         applies the same op to the mask. Mask brush = the normal stroke tool painting a stand-in
         (desktop proxy RGBA → mask; web the mask array itself), undo `MaskPatchCommand`.
         `tools/gradient.py` / `gradient.ts`: colour, layer mask or a soft selection (adjustments
         then fade). Background blur = an effect with `outside_selection` / `outsideSelection`:
         effects.py/ts invert + feather the selection around it and put it back.
      5. ✅ Text v2 (both apps): `Layer.text` = a `TextSpec` (desktop dataclass / web object with the
         same snake_case fields) — `render_spec` / `renderSpec` draws it (glyphs + outline by Pillow
         `stroke_width` / canvas `strokeText`; box, shadow, watermark composed in the model);
         `ox`/`oy` = where the clicked point sits in the image so re-editing keeps it in place even
         after a move. Transforms (`_moved(op=…)`) drop the spec (it's pixels then). ORA keeps it as
         a `umc-text` JSON attribute on the layer element (same format in both apps).
      6. ✅ Annotation (both apps): `ArrowTool` (L, cycles with Line; head size from
         `arrow_head` / `arrowHead`, same numbers), `HighlighterTool` (H; a stroke tool at 40 %
         strength — strokes take the max coverage, so it doesn't build up). Stickers =
         `editor/stickers.py` (shapes on a 100 grid, colours "front"/"back"/hex, drawn 4×
         supersampled); `web/src/editor/stickers.json` is its output (`python -m
         umc.editor.stickers`, test checks they match). Web draws them through the new
         `Rasterizer.draw(box, items)` (outlines clipped inside, like Pillow). Insert:
         `ops.add_sticker` / `addSticker`, centred in view, "Stickers" button in the top bar.
      7. ✅ Pasteboard (both apps; the owner's choice of "artboard"): `Document.pasteboard(step)` /
         `pasteboard(doc, step)` = canvas ∪ visible layer bounds, at most half the longer side past
         each edge (less on big pictures: the whole area stays within `PASTEBOARD_BUDGET`, 40 MP
         desktop / 16 MP web), overhang rounded up to `step` (= longer side / 8) so a drag doesn't rebuild the
         cache on every move. The canvas cache covers that area (`composite(…, clip=False)`),
         drawn faded outside the picture with a thin border; pan limits use it, but the view is
         only re-clamped on full refreshes (never mid-drag). Saving composites the canvas only.
      8. ✅ Clone stamp + content-aware fill (both apps). `CloneStampTool` (S) is a stroke tool
         whose `_paint` / `paintPixel` hook copies from a snapshot taken at stroke start (layer or
         composite); Alt+click sets `source`, `offset` is kept while "aligned"; `notice` asks for a
         source first (canvas → status line), `marker()` = the cross the canvas draws. Fill:
         desktop `editor/inpaint.py` = OpenCV `cv2.inpaint` TELEA (opencv-python-headless,
         Apache-2.0, already pulled in by pdf2docx; checked by `--self-test`); web
         `editor/inpaint.ts` = own Telea port (fast marching, premultiplied average). Both work on
         the selection's box + a margin and blend soft selection edges. The web fill runs on the
         page, so it refuses selections above `MAX_HOLE` (1.5 MP).
      9. ✅ Background removal (both apps) = a layer mask (`ops.mask_from` / `maskFrom`, combined
         with an existing mask; pixels untouched). Desktop `tools/bgremove.py`: IS-Net
         general-use ONNX (Apache-2.0) from rembg's fixed `v0.0.0` release, SHA-256 + size
         pinned, into `tools/models/`, run with onnxruntime (MIT; CPU) at 1024², min-max
         normalised; asked once ("Download … ?"), then `_BackgroundWorker` on a QThread with a
         QProgressDialog. Web: @imgly/background-removal 1.7.0 (AGPL-3.0, peer onnxruntime-web
         1.21.0) `segmentForeground` → "image/x-alpha8", run in the conversion worker through
         the hidden `bgremove` converter (no targets, so never on the convert page); model + ORT
         files come from IMG.LY's CDN (staticimgly.com) as blob URLs. Vite still emits ORT's own
         24 MB wasm (unused). e2e fakes the model (`__editor.fakeSegmenter()`); the sandbox
         can't reach the CDN, so the real web download is only checked on the live site.
   6. ✅ Owner's feedback round (Nov 2026), in this order, both apps, one step at a time:
      1. ✅ Quick fixes. Web: `.layers` is `user-select: none` (+ `body.no-select` while a row
         is dragged) so dragging highlights no text; top-bar `details.menu` close on a pointerdown
         elsewhere / Esc, and opening one closes the others (`closeMenusOnOutsideClick`). Both:
         the mask brush gives a mask-less layer an all-white mask on its first stroke (a new Layer
         object; the stroke's undo is then a `LayerListCommand` that removes it); `ops.solo_layer` /
         `soloLayer` (Alt+click an eye or the layer menu; again = show all; one undo step);
         colour-picker loupe (`_paint_loupe` / `paintLoupe`: 11 × 11 cached pixels at 11×, up-left
         of the pointer, kept on screen).
      2. ✅ Move a selection (both apps): every selection tool has a `_SelectionMover` /
         `SelectionMover` (`tools/select.py` / `select.ts`): a press inside the selection with no
         Shift/Alt (`selection.contains`) drags the outline — previewed by offsetting
         `doc.selection` (mask kept), committed on release by `move_selection` / `moveSelection`
         (trimmed to the canvas by `shifted`, one undo step). A click inside still deselects (rect /
         ellipse / lasso), picks (wand) or starts a polygon. Arrows (Shift = 10 px) nudge it with a
         selection tool — a run of presses is one undo step (`nudge_selection` / `nudgeSelection`,
         trimmed once from where the run started); a drag starts after 3 screen px, so a wobble is
         still a click; the cursor turns into a move cursor inside it.
      3. ✅ Tool rail (both apps): one layout, `editor/rail.py` → `web/src/editor/rail.json`
         (`python -m umc.editor.rail`; `tests/test_editor_rail.py` checks they match, every tool is
         on it once, and every icon exists in both icon sets). Groups Select → Move & crop → Paint →
         Retouch → Shapes & text → Adjust → Filters → Image (Effects comes with step 7); items are
         tools, actions (run at once) or a menu (Rotate & flip). Icons are Tabler 3.24.0 (added to
         `gui/icon_data.py` / `web/src/ui/icon_data.ts`); the old painted / hand-drawn tool icons are
         gone. Desktop `gui/editor/tool_rail.py` `ToolRail` (QSettings `editor/rail_narrow`), web
         `ToolRail` in `ui/editor/panels.ts` (localStorage `umc-rail-narrow`; below 900 px it
         becomes an icon row). Names shown by default, the chevron narrows to icons. The top bar's
         Image / Select / Adjust / Filters menus and the Stickers button are gone; e2e uses `rail()`.
      4. ✅ Floating windows (both apps): `gui/editor/floating.py` (`PanelHost` / `FloatingPanel`,
         children of the canvas) and `web/src/ui/editor/floating.ts` (`FloatingHost`, the dialog
         element shown with `show()` inside `.canvas-host`). Title bar drags (kept inside the
         editor), — minimises into the rail icon (`set_panel_state` / `setPanelState` marks it
         "open" / "minimised"), × closes like Cancel; clicking the icon again toggles. Several
         open at once; positions in QSettings `editor/panel/<key>` / localStorage `umc-panel-<key>`.
         The old dialogs are embedded unchanged: desktop `QDialog`s become plain child widgets
         (`page._window(key, title, make, on_accept)`, OK = `accepted`), web `modal()` hands its
         <dialog> to the host (`setFloatingHost`; keys = the dialog class, `-` → `_`, = rail ids);
         Save options, "unsaved changes?" and the model download question stay modal. Live
         previews: the window changed last owns the preview (`page._preview_owner` /
         `previewRefresh`), a minimised one parks it, a picture change re-previews it. The tool
         options are a window too ("tool", only minimises, pinned to the canvas's top-right
         corner until dragged, title = the tool); clicking the chosen tool's icon toggles it. The
         right side holds only colours and layers. e2e `openEditor` minimises the tool window
         (it covers the picture); `showToolOptions()` brings it back.
      5. ✅ Live text layers (both apps): a Text-tool click puts a stand-in layer into the document
         straight away (`placeholder_layer` / `placeholderLayer`, no history); every keystroke,
         style or colour change redraws it (`live_text_layer` / `liveTextLayer` — also keeps a
         renamed / hidden / masked layer's settings) and refreshes the layers list. The typing box
         is transparent (desktop paints only the caret in `TextBox.paintEvent`, web
         `.text-box.live` + `caret-color`); a grip (`TextGrip` / `.text-grip`, never takes focus)
         drags the anchor. Committing restores the document (`_end_live_text` / `endLiveText`) and
         pushes the usual add / edit command — one undo step; `edit_text_layer(…, anchor)` moves it.
         The box follows zoom / pan (desktop `canvas.view_changed`).
      6. ✅ Shape layers (both apps): every line / arrow / rectangle / ellipse goes on a new layer
         (`ops.add_layers` / `addLayers`) carrying a `ShapeSpec` on `Layer.shape` (kind, points
         relative to the layer's x / y, colours, width, mode, heads, opacity; same fields in both
         apps; ORA attribute `umc-shape`). `shape_layer` / `shapeLayer` draws it (whole shape, no
         canvas clamp); `handles()` on the shape tools gives the corners / ends the canvas draws;
         a press on one reshapes (live, then one "Edit shape" step). A shape painted over
         (`shape_painted_over` / `shapePaintedOver` re-renders and compares) refuses with a notice.
         Transforms drop the spec like text (`_moved(op=…)`, web `shape: null`); layer menu
         "Rasterize layer" (`ops.rasterize_layer` / `rasterizeLayer`) does it for text and shapes.
         Shapes no longer follow the selection (they're layers).
         Step 5 review: every entry point commits text being typed first (`_commit_first`, canvas
         `before_press`, web `addFiles` / `setDocument` / a capturing pointerdown); focus moving to
         the tool options or the colours doesn't end the typing; live redraws repaint only the
         changed rectangle and the grip moves the layer instead of drawing it again.
      7. ✅ Layer effects (both apps): `Layer.fx` = a `LayerFx` (`editor/layerfx.py` / `layerfx.ts`, same
         fields; colours as "#rrggbb"): drop shadow, glow, outline, colour overlay, drawn live by
         `composite` from what the layer shows (mask applied, before opacity), bottom to top shadow →
         glow → outline → layer + overlay. `region` / `fxRegion` works on any rectangle (reads
         `margin` px around it), so partial repaints match the whole; the canvases grow dirty rects
         by the largest margin. Merges and "Rasterize layer" bake them in (`baked` / `bakedLayer`),
         transforms / duplicate / text and shape redraws keep them; ORA attribute `umc-fx` (the
         layer PNG stays its own pixels). Rail group "Effects" (`fx_shadow` …): one window per
         effect (`gui/editor/fx_window.py`, web `page.openFx`), opening it switches the effect on;
         a run of changes from one window is one undo step (`ops.tweak_layer_fx` / `tweakLayerFx`);
         an "fx" badge in the layers list, effect items + "Clear layer effects" in the layer menu.
         Desktop blur = Pillow GaussianBlur, web = its own 3-box approximation (soft edges differ a
         little). The web `SettingsForm` got working `set` / `setValues` and an id prefix.
         Step 7 review: whole-layer renders are cached (`_whole` / `whole`, last 4, keyed by a
         checksum of the pixels + mask + fx, so in-place strokes are noticed) and used when a
         repaint covers ≥ ¼ of the layer; desktop dilation uses OpenCV. An effect switched off keeps
         its settings (fx = None only when all back to defaults); file values are clamped to the
         window ranges (`LIMITS`); a run that ends where it started drops its redo
         (`History.drop_redo` / `dropRedo`). ORA marks checked recipes `umc-checked="1"`; recipes
         without it (files from before) keep the file's pixels as they are.
         Step 6 review: ORA keeps a text / shape recipe only while the pixels still match it (and
         there's no mask); on opening, a recipe is redrawn if the stored pixels are close (another
         app's anti-aliasing), else dropped — so shapes saved by one app reshape in the other.
         Reshaping keeps the mask on the same picture pixels and the handle's grab offset (a click
         changes nothing); flat rectangles add no layer; the live reshape preview is limited to the
         pasteboard.
   7. ✅ Document editor, first version (desktop) — spec `docs/superpowers/specs/2026-11-10-document-editor-design.md`:
      Convert | Edit for one DOCX, ODT, RTF, DOC, Markdown, TXT or HTML file. A `QTextEdit` page
      (`gui/doceditor/`) with headings, fonts, colours, highlight, lists, tables, pictures, links,
      page breaks, find & replace and undo. The model is Qt-free (`doceditor/`): the document is a
      small HTML subset plus picture bytes; DOCX is read and written by our own code, the other
      formats go through the document route planner. Saves back to the same format, as PDF, or as
      any document format; parts the editor can't keep (headers, comments, …) are listed in a
      notice before they are lost. Self-test step "document editor".
      Not yet: PDF editing, headers / footers, comments, tracked changes, zoom.
      TXT keeps its encoding / BOM / line endings / missing final break (`OpenedDocument.
      text_file` → `SaveContent.text_file`, `codeedit.textfile`; UTF-8 + a notice when a letter
      doesn't fit; web the same). Saving over a DOCX keeps its headers (template), so the page
      drops `W_HEADERS` from its warnings there. Typing at a link's end doesn't extend it.
   7b. ✅ Document editor on the website — plan `docs/superpowers/plans/2026-11-11-web-document-editor.md`:
      same features and shortcuts; ProseMirror (MIT) page in `web/src/ui/doceditor/`, logic in
      `web/src/doceditor/` (own DOCX reader / writer, markdown-it, the same HTML subset — byte-identical
      output checked by `tests/fixtures/doceditor-vectors.json` in both suites). Runs on the page;
      only ODT / RTF / PDF go through the worker (Pandoc / MuPDF), so DOCX / MD / TXT / HTML never
      download Pandoc. Markdown with pictures saves as a ZIP; no DOC. Chromium's XMLSerializer
      keeps a parsed part's `<?xml?>` (jsdom drops it): `docx-package.ts` `serialise` strips it,
      or the part gets two and won't parse. e2e `e2e/doceditor.spec.ts`
      (`test_cross_app_docx` runs the desktop reader on a web-saved DOCX; needs a Python with
      python-docx: `python3`, `UMC_PYTHON` or the desktop `.venv`).
      Opening must not freeze the page ≥ 3 s ("big table stays responsive", 20 000 rows): MD /
      HTML / DOCX come back `normalised: true` (`view.load` skips a second pass, ~0.8 s), and
      `openDocument(…, pause)` waits a frame between its heavy steps (page: `nextFrame`).
   8. ✅ 3D viewer (both apps; first step of the 3D editor): Convert | Edit when every file is a 3D
      model. Qt-free model `editor3d/` (`mesh.py` = `load_view_model` via the converter's
      `load_model`, so mm rules match converting; stood on the bed like "Centre on the print bed";
      size / triangles / parts / watertight / volume rows from `describe`; `camera.py` = Z-up orbit
      camera, presets `VIEWS`). Web `web/src/editor3d/mesh.ts` / `camera.ts` are line-by-line
      ports (`tests/test_editor3d.py` ↔ `web/tests/editor3d.test.ts`, same cases). Desktop view
      `gui/editor3d/gl_view.py`: QOpenGLWidget, GLSL 1.20, no VAOs (runs on GL 2.1 / Mesa /
      opengl32sw); blending must keep dest alpha (`glBlendFuncSeparate(…, ZERO, ONE)`) or Qt
      composites the widget with wrong colours; Qt's offscreen platform has no QOpenGLWidget, so
      `gl_problem()` makes the page show a message (pixel test runs under xvfb + xcb only). Web
      page `ui/editor3d/page.ts` (three.js WebGL, models read in the worker by the hidden
      `model3d-view` converter → `mesh.bin` + `info.json`; `window.__viewer3d` with `?e2e`).
      Next: basic editing for 3D printing (plan in the session handoff / owner's go-ahead).
      Logos (owner, Nov 2026; spec `docs/superpowers/specs/2026-11-25-3d-logo-design.md`): a
      picture → a raised logo, alone (base plate, keychain hole) or on a flat face of a model;
      one silhouette, no colours. Step 1 ✅ model: `editor3d/logo.py` ↔ `logo.ts` (mask →
      `trace` = pixel-edge corners walked with a right-turn rule, Douglas–Peucker, corners where
      parts touch diagonally moved `SADDLE_NUDGE` apart (else a zero-width shared edge) →
      `shape` (mm, holes nested, specks dropped) → `extrude` / `badge` (earcut: desktop
      `mapbox_earcut`, web `earcut`, both ISC) → `placement` / `placed_logo`), `editor3d/pick.py`
      ↔ `pick.ts` (`ray`, `hit`, `flat_face`, `overhang`). Shared cases
      `tests/fixtures/logo3d_cases.json` (`python scripts/make_logo3d_cases.py`, on purpose
      only); earcut's triangle order may differ between the two, so cases compare counts /
      areas / volumes. trimesh's `is_watertight` accepts edges shared by 4 triangles — the
      tests count edges themselves. Self-test step "3D logo".
      Step 2 ✅ desktop: `editor3d/scene.py` (Qt-free: `Picture`, `LogoSettings`, `Logo`,
      `build_logo` (a given `shp` skips tracing: drags only re-place), immutable `Scene` +
      snapshot `History`, `combined` → one ViewModel, `export` = everything as ONE object via
      `save_model(…, repair=False, center_on_bed=False)` so a slicer can't spread the parts
      apart). `pick.flat_face` only welds triangles already in the clicked plane (big models).
      Page `gui/editor3d/viewer_page.py` (Add logo… / Undo / Redo / Save as…, "Logos" list with
      Change… / Remove, one History per file + one for the empty viewer; tracing on a
      `TaskRunner` 250 ms after the last change) + `logo_panel.py` (one QFormLayout,
      `setRowVisible`; in the "model" add-on's `modules`). `gl_view`: `set_overlay` (preview in
      the accent colour), `clicked` (a press that moved < 3 px), `grab_test` + `grab_moved` (a
      left press on the preview drags it over the face's plane instead of orbiting),
      `set_model(…, fit=False)`. Tests `tests/test_gui_logo3d.py`; its real click / drag test
      needs GL: `QT_QPA_PLATFORM=xcb xvfb-run -a pytest …` (apt `libxcb-cursor0` etc.).
      Step 3 ✅ website: `web/src/editor3d/scene.ts` (port of scene.py; `combined` → ViewModel,
      `sceneStl` = one binary STL that the worker's `model3d` converter turns into the chosen
      format with `center_on_bed` / `repair` off and `merge_parts` on), page `ui/editor3d/page.ts`
      (pictures read on the page with `createImageBitmap` / an `<img>` for SVG, traced on the
      page; Add logo… / Undo / Redo / Save as… (`dialog.logo-save-dialog`,
      `#logo-save-format`), `.logo-list li`, Ctrl+Z / Ctrl+Y, Esc; `maybeLeave` confirms, and
      app.ts asks it on Convert / Properties) + `logopanel.ts` (`.logo-panel`, `#logo-*` inputs,
      `.logo-note`, `.logo-picture-name`; rows are `<div>` + `<label for>` — a `<label>` wrapping
      a `<select>` takes the option text into its name). Both apps keep the grabbed spot under
      the pointer while dragging (`grab_offset` / `grabOffset`). e2e `e2e/logo3d.spec.ts` (real
      clicks via the hook's `screenOf(point)`), vitest `tests/logo3d.test.ts` "scene".
      Review fixes (Nov 2026): earcut leaves zero-area triangles / overlapping edges where a
      hole's edge and an outer edge lie on one line (text, blocky pictures), so the caps didn't
      meet the walls: `_triangulate` / `triangulate` drop zero-area triangles and `_split_at` /
      `splitAt` fan-split any triangle whose edge passes over a corner (level / upright edges
      look corners up by exact row / column; sloping ones check all) — shared cases "busy"
      (seeded `random.Random` blocks) check closedness + equal triangle counts. Keychain hole:
      ≥ `MIN_WALL_MM` (1 mm) of plate all round (the tab grows for thin logos / no margin); the
      badge's distance from the model uses the plate outline itself. `Logo.overlap` (area × sunk
      depth) keeps the info volume from counting the sunk part twice. Leaving: "Save" can save
      any file's logos (`save_as(key)`, None = the empty viewer's badge); "Don't save" =
      `History.revert` (the logos go). A model dropped while a logo is being made waits in the
      list. Apply while a trace runs applies when it's back (`apply_when_traced` /
      `applyWhenTraced`). Web: tracing runs in `ui/editor3d/traceworker.ts` (a module Worker);
      `beforeunload` while unsaved. A logo has 2+ shapes but counts as one part.
      Second review: `trace_both` / `traceBoth` keep each ring's unsimplified corners and
      `shape(…, raw)` uses them for a polygon whose simplified rings touch or cross (incl. a
      ring crossing itself) — `_rings_meet` / `ringsMeet` = a sweep over edges sorted by left x
      (shared cases "meet" / "fallback"). Cap triangles are made once per shape (`prepare` on the
      desktop trace thread / in the web trace worker; `Polygon.caps`), so drags only transform;
      `_split_at` checks sloping edges against corners within their x range only. The web trace
      worker's `onerror` clears the stuck "Tracing…" state.
      Third review: `_rings_meet` / `ringsMeet` treat a corner within the same `eps` of an edge
      as touching (`_orient` / `orient`), like `_split_at`. Earcut can overlap triangles on valid
      rings (noise pictures): `_caps` / `caps` check the triangles cover exactly the polygon's
      area (`_covers` / `covers`) and else switch it to its unsimplified rings (`Polygon.raw`);
      `extrude` asks for the caps before reading the rings. The two earcut builds can differ
      there, so shared case "noise" compares volumes loosely on the web.
      Curved surfaces (owner, Nov 2026; spec `docs/superpowers/specs/2026-11-27-3d-logo-curved-design.md`,
      both apps): "On the model" logos follow the surface. `pick.surface` / `surface` = all of a
      logo's rays run along −n, so ray casting becomes point-in-triangle in the logo's (u, v)
      plane over a uniform grid (CSR `starts` / `items`, ~`CELL_TRIS` per cell, ≤ `MAX_CELLS`²);
      only front-facing triangles within reach + 1 mm and 2·reach + 1 deep count, nearest the
      plane wins (ties: first listed). `area_normal` / `areaNormal` = the area-weighted normal
      around the click (within 60°), so one noisy triangle can't tilt the logo. `logo.refine` /
      `refine` = red–green midpoint splits (`refine_edge` = clamp(width / 60, 0.3, 2) mm), walls
      from the refined outline edges. `fitted_logo` / `fittedLogo`: `LogoSettings.fit` "flat"
      (flat top, bottom down to the surface; misses warn) or "wrap" (decal: raised along the
      projected bottom's own vertex normals; misses refuse, > 75° fold-back warns as `folded`);
      `style` "raised" or "engraved" (a cutter `thickness` deep + `ENGRAVE_LIFT_MM`; not counted
      as a part, drawn tinted in the overlay). `Logo.overhang` now = missed points. Dragging
      re-hits the model (quick build on the tangent plane, fitted `FIT_MS` 120 ms after the
      pointer stops and on release). Merge on save: `editor3d/solid.py` (manifold3d, Apache-2.0,
      bundled in the app — a single compiled module, so not in the add-on's `site/`) ↔
      `web/src/editor3d/solid.ts` (manifold-3d wasm, loaded on first merge in `traceworker.ts`,
      `engines/manifold.ts`): union of the model + raised logos, then the engraved ones
      subtracted; a failed union saves as before with `MERGE_FAILED`, engraving refuses
      (`ENGRAVE_FAILED`). Desktop: "Merge into one solid when saving" under the Logos list
      (QSettings `viewer3d/merge_logos`), `scene.export_with_note`; web `#logo-save-merge` in the
      save dialog. Shared cases "refine" / "ball" / "surface" / "fit" in `logo3d_cases.json`;
      the two earcut builds differ on holes, so the web compares refine counts only for the
      square. Self-test "3D logo" also wraps a logo onto a ball and merges it.
      Print tools (owner, Nov 2026; spec `docs/superpowers/specs/2026-11-26-3d-print-tools-design.md`).
      Step 1 ✅ model: `editor3d/arrange.py` ↔ `arrange.ts` (4×4 row-major matrices: `rotate`
      exact at multiples of 90°, `scale`, `mirror`, `lay_flat` = Rodrigues turning the normal to
      −Z, `settle` = then back on the bed with the X / Y centre kept, `centred`, `apply` reverses
      mirrored triangles as (a, c, b), `apply_normal` = inverse transpose; `BEDS`, `fit_note`),
      `meshcheck.py` ↔ `meshcheck.ts` (`weld` numbers merged corners in first-appearance order —
      the web welds the Float32 soup; `check` → `Report`; an edge is "ok" with 2 triangles running
      it opposite ways or 2k with k each way (closed parts touching), a repeat only counts the
      same way round (opposite = touching faces); `repair` = clean → orient (BFS over two-triangle
      edges) → fill hole loops flat (earcut on the Newell plane) → turn inward closed parts →
      drop tiny bits (< 1 mm³ and < 1 % of the biggest) → unused vertices out; `notes` /
      `repaired_note(x, after)`), `filament.py` ↔ `filament.ts` (0.8 mm solid shell + infill).
      `Scene.arranged(m)` / `arranged(sc, m)` moves logos too (meshes, point, normal);
      `with_base` for Repair. Shared cases `tests/fixtures/print3d_cases.json`
      (`python scripts/make_print3d_cases.py`). Known limit: overhangs are per face, so a face
      resting on another separate part still counts.
      Step 2 ✅ desktop: `gui/editor3d/print_panels.py` (`ArrangePanel`, `CheckPanel`; in the
      "model" add-on's `modules`), page `open_panel("arrange" | "check")` / `close_panel`,
      `arrange(m, settle)` + `rotate` / `mirror` / `scale_by` / `size_to` / `move_to` / `centre`
      / `units` / `lay_flat_on(tri)` (a click while `laying_flat`), `run_check` (TaskRunner
      "check"; re-runs when the shown scene changes, `checked` signal) and `repair` (base only,
      `repaired` signal). Bed = QSettings `viewer3d/bed` ("name|w|d|h", `load_bed`),
      `gl_view.set_bed` (outline box) / `set_highlight` (overhang faces in red, drawn at the same
      depth while the model is pushed back by its polygon offset). Info rows "Printer bed" and
      the filament rows (QSettings `viewer3d/material` / `viewer3d/infill`; `ViewModel.area`
      cached). Save as works for any model ("<name> edited.3mf" without logos). The top bar sets
      `min-width: 0` on its buttons (Qt gives each 80 px: the bar needed 1645 px).
      Step 3 ✅ website: `ui/editor3d/printpanels.ts` (`ArrangePanel` / `CheckPanel`, ids
      `#arr-*` / `#check-*`; the turn / mirror buttons are named by their title, e.g. "Turn
      +90° about X"), page `openPanel` / `closePanel` / `arrange` / `layFlatOn` / `runCheck` /
      `repair` (check + repair run in the helper worker `traceworker.ts`: messages with `kind`
      "check" / "repair", answers dropped by id; `checked` / `repaired` counters for tests),
      `arranged(sc, m)` / `withBase` / `scenePositions` in `editor3d/scene.ts`. Bed =
      localStorage `umc-bed` ("name|w|d|h"), filament `umc-filament` ("PLA|0.15"; `#filament-*`
      in the details). e2e `e2e/print3d.spec.ts` builds its STL files in the test; Ctrl+Z in a
      number box is the box's own undo (tests click Undo).
      Review fixes: `arranged` scales the logos' thickness / sink / plate margin / plate
      thickness by ∛|det|, the width by the stretch along the logo's own width
      (`_stretch` / `stretch`), and keeps their turn on the face (`_turned` / `turned`), so
      Change… rebuilds the same logo; a mirror makes face logos again (never mirrored text,
      overhang kept) and moves a badge to its mirrored place without flipping it. Undo keeps at most `UNDO_BYTES`
      of models (500 MB desktop / 300 MB web, oldest steps dropped). A move that changes
      nothing (`is_identity` / `isIdentity`) is no undo step. A repair whose model changed
      meanwhile (another step, a logo being made, the panel closed, another file) is dropped
      with "press Repair again"; switching files closes the panels. `fit_note(lo, hi, bed)`
      also says when a model hangs off the bed's edge.
   9. ✅ Start screen = hub (both apps; order and the four "Coming soon" tiles: roadmap 16): editor tiles under the empty drop zone, listed in
      `core/editors.py` / `web/src/core/editors.ts` (same order and text; `available` False =
      greyed "Coming soon"); tests/test_editor_hub.py
      checks both lists. Rows (owner, Nov 2026): as many tiles as fit (≥ `MIN_TILE_W` 260 px),
      spread evenly so none is alone (`hub_rows` / `hubRows`, cases `hub_rows_cases.json`), rows
      centred, tiles stretched to fill the width (desktop `_RowsLayout`, hub vertical policy
      Maximum so the drop zone keeps the spare height; web `.editor-row` + `--tile-w` from a
      ResizeObserver). A 48 px tinted icon square on the left; desktop
      marks a not-ready icon with the `soon` property — Qt ignores an ancestor's `:disabled` in
      a descendant selector, so `QPushButton:disabled QLabel#…` styled every tile. Image tile → "New picture" (`editor/blank.py` / `blank.ts`, presets in
      `web/src/editor/presets.ts` so the start page doesn't load the editor) → `MainWindow.new_picture`
      / `EditorPage.openBlank`; 3D tile → viewer `open_empty` / `openEmpty` with an "Open…" button
      (`files_chosen` / `onOpen` add the models to the queue like a drop); document tile →
      `DocEditorPage.open_empty` / `openEmpty` (an empty "Untitled", not dirty; the first Save
      asks like Save as, DOCX first, then Save / Ctrl+S write there). Tiles hide once files
      are added. Later steps (owner, Nov 2026): own viewer for "Open with", Windows installer with
      optional editors + "Convert" context menu, editors as downloadable add-ons on desktop.
   10. ✅ Viewer (desktop): `UniversalEdit --view FILE` (what "Open with" will run, step 4). Model
      `viewer/files.py` (view kind per file: image / video / audio / pages (PyMuPDF opens it) /
      convert (doc:pdf, vec:pdf, cad:pdf into a `umc-view-*` temp dir first) / text / model /
      other; `folder_items` = the folder's viewable files, natural sort, hidden skipped;
      `editor_for` follows `core/editors.py`) + `viewer/preview.py`. Window `gui/viewer/`:
      `ViewerWindow` (stage, side list with lazy thumbnails, bottom bar Convert / Edit; ← → PgUp
      PgDn Home End, F11, Space), `views.py` (ImageCanvas with QMovie for animations, MediaView =
      QMediaPlayer + QVideoWidget, PagesView renders only visible pages, TextView, InfoView),
      `tasks.py` (`TaskRunner`: lanes "pool" (2 threads) and "pdf" (1 thread — **everything that
      touches PyMuPDF goes there**: MuPDF isn't safe on two threads, even for different docs);
      a newer exclusive job or `cancel_group` drops older results; `shutdown()` on close doesn't
      wait, the preview temp dir is removed by a thread once jobs end). Playback = Qt Multimedia
      from **PySide6-Addons** (LGPL; its own LGPL FFmpeg ~25 MB in the build; `app.py` forces
      `QT_MEDIA_BACKEND=ffmpeg`; `--self-test` plays frames of an H.264 clip — Qt's
      `supportedVideoCodecs()` omits H.264 although it decodes it, so don't test with that).
      The spec's bin/ FFmpeg-DLL filter only drops copies whose source is in `packaging/bin`
      (Qt's FFmpeg DLLs can have the same names). `app.py` →
      `gui/launcher.AppController` holds every window (converter windows import lazily so the
      viewer opens fast); `gui/single_instance.py`: the first GUI run holds a QLockFile in the
      app-data folder and listens on a local socket named after the user (later runs never take
      it over); `--view` first hands its file to a running copy. A missing tool in a preview
      says "Press Convert to install it" (Convert has the one-click installer). PyMuPDF is warmed up
      in the background (its first import takes ~1 s). Offscreen Qt has no GL / audio device:
      the 3D view shows a message there, video is checked by counting frames on `videoSink()`.
   11. ✅ Windows installer + Explorer integration (desktop). `packaging/installer.iss` (Inno Setup
      6, built + silently installed / checked / uninstalled by `build-windows.yml`, artifact
      `UniversalEdit-setup`): per user (`PrivilegesRequired=lowest`,
      `%LOCALAPPDATA%\Programs\Universal Edit`), never change its `AppId`. Tasks "contextmenu" /
      "openwith" run `UniversalEdit.exe --register context-menu|open-with`; uninstall runs
      `--unregister all` (handled in `app.py` before Qt starts). The keys are written only by
      `tools/shell_integration.py` (HKCU via a `Registry` adapter — tests use a fake):
      `SystemFileAssociations\.ext\shell\UniversalEdit.Convert` (MultiSelectModel=Player,
      `--convert "%1"`: Explorer starts one copy per file, `single_instance` passes them on and
      `AppController.convert` groups files arriving within 3 s into one window), ProgID
      `UniversalEdit.View` + `OpenWithProgids` + `Applications\UniversalEdit.exe` + Capabilities
      / `RegisteredApplications` (`--view "%1"`). A program can't make itself the default:
      "Choose default apps…" opens `ms-settings:defaultapps`. The app's Settings window
      (`gui/settings_dialog.py`, cog top-left of the converter) switches both. Windows 11 shows
      the entry under "Show more options" (the short menu needs a signed MSIX — not done).
      **Never touch `HKCU\Software\UniversalEdit`** — that's QSettings (the app's own settings);
      Capabilities live in `Software\UniversalEdit.Integration`. `register_*` first runs
      `unregister_*`, which scans for our verb / ProgID everywhere (older versions' extensions).
      `single_instance.claim`: copies started together (a multi-file right-click while the app
      is closed) race for the QLockFile; the winner becomes the window, the others keep
      offering their file for up to 8 s. The sender is plain Python (`_exchange`: the named
      pipe `\\.\pipe\<name>` on Windows, else a socket in `$XDG_RUNTIME_DIR`, without one Qt's temp
      folder) and passes its `XDG_ACTIVATION_TOKEN` along (`with_activation`): `_bring_forward`
      puts it in the environment while it shows / activates, so Wayland lets the window come
      forward (desktop entries have `StartupNotify=true`; the Nautilus extension asks GDK for one) and waits for the
      window's "ok" before hanging up — closing right after writing lost the message on
      Windows, and a Qt socket on a helper thread crashed Qt. The installer's [Run] writes each switch as ticked and
      its [Code] starts an upgrade's ticks from the current registry state (Settings window).
   12. ✅ Editors as add-ons (desktop build only; from source everything is present).
      `core/addons.py` `ADDONS` (ids = `core/editors.py`): image = `umc.gui.editor` + site
      package `onnxruntime` (~24 MB zip); model = `umc.gui.editor3d.viewer_page` (the viewer's
      3D preview `gl_view` and the Qt-free `umc.editor` / `umc.editor3d` stay in the app: the
      converter (.ora), video text fonts, the hub and the viewer use them); audio =
      `umc.gui.audioeditor`; video = `umc.gui.videoedit` (the Qt-free `umc.audioedit` /
      `umc.videoedit` stay in the app). Zips =
      `addon.json` + `umc/…` + `site/…`, built by `scripts/build_addons.py`, which also writes
      the git-ignored `src/umc/addon_hashes.json` the spec bundles (**run it before
      PyInstaller**; the spec refuses otherwise and keeps every other `umc` module via
      `collect_submodules`). Installed to `%LOCALAPPDATA%\UniversalEdit\addons\<id>` only if the
      SHA-256 matches and the manifest's version is this app's; `activate` (no restart) puts
      `site/` on `sys.path` and appends the add-on folder to the frozen parent package's
      `__path__`; `app.py` calls `activate_all` (also for `--self-test`). Downloads come from the
      GitHub release `v<__version__>` (`build-windows.yml` publishes it on a `v*` tag;
      `UMC_ADDONS_URL` overrides). GUI: `gui/addon_install.ensure_installed` (asked by
      `MainWindow._editor_ready` for tiles and Edit), tiles' "Install" badge, Settings
      "Editors" (install / remove). Installer: [Components] image / model / audio / video → copied to {tmp}
      and installed by `UniversalEdit.exe --install-addon all <folder>`; uninstall deletes the
      add-ons folder. CI installs the built add-ons before `--self-test` ("editor add-ons
      installed and loading"). Tests simulate the built app with `UMC_ADDONS_TEST=1` +
      `UMC_ADDONS_DIR`.
   13. ✅ Audio editor (both apps; owner, Nov 2026: "a simple design like Audacity"). Convert | Edit
      when every file is audio (several are joined end to end at the first one's rate / channels);
      hub tile opens it empty. Model `audioedit/` / `web/src/audioedit/` (line-by-line ports, same
      test cases in `tests/test_audioedit.py` ↔ `web/tests/audioedit.test.ts`): planar float32
      samples; every edit is a list of *splices* (replace `[start, start+len(old))` with `new`),
      so undo keeps only what changed and same-length edits are written in place (history capped:
      500 MB desktop / 300 MB web). Edits: cut / copy / paste (mono ↔ stereo fitted), delete, trim,
      silence, fade in / out (linear), amplify (dB), normalize (peak −1 dB), reverse — amplify /
      normalize / reverse use the whole sound when nothing is selected. Waveform = min / max per
      column from a 256-frame block summary (`peaks.py` / `peaks.ts`; a block shared by two
      columns counts for both), straight from the samples when zoomed in. Opening: FFmpeg →
      `pcm_f32le` WAV, `aformat=channel_layouts=mono|stereo` (desktop `io.decode`; web the hidden
      `audio-edit-open` converter in the worker), read by our own `wav.py` / `wav.ts`; limits
      `MAX_SAMPLES` 240 M desktop / 80 M web. Saving: a float WAV through the normal audio
      converter (all its formats; only the bitrate is asked, for lossy ones); the first Save asks
      for a name ("<name> edited.<ext>", never over the original). Playback: desktop
      `gui/audioeditor/player.py` (QAudioSink pulling int16 from a QIODevice; offscreen / no
      device → a plain message), web Web Audio (AudioBuffer of the range; pause = suspend).
      **PySide6 6.12:** `QAudioSink.error()` / `state()` return `QtAudio` enums, which never equal
      `QAudio.*` — compare with `player.NO_ERROR` / `IDLE` / `STOPPED` (`tests/test_audio_player.py`
      checks a real sink); `stateChanged` can't reach Python at all, so the 30 ms timer polls
      `state()`. Desktop volume slider (QSettings `audioeditor/volume`, 0–100, default 70) →
      `sink_volume` (logarithmic slider → linear sink volume). Web: the same slider (localStorage
      `umc-audio-volume`) → a GainNode, `audioedit/volume.ts` `gainFor` = Qt's formula
      (−ln(1 − v) / ln 100, clamped), both test suites check the same numbers.
      Worker results must reach the page through bound-method slots (a lambda runs on the worker
      thread). Left click / drag only place the cursor / select; middle click = `seek` (play from
      there, a paused player stays paused: `play(…, paused)` starts silent); the view follows the
      play head only while it is on screen (`follow` / `follow`). Shortcuts: Space, Home / End, Ctrl+X / C / V, Delete, Ctrl+T, Ctrl+L, Ctrl+A, Esc,
      + / − (desktop also Ctrl+1 / 3; Chrome keeps those for tabs), Ctrl+E, Ctrl+F, Ctrl+Z / Y,
      Ctrl+S. Desktop add-on "audio" (`umc.gui.audioeditor`; the model stays in the app); self-test
      step "audio editor". e2e `e2e/audioeditor.spec.ts` (`window.__audio` with `?e2e`).
      Song details (owner's follow-up, Nov 2026): `audioedit/tags.py` ↔ `web/src/audioedit/tags.ts`
      (`carried` / `carriedTags`: what every opened file shares, a cover only when all are the
      same; shared cases `tests/fixtures/audioedit_tags_cases.json`). Desktop reads them in
      `open_audio` (`AudioDoc.tags`, mutagen via `properties.music`, + `music.read_cover`) and
      writes them after encoding (`io._write_tags`); web reads with Mediabunny on the page and
      runs the hidden `music-tags` converter after the save (no OGG / Opus cover there). A tag
      problem saves the sound without tags. WAV / AIFF / WMA / AC-3 get none.
      Typed selection times: Start / End / Length boxes in the status line (desktop
      `gui/audioeditor/time_box.TimeBox`, web `input.audio-time`; Enter or leaving applies, Esc
      reverts; while typing only Ctrl+S of the page's shortcuts works). `ops.parse_time` /
      `parseTime` (m:ss.fff, h:mm:ss, plain seconds, comma decimals, ≤ 32 characters) +
      `edited_selection` / `editedSelection` (a start past the end moves the end, an end before
      the start moves the start, clamped to the sound); shared cases
      `tests/fixtures/audioedit_time_cases.json`.
      Speed / pitch… (both apps): `audioedit/speed.py` ↔ `web/src/audioedit/speed.ts` turn a
      choice into FFmpeg's `-af` text (speed = `asetrate` + `aresample`, tempo = `atempo` chained
      within 0.5…2, pitch = both), shared cases `tests/fixtures/audioedit_speed_cases.json`. The
      part gets `PAD_SECONDS` of silence after it (else atempo drops its last ~1 %) and the result
      is cut to `expected_frames` / `expectedFrames`; `AudioDoc.replace_part` / `replacePart` =
      one undo step. Desktop: `io.change_speed` on the page's worker thread (`changing`, status-bar
      Cancel, `change_done` for tests); web: hidden converter `audio-edit-speed` in the worker
      (Cancel = `client.cancel()`, shown only once the worker runs this job — the client is shared;
      leaving the page drops a running change via `changeRun`). Results longer than
      `MAX_SAMPLES` are refused first.
      Noise reduction (both apps): our own spectral gate, `audioedit/noise.py` ↔
      `web/src/audioedit/noise.ts` (FFmpeg's afftdn only managed ~9 dB): "Learn noise" = mean power
      per band of the selection (≤ 30 s, ≥ 2 × SIZE frames; kept per sample rate), "Reduce noise…"
      = STFT 2048 / hop 512, a band louder than profile × sensitivity passes, else `floor`; 100 ms
      release, box smoothing over bands. float64 inside, own radix-2 FFT on the web (≈ 1.5 s per
      stereo minute in the worker, converter `audio-edit-denoise`). Shared cases
      `tests/fixtures/audioedit_noise_cases.json` (`python scripts/make_noise_cases.py`).
      Spectrogram (both apps): the "Spectrogram" switch (QSettings `audioeditor/spectrogram`,
      localStorage `umc-audio-spectrogram`) draws each lane from `audioedit/spectrum.py` ↔
      `spectrum.ts`: one 2048-frame Hann block per column, bands grouped into log-frequency rows
      (30 Hz … rate / 2; low rows may share a band), −100…0 dB → `RAMP` colours. Computed for at
      most `MAX_COLUMNS` (800; wider views stretch) and cached per view; the web FFTs two
      channels at once. Shared cases `tests/fixtures/audioedit_spectrum_cases.json`
      (`python scripts/make_spectrum_cases.py`).
      Recording (both apps): "● Record" / R → `audioedit/record.py` ↔ `record.ts` (`Take` collects
      chunks up to `room()`, the take goes in through `paste(…, label="Record")` = one undo step;
      an empty editor gets a new sound at the take's rate, stereo). Desktop
      `gui/audioeditor/recorder.py` (QAudioSource, Int16 else its preferred format, 50 ms poll);
      another rate → `io.resample` (FFmpeg) on the change thread. Web: getUserMedia (no echo /
      noise / gain processing) → an AudioWorklet from a Blob URL (`RECORDER_WORKLET`) at the
      sound's rate when the browser allows (Firefox doesn't: then OfflineAudioContext resamples).
      Leaving keeps the take. e2e uses Chromium's fake microphone (`playwright.config.ts` flags).
      Tracks (both apps; spec `docs/superpowers/specs/2026-11-20-audio-tracks-design.md`):
      `audioedit/tracks.py` ↔ `tracks.ts` (`Track` = its own AudioDoc + gain dB / pan / mute /
      solo; `mix` sums the audible tracks in float32 exactly like numpy — products rounded with
      `Math.fround` — so `tests/fixtures/audio_mix_cases.json` (`scripts/make_mix_cases.py`)
      matches bit for bit). The page keeps `doc` = the selected track, so every edit / undo /
      recording works on it unchanged; Play and Save use the mix when there are 2+ tracks
      (desktop plays a `tracks.LazyMix`, mixed bit by bit as the player reads). All tracks share the
      first one's rate (files added later are decoded at it) and one `MAX_SAMPLES`. Track
      settings aren't undo steps, and are heard at once while playing: desktop always plays a
      stereo `LazyMix` over the live tracks; the web re-renders the rest from the play head
      (`remixSoon`, `REMIX_MS`). A panned track makes the mix stereo (`out_channels` /
      `outChannels`), so a mono track can be panned. Desktop strip `gui/audioeditor/tracks_panel.py`; web
      `.audio-tracks` (`.audio-track[.active]`, `.audio-track-name`, labels "<name> volume" /
      "<name> left / right", "Mute <name>", "More for <name>" → menuitems "Rename…" / "Remove
      track", rename box "Track name"). Rows have fixed columns; picking a track only moves the
      highlight (`set_tracks` / `showTracks` rebuild only when tracks or names change), else a
      double-click on a name (= rename) is lost. The desktop rename box must accept Esc's
      `ShortcutOverride`, or the page's Esc shortcut (deselect) takes it. pytest-qt closes the window before fixtures clean up:
      a test must not leave unsaved tracks (`_tracks_saved_rev = _tracks_rev`).
      Timing: `Track.offset` = frames where the track starts in the mix (`end`, `extent` = max end
      of all tracks; `mix` reads only each track's overlap; cases "offsets" / "gap" in
      `audio_mix_cases.json`). The wave view works in mix time (`start`, play head, time boxes);
      the selection stays in the track's own frames — convert with `doc_frame_at` / `docFrameAt`
      (mix − offset, clamped). Before the start it's hatched ("no sound before …"). Each row has a
      lane (`_Lane` / `.audio-track-lane` canvas): any track's block drags (3 px threshold, snaps to
      0 within 6 px, span frozen while dragging; ← / → on a focused lane: 0.1 s, Shift 1 s), a click
      selects; offsets aren't undo steps. Row
      menu (right-click or ⋯): Rename, Mute, Solo, Start time…, Duplicate, Remove. Waveform
      right-click: on the selection its actions (`SELECTION_MENU`), elsewhere Play from here /
      Paste here / Select all. Desktop tests replace `page.exec_menu` / `page.ask_text` (a real
      `QMenu.exec` blocks). e2e: the wave canvas is `canvas.audio-canvas` (lanes are canvases too).
      Projects (Nov 2026): `audioedit/project.py` ↔ `project.ts` — a `.umcaudio` ZIP =
      `project.json` (format `universal-edit-audio-project`, version 1, rate, active, tracks with
      name / file / gain_db / pan / mute / solo / offset; same keys in both apps, odd values
      clamped, newer versions refused) + one 32-bit float WAV per track (lossless); packed sizes
      are checked against `MAX_SAMPLES` before unpacking. "Save project…" in both top bars; Open /
      drop take `.umcaudio` (desktop `open_project`, web `openProject`); after a project open or
      save, Save writes the project (desktop `_save_target` fmt "umcaudio", web `project`), Save
      as exports the mix as before. Tests `tests/test_audioedit_project.py`,
      `web/tests/audioedit-project.test.ts`, GUI + e2e round trips.
      The clipboard remembers its sample rate (`clipboard_rate` / `clipboardRate`): pasting into
      a sound at another rate resamples it first (desktop `_paste_resampled` on the change thread).
   14. Properties mode (both apps), step 1 = read-only "About this file" — spec
      `docs/superpowers/specs/2026-11-12-properties-design.md`. Model `properties/` (desktop, no
      Qt) ↔ `web/src/properties/`: each app reads a file with its own engines into the same plain
      "facts" dicts (`read.py` / `converters/properties.ts`, hidden converter "properties-info" →
      facts.json), and `info.build` / `build` turn them into sections — line-by-line ports, both
      suites check `tests/fixtures/properties_cases.json` + `properties_format_cases.json`
      (regenerate only on purpose; avoid exact .5 values there — Python rounds half to even,
      JS `toFixed` half up). Dates are display text (local time) inside the facts, so the
      builders never touch time zones. Desktop panel `gui/properties/panel.py` (TaskRunner; PDFs
      on its "pdf" lane), web `ui/properties.ts`; viewer button → `AppController._move_to_main(…,
      "properties")`. Sample `core/samples.write_test_photo` is hand-written EXIF (no Pillow, the
      web e2e setup calls it). Web: no folder, no subtitle track list, Mediabunny can't read
      AVI / WMV / FLV (shows a "desktop app can" note). In both apps the editors' own top bars
      have no mode switch ("← Back to Convert"), so Properties is reached from the converter
      page. Step 2 ✅ change photo details (JPG / PNG / WebP): `properties/exif.py` (TIFF parse
      + *append* rewrite — originals stay at their offsets because maker notes point into them;
      orphaned old directories / values / GPS are zeroed), `containers.py` (EXIF / XMP in JPEG
      APP1, PNG eXIf + iTXt, WebP EXIF / XMP + VP8X made when missing), `xmp.py` (get / remove a
      property; a changed field drops its XMP twin so it can't win), `photo.py` (fields → tags:
      title = ImageDescription + XPTitle, author = Artist + XPAuthor, comments XPComment, tags
      XPKeywords, taken DateTimeOriginal + Digitized; `save_file` = temp file + `os.replace`,
      keeps mtime). Web ports `web/src/properties/{exif,containers,xmp,photo}.ts` write the SAME
      BYTES: `tests/fixtures/photo_edit_cases.json` (regenerate on purpose with
      `python scripts/make_photo_cases.py`). Forms: desktop `gui/properties/photo_form.py`
      (Save changes asks once, QSettings `properties/ask_before_changing`; Save as copy =
      `name (1).jpg`), web `ui/photoform.ts` (downloads; replaces the queue's File so later
      conversions use it). e2e checks the desktop reader on a web-saved photo (python3).
      Step 3 ✅ music tags (MP3 / M4A / FLAC / OGG / Opus): desktop `properties/music.py` (mutagen;
      MP3 always saved as ID3v2.3 with an APIC front cover; Vorbis numbers + TRACKTOTAL /
      DISCTOTAL), `saving.save_bytes` (shared temp file + `os.replace` for photo and music),
      card `gui/properties/music_form.py`; the panel picks the card by `panel.kind_of(file)`.
      Web `properties/music.ts` (same `cleanValues` / `common`; `ffmpegArgs` = `-c copy` remux),
      hidden converter `music-tags` on its own worker (`PropertiesPane.tagClient`, so a cancelled
      read never stops a save), card `ui/musicform.ts` (`.mf-form`, ids `#mf-*`; reads tags on
      the page with Mediabunny). Shared cases `tests/fixtures/music_cases.json` — the web reads it
      with `?raw` (a lone-surrogate case breaks Vite's JSON loader). FFmpeg can't write OGG / Opus
      covers: the web hides "Choose picture…" there and refuses a change that would drop one.
      The remux can drop or rename tags the card doesn't show (lyrics, ReplayGain, sort names);
      the card says so (`.mf-limit`) — mutagen on the desktop keeps them.
      e2e reads web-saved songs with the desktop reader (`findPython("import mutagen")`).
      Step 4 ✅ video details (MP4 / MOV / M4V / MKV / WebM): desktop `properties/video.py`
      (ffprobe JSON → `VideoDetails`; save = one FFmpeg `-c copy` remux through
      `saving.save_with` with progress / Cancel and a disk-space check; card
      `gui/properties/video_form.py`). Web `properties/video.ts` (same functions; reads FFmpeg's
      `-i` report with `probeFromLog`), hidden converter `video-tags` on the tag worker, card
      `ui/videoform.ts` (`.vf-form`, ids `#vf-*`). Shared cases `tests/fixtures/video_cases.json`.
      Rotation: FFmpeg ≥ 6 `-display_rotation`; FFmpeg 5 (ffmpeg.wasm, Debian 12) reads the
      old `rotate` tag counter-clockwise, ≤ 4 clockwise. ffmpeg.wasm can keep a chatty log level
      from an earlier command: `Engine.inputLog` passes `-loglevel info`, and stream lines may
      read `Stream #0:1(eng), 3, 1/1000: Audio` — parse both forms.
      Step 5 ✅ document details (PDF, DOCX/XLSX/PPTX + macro/template kinds, ODT/ODS/ODP/ODG):
      desktop `properties/document.py` (XML changed as text by `set_text` / `core_xml` /
      `odf_meta`; only the root's own namespace declarations count — openpyxl declares `dc` on
      each element; PDF via `tools/pdf.py` `read_info` / `write_info`, `saveIncr`), card
      `gui/properties/document_form.py` (password box for locked PDFs; passwords kept per path in
      the panel; documents read and saved on the "pdf" lane). Web `properties/document.ts` (same
      functions + `rewriteZip`, which copies untouched entries byte for byte), hidden converter
      `document-tags` (MuPDF: a trailer changed by hand isn't kept by an incremental save, so a
      PDF without Info gets one through `setMetaData`; a locked PDF fails with the
      `NEEDS_PASSWORD` prefix), card `ui/documentform.ts` (`.df-form`, ids `#df-*`). Shared cases
      `tests/fixtures/document_cases.json` (`python scripts/make_document_cases.py`).
      Step 6 ✅ name and modified date (desktop only): `properties/fileinfo.py` (`clean_name`
      adds a missing extension back and refuses another one, Windows-forbidden names / chars;
      `apply` renames — never over another file — and sets mtime keeping atime), card
      `gui/properties/file_form.py` under every file's details card; the panel renames on the GUI
      thread (refused while a details save runs) and `file_renamed` swaps the queue entry.
      Website (Nov 2026): a "Name" card in `ui/properties.ts` (`.name-card`, input "File name",
      buttons "Rename" / "Download with this name", `.name-note`): `properties/fileinfo.ts`
      `cleanName` is a port of `clean_name` (shared cases `tests/fixtures/fileinfo_cases.json`,
      `python scripts/make_fileinfo_cases.py`; both strip only ASCII whitespace); the queue's
      `InputFile` gets a renamed `File` (like the photo form), so conversions use the new name.
      A browser can't rename on disk or set the date, and the card says so.
      Both refuse a bare extension (".png" for r.png) and names over 255 UTF-8 bytes.
   15. Orbiting drop-zone badges (both apps): file-type badges (icon + type, own colour,
      dimmed to 62 %) on six tilted rings around the empty drop zone's text (two tipped nearly
      upright so badges also travel up and down; they're 0.56 the size to stay inside), smaller /
      fainter on the far side, faded near the text's box. "Living" (owner, Nov 2026): 48 slots,
      each fades a badge in, keeps it 9–13 s of a shared 14 s `PERIOD` (one period for all, so
      no type is ever on screen twice), then shows the next — reduced motion = the first 48,
      fully shown (`still`) —
      `slot_badge` / `slotBadge`, worked out from `tau` (no randomness), so all 187 `BADGES` (every
      extension in `core/detect.py`, common ones first; `test_every_file_type_has_a_badge`) take
      turns. A new extension needs a badge, then `python -m umc.core.orbit > web/src/ui/orbit.json`
      and `python -m umc.core.orbit --cases > tests/fixtures/orbit_cases.json`. Dragging a file over pulls them in and speeds them up;
      a drop on the empty page bursts them outward, then adds the files. Model `core/orbit.py`
      (`layout`, Qt-free) → `web/src/ui/orbit.json` (`python -m umc.core.orbit`), port
      `web/src/ui/orbit.ts` (canvas behind the text, `requestAnimationFrame`); desktop
      `gui/widgets/orbit.py` (`Orbit` paints in `DropZone.paintEvent`, 60 fps timer only while
      visible + empty). Both check `tests/fixtures/orbit_cases.json`. Reduce motion (web
      `prefers-reduced-motion`; Windows "Animation effects" via SPI_GETCLIENTAREAANIMATION;
      `UMC_REDUCE_MOTION=1/0` overrides) = still badges, no burst delay.
      Kept calm on purpose (owner): laps of 72–100 s, pull 1.8× speed, 650 ms soft burst.
   16. ✅ Video editor, first version (desktop) — spec `docs/superpowers/specs/2026-11-10-video-editor-design.md`.
      Qt-free model `videoedit/`: frozen project dataclasses, `edits.py` pure edits, snapshot undo,
      `.umcvideo` JSON (each source stored as path + relpath). One FFmpeg `filter_complex` per render
      (`render.py`; the graph is written to a file and passed with `-/filter_complex`; text = a
      generated ASS file + libass). Preview = 360 p windows (`window.py`) as raw frames + PCM through
      pipes; sound through Qt Multimedia (`gui/videoedit/qt_audio_out.py`: PySide6 6.12 returns
      `QtAudio` enums — compare with those, not `QAudio`). Export in groups of 16 for long projects.
      Convert | Edit when a video is added; start-screen tile; desktop add-on "video"; self-test step
      "video editor". Website: ✅ (steps below).
      Not yet: picture-in-picture, keyframes.
      Website: step 1 model ✅ — `web/src/videoedit/` ports, shared `tests/fixtures/videoedit_cases.json` (`python scripts/make_videoedit_cases.py`, on purpose only), `Source.size`.
      Website: step 2 maths ✅ — compose / textlayout / mix / tempo / limits in web/src/videoedit/ (no DOM); FFmpeg reference colours in videoedit_cases.json (grade, transition, fade, text).
      Website: step 3 page ✅ — (then behind a ?video-editor / ?e2e gate, removed in step 6): ui/videoeditor/ (page, timeline + DOM-free timelinemath, media, inspector on SettingsForm, preview + stillqueue, draw.ts, sources.ts = Mediabunny + canDecode, else hidden converter "video-edit-source"), .umcvideo = family "project", locate window (videoedit/locate.ts + match.ts); e2e/videoeditor.spec.ts, hook window.__videoeditor. `timelinemath.wheel` takes DOM deltaY as is; `drawText` scales only outline / box padding (textAt is already at drawn size).
      Website: step 4 playback ✅ — player.ts (AudioContext clock, else wall clock + NO_SOUND; 0.5 s chunks mixed 1 s ahead through mix.ts + one Limiter), sound.ts (4 s 48 kHz blocks, worker-safe, reused by export), framestream.ts, scanner.ts (thumbnails / waveforms keyed by source id); volume = the audio editor's `umc-audio-volume`.
      Website: step 5 export ✅ — videoedit/export.ts (options, exportSize = desktop cases, codec choice), ui/videoeditor/exporter.ts (FrameReader, OffscreenCanvas + draw.ts, SoundStore 1 s chunks → Mediabunny), hidden converter "video-edit-export" (StreamTarget on a picked FileSystemFileHandle, else BufferTarget; GIF = WebM then gifConverter); exportdialog.ts.
      Website: step 6 ✅ — phones (sheets, pinch / two-finger pan in timelinemath), gate removed (tile + Edit for everyone), cross-app .umcvideo test.
   17. Code editor (both apps; owner, Nov 2026: "quick edits, Notepad++ in spirit") — spec
      `docs/superpowers/specs/2026-11-14-code-editor-design.md`, one plan per step.
      1. ✅ Accept code files (plan `docs/superpowers/plans/2026-11-14-code-editor-step1-detection.md`):
         family `code` (`MediaFamily.CODE` / `"code"`). `codeedit/languages.py` is the language
         table (exts, whole file names like `dockerfile` / `.gitignore`, comment marks, Pygments /
         CodeMirror names) → `web/src/codeedit/languages.json` (`python -m
         umc.codeedit.languages`, test checks they match); `CODE_EXTS` = its extensions no other
         family owns (HTML / JSON / TXT / SVG / SRT … keep their family). `.ts` is both video and
         TypeScript: it's code only when it isn't synced (`is_mpeg_ts` / `isMpegTs`: 0x47 every
         188 / 192 bytes) **and** reads as text — so a recording cut mid-packet stays video.
         `.ipynb` is code on the desktop (no converter there) but a document on the web (Pandoc);
         `tests/fixtures/code_exts.json` pins both sets. Folders / unreadable paths are refused.
         Unknown files that `looks_like_text` (no NUL in 8 KB; UTF-8, else ≤ 5 % control bytes)
         are accepted as plain text. `codeedit/textfile.py` / `textfile.ts`: byte-exact read /
         write (BOM, UTF-8 / UTF-16 / Windows-1252 as browsers read it, line endings; untouched
         text saves the original bytes). Shared cases: `tests/fixtures/codeedit_cases.json`,
         `detect_code_cases.json`. Code files only get `pack:*` targets, are shown as text in the
         viewer, and are registered for "Open with" only — never the Convert right-click entry
         (`shell_integration.convert_extensions` drops `CODE_EXTS`); runnable scripts
         (`RUNNABLE_EXTS`: bat, cmd, ps1, py, sh …) get neither, so double-click-to-run is never
         disturbed. Badges CSS + JS.
      2. ✅ Desktop editor (plan `docs/superpowers/plans/2026-11-14-code-editor-step2-desktop.md`),
         add-on "code" (`umc.gui.codeeditor` + Pygments in its `site/`; `umc.codeedit` stays in
         the app, but only the add-on imports `codeedit.lexing`, which needs Pygments).
         `lexing.LineLexer` colours one line at a time: a copy of Pygments' RegexLexer loop
         keeps the state stack between lines, and block comments (`/* */`, `<!-- -->`, which
         Pygments matches with one regex) are followed from the language table's marks.
         `gui/codeeditor/highlight.ChunkedHighlighter` colours `CHUNK_LINES` blocks per timer
         tick (blocks not reached yet get state −1); files over `MAX_HIGHLIGHT_BYTES` (2 MB) open
         without colours, over `MAX_OPEN_BYTES` (50 MB) are refused. One `CodeView` swaps a
         `QTextDocument` per tab; it sets its own font rule (the app's `* { font-size }` beat
         setFont) and gives each new document the code font. Every question goes through
         `page.ask` (tests answer it). Save: `textfile.encode`, temp file + `os.replace`; asks
         before overwriting a file changed on disk, offers UTF-8 when the encoding can't hold the
         text. Edit: `MainWindow.edit_choices()` — MD document editor first, TXT / HTML code
         editor first (`CODE_FIRST_TOO`; the viewer's Edit sends every plain-text file,
         unknown extensions too, to the code editor); the ▾ next to Edit (`edit_more`) offers the other. Code colours are
         `code_*` in `theme.py` and `--code-*` in `styles.css` (test keeps them equal).
         Self-test step "code editor".
         Review fixes: lines over `lexing.MAX_LINE_CHARS` (5000, minified code) aren't coloured;
         an edit's re-colouring stops after `CHUNK_LINES` blocks and the timer does the rest;
         text is read with `gui/plain_text.raw_text` (also the viewer's quick edits; `toPlainText()` turns no-break spaces into
         spaces); after saving, the chosen encoding / line endings are kept, not re-guessed;
         "Don't save" on leaving closes the tabs. `<script>` / `<style>` blocks inside HTML /
         Vue / Svelte (`lexing.EMBEDS`): Pygments' HTML lexer only colours them when the closing
         tag is in the same text, so `LineLexer` carries an embedded state (tag, language, that
         language's own state; `embedded_language` reads `lang="ts"` / `lang="scss"`) and lexes
         the block with a nested `LineLexer` until the closing tag.
      3. ✅ Website editor (plan `docs/superpowers/plans/2026-11-14-code-editor-step3-web.md`):
         CodeMirror 6 (MIT) in `web/src/ui/codeeditor/` (page, findbar, setup, shortcuts), loaded
         on demand from `ui/app.ts` (`ensureCodeEditor`); one `EditorView`, an `EditorState` per
         tab swapped with `setState`; per-tab settings through `setup.compartments`.
         `codeedit/cmlanguages.ts` maps the table's `codemirror` key to a lazily imported
         `lang-*` package or a `legacy-modes` StreamLanguage, plus the table's comment marks
         (Ctrl+/). Colours: `setup.codeHighlight` maps lezer tags to `var(--code-<kind>)`, the
         same kinds as `lexing.KINDS`. `codeedit/search.ts` ports `search.py` (Python pattern
         syntax: `\1`, `\g<name>`, `(?P<name>…)`); both suites run
         `tests/fixtures/codeedit_search_cases.json`. Saving = `textfile.encode` → download or a
         `showSaveFilePicker` handle (Ctrl+S writes there again). Over 2 MB: no language. The
         browser keeps Ctrl+N / Ctrl+W / Ctrl+Tab: New = Alt+N, close tab = Alt+W, tabs =
         Alt+PageDown / PageUp. Edit's ▾ is `.edit-more` + `.edit-menu` (`role=menuitem`
         "Edit as code" / "Edit as document"), same `editChoices` rules as the desktop.
         Test hooks: `.code-editor`, `.code-tab` (`.code-tab-name`, `.code-tab-close`),
         `.code-find-count`, `.code-status`, `window.__codeeditor` (`text`, `setText`, `tabs`,
         `dirty`) with `?e2e`; e2e `e2e/codeeditor.spec.ts`.
      4. ✅ Preview, checks, Tidy (plan `docs/superpowers/plans/2026-11-14-code-editor-step4-extras.md`)
         — the code editor is complete. `codeedit/check.py` ↔ `check.ts`: JSON through our own
         scanner (`scan_json` / `scanJson`, same line / column in both apps), YAML through PyYAML
         / `yaml`, XML through lxml / fast-xml-parser (an unclosed tag reports the last line on
         the web too; two top-level elements are only caught on the desktop). `codeedit/tidy.py`
         ↔ `tidy.ts`: JSON re-emitted from the scanner's tokens (number / string spellings kept),
         XML element-only children indented, anything with text kept as written; refuses while
         the check fails. Shared cases `tests/fixtures/codeedit_check_cases.json` /
         `codeedit_tidy_cases.json`. Desktop: 400 ms check timer (`run_check`, not above
         `MAX_CHECK_BYTES` 2 MB), wavy underline (`CodeView.set_problems`), red clickable note,
         Tidy / Preview buttons; Markdown preview = `gui/codeeditor/preview.MarkdownPane`
         (markdown-it) in a splitter, HTML = a `umc-codepreview-*` copy with `<base href>` →
         default browser. Web: `@codemirror/lint` (MIT) in `compartments.lint`, `.code-note`
         (`.link` when it names a line), `.code-preview` iframe `sandbox="allow-scripts"` with
         `srcdoc` (no `allow-same-origin`), phones swap code and preview (`.previewing`).
11. ✅ **First public release: v1.0.0** (Windows + Linux, Nov 2026). For the next one push a
    `v<__version__>` tag (bump `umc/__init__.py` first; the workflow checks they match): the
    Windows build then publishes the .exe zip, the installer and the editor add-on zips as a
    GitHub release, and the Linux build adds the .deb (+ the apt repository, if the
    `APT_SIGNING_KEY` secret is set). Until that release exists the in-app "Install" buttons can't download
    anything (only the installer adds editors). Done before it: `softprops/action-gh-release`
    is pinned to a commit (v2.6.2) in both workflows; the installer installs the editors from
    [Code] `InstallEditors` and reports a failure (setup still finishes).
12. Ideas: presets, batch queue.
16. **More editors** (owner, Nov 2026): the start screen shows them as "Coming soon" tiles
    (`core/editors.py` / `web/src/core/editors.ts`, `available` False), in the owner's order:
    Image, Video, Audio, Document, Code, 3D viewer, then these. Each gets a spec + plan when its
    turn comes, both apps, like the other editors (set `available` True, add-on on desktop):
    1. Vector editor (`vector`): select / move / reshape SVG shapes and paths, fill / stroke,
       text, layers (groups); saves SVG, exports PDF / PNG through the vector converter.
       Spec `docs/superpowers/specs/2026-11-24-vector-editor-design.md` (4 steps, all ✅).
       1. ✅ Model basics: `vectoredit/` ↔ `web/src/vectoredit/` (line-by-line ports): `xmlsrc`
          (own XML reader keeping each node's source text; the writer re-emits untouched nodes
          as written and rebuilds only changed start tags, so a save changes nothing else;
          refuses entity declarations, unknown entities, nesting past 256), `geom` (`num` =
          ≤ 3 decimals from integers so both apps write the same characters; `Matrix`,
          `parse_transform` / `format_transform`, `Box`), `pathdata` (all path commands →
          absolute M / L / C / Q / A / Z, stops at the first mistake like browsers; arcs → cubics;
          tight bounds from curve extrema). Shared cases `tests/fixtures/vectoredit_cases.json`
          (`python scripts/make_vectoredit_cases.py`, on purpose only). Only `[ \t\r\n]` count as
          whitespace in the regexes (Python's and JavaScript's `\s` differ).
       2. ✅ Model edits (both apps, same shared cases): `shapes` (bounds per kind — text estimated
          at 0.6 em per character, a sizeless `<use>` takes its target's box through `find`;
          `style_get` / `style_set` change a property where it was written: `style` wins, new
          ones go into `style` if there is one, else an attribute; `transformed` rewrites the
          geometry of untransformed simple shapes when the change stays axis-aligned, else folds
          it into `transform` — a move adds to a leading `translate(…)` so `rotate(…)` stays
          readable), `doc` (`VectorDoc`; paths = element-child indexes, comments don't count;
          `items` for the layers list, `hit` / `in_box` look through Inkscape layers and pick a
          group as a whole; edits `move`, `resize`, `transform`, `set_style`, `set_hidden`,
          `rename`, `delete` (web `remove`), `duplicate`, `reorder` (elements trade slots, the
          whitespace stays), `group` / `ungroup` (transform, inherited style and opacity pushed
          down), `add`, `new_shape`, `set_text`, `set_attr`; an edit that changes nothing returns
          the same document, so `History` and `io.to_bytes` compare by identity), `history`
          (merge keys like the data editor), `io` (`codeedit.textfile`; `.svgz` gunzipped in
          pieces with a 20 MB stop, saved gzipped; `new_document(w, h, unit)`).
       3. ✅ Desktop page (add-on "vector", `gui/vectoreditor/`): `VectorEditorPage` (top bar Open /
          New… (size presets, `NewDrawingDialog`) / Undo / Redo / ? / Export… / Save as / Save;
          tool rail; open / save / export on a QThread like the data editor), `VectorCanvas`
          (QSvgRenderer draws the whole document into a cached image keyed by document identity
          + view; overlays painted on top; a gesture only previews (`preview` document) and
          reports the result through `edited`; drags snap to `step()` = 1 at 100 %, 0.1 zoomed
          in, 10 zoomed out, so files get tidy numbers), `panels.LayersPanel` (QTreeWidget,
          topmost first, rebuilt only when the parts change) and `AppearancePanel` (fill /
          outline / width / opacity / position + size / text; all through page methods),
          `shortcuts.py` (`canvas` keys handled in the page's event filter, so the panel boxes
          keep theirs). Model additions in both apps (shared cases): `pathdata.points` /
          `move_point` (a node takes its handles along) / `delete_point` / `split`,
          `shapes.path_data` / `to_path`, `doc.to_path` / `set_path` / `copy_text` /
          `paste_text` (clipboard = plain SVG text: Qt owns it, so quitting is safe).
          `vectoredit/export.py` (desktop) = the vector converter on a temp SVG. Edit: one SVG /
          SVGZ (`editors.VECTOR_EXTS`; the code editor under ▾); the viewer's Edit too. Tile
          available on the desktop (`WEB_LATER` keeps the website's "Coming soon" until step 4);
          installer component + CI add-on list; self-test step "vector editor".
       4. ✅ Website page `web/src/ui/vectoreditor/` (page, shortcuts — ids as the desktop; New =
          Alt+N, Export = Alt+E, actual size = Alt+0: the browser keeps Ctrl+N / E / 1), loaded on
          demand from `ui/app.ts` (`loadVectorEditor`; `editChoices` uses `VECTOR_EXTS`, ▾ "Edit as
          drawing" / "Edit as code"). The drawing is an `<img class="vec-image">` of a blob URL of
          the SVG (re-made only when the shown document changes); `canvas.vec-overlay` on top draws
          page border, selection, handles, rubber band, path points, pen preview — the same
          gestures, snapping (`stepFor` / `snapTo` = desktop `step`), `resized` and tools as the
          desktop canvas. Layers = nested `ul.vec-layers` (topmost first, tick = show / hide,
          double-click = rename through `askText`), Appearance = native colour / number / range
          inputs. Clipboard = the browser's copy / cut / paste events on the focused stage (plain
          SVG text); Ctrl+C / V buttons fall back to `navigator.clipboard`. Export = the vector
          converter in the worker (PNG / JPG / WebP / TIFF). Hooks: `.vector-editor`,
          `.vec-stage`, `.vec-tool[data-tool]`, `.vec-layers li[data-path]`, `dialog.vec-new-dialog`
          (`#vec-size` / `-width` / `-height` / `-unit`), `dialog.vec-save-dialog`,
          `window.__vectoreditor` (`text`, `items`, `selection`, `dirty`, `tool`, `select`,
          `client(x, y)` = a document point on screen for real mouse moves, `setZoom`) with `?e2e`;
          e2e `e2e/vectoreditor.spec.ts`. Also fixed: Convert / Properties now ask about unsaved
          changes in the data editor (and Convert in the code editor) too. The vector editor is
          complete; `WEB_LATER` is empty again.
          Multi-line text (Dec 2026): `doc.text_lines` / `textLines` = a text made only of line
          tspans (`sodipodi:role="line"` or own x / y); the text box shows `text_value` (lines
          joined by "\n") and `set_text` edits line by line (tspan attributes kept, new lines
          copy the last one one step down, a line break in a one-line text makes line tspans).
    2. Font editor (`font`): font names / metadata, letter spacing (side bearings, kerning
       pairs), glyph preview; fontTools on the desktop, HarfBuzz / own tables on the web.
    3. ✅ Subtitle editor (`subtitle`, both apps; spec
       `docs/superpowers/specs/2026-11-20-subtitle-editor-design.md`). Model `subedit/` ↔
       `web/src/subedit/` (line-by-line ports; shared cases `tests/fixtures/subedit_cases.json`,
       `python scripts/make_subedit_cases.py` on purpose only): own SRT / VTT / ASS / SSA / LRC
       readers + writers, SMI read only (no converter round trip). A cue's text keeps the file's
       markup; writing another format converts i / b / u / s only. ASS keeps header, footer and
       every event field (`Cue.extra`); LRC has no ends (next start, or a blank stamp; last +4 s).
       `io.to_bytes` = the raw bytes when untouched, else `codeedit.textfile.encode`; a file
       reopened with a charset (the converter's `CHARSETS`) saves UTF-8 in both apps (no legacy
       encoder in browsers). `History.push(…, merge)`: typing in one cue = one step (key
       `text:<row>`, ended by choosing another row). Edit: one subtitle file (▾ also offers the
       code editor), or one subtitle + one video (the video becomes the preview). Desktop add-on
       "subtitle" (`gui/subtitleeditor/`: QTableView + `CueModel`, preview = QGraphicsVideoItem +
       a text item — QVideoWidget is a native window on some systems and would hide the overlay);
       self-test step. Web `ui/subtitleeditor/page.ts`: virtual list (only visible `.sub-row`s,
       `ROW_PX`), `<video>` + `.sub-caption`, `window.__subeditor` with `?e2e` (`showAt(ms)`
       because headless Chromium may not decode the clip); e2e `e2e/subtitleeditor.spec.ts`.
       Override blocks typed into SRT (`{\an8}`, `{\pos(…)}`) stay for ASS / SRT, are removed
       for VTT / LRC (`\an4…9` → the VTT cue setting `line:50%` / `line:0`, `vtt_line`).
    4. ✅ Data editor (`data`, both apps; spec `docs/superpowers/specs/2026-11-22-data-editor-design.md`):
       CSV / TSV / JSON / XML / YAML / XLSX as an editable table (add / remove rows and columns,
       sort, find), saved back in the same format (Save as through the data converter).
       1. ✅ Model for CSV / TSV / JSON: `dataedit/` ↔ `web/src/dataedit/` (line-by-line ports;
          shared cases `tests/fixtures/dataedit_cases.json`, `python scripts/make_dataedit_cases.py`
          on purpose only — written with \u escapes, the web reads it with `?raw`). `cells`: CSV
          cells are text; typed cells (JSON …) are text / bool / null / `Num` (number keeping its
          spelling) / `Raw` (list or `{}` as compact JSON) / `MISSING` (key absent: not saved as
          null); `from_text` / `fromText` = typing rules (number, true / false / null, JSON, a
          leading ' forces text), `edit_text(c)` round-trips. `csvtext`: own RFC 4180 reader /
          writer + separator sniffing (same results in both apps; keeps quote-all style).
          `jsontree`: values through the code editor's `scan_json` (objects are Maps on the web —
          a plain object reorders "10" / "2"), written back with the file's indentation, lone
          surrogates / controls as lower-case \u. `tree`: the table inside the tree (the data
          converter's `as_table` rules, with the path kept so the rest of the file is put back),
          `a.b` flattening. `table`: frozen `Sheet` / `DataDoc` + pure edits (set cell, rows,
          columns, rename, sort = numbers by value then natural text, blanks last, stable;
          header switch, find / replace with `codeedit.search` rules). `io`: through
          `codeedit.textfile`; untouched = the bytes as read; `new_document` (hub tile) always
          writes. Limits 20 MB, 1 000 000 cells. History merge keys are strings ("cell:r:c") so
          the web's `===` matches.
       2. ✅ YAML, XML, XLSX in the model (both apps, same shared cases; Excel cases are stored
          as part texts and zipped by each test). `xmltree`: own reader / writer (attributes
          "@x", "#text", repeated children → list, leaf text typed by `cells.guess`); `yamltree`:
          PyYAML `compose` ↔ `yaml` failsafe `parseAllDocuments` give raw text + quoting, our
          `resolve` (YAML 1.1 bools, any YAML number → `Num` with its spelling; `number_value`
          only sorts JSON spellings as numbers) and block writer (quotes only what `resolve`
          would read differently; keys plain when safe); `xlsx`: own regex reader (prefixed
          elements too, `_xHHHH_` escapes, 1900 / 1904 dates, date / time number formats),
          saving = `changed_parts` (only changed sheets; untouched cell XML kept per place,
          dimension updated, calcChain dropped). `Sheet.tree` (JSON / YAML / XML): unique
          non-empty names, no header switch, blank = MISSING; spreadsheets blank = null and may
          repeat names. `Opened.lost` lists what an edited save drops (comments …). XLSX can't
          be made new (Save as goes through the converter).
          Review fixes (Dec 2026): `Sheet.lines` = the file row each line came from (header first,
          0 = added; None = in order), kept by insert / delete / sort / header switch; Excel
          saving moves each row's cells, height and style with it, points this sheet's formula
          references at the moved rows (`RowMap`, deleted → `#REF!`), writes shared formulas out
          per cell, and sets `fullCalcOnLoad="1"` in workbook.xml whenever a sheet changed. YAML
          `!!str` / `!` values stay text; anchors / aliases, other tags and `<<` merge keys go
          into `Opened.lost` (the save question).
       3. ✅ Desktop page (add-on "data", `gui/dataeditor/`): `DataEditorPage` (top bar, tool row,
          `_CellBox` edit box above the grid — Enter keeps, Shift+Enter new line, Esc puts back;
          `QTableView` over `SheetModel`, cells with a line break aren't edited in place; sheet
          tabs = `QTabBar`; open / save on a QThread like the subtitle editor), `shortcuts.py`
          (`table` ones — Delete, Ctrl+C / X / V, F2 — are the grid's own keys, handled in its
          event filter so the box and find bar keep theirs). Edit: `core/editors.DATA_FIRST`
          (CSV / TSV / XLSX → data editor first, code editor under ▾) and `DATA_TOO` (JSON / YAML /
          XML: code editor first, "Edit as table" under ▾); the viewer sends `DATA_FIRST` files
          here too. Copy = TSV (`csvtext`), paste grows the sheet, one step (`table.set_cells`,
          both apps). Save: same format = `io.to_bytes` (asks once when `Opened.lost`, offers
          `utf8=True` when the encoding can't hold the text); Save as another format =
          `dataedit/export.py` (plain values → the data converter's writers, table → tree
          unflattens a.b) and the new file is opened. The find bar moved to
          `gui/widgets/find_bar.py` (shared with the subtitle editor). Tile available on the
          desktop; installer component + CI add-on list; self-test step.
       4. ✅ Website page `web/src/ui/dataeditor/` (page, shortcuts — ids as the desktop, New =
          Alt+N), loaded on demand from `ui/app.ts` (`ensureDataEditor`; `editChoices` uses
          `core/editors.ts` `DATA_FIRST` / `DATA_TOO`, `test_editor_hub.py` checks they match
          the desktop's). Grid = `.data-grid` (scrolls both ways; `.data-head` sticky, rows
          absolutely placed, only visible ones drawn — `renderRows` skips when the range and
          sheet are unchanged; one `--data-cols` grid template for head and rows). Choosing a cell
          only moves the highlight (`paintSelection`): redrawing would replace the element under
          the pointer and the browser then never fires a double-click. In-place typing =
          `.data-input` over the cell (typing a letter starts it; Enter ↓, Tab →, Esc); cells with
          a line break go to the box (`.data-box`). Copy / cut / paste = the browser's clipboard
          events on the focused grid (no permission prompt; TSV via `csvtext`). Save as another
          format = `dataedit/export.ts` (`toValue` shared cases with export.py, then
          `converters/data.ts` `write`, now exported). `.data-main` / `.data-grid` need
          `min-width: 0` or the table's width leaks out and a click scrolls the whole page on
          phones. Hooks: `.data-editor`, `.data-row[data-row]`, `.data-cell[data-col]`,
          `.data-col[data-col]`, `.data-tab`, `.data-header-switch`, `.data-save-dialog`,
          `window.__dataeditor` (`columns`, `rows`, `format`, `dirty`, `sheet`, `current`,
          `select`) with `?e2e`; e2e `e2e/dataeditor.spec.ts` (an XLSX saved on the web is read
          by openpyxl: `findPython("import openpyxl")`). The data editor is complete.
    The hub's tiles scroll in a short window (`EditorHub.scroll`); at 1280 × 800 all ten fit
    (tiles 84 px high, empty drop zone ≥ 200 px — `test_empty_window_is_one_big_drop_zone`).
13. ✅ Light / dark mode switch (both apps; owner, Nov 2026): sun / moon button in the top bar,
    System → Light → Dark, remembered (see "UI / UX requirements"). Tests `tests/test_theme.py`,
    `web/tests/theme.test.ts`, `web/e2e/theme.spec.ts` (incl. the 375 px top bar).
14. ✅ Linux (Debian) port (owner, Nov 2026; built from the same `v*` tag as Windows; details
    under "Linux" in Tech stack): 1. ✅ runs on Linux — pytest + `--self-test`, Linux CI.
    2. ✅ the tool dialog shows `sudo apt install …` instead of "Install it for me". 3. ✅ `.deb`
    with every editor (`scripts/build_deb.py`, `build-linux.yml` → same release). 4. ✅ menu
    entry, "Open with" and "Convert with" (`.desktop` + MIME types). 5. ✅ signed flat apt
    repository as release assets (`apt upgrade`) — needs the owner's `APT_SIGNING_KEY` secret.
15. Shell, viewer and updates round (owner, Nov 2026; desktop, Windows + Linux; in this order):
    1. ✅ Viewer v2. Model `viewer/browse.py` (no Qt): `list_location` → `Listing` (sub-folders +
       files grouped by `CATEGORIES`: Folders, Pictures, Videos, Music, Documents, 3D models,
       Text & code; empty groups hidden), `History` (Back / Forward), `parent_of` (Up; a Windows
       drive root → `COMPUTER` = the drive list, Linux stops at `/`), `resolve_address` (quotes,
       `~`, `%VAR%` / `$VAR`, relative, a file → its folder + that file), `step_index` (← / →
       skip files in folded groups). `viewer/waveform.py`: FFmpeg → 2 kHz mono f32 → peak per
       column (`levels_from_samples`). Window `gui/viewer/viewer_window.py`: nav bar (Back /
       Forward / Up, address line with ClickFocus so Space / arrows stay the viewer's; Alt+← / → /
       ↑, Backspace, Ctrl+L, mouse side buttons via an app event filter), side list =
       `QTreeWidget` (groups ▾ / ▸, folds in QSettings `viewer/folded`), `QFileSystemWatcher` +
       300 ms `refresh()` keeps the shown file (or the one now at its place). Player
       `gui/viewer/media.py`: `Playback` (QMediaPlayer + QAudioOutput of one file), attached to
       `MediaView` (big) or `MiniPlayer` (under the list) — a file left while playing moves to the
       mini player without restarting; with the mini player going a new media file opens paused.
       Click on picture / waveform = play / pause only (never seeks); `JumpSlider` jumps to the
       click; wheel = volume ±5 per whole notch (`WheelSteps` adds touchpad bits up; QSettings
       `viewer/volume`; over a video the "N %" shows beside the slider — QVideoWidget is a native
       window that hides child labels). **No sound device → no
       QAudioOutput** (`QMediaDevices.audioOutputs()` empty): with one, Qt's FFmpeg backend
       deadlocked in `stop()` / `setVideoOutput()` (headless CI); without, playback still runs
       at real speed. `Playback.close` never calls `stop()`: a video still playing after the
       mini player detached its picture locked up there even with a working sound device
       (PipeWire); `setSource(QUrl())` ends it instead. `TaskRunner` treats `ConversionCancelled` as a quiet cancel.
    2. ✅ Quick Convert (right-click). `core/quickconvert.py` (no Qt): `menu_for(ext)` = the
       converter's targets for a sample file of that type minus `SKIP_PREFIXES` (pack, slideshow,
       split) / `SKIP_IDS` (PDF rotate / organize / protect / unlock: they need a choice) and the
       same format (`KEEP_SAME_FORMAT`: compress, OCR); `Menu.key` = hash of the ids (types with
       the same menu share one registry key / service menu); `entries()` = flat, or one submenu
       per group when > `NEST_ABOVE` items, groups of ≤ 2 inline; `flat_labels()` ("Audio only:
       MP3") for one-level menus; `job_for` = default options, output next to the file
       (converters never overwrite). CLI `--quick-convert <target> FILE…` and `--quick-choose
       FILE…` (format picker) → `single_instance` messages `quick` / `choose` →
       `AppController.quick_convert` → one `gui/quick_convert.QuickConvertWindow` (queue, one
       file at a time on `start_worker`, problems listed, "Open in Universal Edit" for the rest,
       closes 5 s after success unless hovered; `add` after a finished round starts a new list;
       menus are per type, so `job_for` says "This video has no subtitles / sound to extract."
       via `ffmpeg.stream_summary` when the track is missing). Windows (`shell_integration`): the verb keeps
       its key name `UniversalEdit.Convert` (MUIVerb "Quick Convert") with
       `ExtendedSubCommandsKey` → `Software\Classes\UniversalEdit.QuickConvert.<key>\shell\NN_…`
       (first "Open in Universal Edit…" + `CommandFlags` 0x40 separator; MultiSelectModel Player
       on each item; nested groups = `<key>.NN`). Registry protocol gained `set_dword` /
       `values`. Linux `tools/linux_filemanagers.py`: Nautilus extension
       `packaging/linux/universal-edit-quick-convert.py` (python3-nautilus, Recommends; Nautilus
       3 + 4 APIs; reads `/usr/share/universal-edit/quick-convert.json` = `quick_table`), Dolphin
       service menus (`kio/servicemenus` only — KF5 ≥ 5.85 reads it too, a second copy in
       `kservices5` showed the menu twice; one per menu key; a MIME type keeps the first
       extension's menu so nobody gets two), Nemo = one action → `--quick-choose`, Thunar = per-user
       `~/.config/Thunar/uca.xml` actions in its "Quick Convert" `<submenu>` (other actions kept,
       an unreadable file is never overwritten), added by `app._sync_thunar` (installed build,
       rewritten after an update, QSettings `linux/thunar_quick_convert`) and Settings. Test the
       extension with a stand-in `gi` (tests/test_linux_filemanagers.py).
    3. ✅ File-type icons. `core/fileicons.py`: one icon per kind (`ICONS`: page + white Tabler
       symbol, no text; bolder lines ≤ 32 px) → `scripts/make_file_icons.py` →
       `packaging/fileicons/<kind>.ico` (checked in like icon.ico; bundled by the spec as
       `fileicons/`). Windows: ProgID per kind `UniversalEdit.View.<kind>` (DefaultIcon = its
       .ico) in OpenWithProgids / Capabilities; the old `UniversalEdit.View` stays registered so
       a default chosen before still opens (the user re-picks once to get the icons). Linux:
       the .deb puts the SVGs in hicolor `mimetypes/<type>.svg` (`mime_icons`), used where the
       theme has no icon of that exact name.
    4. ✅ Uninstall clean-up. Windows `shell_integration.reset_defaults` (run by
       `unregister_open_with`, not when re-registering): FileExts `UserChoice` /
       `UserChoiceLatest` pointing to us deleted, our OpenWithProgids / OpenWithList entries
       (MRUList fixed) removed; keys Windows keeps (UCPD-protected .pdf …) → `--unregister`
       exit code `STUCK_EXIT` 3 → the uninstaller's [Code] says so. It also asks (default No)
       to delete `%LOCALAPPDATA%\UniversalEdit` + QSettings. Linux `tools/linux_integration.py`:
       `set_default_viewer` (Settings switch, disabled with a note unless
       `desktop_entry_installed()` — a source / pip run has no universal-edit.desktop; `~/.config/mimeapps.list` [Default Applications],
       earlier choices saved to `universal-edit-defaults.json`), `restore_defaults` (ours out of
       [Default Applications] / [Added Associations], earlier ones back), and `run_cli` for
       `--register` / `--unregister` without a registry; the .deb's prerm runs
       `--unregister all --all-users` on remove (every home, owners kept).
    5. ✅ Update button. `tools/updater.py` (no Qt): `check_all` → `Report` (app = newest
       non-prerelease GitHub release newer than `__version__`, `UMC_UPDATE_URL` overrides; Windows
       asset `UniversalEdit-setup.exe`, Linux `universal-edit_*_amd64.deb`; tools = the app's own
       copies (`installer.private_tools`) with a newer `latest_version` — installed versions are
       recorded in `tools/versions.json` by every install_*, else asked with `--version`;
       `is_newer` compares only the parts the latest has and never guesses an unknown one;
       add-ons whose manifest is for another version; Linux `apt-get -s` dry run of
       `LINUX_TOOL_PACKAGES`). Windows: `download_app` (SHA-256 required) → `start_windows_update`
       = `cmd /s /c "start "" /wait setup /SILENT /CLOSEAPPLICATIONS & start "" app"` (one string:
       list quoting breaks cmd) and the app quits; with a new app version add-ons are left to the
       installer's components (an add-on only loads in its own version). Linux: one `pkexec sh -c`
       (`apt-get -o DPkg::Lock::Timeout=300`: update, always the release's checked .deb — an
       apt source may not exist yet — and `--only-upgrade` tools; the .deb is deleted after,
       `dpkg-query` must then show the new version), then the app restarts by itself
       (`RESTART_DELAY_MS`). A GitHub rate limit (403 / 429) is `installer.RateLimited`
       ("GitHub is busy … Try again after HH:MM", `Report.retry_after` → QSettings
       `updates/retry_after`; the daily check waits for it). GUI `gui/update_dialog.py`
       (`UpdateDialog`, `_Job` thread → signals),
       Settings "Check for updates…", `BackgroundCheck` once a day (installed builds;
       QSettings `updates/last_check`, saved when a check starts) → `MainWindow.show_update`
       ("Update available" pill).
       Until a release is published (roadmap 11) there is nothing to update to. Also fixed:
       `install_calibre` unpacked `latest_calibre()` into two names (it returns three), and a
       missing `}` in `style.qss` made Qt drop every rule after `PanelButton:hover`
       (`test_stylesheet_parses` now guards it).
    6. ✅ Owner's follow-ups (Nov 2026). Quick text edits in the viewer: `viewer/textedit.py`
       (`open_text` → `Opened` = `codeedit.textfile.TextFile` + a (size, mtime) stamp; files over
       `EDIT_LIMIT` 5 MB or not text → read-only preview; `save` = `textfile.encode` (same
       encoding / BOM / line endings, untouched bytes kept) + temp file + `os.replace`;
       `SaveProblem` in plain words). `ViewerWindow`: `TextView` editable, Save / Undo changes
       in the bottom bar while modified (Ctrl+S), "•" before the name; `_leave_ok` (Save / Don't
       save / Cancel through `ask`, which tests replace) runs before `show_file`, `navigate`,
       Back / Forward, Convert / Edit / Properties and closing. The viewer's Edit and the
       converter's Edit open every plain-text file (TXT too, unknown extensions too) in the code
       editor first; only Markdown goes to the document editor first (`CODE_FIRST_TOO`). Video:
       a `Playback` opens its file only after a view connected its picture output (`load`),
       and `switch_video_output` pauses around a switch — playing before the output was set
       showed a green frame on Windows.

    7. ✅ Archives in the viewer (owner, Nov 2026; desktop): view kind `ARCHIVE`, side-list group
       "Archives". Engine `tools/archive.py`: `entries` → `Contents` (ZIP / 7Z / TAR by their
       libraries, RAR by `parse_tv_listing` of `bsdtar -tv`; links left out), `extract(…, only,
       strip, unique)` (a folder name takes what's below it; 7Z / bsdtar unpack into a
       `.umc-extract-*` staging folder first), `rewrite` (ZIP / TAR copy untouched entries
       across with their headers — modes, links, empty folders kept; 7Z unpacks + `create`s and
       refuses when it holds links) into a hidden `.umc-tmp-*` file next to it, then
       `os.replace`; keeps the password. `PasswordNeeded` (py7zr reports a wrong password as
       LZMAError / CrcError, so with a password given those mean "wrong password"). Model `viewer/archive.py` (`Tree` with made-up folders,
       `files_to_add`, `keep_both`, `extract_here_folder`). Page `gui/viewer/archive_view.py`:
       jobs on a plain thread (`Job`, results through bound-method slots). Dragging out never
       waits inside the drag (Wayland refuses a drag whose press is stale): a press on the
       selection unpacks it ahead (`prepare_on_press`, ≤ `PREPARE_ON_PRESS` 256 MB, a `DragPrep`
       job) and `startDrag` offers it if ready (`request_drag`), else starts it and says "drag
       again" when ready; a password is asked only on a real drag attempt. A file inside is unpacked into the viewer's temp
       folder and shown with the normal views (`ViewerWindow._preview_inner`, `inner` = its name;
       Convert / Edit / Properties off, text read-only); Back / Up return to the list. Offscreen
       Qt can't drag: tests replace `EntryList.exec_drag` / call `dropEvent` — check a real drag
       on Windows and GNOME Wayland.
       Write jobs run on non-daemon threads and `shutdown` joins them (else quitting mid-save
       left the temp file); finished `Job`s stay in `_old_jobs` until their thread ends (the last
       reference to a QObject must not drop on the worker thread). `.tar.gz` gets no Open with:
       Explorer / MIME match the last suffix, and every plain `.gz` would be caught.
       Archives are registered for Open with (`fileicons` kind "archive", `archive.ico`) but
       never made the default: `linux_integration.viewer_types` leaves them out (owner).
       Permissions (owner's report, Nov 2026: a zip extracted on Linux lost its executable bit):
       `_keep_exec` gives ZIP (only Unix-made: `create_system` 3) and TAR files back their
       stored execute bits, only where the new file is readable (= the user's umask; reading
       the umask itself would change it for every thread); 7Z keeps py7zr's restored bits minus
       set-uid / set-gid / sticky (`_plain_mode`). Tests `test_archive.py` "executable_bit".

    8. ✅ Viewer round (owner, Dec 2026; spec `docs/specs/019-viewer-player-and-controls.md`).
       Qt stops a player at its end and blanks the picture, and a stopped player shows nothing
       when you seek: `Playback._on_frame` puts the last frame back whenever Qt blanks it, and
       `Playback.seek` pauses a stopped video first (always seek through it). Don't "rest" a video
       just before its end: where the sound outlasts the pictures that loops for ever.
       A dragged slider holds the player still (`begin_scrub` / `end_scrub`; buttons show
       `active()`). Without a sound device Qt never ends a song (`_finish_silent_song`).
       `step_frame` aims at the middle of the wanted frame (from the shown frame's `startTime`).
       Speed / repeat belong to the file, mute to the window; places left are kept in memory
       only (`_positions`). Letter shortcuts are per kind of file (`_own_shortcuts`: only one
       set enabled, else Qt calls them ambiguous). Full screen hides every bar
       (`_full_screen_changed`, from `changeEvent`), the controls after `HIDE_MS`; they take
       room from the picture because nothing can be drawn over QVideoWidget. `keep_awake.py` =
       ScreenSaver.Inhibit on its own D-Bus connection (closing it lets go: PySide can't send
       the uint cookie). Several files (`--view %F`) = `browse.Together`; Windows starts one
       copy per file, grouped within `VIEW_GROUP_SECONDS`. The viewer window is kept after
       closing: `closeEvent` must reset what it shows. Try playback with a sound device
       (PulseAudio null sink) as well as without: they behave differently.

## Handoff — read this first (for the next Claude account)

The converter (roadmap items 1–9) is done in both apps except the one parked item (9.15
LibreOffice-wasm). The owner hands the project over at this point; the next phase is the
**Editor** (item 10). Everything below is the agreed way of working.

### How the owner likes to work
- Plain, non-technical language in replies. One task at a time, then **stop and summarise**
  (what changed, what was verified, what's next) and list every file created/modified.
- Commits: on your worktree's branch, authored as `darkbepo`, imperative subject, **no co-author
  or session trailers**. Merge into `main` and push after each finished task (see "Start here"). Update the README's "What it can do" fold-out tables (right category) and the
  roadmap here in the same commit as the feature.
- New dependencies must be AGPL-3.0-compatible (MIT/BSD/Apache/MPL/LGPL/GPL-3/AGPL). Big external
  programs are never bundled: detect + "Install it for me" (signed MSI/NSIS or SHA-256-checked
  zip, private folder, test conversion) — see `tools/installer.py` (LibreOffice, Pandoc,
  Ghostscript, Calibre, LibreDWG).

### How every change is verified
1. `ruff check . && ruff format --check .`, `pytest` (desktop), and in `web/`: `npx tsc --noEmit`,
   `npm test`, `npm run e2e` (Playwright, real conversions; fixtures made in `e2e/global-setup.ts`,
   no binaries in git except the small, attributed samples in `tests/fixtures/`).
2. Add a step to `src/umc/selftest.py` for anything that adds a library or bundled file, then run
   "Build Windows executable" (Actions → Run workflow): it builds the .exe and runs `--self-test`
   inside it — that's how packaging mistakes (missing hidden imports/data files) are caught.
3. Pushing to `web/` deploys GitHub Pages and re-runs every browser test against the live site
   (`pages.yml`; one retry for network flakes only). Runs that never start are GitHub-side —
   re-run them.
4. One-click installers are only proven by the manual "Test one-click installers" workflow
   (`tests/test_installer_live.py`, real downloads on windows-latest) — run it after touching
   `tools/installer.py` (input "only" = a pytest -k filter, e.g. `ghostscript`). Status of the
   last runs (19 Nov 2026): LibreOffice, Pandoc, Calibre, LibreDWG ✅ (dwg2dxf writes handle 0,
   which ezdxf refuses: `cad.fix_zero_handles` renumbers them). Ghostscript: its NSIS
   installer can't run silently — `.onInit` begins with `SetSilent normal`, so `/S` is ignored and
   it waits on an invisible welcome page (19 Nov runs: nothing written, never exits). Since 24 Nov
   it isn't run at all: `tools/nsis.py` reads the files out of the signed installer (NSIS 3
   Unicode, solid LZMA; follows `SetOutPath` / `StrCpy` / `File` and keeps only what lands under
   `$INSTDIR`; checked byte for byte against 7-Zip on gs10060w64.exe), minus `doc/` and
   `examples/`, into a staging folder, `gswin64c --version` must run, else the bundled
   `vcredist_x64.exe` (Microsoft-signed) is run quietly once, then it replaces the old copy.
   No admin rights, registry or PATH changes. Tests build small installers (`tests/nsis_sample.py`).
   Live run 24 Nov 2026 (gs 10.06.0): ✅ unpacked and converted an EPS on windows-latest.
5. **Keep the Actions list short (owner's rule):** after your pushes have finished their runs (and
   you've read any failure logs you need), run `python scripts/prune_ci_runs.py` (dry run), then
   `python scripts/prune_ci_runs.py --yes`. It keeps the newest 3 runs of every workflow plus the
   newest successful "Build Windows executable" (its .exe download); never touches running ones.
   Deleted runs lose their logs and artifacts for good, so don't prune while you still need them.

### Next phase: the Editor (roadmap item 10) — proposed plan
Keep the converter untouched; the editor is a second mode of the same window and reuses the
converters for saving/exporting. Suggested order (most value first), one task per step:

1. ✅ (desktop) **Shell:** a "Convert | Edit" switch at the top of the window (keep it minimal); dropping a
   single image/video/document while in Edit mode opens the matching editor. Web: same switch in
   `web/src/ui/`. Add GUI tests (pytest-qt) and e2e tests from the start.
2. ✅ first version on desktop — see roadmap 10.2 for what's in and what's next.
   **Image editor** (Photoshop-light). Qt-free model in `src/umc/editor/image/` (layers as Pillow
   RGBA images or numpy arrays, a command/undo stack, selections as masks); Qt view in
   `src/umc/gui/editor/` (`QGraphicsView`, `QUndoStack`). Tools in this order: crop / resize /
   rotate / flip → brightness, contrast, saturation, hue, curves → brush, eraser, fill, shapes,
   text → rectangle / lasso / magic-wand selection → layers (add, reorder, opacity, blend modes)
   → filters (blur, sharpen, noise). Open via `imaging.open_image` (so RAW/PSD/HEIC work); save via
   the existing image converter so every format + option keeps working. Project file: layered
   PSD (Pillow can't write PSD; consider a ZIP of PNG layers + JSON, or OpenRaster `.ora`, an open
   standard GIMP/Krita read). Web: `web/src/editor/` on `OffscreenCanvas` in the worker, same
   command model; export through the existing converters.
3. ✅ (desktop, see roadmap 10.16) **Video timeline:** a model of tracks (video, images, audio, text) and clips (source, in/out,
   start, transitions, volume). Rendering = one FFmpeg `filter_complex` (trim/setpts, concat,
   overlay, xfade, amix, drawtext/ass) — reuse `converters/slideshow.py`, `video.py`,
   `subtitles.py`. Preview: thumbnails/filmstrip via FFmpeg; real playback needs
   `PySide6.QtMultimedia` — now bundled for the viewer (PySide6-Addons, LGPL, roadmap 10.10), so
   the timeline can reuse `gui/viewer/views.MediaView` — or play low-res proxy frames rendered by
   FFmpeg. Web: Mediabunny + WebCodecs for decoding/preview/export.
4. **Text / document editing** (✅ desktop first version, see roadmap 10.6; the website is next): rich-text editing of DOCX/ODT/MD/TXT/HTML (`QTextEdit` reads and
   writes HTML and Markdown; round-trip DOCX through Pandoc/LibreOffice via the document route
   planner). Web: a contenteditable/ProseMirror-style editor (MIT) + pandoc-wasm for import/export.

For each editor feature add rows to the README's fold-out tables (desktop / website columns) and a roadmap
line here, exactly like the converter features.

### Known gaps / ideas left open
- 9.15 LibreOffice-wasm (above). H.265 on the web depends on the visitor's hardware.
- Web: no EPS/PS, SVG → PDF, DWG, 7Z writing, archive encryption, TTF ↔ OTF, Kindle formats, PDF →
  Word with layout (all desktop-only, listed in the README table).
- Code signing for the .exe (owner's decision; SignPath.io is free for open source) — the real fix
  for antivirus false positives.
- Item 12 ideas: presets, batch queue, PWA/offline.

## Progress board and parallel sessions

Shared with other AI tools in `AGENTS.md`:

@AGENTS.md
