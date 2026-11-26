from __future__ import annotations

import io
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, ttk

from PIL import Image, ImageTk

from core.downloader import (
    AUDIO_QUALITIES,
    VIDEO_QUALITIES,
    DownloadProgress,
    MediaFormat,
    MediaInfo,
    download_media,
    fetch_media_info,
    fetch_thumbnail_bytes,
)
from state.settings import AppSettings, SettingsStore, get_app_dir

BG = "#18181b"
SURFACE = "#27272a"
CARD = "#202024"
BORDER = "#3f3f46"
TEXT = "#f4f4f5"
MUTED = "#a1a1aa"
ACCENT = "#2563eb"
ACCENT_HOVER = "#1d4ed8"
DANGER = "#dc2626"
SUCCESS = "#16a34a"

FORMAT_LABELS: dict[str, MediaFormat] = {
    "Video MP4": "mp4",
    "Video Max": "best_video",
    "MP3": "mp3",
}
FORMAT_TO_LABEL: dict[MediaFormat, str] = {v: k for k, v in FORMAT_LABELS.items()}


def _resolve_icon_path() -> Path | None:
    if getattr(sys, "frozen", False):
        bundle_dir = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        candidate = bundle_dir / "assets" / "app.ico"
        if candidate.exists():
            return candidate
    candidate = get_app_dir() / "assets" / "app.ico"
    return candidate if candidate.exists() else None


def _bytes_to_photo(raw: bytes | None, size: tuple[int, int]) -> ImageTk.PhotoImage | None:
    if not raw:
        return None
    try:
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        img.thumbnail(size, Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", size, (24, 24, 27))
        x = (size[0] - img.width) // 2
        y = (size[1] - img.height) // 2
        canvas.paste(img, (x, y))
        return ImageTk.PhotoImage(canvas)
    except Exception:
        return None


class DownloaderApp(tk.Tk):
    """Compact desktop app with YouTube browser, preview card, and downloader."""

    def __init__(self, store: SettingsStore | None = None) -> None:
        super().__init__()
        self.store = store or SettingsStore()
        self.settings = self.store.load()

        self._cancel_event = threading.Event()
        self._is_running = False
        self._preview_photo: ImageTk.PhotoImage | None = None
        self._current_info: MediaInfo | None = None
        self._available_video_qualities: tuple[str, ...] = VIDEO_QUALITIES
        self._browser_proc: subprocess.Popen | None = None

        self.title("YT Downloader")
        self.geometry("620x500")
        self.minsize(560, 460)
        self.configure(bg=BG)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        icon_path = _resolve_icon_path()
        if icon_path:
            try:
                self.iconbitmap(str(icon_path))
            except Exception:
                pass

        self._url_var = tk.StringVar()
        self._format_label_var = tk.StringVar(
            value=FORMAT_TO_LABEL.get(self.settings.media_format, "Video MP4")
        )
        self._quality_var = tk.StringVar(value=self.settings.quality)
        self._folder_var = tk.StringVar(value=self.settings.download_dir)
        self._status_var = tk.StringVar(value="Idle")
        self._item_var = tk.StringVar(value="")
        self._progress_var = tk.DoubleVar(value=0.0)

        self._configure_styles()
        self._build_ui()
        self._sync_quality_options()

    def _configure_styles(self) -> None:
        self.option_add("*TCombobox*Listbox.background", SURFACE)
        self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.option_add("*TCombobox*Listbox.selectForeground", TEXT)

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Dark.TCombobox",
            fieldbackground=SURFACE,
            background=SURFACE,
            foreground=TEXT,
            arrowcolor=TEXT,
            bordercolor=BORDER,
            lightcolor=SURFACE,
            darkcolor=SURFACE,
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", SURFACE)],
            foreground=[("readonly", TEXT)],
            selectbackground=[("readonly", SURFACE)],
            selectforeground=[("readonly", TEXT)],
        )
        style.configure(
            "TProgressbar",
            troughcolor=SURFACE,
            background=ACCENT,
            bordercolor=BORDER,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
            thickness=8,
        )

    def _build_ui(self) -> None:
        root = tk.Frame(self, bg=BG, padx=14, pady=12)
        root.pack(fill="both", expand=True)
        root.columnconfigure(1, weight=1)

        # URL row
        tk.Label(root, text="URL", bg=BG, fg=MUTED, font=("Segoe UI", 9, "bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 8)
        )
        self._url_entry = tk.Entry(
            root,
            textvariable=self._url_var,
            bg=SURFACE,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
            font=("Segoe UI", 10),
        )
        self._url_entry.grid(row=0, column=1, sticky="ew", padx=(8, 6), pady=(0, 8), ipady=4)
        self._url_entry.bind("<Return>", lambda _e: self._fetch_preview())

        url_btns = tk.Frame(root, bg=BG)
        url_btns.grid(row=0, column=2, sticky="e", pady=(0, 8))

        self._fetch_btn = tk.Button(
            url_btns,
            text="Fetch",
            command=self._fetch_preview,
            bg=SURFACE,
            fg=TEXT,
            activebackground=BORDER,
            activeforeground=TEXT,
            relief="flat",
            padx=10,
            pady=4,
            font=("Segoe UI", 9),
            cursor="hand2",
        )
        self._fetch_btn.pack(side="left")

        self._yt_btn = tk.Button(
            url_btns,
            text="Browse YT",
            command=self._open_yt_browser,
            bg=SURFACE,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=TEXT,
            relief="flat",
            padx=10,
            pady=4,
            font=("Segoe UI", 9),
            cursor="hand2",
        )
        self._yt_btn.pack(side="left", padx=(6, 0))

        # Preview Card
        self._card = tk.Frame(
            root, bg=CARD, highlightthickness=1, highlightbackground=BORDER, padx=10, pady=8
        )
        self._card.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(0, 10))
        self._card.columnconfigure(1, weight=1)

        self._thumb_label = tk.Label(
            self._card,
            text="No preview",
            bg=SURFACE,
            fg=MUTED,
            width=22,
            height=5,
            font=("Segoe UI", 8),
        )
        self._thumb_label.grid(row=0, column=0, rowspan=4, sticky="nw", padx=(0, 10))

        self._card_title = tk.Label(
            self._card,
            text="Paste a URL or click Browse YT",
            bg=CARD,
            fg=TEXT,
            anchor="w",
            justify="left",
            wraplength=390,
            font=("Segoe UI", 9, "bold"),
        )
        self._card_title.grid(row=0, column=1, sticky="nw")

        self._card_meta = tk.Label(
            self._card,
            text="",
            bg=CARD,
            fg=MUTED,
            anchor="w",
            font=("Segoe UI", 8),
        )
        self._card_meta.grid(row=1, column=1, sticky="nw", pady=(2, 0))

        self._card_desc = tk.Label(
            self._card,
            text="",
            bg=CARD,
            fg=MUTED,
            anchor="w",
            justify="left",
            wraplength=390,
            font=("Segoe UI", 8),
        )
        self._card_desc.grid(row=2, column=1, sticky="nw", pady=(3, 0))

        self._open_btn = tk.Button(
            self._card,
            text="Open",
            command=self._open_current_url,
            bg=SURFACE,
            fg=TEXT,
            activebackground=BORDER,
            activeforeground=TEXT,
            relief="flat",
            padx=10,
            pady=2,
            font=("Segoe UI", 8),
            state="disabled",
            cursor="hand2",
        )
        self._open_btn.grid(row=3, column=1, sticky="sw", pady=(6, 0))

        self._playlist_box = tk.Listbox(
            self._card,
            bg=SURFACE,
            fg=TEXT,
            selectbackground=ACCENT,
            relief="flat",
            height=4,
            font=("Segoe UI", 8),
        )
        self._playlist_box.bind("<Double-Button-1>", self._on_playlist_item_dblclick)

        # Format & Quality dropdowns
        opt_frame = tk.Frame(root, bg=BG)
        opt_frame.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(0, 8))

        tk.Label(opt_frame, text="Format", bg=BG, fg=MUTED, font=("Segoe UI", 9, "bold")).pack(
            side="left"
        )
        self._format_combo = ttk.Combobox(
            opt_frame,
            textvariable=self._format_label_var,
            values=list(FORMAT_LABELS.keys()),
            state="readonly",
            width=12,
            style="Dark.TCombobox",
        )
        self._format_combo.pack(side="left", padx=(8, 16))
        self._format_combo.bind("<<ComboboxSelected>>", self._on_format_change)

        tk.Label(opt_frame, text="Quality", bg=BG, fg=MUTED, font=("Segoe UI", 9, "bold")).pack(
            side="left"
        )
        self._quality_combo = ttk.Combobox(
            opt_frame,
            textvariable=self._quality_var,
            state="readonly",
            width=12,
            style="Dark.TCombobox",
        )
        self._quality_combo.pack(side="left", padx=(8, 0))
        self._quality_combo.bind("<<ComboboxSelected>>", lambda _e: self._save_settings())

        # Folder row
        tk.Label(root, text="Folder", bg=BG, fg=MUTED, font=("Segoe UI", 9, "bold")).grid(
            row=3, column=0, sticky="w", pady=(0, 10)
        )
        self._folder_entry = tk.Entry(
            root,
            textvariable=self._folder_var,
            bg=SURFACE,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
            font=("Segoe UI", 9),
        )
        self._folder_entry.grid(row=3, column=1, sticky="ew", padx=(8, 6), pady=(0, 10), ipady=4)

        self._browse_btn = tk.Button(
            root,
            text="Browse",
            command=self._choose_folder,
            bg=SURFACE,
            fg=TEXT,
            activebackground=BORDER,
            activeforeground=TEXT,
            relief="flat",
            padx=12,
            pady=4,
            font=("Segoe UI", 9),
            cursor="hand2",
        )
        self._browse_btn.grid(row=3, column=2, sticky="e", pady=(0, 10))

        # Action buttons
        btn_frame = tk.Frame(root, bg=BG)
        btn_frame.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(0, 10))

        self._download_btn = tk.Button(
            btn_frame,
            text="Download",
            command=self._start_download,
            bg=ACCENT,
            fg=TEXT,
            activebackground=ACCENT_HOVER,
            activeforeground=TEXT,
            relief="flat",
            padx=16,
            pady=5,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        )
        self._download_btn.pack(side="left")

        self._cancel_btn = tk.Button(
            btn_frame,
            text="Cancel",
            command=self._cancel_download,
            bg=SURFACE,
            fg=MUTED,
            activebackground=DANGER,
            activeforeground=TEXT,
            relief="flat",
            padx=12,
            pady=5,
            font=("Segoe UI", 9),
            state="disabled",
        )
        self._cancel_btn.pack(side="left", padx=(8, 0))

        # Progress
        self._progress_bar = ttk.Progressbar(
            root, variable=self._progress_var, maximum=100.0, mode="determinate"
        )
        self._progress_bar.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(0, 6))

        self._item_label = tk.Label(
            root, textvariable=self._item_var, bg=BG, fg=TEXT, anchor="w", font=("Segoe UI", 9)
        )
        self._item_label.grid(row=6, column=0, columnspan=3, sticky="ew")

        self._status_label = tk.Label(
            root, textvariable=self._status_var, bg=BG, fg=MUTED, anchor="w", font=("Consolas", 9)
        )
        self._status_label.grid(row=7, column=0, columnspan=3, sticky="ew", pady=(2, 0))

    def _open_yt_browser(self) -> None:
        if self._browser_proc and self._browser_proc.poll() is None:
            return
        cmd = (
            [sys.executable, "--browser"]
            if getattr(sys, "frozen", False)
            else [sys.executable, str(Path(get_app_dir()) / "main.py"), "--browser"]
        )
        self._browser_proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        threading.Thread(target=self._read_browser_urls, daemon=True).start()

    def _read_browser_urls(self) -> None:
        proc = self._browser_proc
        if not proc or not proc.stdout:
            return
        for line in proc.stdout:
            clean = line.strip()
            if clean.startswith("URL:"):
                url = clean[4:].strip()
                self.after(0, self._on_browser_url, url)

    def _on_browser_url(self, url: str) -> None:
        if not self.winfo_exists():
            return
        if url != self._url_var.get().strip():
            self._url_var.set(url)
            self._fetch_preview()

    def _on_format_change(self, _event=None) -> None:
        self._sync_quality_options()
        self._save_settings()

    def _sync_quality_options(self) -> None:
        fmt = FORMAT_LABELS.get(self._format_label_var.get(), "mp4")
        values = AUDIO_QUALITIES if fmt == "mp3" else self._available_video_qualities
        self._quality_combo.configure(values=list(values))
        if self._quality_var.get() not in values:
            self._quality_var.set(values[0])

    def _choose_folder(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self._folder_var.get() or None)
        if chosen:
            self._folder_var.set(chosen)
            self._save_settings()

    def _save_settings(self) -> None:
        fmt = FORMAT_LABELS.get(self._format_label_var.get(), "mp4")
        self.settings = AppSettings(
            download_dir=self._folder_var.get().strip() or AppSettings.default().download_dir,
            media_format=fmt,
            quality=self._quality_var.get() or "Max",
        )
        self.store.save(self.settings)

    def _fetch_preview(self) -> None:
        url = self._url_var.get().strip()
        if not url:
            return
        self._fetch_btn.configure(state="disabled")
        self._card_title.configure(text="Loading preview...")
        self._card_meta.configure(text="")
        self._card_desc.configure(text="")
        self._playlist_box.grid_forget()

        def _worker() -> None:
            try:
                info = fetch_media_info(url)
                thumb_bytes = fetch_thumbnail_bytes(info.thumbnail_url)
                self.after(0, self._apply_preview, info, thumb_bytes, None)
            except Exception as exc:
                self.after(0, self._apply_preview, None, None, str(exc))

        threading.Thread(target=_worker, daemon=True).start()

    def _apply_preview(
        self, info: MediaInfo | None, thumb_bytes: bytes | None, err: str | None
    ) -> None:
        if not self.winfo_exists():
            return
        self._fetch_btn.configure(state="normal")
        if err or not info:
            self._card_title.configure(text="Preview unavailable")
            self._card_meta.configure(text=(err or "")[:80])
            self._open_btn.configure(state="disabled")
            return

        self._current_info = info
        self._available_video_qualities = info.available_qualities
        self._sync_quality_options()

        self._card_title.configure(text=info.title)
        meta_parts = [p for p in (info.channel, info.duration_str) if p]
        if info.is_playlist:
            meta_parts.append(f"Playlist ({len(info.entries)} items)")
        self._card_meta.configure(text="  |  ".join(meta_parts))

        short_desc = " ".join(info.description.split())
        if len(short_desc) > 130:
            short_desc = short_desc[:127] + "..."
        self._card_desc.configure(text=short_desc)
        self._open_btn.configure(state="normal")

        photo = _bytes_to_photo(thumb_bytes, (160, 90))
        if photo:
            self._preview_photo = photo
            self._thumb_label.configure(image=photo, text="", width=160, height=90)
        else:
            self._thumb_label.configure(image="", text="No image", width=22, height=5)

        if info.is_playlist and info.entries:
            self._playlist_box.delete(0, tk.END)
            for idx, entry in enumerate(info.entries, 1):
                dur = f" [{entry.duration_str}]" if entry.duration_str else ""
                self._playlist_box.insert(tk.END, f"{idx}. {entry.title}{dur}")
            self._playlist_box.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        else:
            self._playlist_box.grid_forget()

    def _on_playlist_item_dblclick(self, _event=None) -> None:
        if not self._current_info or not self._current_info.entries:
            return
        sel = self._playlist_box.curselection()
        if not sel:
            return
        entry = self._current_info.entries[sel[0]]
        self._url_var.set(entry.url)
        self._fetch_preview()

    def _open_current_url(self) -> None:
        url = self._current_info.url if self._current_info else self._url_var.get().strip()
        if url:
            webbrowser.open(url)

    def _set_running(self, running: bool) -> None:
        self._is_running = running
        self._download_btn.configure(state="disabled" if running else "normal")
        self._browse_btn.configure(state="disabled" if running else "normal")
        self._url_entry.configure(state="disabled" if running else "normal")
        self._cancel_btn.configure(
            state="normal" if running else "disabled",
            fg=TEXT if running else MUTED,
        )

    def _start_download(self) -> None:
        if self._is_running:
            return
        url = self._url_var.get().strip()
        if not url:
            self._status_var.set("Enter a URL first")
            self._status_label.configure(fg=DANGER)
            return

        self._save_settings()
        self._cancel_event.clear()
        self._set_running(True)
        self._progress_var.set(0.0)
        self._item_var.set("")
        self._status_var.set("Starting...")
        self._status_label.configure(fg=MUTED)

        fmt = self.settings.media_format
        quality = self.settings.quality
        target_dir = Path(self.settings.download_dir)

        def _worker() -> None:
            try:
                download_media(
                    url=url,
                    output_dir=target_dir,
                    media_format=fmt,
                    quality=quality,
                    progress_callback=lambda p: self.after(0, self._handle_progress, p),
                    cancel_check=self._cancel_event.is_set,
                )
            except Exception as exc:
                msg = "Cancelled" if self._cancel_event.is_set() else str(exc)
                self.after(
                    0,
                    self._handle_progress,
                    DownloadProgress(status="error", percent=0.0, detail=msg),
                )

        threading.Thread(target=_worker, daemon=True).start()

    def _cancel_download(self) -> None:
        if self._is_running:
            self._cancel_event.set()
            self._status_var.set("Cancelling...")

    def _handle_progress(self, progress: DownloadProgress) -> None:
        if not self.winfo_exists():
            return
        self._progress_var.set(progress.percent)
        if progress.title:
            self._item_var.set(progress.title[:70])
        self._status_var.set(progress.detail)

        if progress.status == "done":
            self._status_label.configure(fg=SUCCESS)
            self._set_running(False)
        elif progress.status == "error":
            self._status_label.configure(fg=DANGER)
            self._set_running(False)
        else:
            self._status_label.configure(fg=MUTED)

    def _on_close(self) -> None:
        self._cancel_event.set()
        if self._browser_proc and self._browser_proc.poll() is None:
            self._browser_proc.terminate()
        self.destroy()
