# FDM-TUI

English | [Français](README.fr.md)

A terminal download manager written in Python (asyncio + [Textual](https://textual.textualize.io/)), inspired by Free Download Manager.

## Features

- **Accelerated downloads** with multiple connections (up to 32 segments) and dynamic splitting
- **Pause / resume**, including after a restart (state saved in `~/.config/fdm_tui/`)
- **Download queue** with an adjustable number of simultaneous downloads and reordering
- **Speed limit**, global and per file
- **Automatic retries** with increasing delays, plus backup **mirrors**
- **Automatic sorting by category** (Videos, Music, Images, Documents, Archives, Programs, Torrents)
- **Batch downloads**: `http://site/img[001-050].jpg`
- **Web page grabber** with an extension filter
- **Videos** (YouTube, Vimeo…) via [yt-dlp](https://github.com/yt-dlp/yt-dlp)
- **Torrents** (magnet links and `.torrent` files) via libtorrent
- **Scheduler**: allowed time window, end-of-queue action (quit / sleep / shutdown)
- **Per-link options**: referer, cookies, headers, file name, folder, segments
- **Checksum verification** (MD5, SHA-1, SHA-256, SHA-512)
- HTTP / SOCKS5 proxy, clipboard monitoring, list import / export

## Installation

```bash
git clone https://github.com/kenobiObi/fdm-tui.git && cd fdm-tui
chmod +x install.sh
bash install.sh
```

Optional features:

```bash
bash install.sh --video adds yt-dlp
bash install.sh --torrent adds libtorrent via pip
bash install.sh --all adds both
bash install.sh --system-site-packages allows the venv to see system packages—useful when python3-libtorrent is installed via dnf
bash install.sh --uninstall performs an uninstallation
```


## Usage

```bash
tfdm
tfdm "https://site/files.iso" -d ~/Downloads
tfdm -f liens.txt
```

Press `h` in the application for help.

| Key | Action |
|---|---|
| `a` | Add links (multi-line, with options) |
| `g` | Grab the links from a web page |
| `m` / `x` | Import / export a list |
| `p` / `P` | Pause-resume / pause all |
| `r` | Restart |
| `d` / `D` | Remove / remove and delete the files |
| `C` | Clear completed downloads |
| `[` / `]` | Move up / down in the queue |
| `t` | Change filter |
| `l` | Global speed limit |
| `s` | Settings |
| `e` | End-of-queue action |
| `c` | Monitor the clipboard |
| `i` / Enter | Details and segment map |
| `o` / `f` | Open the file / the folder |
| `q` | Quit |

## Security and logs

- `config.json` and `state.json` (in `~/.config/fdm_tui/`) are private (mode 600): they can contain the cookies, headers and URLs you added.
- When a server asks for a login (HTTP 401), a dialog asks for a username and password. They are kept **in memory only** and are never written to disk. Basic authentication is supported.
- Before resuming a download, the remote file is checked (`ETag` / `Last-Modified` with `If-Range`). If it changed, the download stops with an explicit error instead of producing a corrupted file; press `r` to restart it.
- Logs go to `~/.local/state/fdm_tui/fdm_tui.log` (rotating, mode 600). URLs are logged without credentials or query strings, and headers are never logged. Use `--debug` for more detail, or press `L` to open the log.
- Quitting while downloads are in progress asks for confirmation.

## Project layout

```
fdm_tui/
├── cli.py           command-line entry point
├── config.py        user settings
├── constants.py     paths, categories, units
├── limiter.py       bandwidth limiting (token bucket)
├── log.py           private rotating log file
├── manager.py       queue, scheduler, persistence
├── models.py        Download, Segment, errors
├── parsing.py       links, option lines, checksums, web pages
├── utils.py         formatting, file names, system helpers
├── legacy.py        migration of data saved by older versions
├── backends/        http.py, video.py, torrent.py
└── ui/              app.py, screens.py, texts.py
```

## Tests

```bash
python3 tests/test_engine.py      # engine against a local HTTP server (~1 min)
python3 tests/test_tui.py         # interface via Textual's test pilot
python3 tests/test_migration.py   # loading of data saved by older versions
```

### Line syntax

```
URL [URL…] [-o name] [-d folder] [-r referer] [-c "cookie"] [-H "Key: value"]
           [-n segments] [-m mirror] [--checksum sha256:…] [--limite KB/s]
           [-v] [-q 720|best|audio]
```

## Tests

```bash
python3 tests/test_moteur.py   # engine against a local HTTP server (~1 min)
python3 tests/test_tui.py      # interface via Textual's test pilot
```

## Limitations

No browser extension, no FTP, no full web page downloads and no media conversion.

## Disclaimer

Only use this tool to download content you have the right to download.

## License

MIT — see [LICENSE](LICENSE).
