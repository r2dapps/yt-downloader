from __future__ import annotations

import ctypes
import os
import shutil
from pathlib import Path

from state.settings import get_app_dir

_WINMM = ctypes.windll.winmm
_ALIAS = "ytdl_audio"


def _mci(cmd: str) -> tuple[int, str]:
    buf = ctypes.create_unicode_buffer(512)
    err = _WINMM.mciSendStringW(cmd, buf, 511, 0)
    return int(err), buf.value


def _short_path(path: Path) -> str:
    full = str(path.resolve())
    buf = ctypes.create_unicode_buffer(512)
    res = ctypes.windll.kernel32.GetShortPathNameW(full, buf, 512)
    return buf.value if res > 0 else full


class NativeAudioPlayer:
    """Zero-dependency Windows MCI player for offline MP3/M4A playback."""

    def __init__(self) -> None:
        self.current_path: Path | None = None
        self.is_paused = False
        self._tmp_link: Path | None = None

    def _prepare_playable_path(self, path: Path) -> str:
        safe = _short_path(path).replace('"', "")
        if len(safe) < 240:
            return safe
        tmp = get_app_dir() / f".play_tmp{path.suffix.lower()}"
        tmp.unlink(missing_ok=True)
        try:
            os.link(path.resolve(), tmp)
        except OSError:
            shutil.copy2(path.resolve(), tmp)
        self._tmp_link = tmp
        return str(tmp)

    def play(self, path: Path) -> bool:
        self.stop()
        safe = self._prepare_playable_path(path)
        err, _ = _mci(f'open "{safe}" type mpegvideo alias {_ALIAS}')
        if err != 0:
            err, _ = _mci(f'open "{safe}" alias {_ALIAS}')
            if err != 0:
                self.stop()
                return False
        err, _ = _mci(f"play {_ALIAS}")
        if err != 0:
            self.stop()
            return False
        self.current_path = path
        self.is_paused = False
        return True

    def pause_resume(self) -> bool:
        if not self.current_path:
            return False
        if self.is_paused:
            err, _ = _mci(f"resume {_ALIAS}")
            if err == 0:
                self.is_paused = False
            return err == 0
        err, _ = _mci(f"pause {_ALIAS}")
        if err == 0:
            self.is_paused = True
        return err == 0

    def stop(self) -> None:
        _mci(f"stop {_ALIAS}")
        _mci(f"close {_ALIAS}")
        if self._tmp_link:
            self._tmp_link.unlink(missing_ok=True)
            self._tmp_link = None
        self.current_path = None
        self.is_paused = False

    def status(self) -> str:
        if not self.current_path:
            return "stopped"
        err, val = _mci(f"status {_ALIAS} mode")
        return val.strip().lower() if err == 0 else "stopped"
