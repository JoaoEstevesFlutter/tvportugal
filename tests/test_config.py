"""Unit tests for XDG configuration persistence."""

import tempfile
import unittest
from pathlib import Path

from tv_portugal.config import AppConfig, load_playlist_cache, save_playlist_cache


class TestAppConfig(unittest.TestCase):
    def test_save_and_load_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg = AppConfig(
                playlist_url="https://example.com/list.m3u",
                favorites=["id:rtp1.pt"],
                volume=0.45,
                muted=True,
                window_width=1200,
                window_height=720,
                paned_position=350,
            )
            cfg.save(cfg_path)

            loaded = AppConfig.load(cfg_path)
            self.assertEqual(loaded.playlist_url, "https://example.com/list.m3u")
            self.assertEqual(loaded.favorites, ["id:rtp1.pt"])
            self.assertAlmostEqual(loaded.volume, 0.45)
            self.assertTrue(loaded.muted)
            self.assertEqual(loaded.window_width, 1200)
            self.assertEqual(loaded.window_height, 720)
            self.assertEqual(loaded.paned_position, 350)

    def test_toggle_favorite(self) -> None:
        cfg = AppConfig()
        self.assertTrue(cfg.toggle_favorite("id:rtp1.pt"))
        self.assertTrue(cfg.is_favorite("id:rtp1.pt"))
        self.assertFalse(cfg.toggle_favorite("id:rtp1.pt"))
        self.assertFalse(cfg.is_favorite("id:rtp1.pt"))

    def test_playlist_cache_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "playlist.m3u"
            self.assertIsNone(load_playlist_cache(cache_path))
            save_playlist_cache("#EXTM3U\n", cache_path)
            self.assertEqual(load_playlist_cache(cache_path), "#EXTM3U\n")


if __name__ == "__main__":
    unittest.main()
