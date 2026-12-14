# Tesla Footage Dashboard

Review Tesla dashcam and Sentry clips, play four cameras in sync and save originals to a local library. This independent project is unaffiliated with Tesla, Inc.

## Download the beta

| Your computer | Download | Start |
|---|---|---|
| Windows 10 or 11, x64 | [**Windows EXE**](https://github.com/Mechakoush/tesla-footage-dashboard/raw/8cdcb064ce9f429a8f061ebf8e0ac8b05403266e/Tesla-Footage-Windows-x64.exe) | Save the file on your PC and double-click it. |
| Mac with Apple silicon, M series | [**Mac M-series ZIP**](https://github.com/Mechakoush/tesla-footage-dashboard/raw/8cdcb064ce9f429a8f061ebf8e0ac8b05403266e/Tesla-Footage-Mac-Apple-Silicon.zip) | Unzip, drag **Tesla Footage** to Applications and open it. |
| Mac with Intel | [**Mac Intel ZIP**](https://github.com/Mechakoush/tesla-footage-dashboard/raw/8cdcb064ce9f429a8f061ebf8e0ac8b05403266e/Tesla-Footage-Mac-Intel.zip) | Unzip and drag the app to Applications. |

[SHA-256 checksums](https://github.com/Mechakoush/tesla-footage-dashboard/blob/8cdcb064ce9f429a8f061ebf8e0ac8b05403266e/SHA256SUMS) · [Installation and troubleshooting](https://github.com/Mechakoush/tesla-footage-dashboard#run-on-windows)

Mac requires macOS 12 or newer. Check **Apple menu → About This Mac** to identify your chip. The app includes Python. Install [FFmpeg](https://ffmpeg.org/download.html) separately for merged videos and exports.

**Beta 1.0.2** is unsigned and the Mac apps are unnotarized. Your operating system may display a warning. Test with copies first. Native Windows, Mac and physical USB drive testing is pending.

**Upgrading on Windows?** Earlier versions stored imports beside the EXE. The new default is `Videos\Tesla Footage` in your user folder. Existing files stay where they are. [Open an older library](https://github.com/Mechakoush/tesla-footage-dashboard#open-an-older-library).

**Before removing footage** choose **Tesla USB → Check saved copy** or **Save & delete…**. Review the saved footage. Verified removal compares every original again and requires a separate physical drive. **Delete shown…** and direct USB deletion permanently discard selected footage without a backup check.

The app serves footage on `127.0.0.1`. Playback and imports work offline. The optional street map requests tiles from Esri for the area you view.

---

## Features

### Library
- Search by date, place, event type, or notes. The event list loads summaries and fetches clip and photo details when you open an event.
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
- **Tesla USB** lets you choose one drive. **Delete shown…** permanently discards the recordings shown for that date on the selected drive. The confirmation gives a count of excluded events. Imports and exports block deletion of files they are using.
- Library deletions go to **Trash** on macOS or the **Recycle Bin** on Windows.
- Files on the Tesla USB are deleted **permanently** after confirmation.

### Tesla USB
- **Live detection:** a banner appears as soon as a Tesla drive with a top-level `TeslaCam` folder is plugged in. Use **Eject** after all jobs finish. If Windows cannot confirm the device or refuses removal, use **Safely Remove Hardware** and wait for confirmation before unplugging.
- **Map of every Saved/Sentry event,** read from each event's `event.json`. It has filters and a list grouped by day. The scroll position, map view and filters are kept when the list refreshes.
- **Save to library** copies an event from the drive. **Save & delete…** saves it, then opens a byte-for-byte check. You can view the saved event or confirm deletion from the Tesla USB.
- **Check saved copy** repeats verification for an existing import, including after a restart or a drive-letter change. If you imported a folder manually, use **Check an existing library copy** to select it. **Delete from Tesla USB…** compares the files again after confirmation. Missing or changed originals block verified deletion. The app must also confirm that the two copies are on separate physical drives. Use a local drive if a network or virtual volume cannot be identified. The separate **Delete shown…** action skips verification. Verification shows progress and an estimated time remaining. Refresh clears the previous check result.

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
- and/or a 2×2 4-camera video, encoded using VideoToolbox on Mac or NVENC on Windows, with a libx264 CPU fallback.

The grid starts each segment at its clip timestamp, padding missing or short views with black. Unrecorded gaps between clips are skipped. Per-camera files contain the available footage for each camera. Mark a continuous range in the player to preselect it for export.

**Activity** shows import progress and queued, running, or completed exports. One export runs at a time.

Exports go to the event's own `Merged videos` folder.

---

## Library layout

```
<Library>\                                  e.g. D:\Videos\Tesla Footage
  2026\
    2026-06 June\
      2026-06-17 2132 Honk - ON-401 E - cut me off\     <date time reason - place - comment>
        Original clips\                     clips from the car, untouched (+ event.json, thumb.png)
        Merged videos\                      "<event> - 4 cameras.mp4", "<event> - front.mp4", ...
        Notes.txt                           comment, event, import date, source
```

- Windows defaults to `%USERPROFILE%\Videos\Tesla Footage`. Mac defaults to `~/Movies/Tesla Footage`. The `TESLA_FOOTAGE_LIBRARY` environment variable overrides either default.
- Year and month folders group events. The library recognizes Tesla clip names, merged exports and folders marked by an import. New imports include a small `.tesla-footage-event` marker.
- Folders beginning with a dot or underscore are ignored. Select individual files if a mixed folder has no **Delete event** button.
- **Clips** are recognised by Tesla's naming (`YYYY-MM-DD_HH-MM-SS-front.mp4`, and so on). Merged videos by `<name> - 4 cameras|front|back|left_repeater|right_repeater.mp4`.

---

## Run on macOS

Choose the Apple silicon (`aarch64`) or Intel (`x86_64`) ZIP for macOS 12 or later. Unzip it, drag **Tesla Footage.app** to Applications and open it. The app includes Python and opens your default browser. Look in **Apple menu → About This Mac** for the chip type. These development builds do not have Developer ID signing or Apple notarization. If Gatekeeper blocks a build you trust, review it in **System Settings → Privacy & Security** after the first launch attempt.

Plug in a mounted drive containing `TeslaCam`, or use **Import → Import a folder** for footage stored elsewhere. The app stores footage in `~/Movies/Tesla Footage` and writes its log and thumbnail cache under `~/Library/Application Support/Tesla Footage`. Finder may ask for access to removable volumes. On macOS, library deletions use Trash and **Open folder** uses Finder. The app permanently deletes USB footage only after confirmation.

For merged videos and exports, install FFmpeg with `brew install ffmpeg`, then refresh the dashboard. Both Homebrew install locations are recognized. Original footage import, playback and photo thumbnails work without FFmpeg.

## Run on Windows

Double-click **Tesla-Footage-Windows-x64.exe**. Keep it in a writable folder on your PC. The app stores its log, thumbnails and session file under `_dashboard` beside the EXE. It opens in its own app window (Chrome or Edge in app mode). Launching it again while it's running just opens another window.

- **Quitting:** it quits by itself about 2 minutes after the last window is closed, unless an import or export is still running.
- **Updates:** a newer build started while an older one is running asks the old one to quit and takes over. Open windows reload onto the new version within a few seconds, unless a video is playing.
- **No console windows:** background work (eject, delete, ffmpeg) never pops one up.

### Open an older library

Close the app and allow about two minutes for it to exit. If your earlier imports are beside the EXE, create a Windows shortcut to the new EXE, open **Properties** and append ` --use-existing-library` after the closing quote in **Target**. Use that shortcut to start the app. Only use this setting in a dedicated footage folder.

For other library locations, launch from PowerShell with your actual folder path.

```powershell
$env:TESLA_FOOTAGE_LIBRARY = 'D:\Videos\Tesla Footage'
.\Tesla-Footage-Windows-x64.exe
```

If an older event has no Tesla clip names, use **Import a folder** to copy that event into the new library. The app leaves the old folder in place.

### Run from source (Python 3.9+)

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

## App icon

The header and browser tab use `ui/road.svg`. After changing it, run `python3 build_icons.py` with Inkscape on your PATH to regenerate the Windows ICO and Mac ICNS files. Both files are included in the repo so normal builds need no icon tools.

## Build the Mac app

Use Python 3.12+ for packaging. On macOS, install the Xcode Command Line Tools and run `python3 build_mac.py`. On Linux, install `ziglang==0.13.0` in a build virtual environment and run the same command with that interpreter. The builder downloads SHA-256-pinned Apple silicon and Intel CPython runtimes, compiles each Finder launcher, and writes both archives to `.build/mac/`. Use `--arch aarch64` or `--arch x86_64` for a single build.

## Test

Run `python3 -m unittest discover -s tests -v` with Python 3.12+. For the browser smoke test, install Playwright, Chromium and FFmpeg with ffprobe, then run `python3 tests/browser_smoke.py`. Set `CHROMIUM` to a browser executable if needed. The smoke test creates a temporary footage library and checks import integrity, playback, export and layout. Run `python3 tests/usb_smoke.py` to test saved-copy verification, remounting the simulated drive, and verified USB deletion.

## Build the Windows exe

```
python -m venv .build\venv
.build\venv\Scripts\python -m pip install pyinstaller pillow
.build\venv\Scripts\python build_exe.py
```

This writes `Tesla Footage.exe` into the library folder. Rebuild after changing the server, HTML or UI assets.
- Each build carries a build id, which is how the version handoff works.
- If the app is open while you build, the old exe is renamed to `Tesla Footage.exe.old`.
- Pillow is bundled for photo thumbnails. Without it, thumbnails fall back to ffmpeg, and then to the original photo.

**ffmpeg** is needed for merging and exports. Install it into `_dashboard\bin\ffmpeg` (for example `winget install Gyan.FFmpeg --location <that folder>`) or have it on PATH.

---

## Safety

- **API token** — Requests that change data require a per-run token. The server listens on the local loopback interface.
- **Reading:** files can only be read from the library, Tesla USB drives with a top-level `TeslaCam` folder and folders you chose to import.
- **Deleting:** only inside the library or on a Tesla USB. Never the dashboard itself or a drive root. Local deletes use Trash or the Windows Recycle Bin.
- **Writing:** imports and exports are only written inside the library.
- **Import never changes or removes anything on the source.**

## Troubleshooting

- **The app looks out of date:** close every app window and start the exe again. Or wait a few seconds, since open windows reload onto a new build by themselves.
- **"Port in use":** another copy is running. The new launch takes over automatically. If it can't, see `dashboard.log`.
- **Merging/export does nothing:** check that ffmpeg is in `_dashboard\bin\ffmpeg` or on PATH.
- **Photos show wrong or stale:** delete `_dashboard\.thumbs`. It's rebuilt as needed.


## License

[MIT](LICENSE) for this project. Bundled software keeps its own license, including [Leaflet](ui/leaflet/LICENSE), Python and Pillow. Windows builds also include PyInstaller runtime notices. FFmpeg is installed separately.
