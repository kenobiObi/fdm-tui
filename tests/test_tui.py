"""Interface tests, using Textual's test pilot."""

import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import asyncio
import tempfile
from pathlib import Path

import server
from fdm_tui.config import Config
from fdm_tui.manager import DownloadManager
from fdm_tui.ui.app import FdmApp
from textual.widgets import DataTable, Input, Static, TextArea

server.start(8766)
BASE = "http://127.0.0.1:8766"


async def main():
    tmp = Path(tempfile.mkdtemp())
    cfg = Config(download_dir=str(tmp / "dl"))
    manager = DownloadManager(cfg, tmp / "state.json")
    app = FdmApp(cfg, manager,
                 f"{BASE}/small.txt\n{BASE}/cd.pdf -o 'Movie [1080p].pdf'\nftp://bad/x")
    async with app.run_test(size=(150, 45)) as pilot:
        await pilot.pause(0.5)
        table = app.query_one(DataTable)
        assert table.row_count == 2, table.row_count  # the ftp:// line is refused
        for _ in range(30):
            await pilot.pause(0.3)
            if all(d.status == "completed" for d in manager.downloads):
                break
        assert all(d.status == "completed" for d in manager.downloads), \
            [(d.status, d.error) for d in manager.downloads]
        await pilot.pause(1.2)
        row = [str(cell) for cell in table.get_row_at(1)]
        print("row:", row)
        assert "Movie [1080p].pdf" in row[1] and "Completed" in row[6]  # brackets survive

        # add dialog
        await pilot.press("a")
        await pilot.pause(0.3)
        assert len(app.screen_stack) == 2
        text_area = app.screen.query_one(TextArea)
        assert text_area.has_focus
        text_area.text = f"{BASE}/big.bin -n 4\n{BASE}/norange.bin"
        await pilot.press("ctrl+s")
        await pilot.pause(0.5)
        assert len(app.screen_stack) == 1 and table.row_count == 4, (len(app.screen_stack), table.row_count)
        await pilot.press("a")
        await pilot.pause(0.3)
        await pilot.press("escape")
        await pilot.pause(0.3)
        assert len(app.screen_stack) == 1
        # shortcuts must not fire while typing in a dialog
        await pilot.press("a")
        await pilot.pause(0.3)
        await pilot.press("p", "d")
        await pilot.pause(0.2)
        assert len(app.screen_stack) == 2 and app.screen.query_one(TextArea).text == "pd"
        await pilot.press("escape")
        await pilot.pause(0.3)

        for _ in range(60):
            await pilot.pause(0.3)
            if all(d.status in ("completed", "error") for d in manager.downloads):
                break
        print("statuses:", [(d.id, d.status, d.error) for d in manager.downloads])
        assert all(d.status == "completed" for d in manager.downloads)

        # filter
        await pilot.press("t")
        await pilot.pause(0.2)
        await pilot.press("t")
        await pilot.pause(0.2)
        assert app.filter_index == 2 and table.row_count == 0
        for _ in range(3):
            await pilot.press("t")
        await pilot.pause(0.3)
        assert app.filter_index == 0 and table.row_count == 4

        # reorder with [ and ]
        table.move_cursor(row=1)
        await pilot.pause(0.1)
        selected_id = app._selected().id
        await pilot.press("left_square_bracket")
        await pilot.pause(0.3)
        assert manager.downloads[0].id == selected_id
        await pilot.press("right_square_bracket")
        await pilot.pause(0.3)
        assert manager.downloads[1].id == selected_id

        # details and help
        await pilot.press("i")
        await pilot.pause(0.5)
        assert len(app.screen_stack) == 2
        content = str(app.screen.query_one("#content", Static).render())
        assert "Segment map" in content, content
        await pilot.press("escape")
        await pilot.pause(0.3)
        assert len(app.screen_stack) == 1
        await pilot.press("h")
        await pilot.pause(0.3)
        assert len(app.screen_stack) == 2
        await pilot.press("escape")
        await pilot.pause(0.3)

        # speed limit
        await pilot.press("l")
        await pilot.pause(0.3)
        app.screen.query_one(Input).value = "500"
        await pilot.press("enter")
        await pilot.pause(0.3)
        assert cfg.speed_limit_kb == 500 and manager.limiter.rate == 512000
        await pilot.press("l")
        await pilot.pause(0.3)
        app.screen.query_one(Input).value = "0"
        await pilot.press("enter")
        await pilot.pause(0.3)

        # settings (valid, then invalid)
        await pilot.press("s")
        await pilot.pause(0.4)
        app.screen.query_one("#s-max_concurrent", Input).value = "5"
        await pilot.press("ctrl+s")
        await pilot.pause(0.4)
        assert cfg.max_concurrent == 5 and len(app.screen_stack) == 1
        await pilot.press("s")
        await pilot.pause(0.4)
        app.screen.query_one("#s-time_window", Input).value = "bad"
        await pilot.press("ctrl+s")
        await pilot.pause(0.3)
        assert len(app.screen_stack) == 2  # refused: the dialog stays open
        await pilot.press("escape")
        await pilot.pause(0.3)

        # end action cycles none -> quit -> sleep -> shutdown -> none
        await pilot.press("e")
        await pilot.pause(0.2)
        assert cfg.end_action == "quit"
        await pilot.press("e", "e", "e")
        await pilot.pause(0.2)
        assert cfg.end_action == "none"

        # remove, then remove with files (confirmation)
        count = table.row_count
        await pilot.press("d")
        await pilot.pause(0.3)
        assert table.row_count == count - 1
        download = app._selected()
        path = download.path
        await pilot.press("D")
        await pilot.pause(0.3)
        assert len(app.screen_stack) == 2
        await pilot.click("#yes")
        await pilot.pause(0.4)
        assert table.row_count == count - 2 and not Path(path).exists()

        # clear completed, toolbar button
        await pilot.press("C")
        await pilot.pause(0.3)
        assert table.row_count == 0
        await pilot.click("#btn-add")
        await pilot.pause(0.3)
        assert len(app.screen_stack) == 2
        await pilot.press("escape")
        await pilot.pause(0.3)

        # grab the links of a page
        await pilot.press("g")
        await pilot.pause(0.3)
        app.screen.query_one(Input).value = f"{BASE}/page pdf,png"
        await pilot.press("enter")
        await pilot.pause(1.0)
        assert len(app.screen_stack) == 2, "a confirmation dialog was expected"
        await pilot.click("#yes")
        await pilot.pause(0.5)
        print("after grabbing:", [d.url for d in manager.downloads])
        assert len(manager.downloads) == 2

        print("status bar:", app.query_one("#status-bar", Static).render())

        # authentication dialog: a 401 opens it, the password is masked, a login unlocks the download
        for _ in range(30):  # let the grabbed downloads finish
            await pilot.pause(0.2)
            if not any(d.status in ("downloading", "queued") for d in manager.downloads):
                break
        app.add_text(f"{BASE}/secret.bin")
        for _ in range(30):
            await pilot.pause(0.2)
            if len(app.screen_stack) == 2:
                break
        assert len(app.screen_stack) == 2, "the login dialog was expected"
        assert app.screen.query_one("#auth-password", Input).password is True
        app.screen.query_one("#auth-user", Input).value = "alice"
        await pilot.press("enter")  # moves to the password field
        await pilot.pause(0.2)
        app.screen.query_one("#auth-password", Input).value = "s3cret"
        await pilot.press("enter")  # submits
        secret = manager.downloads[-1]
        for _ in range(60):
            await pilot.pause(0.3)
            if secret.status in ("completed", "error"):
                break
        assert secret.status == "completed", (secret.status, secret.error)
        assert len(app.screen_stack) == 1
        print("authentication dialog OK")

        # cookies: the --cookies option works from the add dialog, and settings reject a bad file
        cookies_file = tmp / "cookies.txt"
        cookies_file.write_text("127.0.0.1\tFALSE\t/\tFALSE\t0\tsession\tabc123\n")
        app.add_text(f"{BASE}/cookie.bin --cookies {cookies_file}")
        cookie_download = manager.downloads[-1]
        for _ in range(60):
            await pilot.pause(0.3)
            if cookie_download.status in ("completed", "error"):
                break
        assert cookie_download.status == "completed", (cookie_download.status, cookie_download.error)
        await pilot.press("s")
        await pilot.pause(0.4)
        app.screen.query_one("#s-cookies_file", Input).value = str(tmp / "missing-cookies.txt")
        await pilot.press("ctrl+s")
        await pilot.pause(0.3)
        assert len(app.screen_stack) == 2  # refused: the dialog stays open
        app.screen.query_one("#s-cookies_file", Input).value = str(cookies_file)
        await pilot.press("ctrl+s")
        await pilot.pause(0.4)
        assert len(app.screen_stack) == 1 and cfg.cookies_file == str(cookies_file)
        cfg.cookies_file = ""
        print("cookies dialog OK")

        # quitting with a download in progress asks for confirmation
        manager.set_speed_limit(300)
        app.add_text(f"{BASE}/big.bin?slow")
        await pilot.pause(1.5)
        assert any(d.status == "downloading" for d in manager.downloads)
        await pilot.press("q")
        await pilot.pause(0.4)
        assert len(app.screen_stack) == 2, "a quit confirmation was expected"
        await pilot.click("#no")
        await pilot.pause(0.4)
        assert len(app.screen_stack) == 1 and app.is_running
        assert any(d.status == "downloading" for d in manager.downloads)
        await pilot.press("q")
        await pilot.pause(0.4)
        await pilot.click("#yes")
        await pilot.pause(0.5)
        print("quit confirmation OK")
    reloaded = DownloadManager(cfg, tmp / "state.json")
    reloaded.load_state()
    interrupted = [d for d in reloaded.downloads if d.url.endswith("big.bin?slow")]
    assert interrupted and interrupted[0].status == "queued" and interrupted[0].done > 0
    assert "s3cret" not in (tmp / "state.json").read_text()
    print("reloaded:", len(reloaded.downloads))
    print("TUI OK")


asyncio.run(main())
