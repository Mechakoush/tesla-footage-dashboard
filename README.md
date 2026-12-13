# Tesla Footage Dashboard

A small local app for reviewing Tesla dashcam / Sentry footage on Windows: browse a footage library, watch all cameras in sync, delete redundant clips, and import new events from the Tesla USB drive or any folder (including a NAS).

Everything runs on your own PC. The server only listens on `127.0.0.1`, and no footage leaves the machine.

## Features

- **Library**: every folder in the library is one event, showing its clips, photos, other videos and files.
- **4-camera player**: front, rear, left and right play in sync, continue across 1-minute clips, and jump to the moment of the event. Speeds 0.25×–16×.
- **Delete**: remove a single 1-minute clip, a photo, or a whole event. Files on the PC go to the **Recycle Bin**. Files on the Tesla USB are deleted permanently, because USB drives have no Recycle Bin.
- **Tesla USB tab**: a map of every Saved/Sentry event (from each event's `event.json`), with Watch, Import and Delete buttons.
- **Import**: copy any folder (for example `\\NAS\share\...`) or a USB event into the library, with progress shown.

## Layout

```
<Library>\                      e.g. D:\Videos\Tesla Footage
  Open Tesla Dashboard.cmd      double-click to start
  _dashboard\                   this repo
    server.py                   Python standard library only, no installs needed
    index.html                  the page
  2026-06-17 Incident ...\      one folder per event
  2023-05-27 Major crash\
```

The library is the folder that contains `_dashboard`. Folders starting with `_` or `.` are ignored.

## Run

Requires Python 3.9+ (standard library only).

```
python server.py            # opens http://127.0.0.1:8765
python server.py --no-browser
```

Or double-click `Open Tesla Dashboard.cmd` in the library folder.

## Safety

- The API requires a per-run token embedded in the page, so other websites can't call it.
- Files can only be read from the library, Tesla USB drives (`?:\TeslaCam`) and folders you chose to import.
- Files can only be deleted inside the library or on a Tesla USB, never the dashboard itself or a drive root.
