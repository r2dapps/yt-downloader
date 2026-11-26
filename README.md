# YT Downloader

Compact Windows desktop app for browsing YouTube ad-free, previewing videos/playlists, downloading at maximum quality with thumbnails, and playing downloaded tracks offline.

## Features

- **Embedded YouTube Browser (`Browse YT`):** Real Edge WebView2 YouTube window where you can search, browse, and sign in (session stored locally in `.browser_data/`). Includes a floating bar with **Select**, **Download**, **Dark/Light** theme switch, and automatic ad-skipping.
- **Smart Single vs. Playlist Choice:** Links containing both a video and a playlist (`watch?v=...&list=...`) show a **This Song Only** vs. **Playlist (`N`)** toggle plus multi-select track picking (`All` / `Clear`).
- **Preview Cards & Dynamic Formats:** Displays thumbnail, title, channel, duration, description snippet, `Open` button, and real available resolutions (`2160p`, `1440p`, `1080p`, etc.) for `Video MP4`, `Video Max`, and `MP3` (`Max (320k)`, `192k`, `128k`).
- **Real Progress Bar:** Shows percentage, downloaded/total MiB, speed, and ETA.
- **Offline Ad-Free Player (`Player` tab):** Scans your download folder and plays downloaded `.mp3` tracks with album art (`Prev`, `Play`, `Pause`, `Stop`, `Next`) or opens downloaded videos.
- **Portable Storage:** Stores `settings.json` and `.browser_data/` next to the app instead of `C:` AppData.

## Run from Source

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## Build Standalone EXE

```powershell
.\.venv\Scripts\pyinstaller.exe --noconfirm --onefile --windowed --name YTDownloader-v1 --icon assets\app.ico --add-data "assets\app.ico;assets" --collect-all yt_dlp --collect-all webview main.py
```

## QA Test Results

Run the automated QA suite:

```powershell
.\.venv\Scripts\python.exe .\qa\test_all.py
```

Latest verified output ([qa/results.txt](qa/results.txt)):

```text
=== QA START ===
[PASS] 1. SettingsStore save/load
[PASS] 2. Single video metadata & formats (9 resolutions)
[PASS] 3. Playlist detection (42 items, titles & thumbnails verified)
[PASS] 4. Progress bar calc:  50.0%  |  5.0 MiB / 10.0 MiB  |  2.5MiB/s  |  ETA 00:02 | frag=25.0%
[PASS] 5. Browser URL filter + Select/Download/Theme/AdSkip JS
[PASS] 6. NativeAudioPlayer: played=True status=playing paused=True
[PASS] 7. UI rendered & 3 neutral reference screenshots saved to qa/screenshots/
=== QA ALL PASSED ===
```

### Screenshots

| Single Video Preview | Playlist & Track Picker | Offline Ad-Free Player |
|---|---|---|
| ![Single Video](qa/screenshots/v1_single.png) | ![Playlist](qa/screenshots/v1_playlist.png) | ![Player](qa/screenshots/v1_player.png) |

## Disclaimer & License

This project is provided strictly for **educational and personal purposes only**. See [LICENSE](LICENSE). The authors are not responsible for any unauthorized downloading or redistribution of third-party content.
