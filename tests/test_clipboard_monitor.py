"""
Unit tests for ClipboardMonitor logic.
"""

import threading
import time
from unittest.mock import MagicMock
from clipden.clipboard_monitor import ClipboardMonitor


def test_monitor_enqueue_new_text():
    monitor = ClipboardMonitor()
    mock_db = MagicMock()
    mock_db.create_snippet.return_value = {"id": "123", "title": "Test", "content": "Sample text"}
    monitor.set_db_service(mock_db)

    # Initial state
    assert monitor._queue.empty()

    # Feed text
    monitor._handle_new_clipboard_text("Hello ClipDen World")

    # Item should be in queue
    assert not monitor._queue.empty()
    item = monitor._queue.get_nowait()
    assert item["content"] == "Hello ClipDen World"
    assert item["source"] == "clipboard"
    assert "Hello" in item["title"]


def test_monitor_deduplication():
    monitor = ClipboardMonitor()

    # First text
    monitor._handle_new_clipboard_text("Duplicate candidate")
    assert monitor._queue.qsize() == 1

    # Same text consecutively
    monitor._handle_new_clipboard_text("Duplicate candidate")
    assert monitor._queue.qsize() == 1  # Should NOT increase


def test_monitor_empty_text_ignored():
    monitor = ClipboardMonitor()
    monitor._handle_new_clipboard_text("")
    monitor._handle_new_clipboard_text("   \n\t  ")
    assert monitor._queue.empty()


def test_wayland_monitor_uses_event_watcher_instead_of_polling(monkeypatch):
    status_changes = []
    monitor = ClipboardMonitor(on_status_change=status_changes.append)
    watch_calls = []
    clipboard_reads = []

    monkeypatch.setattr("clipden.clipboard_monitor.shutil.which", lambda _: "/usr/bin/wl-paste")

    def watch_once():
        watch_calls.append(True)
        monitor._monitoring_error = "unsupported compositor"

    def read_clipboard():
        clipboard_reads.append(True)
        monitor._monitor_stop_event.set()
        return None

    monitor._watch_wayland_clipboard = watch_once
    monitor._read_clipboard = read_clipboard
    monitor._monitor_loop()

    assert watch_calls == [True]
    assert clipboard_reads == []
    assert monitor.is_paused
    assert monitor.monitoring_error == "unsupported compositor"
    assert status_changes == [False]


def test_monitor_self_copy_ignored():
    monitor = ClipboardMonitor()

    text = "Secret text copied from within ClipDen"
    # Mark as internal copy
    h = monitor._hash_content(text)
    monitor._internal_hashes.add(h)

    # When monitor sees this text
    monitor._handle_new_clipboard_text(text)
    assert monitor._queue.empty()
    assert h not in monitor._internal_hashes


def test_monitor_pause_resume():
    monitor = ClipboardMonitor()

    monitor.pause()
    assert monitor.is_paused is True

    monitor._handle_new_clipboard_text("Should be ignored while paused")
    assert monitor._queue.empty()

    monitor.resume()
    assert monitor.is_paused is False


def test_start_primes_slow_clipboard_reader_on_worker_thread():
    monitor = ClipboardMonitor()
    reader_started = threading.Event()
    second_read = threading.Event()
    release_reader = threading.Event()
    calls = []

    def slow_reader():
        calls.append(threading.current_thread().name)
        if len(calls) == 1:
            reader_started.set()
            release_reader.wait(timeout=2)
        else:
            second_read.set()
        return "Text already on the clipboard at launch"

    monitor.set_clipboard_reader(slow_reader)
    started_at = time.monotonic()
    try:
        monitor.start()
        assert time.monotonic() - started_at < 0.25
        assert reader_started.wait(timeout=1)
        release_reader.set()
        assert second_read.wait(timeout=2)
        assert calls[0] == "ClipDen-Watcher"
        assert monitor._queue.empty()  # Startup content is primed, not captured.
    finally:
        release_reader.set()
        monitor.stop()


def test_resume_primes_clipboard_reader_without_blocking_caller():
    monitor = ClipboardMonitor()
    first_read = threading.Event()
    reader_started = threading.Event()
    release_reader = threading.Event()

    def initial_reader():
        first_read.set()
        return None

    monitor.set_clipboard_reader(initial_reader)
    monitor.start()
    assert first_read.wait(timeout=1)
    monitor.pause()

    def slow_reader():
        reader_started.set()
        release_reader.wait(timeout=2)
        return None

    monitor.set_clipboard_reader(slow_reader)
    started_at = time.monotonic()
    try:
        monitor.resume()
        assert time.monotonic() - started_at < 0.25
        assert reader_started.wait(timeout=1)
    finally:
        release_reader.set()
        monitor.stop()
