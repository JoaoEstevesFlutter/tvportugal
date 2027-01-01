"""Unit tests for the M3U/M3U8 playlist parser."""

import unittest

from tv_portugal.m3u_parser import extract_groups, parse_m3u


class TestM3UParser(unittest.TestCase):
    def test_parses_extinf_attributes_and_groups(self) -> None:
        playlist = """\ufeff#EXTM3U
#EXTINF:-1 tvg-id="rtp1.pt" tvg-name="RTP 1" tvg-logo="https://example.com/rtp1.png" group-title="General, Free",RTP 1 HD
#EXTVLCOPT:http-user-agent=CustomUA/1.0
#EXTVLCOPT:http-referrer=https://www.rtp.pt/
https://example.com/rtp1/index.m3u8

#EXTINF:-1 group-title="News",SIC Notícias
https://example.com/sicn/index.m3u8
"""
        channels = parse_m3u(playlist)
        self.assertEqual(len(channels), 2)

        rtp1 = channels[0]
        self.assertEqual(rtp1.name, "RTP 1 HD")
        self.assertEqual(rtp1.group, "General, Free")
        self.assertEqual(rtp1.tvg_id, "rtp1.pt")
        self.assertEqual(rtp1.logo, "https://example.com/rtp1.png")
        self.assertEqual(rtp1.user_agent, "CustomUA/1.0")
        self.assertEqual(rtp1.referrer, "https://www.rtp.pt/")
        self.assertEqual(rtp1.key, "id:rtp1.pt")

        sicn = channels[1]
        self.assertEqual(sicn.name, "SIC Notícias")
        self.assertEqual(sicn.group, "News")
        self.assertEqual(sicn.key, "name:sic notícias")

        self.assertEqual(extract_groups(channels), ["General, Free", "News"])

    def test_handles_extgrp_and_relative_urls(self) -> None:
        playlist = """#EXTM3U
#EXTGRP:Radio
#EXTINF:-1,Antena 1
streams/antena1.m3u8
"""
        channels = parse_m3u(playlist, base_url="https://m3upt.com/iptv")
        self.assertEqual(len(channels), 1)
        self.assertEqual(channels[0].group, "Radio")
        self.assertEqual(channels[0].url, "https://m3upt.com/streams/antena1.m3u8")

    def test_skips_disallowed_schemes_and_duplicates(self) -> None:
        playlist = """#EXTM3U
#EXTINF:-1,Local File
file:///etc/passwd
#EXTINF:-1,Valid 1
https://example.com/stream.m3u8
#EXTINF:-1,Duplicate
https://example.com/stream.m3u8
#EXTINF:-1,Javascript
javascript:alert(1)
"""
        channels = parse_m3u(playlist)
        self.assertEqual(len(channels), 1)
        self.assertEqual(channels[0].name, "Valid 1")


if __name__ == "__main__":
    unittest.main()
