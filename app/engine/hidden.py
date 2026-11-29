"""Mark a folder as hidden in Windows. For tidiness only, not for security."""

import logging
import sys
from pathlib import Path

log = logging.getLogger(__name__)

_HIDDEN = 0x2                 # FILE_ATTRIBUTE_HIDDEN
_FAILED = 0xFFFFFFFF          # INVALID_FILE_ATTRIBUTES


def hide_folder(folder: Path) -> None:
    """Failing to hide is logged and ignored: the download matters more."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        get = kernel.GetFileAttributesW
        get.argtypes, get.restype = [wintypes.LPCWSTR], wintypes.DWORD
        set_ = kernel.SetFileAttributesW
        set_.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
        set_.restype = wintypes.BOOL
        current = get(str(folder))
        if current == _FAILED or not set_(str(folder), current | _HIDDEN):
            log.warning("Couldn't hide %s (Windows error %s)",
                        folder, ctypes.get_last_error())
    except OSError:
        log.warning("Couldn't hide %s", folder, exc_info=True)
