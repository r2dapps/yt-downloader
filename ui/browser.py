from __future__ import annotations

import threading
import time
from urllib.parse import urlparse

import webview

from state.settings import get_app_dir


def _is_downloadable_yt_url(url: str) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    host = (parsed.netloc or "").lower()
    if "youtube.com" not in host and "youtu.be" not in host:
        return False
    path = parsed.path or ""
    return (
        path.startswith("/watch")
        or path.startswith("/playlist")
        or path.startswith("/shorts")
        or "youtu.be" in host
    )


def run_browser() -> None:
    """Open embedded YouTube browser (Edge WebView2) and emit selected URLs."""
    storage_dir = get_app_dir() / ".browser_data"
    storage_dir.mkdir(parents=True, exist_ok=True)

    window = webview.create_window(
        "YouTube Browser - YT Downloader",
        "https://www.youtube.com",
        width=1060,
        height=720,
    )

    stop_event = threading.Event()

    def _watch_url() -> None:
        last_url = ""
        while not stop_event.is_set():
            try:
                current = window.get_current_url() or ""
                if current != last_url and _is_downloadable_yt_url(current):
                    last_url = current
                    print(f"URL:{current}", flush=True)
            except Exception:
                break
            time.sleep(0.6)

    def _on_closed() -> None:
        stop_event.set()

    window.events.closed += _on_closed

    def _on_loaded() -> None:
        threading.Thread(target=_watch_url, daemon=True).start()

    webview.start(_on_loaded, private_mode=False, storage_path=str(storage_dir))
