"""Run an external program, stopping its whole process tree if needed."""

import os
import signal
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class ProcessResult:
    returncode: int
    stdout: str
    stderr: str


def kill_tree(process: subprocess.Popen) -> None:
    """Stop a process and its children (yt-dlp.exe starts child processes)."""
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(process.pid)],
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=False,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def run_process(command: Sequence[str], timeout: float) -> ProcessResult:
    """Run a command and capture UTF-8 output. Raises TimeoutExpired or OSError."""
    process = subprocess.Popen(
        list(command),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        start_new_session=os.name != "nt",
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except BaseException:  # includes timeout and Ctrl+C
        kill_tree(process)
        process.communicate()
        raise
    return ProcessResult(process.returncode, stdout, stderr)
