"""Tests für die Übertragungsanzeige in der Statuszeile: Rechnung, Zustände, Anbindung an das SFTP-Fenster."""
import os
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))

from gui_base import GuiTestCase

try:
    from PySide6.QtCore import QObject, Signal
except ImportError:
    QObject = object
    Signal = None


class FakeJob(QObject if Signal else object):
    if Signal:
        progress = Signal(int, int, str)
        result = Signal(object)
        failed = Signal(object)
        finished = Signal()

    def __init__(self):
        super().__init__()
        self.cancel_event = threading.Event()


class FakeWindow:
    def __init__(self):
        self.raised = 0

    def bring_to_front(self):
        self.raised += 1


class TransferStatusTests(GuiTestCase):
    def setUp(self):
        super().setUp()
        from sesam.gui.transfer_status import TransferStatus, TransferTracker

        self.tracker = TransferTracker()
        self.widget = TransferStatus(self.tracker)
        self.addCleanup(self.widget.deleteLater)

    def begin(self, host="web-01", direction="up", label="backup.tar.gz", window=None):
        job = FakeJob()
        transfer = self.tracker.begin(job, host, direction, label, window)
        return job, transfer

    def feed(self, transfer, points):
        """Fortschritt mit festen Zeitpunkten (monotonic wird ersetzt)."""
        for t, done, total in points:
            with mock.patch("sesam.gui.transfer_status.time.monotonic", return_value=t):
                transfer.on_progress(done, total, "x")

    def test_format_eta(self):
        from sesam.gui.transfer_status import format_eta

        self.assertEqual(format_eta(14), "14 s")
        self.assertEqual(format_eta(95), "1 Min. 35 s")
        self.assertEqual(format_eta(2 * 3600 + 5 * 60 + 10), "2 Std. 5 Min.")

    def test_invisible_without_transfers(self):
        self.assertIsNone(self.tracker.summary())
        self.widget.refresh()
        self.assertTrue(self.widget.isHidden())

    def test_speed_is_moving_average(self):
        _, t = self.begin()
        self.feed(t, [(100.0, 0, 1000), (101.0, 100, 1000), (102.0, 300, 1000), (103.0, 600, 1000)])
        self.assertAlmostEqual(t.speed(), 200.0)  # (600-0)/(103-100)
        self.feed(t, [(110.0, 1000, 1000)])  # alte Messpunkte fallen heraus
        self.assertGreater(t.speed(), 0)

    def test_single_running_summary(self):
        job, t = self.begin()
        self.feed(t, [(10.0, 0, 2000), (12.0, 1000, 2000)])
        s = self.tracker.summary()
        self.assertEqual((s.state, s.icon, s.permille), ("run", "arrow_up", 500))
        self.assertEqual(s.title, "backup.tar.gz → web-01")
        self.assertIn("50 %", s.detail)
        self.assertIn("/s", s.detail)
        self.assertIn("noch", s.detail)
        self.widget.refresh()
        self.assertFalse(self.widget.isHidden())
        self.assertEqual(self.widget.bar.value(), 500)

    def test_download_uses_down_icon_and_arrow(self):
        _, t = self.begin(direction="down", label="log.txt")
        s = self.tracker.summary()
        self.assertEqual((s.icon, s.title), ("arrow_down", "log.txt ← web-01"))

    def test_multiple_sum_and_title(self):
        _, a = self.begin(host="web-01")
        _, b = self.begin(host="nas", direction="down")
        self.feed(a, [(1.0, 0, 1000), (2.0, 500, 1000)])
        self.feed(b, [(1.0, 0, 3000), (2.0, 1500, 3000)])
        s = self.tracker.summary()
        self.assertEqual(s.title, "2 Übertragungen: web-01, nas")
        self.assertEqual(s.icon, "transfer")
        self.assertEqual(s.permille, 500)  # 2000 von 4000

    def test_finished_ok_then_disappears(self):
        job, t = self.begin()
        self.feed(t, [(5.0, 0, 2048), (6.0, 2048, 2048)])
        job.result.emit(1)
        job.finished.emit()
        self.app.processEvents()
        s = self.tracker.summary()
        self.assertEqual(s.state, "ok")
        self.assertTrue(s.title.startswith("Fertig:"))
        self.assertIn("2,0 KB in", s.detail)
        self.assertIsNone(self.tracker.summary(now=t.ended + 60))

    def test_error_stays_until_dismissed(self):
        job, t = self.begin()
        job.failed.emit(OSError("Platte voll"))
        job.finished.emit()
        self.app.processEvents()
        s = self.tracker.summary(now=t.ended + 3600)
        self.assertEqual((s.state, s.detail), ("error", "Platte voll"))
        self.tracker.dismiss()
        self.assertIsNone(self.tracker.summary(now=t.ended + 3600))

    def test_cancelled(self):
        from sesam import sftp

        job, t = self.begin()
        job.failed.emit(sftp.TransferCancelled())
        job.finished.emit()
        self.app.processEvents()
        self.assertEqual(self.tracker.summary().state, "cancelled")

    def test_cancel_button_cancels_all_and_dismiss_when_finished(self):
        (j1, _), (j2, _) = self.begin(), self.begin(host="nas")
        self.widget.refresh()
        self.widget.close_button.click()
        self.assertTrue(j1.cancel_event.is_set() and j2.cancel_event.is_set())
        j1.failed.emit(Exception("x"))
        j2.failed.emit(Exception("x"))
        self.app.processEvents()
        self.widget.refresh()
        self.widget.close_button.click()
        self.assertIsNone(self.tracker.summary(now=1e12))

    def test_click_raises_window(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        window = FakeWindow()
        self.begin(window=window)
        self.widget.refresh()
        self.widget.show()
        QTest.mouseClick(self.widget, Qt.MouseButton.LeftButton, pos=QPoint(3, 3))
        self.assertEqual(window.raised, 1)

    def test_release_marks_unreported_as_cancelled(self):
        window = FakeWindow()
        _, t = self.begin(window=window)
        self.tracker.release(window)
        self.assertEqual(t.state, "cancelled")

    def test_progress_from_worker_thread_is_delivered(self):
        job, t = self.begin()
        threading.Thread(target=lambda: job.progress.emit(10, 100, "x")).start()
        self.wait_for(lambda: t.done == 10)

    def wait_for(self, cond, timeout=3.0):
        import time

        end = time.monotonic() + timeout
        while not cond() and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertTrue(cond())


if __name__ == "__main__":
    unittest.main()
