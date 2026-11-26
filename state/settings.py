from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from core.downloader import MediaFormat


def get_app_dir() -> Path:
    """Return the directory where the executable or script resides."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


@dataclass
class AppSettings:
    """Persisted user preferences stored locally next to the app."""

    download_dir: str
    media_format: MediaFormat = "mp4"
    quality: str = "Max"

    @classmethod
    def default(cls) -> AppSettings:
        return cls(
            download_dir=str(get_app_dir() / "downloads"),
            media_format="mp4",
            quality="Max",
        )


class SettingsStore:
    """JSON repository for AppSettings, isolated from C: AppData."""

    def __init__(self, settings_path: Path | None = None) -> None:
        self.path = settings_path or (get_app_dir() / "settings.json")

    def load(self) -> AppSettings:
        if not self.path.exists():
            return AppSettings.default()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            fmt = raw.get("media_format", "mp4")
            if fmt not in ("mp4", "best_video", "mp3"):
                fmt = "mp4"
            quality = str(raw.get("quality") or "Max")
            download_dir = str(raw.get("download_dir") or AppSettings.default().download_dir)
            return AppSettings(download_dir=download_dir, media_format=fmt, quality=quality)
        except (OSError, json.JSONDecodeError, TypeError):
            return AppSettings.default()

    def save(self, settings: AppSettings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(asdict(settings), indent=2),
            encoding="utf-8",
        )
