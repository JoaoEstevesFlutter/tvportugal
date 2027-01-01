"""Robust M3U/M3U8 IPTV playlist parser."""

import re
from dataclasses import dataclass
from typing import Dict, List, Optional
from urllib.parse import urljoin, urlparse

_ATTR_RE = re.compile(r'([A-Za-z0-9_-]+)="([^"]*)"')
_ALLOWED_SCHEMES = {"http", "https"}


@dataclass(frozen=True)
class Channel:
    name: str
    url: str
    group: str = "Other"
    logo: str = ""
    tvg_id: str = ""
    user_agent: str = ""
    referrer: str = ""

    @property
    def key(self) -> str:
        """Stable identifier used for favorites and remembering the last channel."""
        if self.tvg_id:
            return f"id:{self.tvg_id}"
        return f"name:{self.name.strip().lower()}"


def _split_extinf_name(extinf_line: str) -> str:
    """Return display name after the last comma outside double quotes."""
    in_quotes = False
    comma_idx = -1
    for idx, ch in enumerate(extinf_line):
        if ch == '"':
            in_quotes = not in_quotes
        elif ch == "," and not in_quotes:
            comma_idx = idx
    if comma_idx == -1:
        return ""
    return extinf_line[comma_idx + 1 :].strip()


def _parse_attrs(extinf_line: str) -> Dict[str, str]:
    attrs: Dict[str, str] = {}
    for match in _ATTR_RE.finditer(extinf_line):
        attrs[match.group(1).lower()] = match.group(2).strip()
    return attrs


def parse_m3u(content: str, base_url: Optional[str] = None) -> List[Channel]:
    """Parse an M3U/M3U8 playlist into a list of Channel objects.

    Only http:// and https:// stream URLs are included.
    """
    if not content:
        return []

    # Strip UTF-8 BOM if present.
    if content.startswith("\ufeff"):
        content = content.lstrip("\ufeff")

    channels: List[Channel] = []
    seen_urls = set()

    current_name = ""
    current_group = ""
    current_logo = ""
    current_tvg_id = ""
    current_user_agent = ""
    current_referrer = ""

    def reset_entry() -> None:
        nonlocal current_name, current_group, current_logo
        nonlocal current_tvg_id, current_user_agent, current_referrer
        current_name = ""
        current_group = ""
        current_logo = ""
        current_tvg_id = ""
        current_user_agent = ""
        current_referrer = ""

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if line.startswith("#EXTINF"):
            attrs = _parse_attrs(line)
            display_name = _split_extinf_name(line)
            current_name = display_name or attrs.get("tvg-name", "") or "Unnamed Channel"
            current_group = attrs.get("group-title", "") or current_group
            current_logo = attrs.get("tvg-logo", "")
            current_tvg_id = attrs.get("tvg-id", "")
            continue

        if line.startswith("#EXTGRP:"):
            group_val = line[len("#EXTGRP:") :].strip()
            if group_val:
                current_group = group_val
            continue

        if line.startswith("#EXTVLCOPT:"):
            opt = line[len("#EXTVLCOPT:") :].strip()
            lower_opt = opt.lower()
            if lower_opt.startswith("http-user-agent="):
                current_user_agent = opt.split("=", 1)[1].strip().strip("\"'")
            elif lower_opt.startswith("http-referrer=") or lower_opt.startswith("http-referer="):
                current_referrer = opt.split("=", 1)[1].strip().strip("\"'")
            continue

        if line.startswith("#"):
            continue

        url = urljoin(base_url, line) if base_url else line
        parsed = urlparse(url)
        if parsed.scheme.lower() not in _ALLOWED_SCHEMES or not parsed.netloc:
            reset_entry()
            continue

        if url in seen_urls:
            reset_entry()
            continue
        seen_urls.add(url)

        channels.append(
            Channel(
                name=current_name or parsed.path.rsplit("/", 1)[-1] or parsed.netloc,
                url=url,
                group=current_group.strip() or "Other",
                logo=current_logo,
                tvg_id=current_tvg_id,
                user_agent=current_user_agent,
                referrer=current_referrer,
            )
        )
        reset_entry()

    return channels


def extract_groups(channels: List[Channel]) -> List[str]:
    """Return sorted unique channel group names."""
    groups = {ch.group for ch in channels if ch.group}
    return sorted(groups, key=lambda g: g.casefold())
