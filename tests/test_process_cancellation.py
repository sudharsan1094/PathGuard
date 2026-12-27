from __future__ import annotations

import sys
import threading
import time

from core.process import run_bounded


def test_bounded_process_stops_when_cancel_event_is_set():
    cancel = threading.Event()
    timer = threading.Timer(0.2, cancel.set)
    timer.start()
    try:
        result = run_bounded([sys.executable, "-c", "import time; time.sleep(5)"],
                             timeout=3, cancel_event=cancel)
    finally:
        timer.cancel()
    assert result.cancelled
    assert not result.timed_out


def test_bounded_process_stops_at_its_deadline():
    started = time.monotonic()
    result = run_bounded([sys.executable, "-c", "import time; time.sleep(5)"], timeout=1)
    assert result.timed_out
    assert not result.cancelled
    assert time.monotonic() - started < 3
