"""Fortschritt von SFTP-Übertragungen in der Statuszeile des Hauptfensters.

``TransferTracker`` sammelt alle laufenden Übertragungen (auch aus mehreren Dateifenstern), ``TransferStatus`` zeigt sie
unten links an. Die Fortschrittsmeldungen kommen aus Arbeitsthreads: Sie landen nur in Slots von ``Transfer`` (lebt im
Hauptthread, Zustellung per Warteschlange); die Anzeige wird per Zeitgeber alle 250 ms aufgefrischt, nicht bei jeder Meldung.
"""
from __future__ import annotations

import time
import weakref
from collections import deque
from dataclasses import dataclass

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QToolButton, QWidget

from . import safe, style, theme
from .sftp_window import format_size
from ..i18n import tr

SPEED_WINDOW = 3.0  # Sekunden, über die Tempo und Restzeit gemittelt werden
DONE_VISIBLE = 8.0  # so lange bleibt „Fertig“ bzw. „Abgebrochen“ stehen; Fehler bleiben bis zum Klick


def format_eta(seconds: float) -> str:
    """„14 s“, „1 Min. 35 s“, „2 Std. 5 Min.“ (Restzeit bzw. Dauer)."""
    total = max(0, int(round(seconds)))
    if total < 60:
        return f"{total} s"
    if total < 3600:
        return tr("{m} Min. {s} s", m=total // 60, s=total % 60)
    return tr("{h} Std. {m} Min.", h=total // 3600, m=total % 3600 // 60)


class Transfer(QObject):
    """Handle einer Übertragung. Die Slots werden aus den Job-Signalen (Arbeitsthread) per Warteschlange im Hauptthread aufgerufen."""

    def __init__(self, tracker: "TransferTracker", job, host: str, direction: str, label: str, window):
        super().__init__(tracker)
        self.job, self.host, self.direction, self.label = job, host, direction, label
        self.window = weakref.ref(window) if window is not None else (lambda: None)
        self.done = self.total = 0
        self.state = "run"  # run | ok | cancelled | error
        self.message = ""
        self.samples: deque[tuple[float, int]] = deque()
        self.started = time.monotonic()
        self.ended = 0.0
        self.dismissed = False
        job.progress.connect(self.on_progress)
        job.result.connect(self.on_result)
        job.failed.connect(self.on_failed)
        job.finished.connect(self.on_finished)

    @Slot(int, int, str)
    def on_progress(self, done: int, total: int, name: str):
        if self.state != "run":
            return
        now = time.monotonic()
        self.done, self.total = done, total
        self.samples.append((now, done))
        while len(self.samples) > 2 and now - self.samples[1][0] > SPEED_WINDOW:
            self.samples.popleft()

    def _end(self, state: str, message: str = ""):
        if self.state != "run":
            return
        self.state, self.message, self.ended = state, message, time.monotonic()
        tracker = self.parent()
        if tracker is not None:
            tracker.changed.emit()

    @Slot(object)
    def on_result(self, _count):
        self.done = self.total = max(self.total, self.done)
        self._end("ok")

    @Slot(object)
    def on_failed(self, exc):
        from .. import sftp

        if isinstance(exc, sftp.TransferCancelled):
            self._end("cancelled")
        else:
            self._end("error", str(exc))

    @Slot()
    def on_finished(self):
        self._end("cancelled")  # ohne Ergebnis beendet (nur als Absicherung)

    def speed(self) -> float:
        """Bytes pro Sekunde, gleitender Mittelwert über die letzten Sekunden."""
        if len(self.samples) < 2:
            return 0.0
        (t0, d0), (t1, d1) = self.samples[0], self.samples[-1]
        return (d1 - d0) / (t1 - t0) if t1 > t0 else 0.0

    def duration(self) -> float:
        return (self.ended or time.monotonic()) - self.started

    def title(self) -> str:
        return f"{self.label} → {self.host}" if self.direction == "up" else f"{self.label} ← {self.host}"

    def cancel(self):
        self.job.cancel_event.set()


@dataclass
class Summary:
    state: str  # run | ok | cancelled | error
    icon: str
    title: str
    detail: str
    permille: int


class TransferTracker(QObject):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.transfers: list[Transfer] = []

    def begin(self, job, host: str, direction: str, label: str, window=None) -> Transfer:
        transfer = Transfer(self, job, host, direction, label, window)
        self.transfers = [t for t in self.transfers if t.state == "run" or not t.dismissed]
        self.transfers.append(transfer)
        self.changed.emit()
        return transfer

    def running(self) -> list[Transfer]:
        return [t for t in self.transfers if t.state == "run"]

    def release(self, window) -> None:
        """Ein Dateifenster wurde geschlossen: seine nicht mehr gemeldeten Übertragungen gelten als abgebrochen."""
        for t in self.running():
            if t.window() is window:
                t._end("cancelled")

    def cancel_all(self) -> None:
        for t in self.running():
            t.cancel()

    def dismiss(self) -> None:
        for t in self.transfers:
            if t.state != "run":
                t.dismissed = True
        self.changed.emit()

    def raise_latest(self) -> None:
        pool = self.running() or [t for t in self.transfers if not t.dismissed]
        for t in reversed(pool):
            window = t.window()
            if window is None:
                continue
            try:
                window.bring_to_front()
                return
            except RuntimeError:  # Fenster inzwischen zerstört
                continue

    def summary(self, now: float | None = None) -> Summary | None:
        now = time.monotonic() if now is None else now
        running = self.running()
        if running:
            done = sum(t.done for t in running)
            total = sum(t.total for t in running)
            speed = sum(t.speed() for t in running)
            if len(running) == 1:
                t = running[0]
                title, icon = t.title(), "arrow_up" if t.direction == "up" else "arrow_down"
            else:
                hosts = ", ".join(dict.fromkeys(t.host for t in running))
                title = tr("{n} Übertragungen: {hosts}", n=len(running), hosts=hosts)
                directions = {t.direction for t in running}
                icon = ("arrow_up" if directions == {"up"} else "arrow_down") if len(directions) == 1 else "transfer"
            if total <= 0:
                return Summary("run", icon, title, tr("Plane …"), 0)
            parts = [f"{int(100 * done / total)} %", tr("{done} von {total}", done=format_size(done), total=format_size(total))]
            if speed > 0:
                parts += [f"{format_size(int(speed))}/s", tr("noch {t}", t=format_eta((total - done) / speed))]
            return Summary("run", icon, title, "  ·  ".join(parts), int(1000 * done / total))
        shown = [t for t in self.transfers if not t.dismissed and (t.state == "error" or now - t.ended < DONE_VISIBLE)]
        if not shown:
            return None
        t = max(shown, key=lambda x: x.ended)
        if t.state == "ok":
            return Summary("ok", "check", tr("Fertig: {title}", title=t.title()),
                           tr("{size} in {time}", size=format_size(t.total), time=format_eta(t.duration())), 1000)
        if t.state == "cancelled":
            return Summary("cancelled", "close", tr("Abgebrochen: {title}", title=t.title()), "", int(1000 * t.done / t.total) if t.total else 0)
        return Summary("error", "close", tr("Fehler: {title}", title=t.title()), t.message, int(1000 * t.done / t.total) if t.total else 0)


class TransferStatus(QWidget):
    """Der Anzeigebereich in der Statuszeile; unsichtbar, solange nichts zu zeigen ist."""

    def __init__(self, tracker: TransferTracker, parent=None):
        super().__init__(parent)
        self.tracker = tracker
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(16, 16)
        self.title_label = safe.plain(QLabel())
        self.title_label.setObjectName("transferTitle")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedSize(180, 10)
        self.detail_label = safe.plain(QLabel())
        self.detail_label.setObjectName("transferDetail")
        self.close_button = QToolButton()
        self.close_button.setAutoRaise(True)
        self.close_button.setCursor(Qt.CursorShape.ArrowCursor)
        self.close_button.clicked.connect(self._close_clicked)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 4, 0)
        lay.setSpacing(8)
        for w in (self.icon_label, self.title_label, self.bar, self.detail_label, self.close_button):
            lay.addWidget(w)
        self.detail_label.setMinimumWidth(QFontMetrics(self.detail_label.font()).horizontalAdvance("100 %  ·  999,9 GB von 999,9 GB  ·  999,9 MB/s  ·  noch 99 Min. 59 s"))
        self.timer = QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.refresh)
        tracker.changed.connect(self.refresh)
        theme.notifier().changed.connect(self._restyle)
        self._summary: Summary | None = None
        self._restyle()
        self.hide()

    def _restyle(self, *_):
        c = theme.colors()
        self._colors = c
        self.setStyleSheet(
            f"QLabel#transferTitle {{ font-weight: 600; color: {c['text']}; }}"
            f"QLabel#transferDetail {{ color: {c['muted']}; }}"
            f"QProgressBar {{ background: {c['border']}; border: none; border-radius: 5px; }}"
            f"QProgressBar::chunk {{ background: {c['accent']}; border-radius: 5px; }}"
            f"QProgressBar[state=\"ok\"]::chunk {{ background: {c['ok']}; }}"
            f"QProgressBar[state=\"error\"]::chunk, QProgressBar[state=\"cancelled\"]::chunk {{ background: {c['danger']}; }}"
        )
        self.close_button.setIcon(style.icon("close", c["muted"], size=14))
        self.close_button.setIconSize(QSize(14, 14))
        if self._summary is not None:
            self._apply(self._summary)

    def _close_clicked(self):
        if self._summary is not None and self._summary.state == "run":
            self.tracker.cancel_all()
        else:
            self.tracker.dismiss()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.tracker.raise_latest()
        super().mousePressEvent(event)

    def refresh(self):
        summary = self.tracker.summary()
        self._summary = summary
        if summary is None:
            self.timer.stop()
            self.hide()
            return
        if not self.timer.isActive():
            self.timer.start()
        self._apply(summary)
        self.show()

    def _apply(self, s: Summary):
        c = self._colors
        color = {"ok": c["ok"], "error": c["danger"], "cancelled": c["danger"]}.get(s.state, c["accent"])
        self.icon_label.setPixmap(style.icon(s.icon, color, size=16).pixmap(16, 16))
        metrics = QFontMetrics(self.title_label.font())
        self.title_label.setText(metrics.elidedText(s.title, Qt.TextElideMode.ElideMiddle, 340))
        self.title_label.setToolTip(safe.tip(s.title))
        self.detail_label.setText(s.detail)
        self.detail_label.setToolTip(safe.tip(s.detail))
        self.bar.setValue(s.permille)
        if self.bar.property("state") != s.state:
            self.bar.setProperty("state", s.state)
            self.bar.style().unpolish(self.bar)
            self.bar.style().polish(self.bar)
        self.close_button.setToolTip(tr("Übertragung abbrechen") if s.state == "run" else tr("Ausblenden"))
        self.setToolTip(tr("Klicken, um das Dateifenster zu öffnen"))
