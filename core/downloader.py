from __future__ import annotations

import sys
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal

import imageio_ffmpeg
import yt_dlp

MediaFormat = Literal["mp4", "best_video", "mp3"]

VIDEO_QUALITIES: tuple[str, ...] = ("Max", "2160p", "1440p", "1080p", "720p", "480p")
AUDIO_QUALITIES: tuple[str, ...] = ("Max (320k)", "192k", "128k")


@dataclass(frozen=True)
class DownloadProgress:
    """Normalized progress snapshot emitted during a download."""

    status: Literal["downloading", "processing", "done", "error"]
    percent: float
    detail: str
    title: str = ""


@dataclass(frozen=True)
class MediaEntry:
    """Metadata for a single video or search result."""

    title: str
    url: str
    channel: str = ""
    duration_str: str = ""
    thumbnail_url: str = ""


@dataclass(frozen=True)
class MediaInfo:
    """Preview metadata for a video or playlist URL."""

    title: str
    url: str
    channel: str
    duration_str: str
    thumbnail_url: str
    is_playlist: bool
    entries: list[MediaEntry] = field(default_factory=list)


def format_duration(seconds: int | float | None) -> str:
    """Format seconds as H:MM:SS or M:SS."""
    if not seconds:
        return ""
    total = int(seconds)
    hrs, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def _pick_thumbnail_url(info: dict) -> str:
    thumb = info.get("thumbnail") or ""
    if thumb:
        return str(thumb)
    thumbs = info.get("thumbnails") or []
    if thumbs:
        last = thumbs[-1]
        if isinstance(last, dict):
            return str(last.get("url") or "")
    vid = info.get("id") or ""
    if vid and len(str(vid)) == 11:
        return f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
    return ""


def fetch_thumbnail_bytes(url: str, timeout: float = 8.0) -> bytes | None:
    """Fetch thumbnail image bytes for preview rendering."""
    if not url:
        return None
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except Exception:
        return None


def fetch_media_info(url: str) -> MediaInfo:
    """Extract video or playlist metadata without downloading."""
    clean_url = url.strip()
    if not clean_url:
        raise ValueError("URL is empty")

    opts = {
        "extract_flat": "in_playlist",
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(clean_url, download=False)

    if not info:
        raise ValueError("Could not read metadata")

    raw_entries = list(info.get("entries") or [])
    is_playlist = bool(raw_entries) or info.get("_type") == "playlist"

    entries: list[MediaEntry] = []
    for item in raw_entries:
        if not isinstance(item, dict):
            continue
        vid_id = item.get("id") or ""
        entry_url = item.get("url") or item.get("webpage_url") or ""
        if entry_url and not str(entry_url).startswith("http") and vid_id:
            entry_url = f"https://www.youtube.com/watch?v={vid_id}"
        elif not entry_url and vid_id:
            entry_url = f"https://www.youtube.com/watch?v={vid_id}"
        entries.append(
            MediaEntry(
                title=str(item.get("title") or "Untitled"),
                url=str(entry_url or clean_url),
                channel=str(item.get("channel") or item.get("uploader") or ""),
                duration_str=format_duration(item.get("duration")),
                thumbnail_url=_pick_thumbnail_url(item),
            )
        )

    thumb_url = _pick_thumbnail_url(info)
    if not thumb_url and entries:
        thumb_url = entries[0].thumbnail_url

    return MediaInfo(
        title=str(info.get("title") or "Untitled"),
        url=str(info.get("webpage_url") or clean_url),
        channel=str(info.get("channel") or info.get("uploader") or ""),
        duration_str=format_duration(info.get("duration")),
        thumbnail_url=thumb_url,
        is_playlist=is_playlist,
        entries=entries,
    )


def search_youtube(query: str, limit: int = 12) -> list[MediaEntry]:
    """Search YouTube via yt-dlp without API keys."""
    clean_query = query.strip()
    if not clean_query:
        return []

    opts = {
        "extract_flat": True,
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{limit}:{clean_query}", download=False)

    results: list[MediaEntry] = []
    for item in (info or {}).get("entries") or []:
        if not isinstance(item, dict):
            continue
        vid_id = item.get("id") or ""
        entry_url = item.get("url") or item.get("webpage_url") or ""
        if entry_url and not str(entry_url).startswith("http") and vid_id:
            entry_url = f"https://www.youtube.com/watch?v={vid_id}"
        elif not entry_url and vid_id:
            entry_url = f"https://www.youtube.com/watch?v={vid_id}"
        results.append(
            MediaEntry(
                title=str(item.get("title") or "Untitled"),
                url=str(entry_url),
                channel=str(item.get("channel") or item.get("uploader") or ""),
                duration_str=format_duration(item.get("duration")),
                thumbnail_url=_pick_thumbnail_url(item),
            )
        )
    return results


def resolve_ffmpeg_path() -> str:
    """Locate ffmpeg binary from PyInstaller bundle or imageio-ffmpeg."""
    if getattr(sys, "frozen", False):
        bundle_dir = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        bundled_ffmpeg = bundle_dir / "ffmpeg.exe"
        if bundled_ffmpeg.exists():
            return str(bundled_ffmpeg)
    return imageio_ffmpeg.get_ffmpeg_exe()


def _height_from_quality(quality: str) -> int | None:
    digits = "".join(ch for ch in quality if ch.isdigit())
    return int(digits) if digits else None


def build_ydl_options(
    output_dir: Path,
    media_format: MediaFormat,
    quality: str,
    progress_callback: Callable[[DownloadProgress], None],
    cancel_check: Callable[[], bool] | None = None,
) -> dict:
    """Build yt-dlp options for selected format, quality, and thumbnail."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_path = resolve_ffmpeg_path()
    outtmpl = str(output_dir / "%(playlist_title&{}|.)s" / "%(title)s.%(ext)s")

    def _hook(data: dict) -> None:
        if cancel_check and cancel_check():
            raise yt_dlp.utils.DownloadCancelled("Cancelled by user")

        status = data.get("status", "")
        info = data.get("info_dict") or {}
        title = info.get("title") or Path(data.get("filename", "")).stem

        if status == "downloading":
            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            downloaded = data.get("downloaded_bytes") or 0
            pct = (downloaded / total * 100.0) if total > 0 else 0.0
            speed = data.get("_speed_str", "").strip()
            eta = data.get("_eta_str", "").strip()
            detail_parts = [f"{pct:5.1f}%"]
            if speed:
                detail_parts.append(speed)
            if eta:
                detail_parts.append(f"ETA {eta}")
            progress_callback(
                DownloadProgress(
                    status="downloading",
                    percent=min(max(pct, 0.0), 100.0),
                    detail="  |  ".join(detail_parts),
                    title=title,
                )
            )
        elif status == "finished":
            progress_callback(
                DownloadProgress(
                    status="processing",
                    percent=100.0,
                    detail="Merging / converting...",
                    title=title,
                )
            )

    postprocessors: list[dict] = [
        {"key": "FFmpegThumbnailsConvertor", "format": "jpg"},
    ]
    extra_opts: dict = {}

    if media_format == "mp3":
        fmt = "ba/b"
        bitrate = "0"
        if quality == "192k":
            bitrate = "192"
        elif quality == "128k":
            bitrate = "128"
        postprocessors.insert(
            0,
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": bitrate,
            },
        )
    else:
        max_h = _height_from_quality(quality)
        if media_format == "mp4":
            if max_h:
                fmt = (
                    f"bv*[height<={max_h}][ext=mp4]+ba[ext=m4a]/"
                    f"bv*[height<={max_h}]+ba/b[height<={max_h}]"
                )
            else:
                fmt = "bv*[ext=mp4]+ba[ext=m4a]/bv*+ba/b"
            extra_opts["merge_output_format"] = "mp4"
        else:
            if max_h:
                fmt = f"bv*[height<={max_h}]+ba/b[height<={max_h}]"
            else:
                fmt = "bv*+ba/b"

    return {
        "format": fmt,
        "ffmpeg_location": ffmpeg_path,
        "outtmpl": outtmpl,
        "writethumbnail": True,
        "postprocessors": postprocessors,
        "progress_hooks": [_hook],
        "ignoreerrors": "only_download",
        "no_warnings": True,
        "quiet": True,
        "noprogress": True,
        "windowsfilenames": True,
        **extra_opts,
    }


def download_media(
    url: str,
    output_dir: str | Path,
    media_format: MediaFormat,
    quality: str,
    progress_callback: Callable[[DownloadProgress], None],
    cancel_check: Callable[[], bool] | None = None,
) -> None:
    """Download a single video, movie, or full playlist with thumbnail."""
    clean_url = url.strip()
    if not clean_url:
        raise ValueError("URL is empty")

    target_dir = Path(output_dir).expanduser().resolve()
    opts = build_ydl_options(
        output_dir=target_dir,
        media_format=media_format,
        quality=quality,
        progress_callback=progress_callback,
        cancel_check=cancel_check,
    )

    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([clean_url])

    progress_callback(
        DownloadProgress(
            status="done",
            percent=100.0,
            detail="Done",
        )
    )
