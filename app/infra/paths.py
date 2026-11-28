"""Where the app keeps its files. Packaging (Milestone 7) will revisit this."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = PROJECT_ROOT / "tools"
LOGS_DIR = PROJECT_ROOT / "logs"
