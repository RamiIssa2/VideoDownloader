import subprocess
import sys

import pytest

from app.engine.process import run_process


def test_captures_output():
    code = "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"
    result = run_process([sys.executable, "-c", code], timeout=30)
    assert (result.returncode, result.stdout.strip(), result.stderr.strip()) == (
        3, "out", "err")


def test_timeout_stops_child_processes_too():
    # The child inherits the output pipes: if it survived, this would hang.
    code = ("import subprocess, sys, time; "
            "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            "time.sleep(60)")
    with pytest.raises(subprocess.TimeoutExpired):
        run_process([sys.executable, "-c", code], timeout=3)
