# Changelog

## 1.1.0

### Security
- `config.json` and `state.json` are now written with private permissions (mode 600), and their folder with mode 700. Existing files are fixed the next time they are saved.
- Credentials typed in the login dialog are kept in memory only and never saved.
- Credentials embedded in URLs (`user:password@host`) are hidden in the interface and in exported lists.

### Reliability
- Resuming a download now checks that the remote file did not change (`ETag` / `Last-Modified` sent as `If-Range`). A changed file stops the download with a clear error instead of producing a corrupted file.
- Quitting while downloads are in progress now asks for confirmation.

### Features
- HTTP 401 answers open a login dialog (Basic authentication). The credentials are reused for every download from the same site during the session.
- A rotating log file (`~/.local/state/fdm_tui/fdm_tui.log`, mode 600) records what happens, with URLs redacted. `--debug` makes it more verbose, and the `L` key opens it.

## 1.0.0

- Initial release: multi-connection downloads, queue, scheduler, speed limits, videos (yt-dlp), torrents (libtorrent), batch downloads, page grabber.
- The code and the interface are in English. Data saved by earlier versions is migrated automatically.
