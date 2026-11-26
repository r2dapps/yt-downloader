from __future__ import annotations

import threading
import time
from urllib.parse import urlparse

import webview

from state.settings import get_app_dir

INJECT_JS = r"""
(function() {
  if (window.__ytDlBarInit) return;
  window.__ytDlBarInit = true;

  // Ad-blocker CSS
  if (!document.getElementById('yt-dl-ad-css')) {
    const style = document.createElement('style');
    style.id = 'yt-dl-ad-css';
    style.textContent = `
      ytd-ad-slot-renderer, #player-ads, .ytp-ad-overlay-container,
      ytd-promoted-sparkles-web-renderer, ytd-banner-promo-renderer {
        display: none !important;
      }
      #yt-dl-bar {
        position: fixed;
        bottom: 16px;
        right: 16px;
        z-index: 999999;
        display: flex;
        gap: 8px;
        background: rgba(24, 24, 27, 0.94);
        border: 1px solid #3f3f46;
        border-radius: 8px;
        padding: 8px 10px;
        box-shadow: 0 4px 16px rgba(0,0,0,0.45);
        font-family: "Segoe UI", sans-serif;
      }
      #yt-dl-bar button {
        border: none;
        border-radius: 5px;
        padding: 6px 11px;
        font-size: 12px;
        font-weight: 600;
        cursor: pointer;
        color: #f4f4f5;
        background: #27272a;
      }
      #yt-dl-bar button:hover { background: #3f3f46; }
      #yt-dl-bar button.primary { background: #2563eb; }
      #yt-dl-bar button.primary:hover { background: #1d4ed8; }
    `;
    (document.head || document.documentElement).appendChild(style);
  }

  function ensureBar() {
    if (document.getElementById('yt-dl-bar') || !document.body) return;
    const bar = document.createElement('div');
    bar.id = 'yt-dl-bar';

    const btnSelect = document.createElement('button');
    btnSelect.textContent = 'Select';
    btnSelect.onclick = () => {
      if (window.pywebview && window.pywebview.api) {
        window.pywebview.api.select_url(window.location.href);
      }
    };

    const btnDownload = document.createElement('button');
    btnDownload.className = 'primary';
    btnDownload.textContent = 'Download';
    btnDownload.onclick = () => {
      if (window.pywebview && window.pywebview.api) {
        window.pywebview.api.download_url(window.location.href);
      }
    };

    const btnTheme = document.createElement('button');
    btnTheme.textContent = document.documentElement.hasAttribute('dark') ? 'Light' : 'Dark';
    btnTheme.onclick = () => {
      const html = document.documentElement;
      const isDark = html.hasAttribute('dark');
      if (isDark) {
        html.removeAttribute('dark');
        html.style.colorScheme = 'light';
        btnTheme.textContent = 'Dark';
      } else {
        html.setAttribute('dark', '');
        html.style.colorScheme = 'dark';
        btnTheme.textContent = 'Light';
      }
    };

    bar.appendChild(btnSelect);
    bar.appendChild(btnDownload);
    bar.appendChild(btnTheme);
    document.body.appendChild(bar);
  }

  // Ad skipper loop + bar persistence across YouTube SPA navigations
  setInterval(() => {
    ensureBar();
    const player = document.getElementById('movie_player');
    if (player && player.classList.contains('ad-showing')) {
      const video = player.querySelector('video');
      if (video) {
        video.muted = true;
        if (isFinite(video.duration) && video.duration > 0) {
          video.currentTime = video.duration;
        }
      }
      const skip = document.querySelector(
        '.ytp-ad-skip-button, .ytp-skip-ad-button, .ytp-ad-skip-button-modern'
      );
      if (skip) skip.click();
    }
  }, 600);
})();
"""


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


class _BrowserApi:
    def select_url(self, url: str) -> None:
        if url:
            print(f"SELECT:{url}", flush=True)

    def download_url(self, url: str) -> None:
        if url:
            print(f"DOWNLOAD:{url}", flush=True)


def run_browser() -> None:
    """Open embedded YouTube browser (Edge WebView2) with ad-skip, theme, and actions."""
    storage_dir = get_app_dir() / ".browser_data"
    storage_dir.mkdir(parents=True, exist_ok=True)

    api = _BrowserApi()
    window = webview.create_window(
        "YouTube Browser - YT Downloader",
        "https://www.youtube.com",
        width=1080,
        height=720,
        js_api=api,
    )

    stop_event = threading.Event()

    def _watch_and_inject() -> None:
        last_url = ""
        while not stop_event.is_set():
            try:
                current = window.get_current_url() or ""
                window.evaluate_js(INJECT_JS)
                if current != last_url and _is_downloadable_yt_url(current):
                    last_url = current
                    print(f"URL:{current}", flush=True)
            except Exception:
                pass
            time.sleep(0.8)

    def _on_closed() -> None:
        stop_event.set()

    window.events.closed += _on_closed

    def _on_loaded() -> None:
        threading.Thread(target=_watch_and_inject, daemon=True).start()

    webview.start(_on_loaded, private_mode=False, storage_path=str(storage_dir))
