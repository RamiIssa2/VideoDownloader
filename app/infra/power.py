"""Turn the PC off (Windows only)."""

import logging
import subprocess
import sys

log = logging.getLogger(__name__)
_NO_WINDOW = 0x08000000


def shut_down_pc() -> bool:
    """Ask Windows to shut down now. Returns False if it couldn't."""
    if sys.platform != "win32":
        log.warning("Shutting down is only supported on Windows")
        return False
    try:
        subprocess.Popen(["shutdown", "/s", "/t", "0"], creationflags=_NO_WINDOW)
    except OSError:
        log.exception("Could not shut down the PC")
        return False
    log.info("Shutting down the PC")
    return True
