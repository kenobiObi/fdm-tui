"""FDM-TUI: a terminal download manager inspired by Free Download Manager."""

import logging

__version__ = "1.1.0"

# Without this, Python would print warnings on the terminal used by the interface
logging.getLogger("fdm_tui").addHandler(logging.NullHandler())
