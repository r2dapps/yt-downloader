from __future__ import annotations

import ctypes
import io
import sys
import time
import tkinter as tk
from ctypes import wintypes
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.downloader import (
    MediaEntry,
    MediaInfo,
    build_ydl_options,
    compute_progress,
    fetch_media_info,
    fetch_thumbnail_bytes,
    list_library_items,
    url_has_video_and_playlist,
)
from state.settings import AppSettings, SettingsStore
from ui.app import DownloaderApp
from ui.browser import INJECT_JS, _is_downloadable_yt_url
from ui.player import NativeAudioPlayer

SCREENSHOT_DIR = ROOT / "qa" / "screenshots"
SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


def _grab_window(app: DownloaderApp, out_path: Path) -> None:
    app.update_idletasks()
    app.update()
    time.sleep(0.3)
    hwnd = app.winfo_id()
    rect = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w = max(1, rect.right - rect.left)
    h = max(1, rect.bottom - rect.top)

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    hdc_win = user32.GetWindowDC(hwnd)
    hdc_mem = gdi32.CreateCompatibleDC(hdc_win)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_win, w, h)
    old = gdi32.SelectObject(hdc_mem, hbmp)
    user32.PrintWindow(hwnd, hdc_mem, 2)

    bmi = _BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
    bmi.biWidth = w
    bmi.biHeight = -h
    bmi.biPlanes = 1
    bmi.biBitCount = 32
    bmi.biCompression = 0

    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), 0)
    img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
    img.save(out_path)

    gdi32.SelectObject(hdc_mem, old)
    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(hwnd, hdc_win)


def _make_sample_thumb(color: tuple[int, int, int], label: str) -> bytes:
    img = Image.new("RGB", (320, 180), color)
    d = ImageDraw.Draw(img)
    d.rectangle([16, 16, 304, 164], outline=(244, 244, 245), width=2)
    d.text((28, 80), label, fill=(244, 244, 245))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def run_qa() -> None:
    print("=== QA START ===")

    # 1. Settings persistence
    tmp_cfg = ROOT / "qa" / "_tmp_settings.json"
    store = SettingsStore(tmp_cfg)
    store.save(AppSettings(download_dir=str(ROOT / "downloads"), media_format="mp3", quality="192k"))
    loaded = store.load()
    assert loaded.media_format == "mp3" and loaded.quality == "192k"
    tmp_cfg.unlink(missing_ok=True)
    print("[PASS] 1. SettingsStore save/load")

    # 2. Single video metadata & formats
    song_url = "https://www.youtube.com/watch?v=9dV6Hl2u3vM&pp=ygUMdGVsdWd1IHNvbmdz"
    song = fetch_media_info(song_url)
    song_thumb = fetch_thumbnail_bytes(song.thumbnail_url)
    assert song.title and len(song.available_qualities) > 1 and song_thumb
    print(f"[PASS] 2. Single video metadata & formats ({len(song.available_qualities)} resolutions)")

    # 3. Linked playlist detection, titles & thumbnails
    pl_url = "https://www.youtube.com/watch?v=MwJKxd3DwpI&list=PL0YQyE8p1psRVG5_jfSoUR4Nzh9KFVbVc"
    assert url_has_video_and_playlist(pl_url) is True
    pl = fetch_media_info(pl_url)
    assert pl.is_playlist and pl.has_video_and_playlist and len(pl.entries) >= 10
    assert all(e.title and e.title != "Untitled" and e.thumbnail_url for e in pl.entries[:5])
    o_single = build_ydl_options(ROOT / "downloads", "mp3", "320k", lambda p: None, scope="single")
    o_pl = build_ydl_options(
        ROOT / "downloads", "mp4", "1080p", lambda p: None, scope="playlist", playlist_items="1,3"
    )
    assert o_single["noplaylist"] is True
    assert o_pl["noplaylist"] is False and o_pl["playlist_items"] == "1,3"
    print(f"[PASS] 3. Playlist detection ({len(pl.entries)} items, titles & thumbnails verified)")

    # 4. Real progress computation
    p_bytes = compute_progress(
        {"downloaded_bytes": 5 * 1024 * 1024, "total_bytes": 10 * 1024 * 1024, "_speed_str": "2.5MiB/s", "_eta_str": "00:02"}
    )
    p_frag = compute_progress({"fragment_index": 25, "fragment_count": 100, "downloaded_bytes": 1024 * 1024})
    assert p_bytes[0] == 50.0 and p_frag[0] == 25.0
    print(f"[PASS] 4. Progress bar calc: {p_bytes[1]} | frag={p_frag[0]}%")

    # 5. Browser URL filter & injected controls
    assert _is_downloadable_yt_url("https://www.youtube.com/watch?v=abc") is True
    assert _is_downloadable_yt_url("https://www.youtube.com/") is False
    for token in ("Select", "Download", "Dark", "Light", "ytp-ad-skip-button"):
        assert token in INJECT_JS
    print("[PASS] 5. Browser URL filter + Select/Download/Theme/AdSkip JS")

    # 6. Offline Library & NativeAudioPlayer
    lib_items = list_library_items(ROOT / "downloads")
    audio_items = [i for i in lib_items if i.is_audio]
    assert len(audio_items) >= 1
    player = NativeAudioPlayer()
    played = player.play(audio_items[0].media_path)
    time.sleep(0.4)
    st = player.status()
    paused = player.pause_resume()
    player.stop()
    assert played and paused and st in ("playing", "paused", "stopped")
    print(f"[PASS] 6. NativeAudioPlayer: played={played} status={st} paused={paused}")

    # 7. UI & Neutral Reference Screenshots
    app_store = SettingsStore(ROOT / "qa" / "_ui_settings.json")
    app_store.save(AppSettings(download_dir="D:/Media/Downloads", media_format="mp4", quality="Max"))
    app = DownloaderApp(store=app_store)

    ref_single = MediaInfo(
        title="Sample Nature Documentary (4K Ultra HD)",
        url="https://www.youtube.com/watch?v=sample001",
        channel="Sample Studio",
        duration_str="12:34",
        description="Reference preview card showing title, channel, duration, description, and available resolutions.",
        thumbnail_url="",
        available_qualities=("Max", "2160p", "1440p", "1080p", "720p"),
        is_playlist=False,
    )
    app._url_var.set(ref_single.url)
    app._apply_preview(ref_single, _make_sample_thumb((30, 58, 138), "SAMPLE VIDEO 4K"), None)
    _grab_window(app, SCREENSHOT_DIR / "v1_single.png")

    ref_pl = MediaInfo(
        title="Sample Ambient Audio Collection",
        url="https://www.youtube.com/watch?v=sample001&list=PLsample001",
        channel="Sample Audio Lab",
        duration_str="",
        description="Playlist preview with single-song toggle, checkboxes, and track thumbnails.",
        thumbnail_url="",
        available_qualities=("Max", "1080p", "720p"),
        is_playlist=True,
        has_video_and_playlist=True,
        entries=[
            MediaEntry(f"Track {i:02d} - Ambient Sample", f"https://youtu.be/s{i}", duration_str=f"3:{10+i:02d}")
            for i in range(1, 9)
        ],
    )
    app._url_var.set(ref_pl.url)
    app._apply_preview(ref_pl, _make_sample_thumb((22, 101, 52), "SAMPLE PLAYLIST"), None)
    for idx in range(8):
        color = ((30, 64, 175), (88, 28, 135), (15, 118, 110))[idx % 3]
        frames = app._pl_items_frame.winfo_children()
        if idx < len(frames):
            lbl = frames[idx].grid_slaves(row=0, column=1)[0]
            app._set_row_thumb(lbl, _make_sample_thumb(color, f"T{idx+1}"))
    app.update_idletasks()
    app._pl_canvas.yview_moveto(0.4)
    assert app._pl_canvas.yview()[0] > 0.0, "Playlist canvas did not scroll!"
    app._pl_canvas.yview_moveto(0.0)
    _grab_window(app, SCREENSHOT_DIR / "v1_playlist.png")

    app._tabs.select(app._player_tab)
    app._lib_box.delete(0, tk.END)
    for name in ("[MP3] Track 01 - Ambient Sample", "[MP3] Track 02 - Ambient Sample", "[MP4] Sample Nature Documentary"):
        app._lib_box.insert(tk.END, name)
    app._lib_box.select_set(0)
    app._player_title_var.set("Track 01 - Ambient Sample")
    app._player_status_var.set("Playing")
    art = app._player_thumb
    from ui.app import _bytes_to_photo
    art_photo = _bytes_to_photo(_make_sample_thumb((30, 64, 175), "AUDIO"), (96, 54))
    app._player_photo = art_photo
    art.configure(image=art_photo, text="", width=96, height=54)
    _grab_window(app, SCREENSHOT_DIR / "v1_player.png")

    app.destroy()
    (ROOT / "qa" / "_ui_settings.json").unlink(missing_ok=True)
    print("[PASS] 7. UI rendered & 3 neutral reference screenshots saved to qa/screenshots/")
    print("=== QA ALL PASSED ===")


if __name__ == "__main__":
    run_qa()
