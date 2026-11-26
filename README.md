# YT Downloader

Compact Windows desktop app for downloading YouTube videos, movies, songs, and full playlists at maximum quality with thumbnails.

## Features

- **Preview Cards:** Paste any video or playlist URL to view thumbnail, title, channel, duration, and playlist track list before downloading.
- **Browse YouTube:** Built-in YouTube search tab with thumbnail cards and one-click Select or Download.
- **Format & Quality Dropdowns:**
  - `Video MP4` (`Max`, `2160p`, `1440p`, `1080p`, `720p`, `480p`)
  - `Video Max` (best native container/resolution)
  - `MP3` (`Max (320k)`, `192k`, `128k`)
- **Thumbnails Included:** Saves `.jpg` thumbnails alongside downloaded media in your chosen folder (playlists are grouped into subfolders).
- **Portable Storage:** Stores `settings.json` next to the app instead of `C:` AppData.

## Run from Source

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## Build Standalone EXE

```powershell
.\.venv\Scripts\pyinstaller.exe --noconfirm --onefile --windowed --name YTDownloader --icon assets\app.ico --add-data "assets\app.ico;assets" --collect-all yt_dlp main.py
```
