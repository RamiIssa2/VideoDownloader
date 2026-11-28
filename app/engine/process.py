"""Run an external program, stopping its whole process tree if needed."""

import os
import queue
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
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


class ProcessStopped(Exception):
    """The caller asked for the process to stop."""


def run_process(
    command: Sequence[str],
    timeout: float,
    stop: threading.Event | None = None,
) -> ProcessResult:
    """Run a command and capture UTF-8 output.

    Raises TimeoutExpired, OSError, or ProcessStopped if stop gets set.
    """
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
    deadline = time.monotonic() + timeout
    try:
        while True:
            if stop is not None and stop.is_set():
                raise ProcessStopped
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(list(command), timeout)
            try:
                stdout, stderr = process.communicate(timeout=min(0.2, remaining))
                break
            except subprocess.TimeoutExpired:
                continue  # communicate() keeps the output read so far
    except BaseException:  # includes timeout, stop and Ctrl+C
        kill_tree(process)
        process.communicate()
        raise
    return ProcessResult(process.returncode, stdout, stderr)


def stream_process(
    command: Sequence[str],
    on_line: Callable[[str], None],
    idle_timeout: float,
    stop: threading.Event | None = None,
) -> int:
    """Run a command, passing each output line (stdout and stderr) to on_line.

    There is no total time limit, since downloads can be long. TimeoutExpired is
    raised only after idle_timeout seconds without any output.
    """
    process = subprocess.Popen(
        list(command),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        start_new_session=os.name != "nt",
    )
    lines: queue.Queue[str | None] = queue.Queue()

    def read_output() -> None:
        for line in process.stdout:
            lines.put(line.rstrip("\r\n"))
        lines.put(None)  # end of output

    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()
    try:
        last_output = time.monotonic()
        while True:
            if stop is not None and stop.is_set():
                raise ProcessStopped
            try:
                # Short waits keep Ctrl+C responsive on Windows.
                line = lines.get(timeout=0.2)
            except queue.Empty:
                if time.monotonic() - last_output > idle_timeout:
                    raise subprocess.TimeoutExpired(list(command), idle_timeout)
                continue
            if line is None:
                break
            last_output = time.monotonic()
            on_line(line)
        return process.wait(timeout=30)
    except BaseException:
        kill_tree(process)
        process.wait()
        raise
    finally:
        reader.join(timeout=5)
        process.stdout.close()
