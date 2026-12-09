"""WireGuard-Clients eines Servers als Reiter im Hauptfenster: Tabelle mit Zustand, Name, Tunnel-IP, Endpunkt, Handshake und Datenmenge.

Rein lesend. Die Abfrage läuft im Hintergrund (``wgserver.list_peers``) und wiederholt sich alle ``POLL_MS`` Millisekunden, solange der Reiter sichtbar ist.
"""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QSize, Qt, QTimer, Slot
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import sftp, wgserver
from ..i18n import tr
from ..models import Config
from ..wireguard import CONNECTED, STALE
from . import style, theme
from .jobs import Job
from .sftp_window import format_size

POLL_MS = 10000
COLUMNS = ("name", "interface", "ips", "endpoint", "handshake", "rx", "tx")
_DOT = {CONNECTED: "ok", STALE: "warn"}  # Zustand → Farbwert; alles andere (nie verbunden) ist gedämpft


def age_text(age: float | None) -> str:
    if age is None:
        return tr("nie")
    seconds = int(age)
    if seconds < 60:
        return tr("vor {n} s", n=seconds)
    if seconds < 3600:
        return tr("vor {n} min", n=seconds // 60)
    if seconds < 86400:
        return tr("vor {n} h", n=seconds // 3600)
    return tr("vor {n} d", n=seconds // 86400)


def dot_icon(color: str, size: int = 12) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawEllipse(1, 1, size - 2, size - 2)
    painter.end()
    return QIcon(pixmap)


class _Row(QTreeWidgetItem):
    """Zeile eines Clients; sortiert Zahlen und Zeiten nach ihrem Wert, nicht nach dem Text."""

    def __init__(self, peer: wgserver.Peer):
        super().__init__()
        self.peer = peer

    def __lt__(self, other):
        column = self.treeWidget().sortColumn()
        if isinstance(other, _Row):
            a, b = self.peer, other.peer
            key = {
                COLUMNS.index("handshake"): lambda p: float("inf") if p.handshake_age is None else p.handshake_age,
                COLUMNS.index("rx"): lambda p: p.rx,
                COLUMNS.index("tx"): lambda p: p.tx,
            }.get(column)
            if key is not None:
                return key(a) < key(b)
        return self.text(column).casefold() < other.text(column).casefold()


class WgServerView(QWidget):
    """Reiter „WireGuard · <Verbindung>“. ``conn_id`` verweist auf die Verbindung; ihre Daten werden bei jeder Abfrage frisch gelesen."""

    def __init__(self, cfg: Config, conn_id: str, parent=None):
        super().__init__(parent)
        self.setObjectName("wgServerView")
        self.cfg = cfg
        self.conn_id = conn_id
        self.snapshot: wgserver.Snapshot | None = None
        self.error = ""
        self._password: str | None = None  # nachgefragt, nur im Speicher
        self._job: Job | None = None
        self._gen = 0
        self._stopped = False

        self.summary = QLabel("")
        self.summary.setObjectName("wgServerSummary")
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(tr("Filtern"))
        self.filter.setClearButtonEnabled(True)
        self.filter.setMaximumWidth(220)
        self.filter.textChanged.connect(self._apply_filter)
        self.refresh_button = QPushButton()
        self.refresh_button.setObjectName("wgServerRefresh")
        self.refresh_button.setFlat(True)
        self.refresh_button.setToolTip(tr("Aktualisieren"))
        self.refresh_button.setAccessibleName(tr("Aktualisieren"))
        self.refresh_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_button.clicked.connect(self.refresh)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(self.summary, 1)
        top.addWidget(self.filter)
        top.addWidget(self.refresh_button)

        self.tree = QTreeWidget()
        self.tree.setObjectName("wgServerTree")
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(False)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setColumnCount(len(COLUMNS))
        self.tree.setHeaderLabels([tr("Name"), tr("Schnittstelle"), tr("Tunnel-IP"), tr("Endpunkt"), tr("Letzter Handshake"),
                                   tr("Empfangen"), tr("Gesendet")])
        self.tree.headerItem().setToolTip(COLUMNS.index("rx"), tr("Vom Client empfangen (aus Sicht des Servers)"))
        self.tree.headerItem().setToolTip(COLUMNS.index("tx"), tr("An den Client gesendet (aus Sicht des Servers)"))
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(COLUMNS.index("name"), Qt.SortOrder.AscendingOrder)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(COLUMNS.index("name"), QHeaderView.ResizeMode.Stretch)
        for column in range(1, len(COLUMNS)):
            self.tree.setColumnWidth(column, 130)
        self.tree.setColumnWidth(COLUMNS.index("interface"), 100)
        self.tree.setColumnHidden(COLUMNS.index("interface"), True)  # nur bei mehreren Schnittstellen

        self.hint = QLabel("")
        self.hint.setObjectName("wgServerHint")
        self.hint.setWordWrap(True)
        self.hint.setVisible(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)
        layout.addLayout(top)
        layout.addWidget(self.hint)
        layout.addWidget(self.tree, 1)

        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._tick)
        theme.notifier().changed.connect(self._restyle)
        self._restyle()
        self._set_summary(tr("Wird geladen …"))
        self._timer.start()
        QTimer.singleShot(0, self.refresh)

    # --- Abfrage ---
    def _tick(self):
        if self.isVisible():  # nur der sichtbare Reiter fragt den Server
            self.refresh()

    def stop(self):
        """Beendet die regelmäßige Abfrage (Reiter geschlossen); eine noch laufende Antwort wird verworfen."""
        self._stopped = True
        self._gen += 1
        self._timer.stop()

    @Slot()
    def refresh(self):
        if self._stopped or (self._job is not None and self._job.isRunning()):
            return
        conn = self.cfg.connection_by_id(self.conn_id)
        if conn is None:
            return
        snapshot_conn, password, gen = replace(conn), self._password, self._gen

        def work(job):
            try:
                return job, gen, wgserver.list_peers(self.cfg, snapshot_conn, password=password), None
            except Exception as exc:  # jede Meldung landet als Text im Reiter
                return job, gen, None, exc

        job = Job(work, self)
        self._job = job
        job.result.connect(self._loaded)
        job.start()

    @Slot(object)
    def _loaded(self, res):
        job, gen, snapshot, exc = res
        if job is self._job:
            self._job = None
        if self._stopped or gen != self._gen:
            return
        conn = self.cfg.connection_by_id(self.conn_id)
        if conn is None:
            return
        if isinstance(exc, sftp.SftpAuthError) and self._password is None:  # kein gespeichertes Passwort / kein Schlüssel hat funktioniert: einmal nachfragen
            text, ok = QInputDialog.getText(
                self, tr("Anmeldung"), tr("Passwort für {v}{host}:", v=conn.user + "@" if conn.user else "", host=conn.host),
                QLineEdit.EchoMode.Password)
            if ok and text:
                self._password = text
                self.refresh()
                return
        if exc is not None:
            self.error = str(exc) or type(exc).__name__
            self._password = None if isinstance(exc, sftp.SftpAuthError) else self._password
            self._show_error(self.error)
            return
        self.error = ""
        self.apply(snapshot)

    # --- Anzeige ---
    def apply(self, snapshot: wgserver.Snapshot):
        """Zeigt die Clients (auch von Tests aufgerufen)."""
        self.snapshot = snapshot
        self.hint.setVisible(False)
        selected = self._selected_key()
        colors = theme.colors()
        self.tree.setSortingEnabled(False)
        self.tree.clear()
        multi = len(snapshot.interfaces) > 1
        self.tree.setColumnHidden(COLUMNS.index("interface"), not multi)
        for peer in snapshot.peers:
            row = _Row(peer)
            row.setText(0, peer.display_name)
            row.setText(1, peer.interface)
            row.setText(2, peer.allowed_ips)
            row.setText(3, peer.endpoint or "–")
            row.setText(4, age_text(peer.handshake_age))
            row.setText(5, format_size(peer.rx))
            row.setText(6, format_size(peer.tx))
            row.setIcon(0, dot_icon(colors[_DOT.get(peer.state, "muted")]))
            row.setToolTip(0, tr("Öffentlicher Schlüssel: {key}", key=peer.public_key))
            for column in (5, 6):
                row.setTextAlignment(column, int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
            if peer.state not in _DOT:  # nie verbunden: gedämpft
                for column in range(len(COLUMNS)):
                    row.setForeground(column, QColor(colors["muted"]))
            self.tree.addTopLevelItem(row)
            if selected == (peer.interface, peer.public_key):
                self.tree.setCurrentItem(row)
        self.tree.setSortingEnabled(True)
        names = ", ".join(i.name for i in snapshot.interfaces)
        ports = [str(i.port) for i in snapshot.interfaces if i.port]
        parts = [names]
        if len(snapshot.interfaces) == 1 and ports:
            parts.append(tr("Port {port}", port=ports[0]))
        parts.append(tr("{online} von {total} Clients online", online=snapshot.online, total=len(snapshot.peers)))
        self._set_summary(" · ".join(parts))
        self._apply_filter()

    def _show_error(self, text: str):
        self.hint.setText(text)
        self.hint.setVisible(True)
        if self.snapshot is None:
            self._set_summary(tr("Nicht verfügbar"))

    def _set_summary(self, text: str):
        self.summary.setText(text)

    def _selected_key(self) -> tuple[str, str] | None:
        item = self.tree.currentItem()
        return (item.peer.interface, item.peer.public_key) if isinstance(item, _Row) else None

    def _apply_filter(self, *_):
        needle = self.filter.text().strip().casefold()
        for i in range(self.tree.topLevelItemCount()):
            row = self.tree.topLevelItem(i)
            peer = row.peer
            haystack = " ".join((peer.display_name, peer.interface, peer.allowed_ips, peer.endpoint, peer.public_key)).casefold()
            row.setHidden(bool(needle) and needle not in haystack)

    def visible_names(self) -> list[str]:
        return [self.tree.topLevelItem(i).text(0) for i in range(self.tree.topLevelItemCount()) if not self.tree.topLevelItem(i).isHidden()]

    def _restyle(self, *_):
        side = max(14, round(16 * theme.scale() / 100))
        self.refresh_button.setIcon(style.icon("sync", theme.colors()["text"], size=side))
        self.refresh_button.setIconSize(QSize(side, side))
        if self.snapshot is not None:
            self.apply(self.snapshot)
