"""XDG-compliant configuration, favorites, and playlist cache."""

import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List, Optional

from gi.repository import GLib

from . import DEFAULT_PLAYLIST_URL


log = logging.getLogger("tv_portugal.config")


def _config_dir() -> Path:
    return Path(GLib.get_user_config_dir()) / "tv-portugal"


def _cache_dir() -> Path:
    return Path(GLib.get_user_cache_dir()) / "tv-portugal"


@dataclass
class AppConfig:
    playlist_url: str = DEFAULT_PLAYLIST_URL
    favorites: List[str] = field(default_factory=list)
    volume: float = 0.8
    muted: bool = False
    window_width: int = 1040
    window_height: int = 640
    paned_position: int = 310
    player_backend: str = "gstreamer"  # "gstreamer" or "mpv"
    last_channel_id: str = ""
    language: str = "system"  # "system", "en", or "pt"

    @classmethod
    def config_path(cls) -> Path:
        return _config_dir() / "config.json"

    @classmethod
    def cache_path(cls) -> Path:
        return _cache_dir() / "playlist.m3u"

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "AppConfig":
        target = path or cls.config_path()
        if not target.is_file():
            return cls()
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        cfg = cls()
        if isinstance(raw.get("playlist_url"), str) and raw["playlist_url"].strip():
            cfg.playlist_url = raw["playlist_url"].strip()
        if isinstance(raw.get("favorites"), list):
            cfg.favorites = [str(item) for item in raw["favorites"] if item]
        if isinstance(raw.get("volume"), (int, float)):
            cfg.volume = max(0.0, min(1.0, float(raw["volume"])))
        if isinstance(raw.get("muted"), bool):
            cfg.muted = raw["muted"]
        if isinstance(raw.get("window_width"), int):
            cfg.window_width = max(640, raw["window_width"])
        if isinstance(raw.get("window_height"), int):
            cfg.window_height = max(420, raw["window_height"])
        if isinstance(raw.get("paned_position"), int):
            cfg.paned_position = max(200, raw["paned_position"])
        if raw.get("player_backend") in ("gstreamer", "mpv"):
            cfg.player_backend = raw["player_backend"]
        if isinstance(raw.get("last_channel_id"), str):
            cfg.last_channel_id = raw["last_channel_id"]
        if raw.get("language") in ("system", "en", "pt"):
            cfg.language = raw["language"]
        return cfg

    def save(self, path: Optional[Path] = None) -> None:
        target = path or self.config_path()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(asdict(self), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            tmp.replace(target)
        except OSError:
            pass

    def toggle_favorite(self, channel_key: str) -> bool:
        """Toggle a channel key in favorites. Returns True if now favorited."""
        if channel_key in self.favorites:
            self.favorites.remove(channel_key)
            return False
        self.favorites.append(channel_key)
        return True

    def is_favorite(self, channel_key: str) -> bool:
        return channel_key in self.favorites


def save_playlist_cache(content: str, path: Optional[Path] = None) -> None:
    target = path or AppConfig.cache_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".m3u.tmp")
        tmp.write_text(content, encoding="utf-8")
        tmp.replace(target)
    except OSError:
        pass


def load_playlist_cache(path: Optional[Path] = None) -> Optional[str]:
    target = path or AppConfig.cache_path()
    if not target.is_file():
        return None
    try:
        return target.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
