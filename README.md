# YT Downloader

Compact Windows desktop app for browsing YouTube and downloading videos, movies, songs, and full playlists with thumbnails.

## Features

- **Embedded YouTube Browser:** Click `Browse YT` to open a real YouTube window (Edge WebView2) where you can search, browse, and sign in. Navigating to any video or playlist automatically syncs its URL and preview card.
- **Preview Cards:** Displays thumbnail, title, channel, duration, description snippet, `Open` button, and a scrollable track list for playlists.
- **Dynamic Formats & Qualities:** Fetches real available resolutions for the selected video (`2160p`, `1440p`, `1080p`, `720p`, `480p`, etc.) plus `Video MP4`, `Video Max`, and `MP3` (`Max (320k)`, `192k`, `128k`).
- **Real Download Progress:** Shows percentage, downloaded/total MiB, speed, and ETA.
- **Thumbnails Included:** Saves `.jpg` thumbnails alongside downloaded media in your chosen folder (playlists are grouped into subfolders).
- **Portable Storage:** Stores `settings.json` and `.browser_data/` next to the app instead of `C:` AppData.

## Run from Source

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## Build Standalone EXE

```powershell
.\.venv\Scripts\pyinstaller.exe --noconfirm --onefile --windowed --name YTDownloader --icon assets\app.ico --add-data "assets\app.ico;assets" --collect-all yt_dlp --collect-all webview main.py
```
