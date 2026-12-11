"""Start point of the packaged app (PyInstaller runs this file)."""

import sys

from app.main import main

if __name__ == "__main__":
    sys.exit(main())
