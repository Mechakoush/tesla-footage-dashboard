# Tesla Footage Dashboard

A small local Windows app for reviewing Tesla dashcam and Sentry footage. You can:

- browse an organized footage library;
- watch all four cameras in sync, seamlessly across clips;
- delete what you don't need;
- export continuous videos;
- import events from the Tesla USB drive or any folder (a NAS too), with an optional comment.

Everything runs on your own PC. The server only listens on `127.0.0.1`, and no footage leaves the machine.

---

## Features

### Library (D:)
- **Organized by date.** Events live in `Year\YYYY-MM Month\<event>` folders. The list is grouped by month ("June 2026 · 3 events").
- **Event detail.** It shows:
  - the event's Tesla info (reason, time, place, map);
  - its 1-minute clips;
  - **Merged videos**;
  - photos and other files.
- **Comments.** A comment saved at import shows as 💬 under the event name.
- **Merged videos.** These are grouped into sets (*All 4 cameras*, *Front*, *Rear*, *Left side*, *Right side*). Each set is shown as tiles with a thumbnail, length and size.
  - Click a tile to open the **in-app viewer**.
  - Switching camera (tabs, or keys `1`–`5`) keeps the same moment.
- **Photos.** These load as small cached thumbnails, so large photo sets scroll smoothly. Click one to open the full-size original.

### Seamless 4-camera player
- Front, rear, left and right play in sync.
- The next 1-minute clip is preloaded, so playback runs across clips without a blank.
- The timeline covers the whole event, showing recorded clips, gaps and red event markers.
- Speeds run from 0.25× to 16×.
- It opens full screen, or as a **floating window** over the map. Drag the floating window anywhere; it snaps to the corners or the middle.

### Delete
- Delete a single clip, a photo, a video or a whole event.
- **Several clips at once:**
  - In the event's clip table: tick boxes, click rows, or Shift-click a range. Then use **Delete selected**.
  - In the player: **⟦ Mark start** / **Mark end ⟧** (keys `I` / `O`), or Ctrl/Shift-click timeline bars. Then use **Delete selected** (or the `Delete` key).
- **Tesla USB:** delete a whole event, or a **whole day** with 🗑 *Delete day*.
- Files on the PC go to the **Recycle Bin**. Restoring a file puts it back in its folder.
- Files on the Tesla USB are deleted **permanently**, because USB drives have no Recycle Bin. Every delete asks first.

### Tesla USB
- **Live detection:** a banner appears as soon as a Tesla drive (`?:\TeslaCam`) is plugged in. There's a ⏏ **Eject** button too.
- **Map of every Saved/Sentry event,** read from each event's `event.json`. It has filters and a list grouped by day. The scroll position, map view and filters are kept when the list refreshes.
- **⤓ Import on each event.** This opens the import dialog. The button then shows *Copying %*, *Merging %* and finally *✓ On PC*.

### Import
The dialog asks for:
- an **optional comment**, which is added to the end of the folder name and saved in `Notes.txt`;
- what to make:
  - **Original clips:** always. An exact byte-for-byte copy, with timestamps kept. The drive is not changed.
  - **All 4 cameras merged** into one video: on by default.
  - **One joined video per camera:** lossless.

The **Import** tab also copies any folder (for example `\\NAS\share\...`) into the library.

### Export
From the player you can join a range of clips into:
- one video per camera, losslessly (`-c copy`);
- and/or a 2×2 4-camera video, encoded on an NVIDIA GPU (NVENC) or on the CPU (libx264).

Exports go to the event's own `Merged videos` folder.

---

## Library layout

```
<Library>\                                  e.g. D:\Videos\Tesla Footage
  Tesla Footage.exe                         double-click to start (built from this repo)
  Open Tesla Dashboard.cmd                  starts the exe, or the Python source if there is no exe
  2026\
    2026-06 June\
      2026-06-17 2132 Honk - ON-401 E - cut me off\     <date time reason - place - comment>
        Original clips\                     clips from the car, untouched (+ event.json, thumb.png)
        Merged videos\                      "<event> - 4 cameras.mp4", "<event> - front.mp4", ...
        Notes.txt                           comment, event, import date, source
  _dashboard\                               this repo
    server.py                               the app (Python standard library; Pillow optional)
    index.html                              the page
    build_exe.py                            builds Tesla Footage.exe
    bin\ffmpeg\...                          ffmpeg for merging/exports            (not in git)
    .thumbs\                                photo thumbnail cache, safe to delete (not in git)
    dashboard.log                           log when run as the exe             (not in git)
```

- **The library** is the folder that contains `_dashboard`, or the folder the exe is in.
- **Folder rules:**
  - Folders starting with `_` or `.` are ignored.
  - A 4-digit folder is a year, and `YYYY-MM ...` is a month.
  - Any other folder is an event, so older flat folders still work.
- **Clips** are recognised by Tesla's naming (`YYYY-MM-DD_HH-MM-SS-front.mp4`, and so on). Merged videos by `<name> - 4 cameras|front|back|left_repeater|right_repeater.mp4`.

---

## Run

Double-click **Tesla Footage.exe**. It opens in its own app window (Chrome or Edge in app mode). Launching it again while it's running just opens another window.

- **Quitting:** it quits by itself about 2 minutes after the last window is closed, unless an import or export is still running.
- **Updates:** a newer build started while an older one is running asks the old one to quit and takes over. Open windows reload onto the new version within a few seconds, unless a video is playing.
- **No console windows:** background work (eject, delete, ffmpeg) never pops one up.

From source (Python 3.9+):

```
python server.py                  # opens the app window
python server.py --no-browser     # server only, at http://127.0.0.1:8765
python server.py --port 8766      # another port, e.g. to test next to the running exe
python server.py --auto-exit      # quit when no window is open, like the exe
```

### Keyboard shortcuts

| Where | Keys |
|---|---|
| 4-camera player | `Space` play/pause · `←`/`→` 5 s · `↑`/`↓` previous/next clip · `I`/`O` mark start/end · `Delete` delete selected · `Esc` close |
| Merged-video viewer | `1`–`5` switch camera (same moment) · `Space` · `←`/`→` 5 s · `Esc` |
| Import dialog | `Enter` import · `Esc` cancel |

---

## Build the exe

```
python -m venv .build\venv
.build\venv\Scripts\python -m pip install pyinstaller pillow
.build\venv\Scripts\python build_exe.py
```

This writes `Tesla Footage.exe` into the library folder. Rebuild after changing `server.py` or `index.html`.
- Each build carries a build id, which is how the version handoff works.
- If the app is open while you build, the old exe is renamed to `Tesla Footage.exe.old`.
- Pillow is bundled for photo thumbnails. Without it, thumbnails fall back to ffmpeg, and then to the original photo.

**ffmpeg** is needed for merging and exports. Install it into `_dashboard\bin\ffmpeg` (for example `winget install Gyan.FFmpeg --location <that folder>`) or have it on PATH.

---

## Safety

- **API token:** the API needs a per-run token embedded in the page, so other websites can't call it.
- **Reading:** files can only be read from the library, Tesla USB drives (`?:\TeslaCam`) and folders you chose to import.
- **Deleting:** only inside the library or on a Tesla USB. Never the dashboard itself or a drive root. PC deletes use the Windows Recycle Bin.
- **Writing:** imports and exports are only written inside the library.
- **Import never changes or removes anything on the source.**

## Troubleshooting

- **The app looks out of date:** close every app window and start the exe again. Or wait a few seconds, since open windows reload onto a new build by themselves.
- **"Port in use":** another copy is running. The new launch takes over automatically. If it can't, see `dashboard.log`.
- **Merging/export does nothing:** check that ffmpeg is in `_dashboard\bin\ffmpeg` or on PATH.
- **Photos show wrong or stale:** delete `_dashboard\.thumbs`. It's rebuilt as needed.
