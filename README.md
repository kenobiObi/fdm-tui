# FDM-TUI


[![CI](https://github.com/kenobiObi/fdm-tui/actions/workflows/ci.yml/badge.svg)](https://github.com/kenobiObi/fdm-tui/actions/workflows/ci.yml)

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
- **Cookie import** (`cookies.txt`) for sites that need a login
- HTTP / SOCKS5 proxy, clipboard monitoring, list import / export

## Screenshots

![Main screen](docs/screenshots/main.png)

| Add dialog | Download details |
|---|---|
| ![Add dialog](docs/screenshots/add-dialog.png) | ![Download details](docs/screenshots/details.png) |

## Installation

### Quick install (`tfdm` command)

```bash
git clone https://github.com/kenobiObi/fdm-tui.git
cd fdm-tui
bash install.sh          # add --all for video and torrent support
tfdm
```

Run `bash install.sh` again to update, or `bash install.sh --uninstall` to remove it.

### Manual install

```bash
git clone https://github.com/kenobiObi/fdm-tui.git
cd fdm-tui
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python3 -m fdm_tui
```

Optional features:

```bash
pip install yt-dlp          # videos
pip install libtorrent      # torrents (or: sudo dnf install python3-libtorrent)
```

On Fedora, if libtorrent was installed with `dnf`, create the venv with `--system-site-packages`.
For clipboard monitoring: `wl-clipboard` (Wayland), `xclip` or `xsel` (X11).
`socks5://` proxies require `pip install "httpx[socks]"`.

You can also run `./run.sh`, which creates the venv on the first launch and then starts the application.

## Usage

```bash
tfdm                                   # or: python3 -m fdm_tui
tfdm "https://site/file.iso" "magnet:?xt=..." -d ~/Downloads
tfdm -f links.txt
```

Command-line options: `-d/--dir` (download folder), `-f/--file` (links file), `--proxy`, `--concurrent` (simultaneous downloads), `--limit` (global limit in KB/s), `--cookies` (cookies.txt file), `--debug` (verbose log).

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
| `L` | Open the log file |
| `q` | Quit |

### Line syntax

```
URL [URL…] [-o name] [-d folder] [-r referer] [-c "cookie"] [-H "Key: value"]
           [-n segments] [-m mirror] [--checksum sha256:…] [--limit KB/s]
           [--cookies cookies.txt] [-v] [-q 720|best|audio]
```

## Sites that need a login (cookies)

1. Log in to the site in your browser.
2. Export your cookies with a browser extension that produces a `cookies.txt` file (Netscape format, the one used by curl, wget and yt-dlp).
3. Give the file to FDM-TUI:
   - for one link: add `--cookies ~/cookies.txt` to its line in the add dialog (`a`);
   - for every download: Settings (`s`) > *Cookies file*, or start with `tfdm --cookies ~/cookies.txt`.

Only the cookies that belong to the requested site are sent (domain, path, `Secure` flag and expiry are respected, including after redirects). Cookie values are never saved: only the path of the file is stored. The file contains your sessions, so keep it private (`chmod 600 cookies.txt`); a warning is shown if other users can read it. Video downloads use the same file through yt-dlp.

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
├── cookies.py       cookies.txt import
├── limiter.py       bandwidth limiting (token bucket)
├── log.py           private rotating log file
├── manager.py       queue, scheduler, persistence
├── models.py        Download, Segment, errors
├── parsing.py       links, option lines, checksums, web pages
├── utils.py         formatting, file names, system helpers
├── legacy.py        migration of data saved by older versions
├── backends/        http.py, video.py, torrent.py
└── ui/              app.py, screens.py, texts.py
scripts/take_screenshots.py   generates the README screenshots
docs/screenshots/             the screenshots (SVG and PNG)
.github/workflows/ci.yml      continuous integration
```

## Tests

```bash
python3 tests/test_engine.py      # engine against a local HTTP server (~1 min)
python3 tests/test_tui.py         # interface via Textual's test pilot
python3 tests/test_migration.py   # loading of data saved by older versions
```

## Development

```bash
pip install -r requirements-dev.txt
ruff check .                                   # lint
python3 scripts/take_screenshots.py --png      # refresh docs/screenshots/
```

The continuous integration (GitHub Actions) runs the linters, the three test suites on Python 3.10 to 3.13, and checks that the package and `install.sh` install correctly.

## Limitations

No browser extension, no FTP, no full web page downloads and no media conversion.

## Disclaimer

Only use this tool to download content you have the right to download.

## License

MIT — see [LICENSE](LICENSE).
