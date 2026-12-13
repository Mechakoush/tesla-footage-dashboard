# Tesla Footage Dashboard

A small local app for reviewing Tesla dashcam / Sentry footage on Windows: browse a footage library, watch all cameras in sync, delete redundant clips, export continuous videos, and import new events from the Tesla USB drive or any folder (including a NAS).

Everything runs on your own PC. The server only listens on `127.0.0.1`, and no footage leaves the machine.

## Features

- **Library**: every folder in the library is one event, showing its clips, photos, other videos and files.
- **Seamless 4-camera player**: front, rear, left and right play in sync. The next 1-minute clip is preloaded, so playback runs across clips without a blank. The timeline covers the whole event, showing recorded clips, gaps and event markers. Speeds 0.25×–16×.
- **Export**: join a range of clips into one video per camera (lossless) and/or a 4-camera grid video (NVIDIA NVENC, with CPU fallback). Saved in the event's `Exports` folder.
- **Delete**: remove a single 1-minute clip, a photo, or a whole event. Files on the PC go to the **Recycle Bin**. Files on the Tesla USB are deleted permanently, because USB drives have no Recycle Bin.
- **Tesla USB tab**: a map of every Saved/Sentry event (from each event's `event.json`), with Watch, Import and Delete buttons.
- **Import**: copy any folder (for example `\\NAS\share\...`) or a USB event into the library, with progress shown.

## Layout

```
<Library>\                      e.g. D:\Videos\Tesla Footage
  Tesla Footage.exe             double-click to start (built from this repo)
  Open Tesla Dashboard.cmd      starts the exe, or the Python source if there is no exe
  _dashboard\                   this repo
    server.py                   the app (Python standard library only)
    index.html                  the page
    build_exe.py                builds Tesla Footage.exe
    bin\ffmpeg\...              ffmpeg for exports (not in git)
  2026-06-17 Incident ...\      one folder per event
  2023-05-27 Major crash\
```

The library is the folder that contains `_dashboard` (or the folder the exe is in). Folders starting with `_` or `.` are ignored.

## Run

Double-click **Tesla Footage.exe**. It opens in its own app window (Chrome or Edge in app mode). Launching it again while it is running just opens another window. It quits by itself about 2 minutes after the last window is closed, unless an import or export is still running. Its log is `_dashboard\dashboard.log`.

From source (Python 3.9+):

```
python server.py                # opens the app window
python server.py --no-browser
python server.py --auto-exit    # quit when no window is open, like the exe
```

## Build the exe

```
python -m venv .build\venv
.build\venv\Scripts\python -m pip install pyinstaller pillow
.build\venv\Scripts\python build_exe.py
```

This writes `Tesla Footage.exe` into the library folder. Rebuild after changing `server.py` or `index.html`.

Exports need ffmpeg: install it into `_dashboard\bin\ffmpeg` (for example `winget install Gyan.FFmpeg --location <that folder>`) or have it on PATH.

## Safety

- The API requires a per-run token embedded in the page, so other websites can't call it.
- Files can only be read from the library, Tesla USB drives (`?:\TeslaCam`) and folders you chose to import.
- Files can only be deleted inside the library or on a Tesla USB, never the dashboard itself or a drive root.
- Exports can only be written inside the library.
