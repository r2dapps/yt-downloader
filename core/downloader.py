from __future__ import annotations

import json
import sys
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal
from urllib.parse import parse_qs, urlparse

import imageio_ffmpeg
import yt_dlp

MediaFormat = Literal["mp4", "best_video", "mp3"]
DownloadScope = Literal["single", "playlist"]

VIDEO_QUALITIES: tuple[str, ...] = ("Max", "2160p", "1440p", "1080p", "720p", "480p", "360p")
AUDIO_QUALITIES: tuple[str, ...] = ("Max (320k)", "192k", "128k")
MEDIA_EXTENSIONS = {".mp3", ".m4a", ".mp4", ".webm", ".mkv"}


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
    description: str
    thumbnail_url: str
    available_qualities: tuple[str, ...]
    is_playlist: bool
    has_video_and_playlist: bool = False
    entries: list[MediaEntry] = field(default_factory=list)


@dataclass(frozen=True)
class LibraryItem:
    """Downloaded media file paired with its thumbnail if present."""

    title: str
    media_path: Path
    thumb_path: Path | None
    is_audio: bool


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


def _format_mib(num_bytes: int | float | None) -> str:
    if not num_bytes or num_bytes <= 0:
        return ""
    return f"{num_bytes / (1024 * 1024):.1f} MiB"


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


def _extract_available_qualities(info: dict) -> tuple[str, ...]:
    heights: set[int] = set()
    for fmt in info.get("formats") or []:
        if not isinstance(fmt, dict):
            continue
        vcodec = fmt.get("vcodec")
        h = fmt.get("height")
        if vcodec and vcodec != "none" and isinstance(h, int) and h >= 144:
            heights.add(h)
    if not heights:
        return VIDEO_QUALITIES
    sorted_heights = sorted(heights, reverse=True)
    return ("Max", *[f"{h}p" for h in sorted_heights])


def url_has_video_and_playlist(url: str) -> bool:
    """Return True if URL points to a specific video inside a playlist."""
    parsed = urlparse(url.strip())
    qs = parse_qs(parsed.query)
    return bool(qs.get("v") and qs.get("list"))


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


def _oembed_title(video_id: str) -> str:
    if not video_id:
        return ""
    try:
        url = f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={video_id}&format=json"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return str(data.get("title") or "").strip()
    except Exception:
        return ""


def fetch_media_info(url: str) -> MediaInfo:
    """Extract video or playlist metadata, description, and available formats."""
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
        vid_id = str(item.get("id") or "")
        entry_url = item.get("url") or item.get("webpage_url") or ""
        if entry_url and not str(entry_url).startswith("http") and vid_id:
            entry_url = f"https://www.youtube.com/watch?v={vid_id}"
        elif not entry_url and vid_id:
            entry_url = f"https://www.youtube.com/watch?v={vid_id}"
        raw_title = str(item.get("title") or "").strip()
        if not raw_title or raw_title in ("[Private video]", "[Deleted video]"):
            if not raw_title and vid_id:
                raw_title = _oembed_title(vid_id) or f"Video ({vid_id})"
        thumb = _pick_thumbnail_url(item)
        if not thumb and len(vid_id) == 11:
            thumb = f"https://i.ytimg.com/vi/{vid_id}/mqdefault.jpg"
        entries.append(
            MediaEntry(
                title=raw_title or "Unavailable video",
                url=str(entry_url or clean_url),
                channel=str(item.get("channel") or item.get("uploader") or ""),
                duration_str=format_duration(item.get("duration")),
                thumbnail_url=thumb,
            )
        )

    thumb_url = _pick_thumbnail_url(info)
    if not thumb_url and entries:
        thumb_url = entries[0].thumbnail_url

    desc = str(info.get("description") or "").strip()

    return MediaInfo(
        title=str(info.get("title") or "Untitled"),
        url=str(info.get("webpage_url") or clean_url),
        channel=str(info.get("channel") or info.get("uploader") or ""),
        duration_str=format_duration(info.get("duration")),
        description=desc,
        thumbnail_url=thumb_url,
        available_qualities=_extract_available_qualities(info),
        is_playlist=is_playlist,
        has_video_and_playlist=is_playlist and url_has_video_and_playlist(clean_url),
        entries=entries,
    )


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


def compute_progress(data: dict) -> tuple[float, str]:
    """Compute real percentage and detail string from yt-dlp hook data."""
    total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
    downloaded = data.get("downloaded_bytes") or 0
    frag_idx = data.get("fragment_index") or 0
    frag_cnt = data.get("fragment_count") or 0

    if total > 0:
        pct = min(max(downloaded / total * 100.0, 0.0), 100.0)
    elif frag_cnt > 0:
        pct = min(max(frag_idx / frag_cnt * 100.0, 0.0), 100.0)
    else:
        pct = 0.0

    parts = [f"{pct:5.1f}%"]
    dl_str = _format_mib(downloaded)
    tot_str = _format_mib(total)
    if dl_str and tot_str:
        parts.append(f"{dl_str} / {tot_str}")
    elif dl_str:
        parts.append(dl_str)

    speed = (data.get("_speed_str") or "").strip()
    eta = (data.get("_eta_str") or "").strip()
    if speed and speed != "Unknown B/s":
        parts.append(speed)
    if eta and eta != "Unknown":
        parts.append(f"ETA {eta}")
    return pct, "  |  ".join(parts)


def build_ydl_options(
    output_dir: Path,
    media_format: MediaFormat,
    quality: str,
    progress_callback: Callable[[DownloadProgress], None],
    cancel_check: Callable[[], bool] | None = None,
    scope: DownloadScope = "playlist",
    playlist_items: str | None = None,
) -> dict:
    """Build yt-dlp options for selected format, quality, scope, and thumbnail."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_path = resolve_ffmpeg_path()
    if scope == "single":
        outtmpl = str(output_dir / "%(title)s.%(ext)s")
    else:
        outtmpl = str(output_dir / "%(playlist_title&{}|.)s" / "%(title)s.%(ext)s")

    def _hook(data: dict) -> None:
        if cancel_check and cancel_check():
            raise yt_dlp.utils.DownloadCancelled("Cancelled by user")

        status = data.get("status", "")
        info = data.get("info_dict") or {}
        title = info.get("title") or Path(data.get("filename", "")).stem

        if status == "downloading":
            pct, detail = compute_progress(data)
            progress_callback(
                DownloadProgress(
                    status="downloading",
                    percent=pct,
                    detail=detail,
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
    extra_opts: dict = {
        "noplaylist": scope == "single",
    }
    if scope == "playlist" and playlist_items:
        extra_opts["playlist_items"] = playlist_items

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
    scope: DownloadScope = "playlist",
    playlist_items: str | None = None,
) -> None:
    """Download a single video, movie, or selected playlist items with thumbnail."""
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
        scope=scope,
        playlist_items=playlist_items,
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


def list_library_items(folder: str | Path) -> list[LibraryItem]:
    """Scan folder recursively for downloaded media and pair thumbnails."""
    root = Path(folder)
    if not root.exists():
        return []

    items: list[LibraryItem] = []
    for path in sorted(root.rglob("*"), key=lambda p: p.stat().st_mtime, reverse=True):
        if not path.is_file():
            continue
        ext = path.suffix.lower()
        if ext not in MEDIA_EXTENSIONS:
            continue
        thumb = path.with_suffix(".jpg")
        items.append(
            LibraryItem(
                title=path.stem,
                media_path=path,
                thumb_path=thumb if thumb.exists() else None,
                is_audio=ext in {".mp3", ".m4a"},
            )
        )
    return items
