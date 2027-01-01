# TV Portugal

A simple, lightweight Linux Mint & Flatpak desktop application for watching public free-to-air Portuguese TV channels, radio stations, and live cameras from the open [M3UPT](https://m3upt.com) playlist (`https://m3upt.com/iptv`).

## Features

- **Built-in GStreamer HLS video player** (`playbin` + `gtksink`) with automatic reconnect — completely self-contained inside Flatpak
- **Optional external `mpv` backend** when `mpv` is installed outside Flatpak (toggle from the main menu)
- **Fast search & category filtering** (`All Categories`, `Favorites`, and parsed `group-title` categories)
- **Favorites** saved locally in your XDG config directory
- **Playlist caching** for instant startup and offline browsing
- **Custom M3U/M3U8 playlist URL** support from the menu
- **Fullscreen mode**, volume/mute controls, audio-only radio view, and keyboard shortcuts
- **English (default) & Portuguese (`pt`)** translations via `gettext`

## Quick Run (from source)

```bash
chmod +x scripts/run.sh
./scripts/run.sh
```

Requirements when running directly from source:
- Python 3 + PyGObject (`python3-gi`)
- GTK 3 (`gir1.2-gtk-3.0`)
- GStreamer 1.0 (`gir1.2-gstreamer-1.0`, `gstreamer1.0-gtk3`, `gstreamer1.0-plugins-good`, `gstreamer1.0-plugins-bad`)

## Easy Flatpak Install (Local Build)

This installs TV Portugal directly into your Linux Mint application menu inside a sandboxed Flatpak:

```bash
chmod +x flatpak/install-flatpak.sh
./flatpak/install-flatpak.sh
```

To run it from the terminal:

```bash
flatpak run io.github.joaoestevesflutter.tvportugal
```

## Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+F` | Focus channel search |
| `Ctrl+R` / `F5` | Refresh playlist |
| `Double-click` / `Enter` | Play selected channel |
| `Space` | Play / Pause |
| `M` | Mute / Unmute |
| `F` / `F11` | Toggle fullscreen |
| `Esc` | Exit fullscreen |
| `Ctrl+Q` | Quit |

## Publishing to the Linux Mint Software Manager (Flathub)

Linux Mint's Software Manager installs Flatpak apps from **Flathub**. See [FLATHUB_SUBMISSION.md](FLATHUB_SUBMISSION.md) for the exact step-by-step approval checklist.

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
