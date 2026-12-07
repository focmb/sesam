"""Kacheln der Startseite: Farbstreifen der Verbindung, Betriebssystem-Abzeichen und Schnellknöpfe beim Überfahren (Terminal, SFTP)."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QToolTip

from ..i18n import tr
from . import os_badge, style, theme

ID_ROLE = int(Qt.ItemDataRole.UserRole)  # Verbindungs-ID (wie bisher)
COLOR_ROLE = ID_ROLE + 31  # Farbwert der Verbindung (leer: kein Streifen)
BUTTONS_ROLE = ID_ROLE + 32  # True: Schnellknöpfe anbieten (nicht bei reinen VNC-/RDP-Zielen)
TILE_MARGIN = 6  # unterer Außenabstand der Kachel, siehe ``QListWidget#startList::item`` in style.py
STRIPE_WIDTH, BUTTON_SIZE, BUTTON_GAP = 4, 26, 6
ACTIONS = (("terminal", "terminal"), ("sftp", "transfer"))  # Aktion und Symbol, von links nach rechts


def action_label(action: str) -> str:
    return tr("Neues Terminal") if action == "terminal" else tr("Dateien (SFTP)")


class StartTileDelegate(QStyledItemDelegate):
    def __init__(self, view: "StartList"):
        super().__init__(view)
        self.view = view

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        base = super().sizeHint(option, index)
        # zwei Textzeilen, Innenabstand 10 px oben und unten, Rahmen 1 px (siehe style.py); schützt vor überlappenden Kacheln
        wanted = 2 * option.fontMetrics.height() + 2 * 10 + 2 + TILE_MARGIN
        return QSize(base.width(), max(base.height(), wanted))

    def tile_rect(self, rect):
        return rect.adjusted(0, 0, 0, -TILE_MARGIN)

    def button_rects(self, rect, label: str, font) -> list[tuple[str, QRectF]]:
        """Orte der Schnellknöpfe (links vom Betriebssystem-Abzeichen, von links nach rechts: Terminal, SFTP)."""
        tile = self.tile_rect(rect)
        right = tile.right() - os_badge.MARGIN
        if label:
            right = os_badge.tile_badge_rect(tile, label, font).left() - 10
        out = []
        for action, _icon in reversed(ACTIONS):
            box = QRectF(right - BUTTON_SIZE, tile.top() + (tile.height() - BUTTON_SIZE) / 2, BUTTON_SIZE, BUTTON_SIZE)
            out.append((action, box))
            right = box.left() - BUTTON_GAP
        return list(reversed(out))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        super().paint(painter, option, index)
        c = theme.colors()
        tile = self.tile_rect(option.rect)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = index.data(COLOR_ROLE)
        if color:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            painter.drawRoundedRect(QRectF(tile.left() + 1, tile.top() + 8, STRIPE_WIDTH, tile.height() - 16), 2, 2)
        painter.restore()
        label = index.data(os_badge.OS_ROLE) or ""
        if label:
            text, _w, _h = os_badge.badge_size(label, option.font)
            os_badge.draw_pill(painter, os_badge.tile_badge_rect(tile, label, option.font), text, option.font)
        if index.row() == self.view.hover_row and index.data(BUTTONS_ROLE):
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            icons = dict(ACTIONS)
            boxes = self.button_rects(option.rect, label, option.font)
            left, right = boxes[0][1].left() - BUTTON_GAP, boxes[-1][1].right() + BUTTON_GAP
            selected = bool(option.state & QStyle.StateFlag.State_Selected)
            painter.setPen(Qt.PenStyle.NoPen)  # Untergrund in der Farbe der Kachel: der Text darunter wird sauber abgeschnitten
            painter.setBrush(QColor(c["sel"] if selected else c["row_hover"]))
            painter.drawRoundedRect(QRectF(left, tile.top() + 3, right - left, tile.height() - 6), 8, 8)
            for action, box in boxes:
                painter.setPen(QPen(QColor(c["border"])))
                painter.setBrush(QColor(c["surface"]))
                painter.drawEllipse(box)
                style.icon(icons[action], c["text"], size=16).paint(painter, box.toRect().adjusted(5, 5, -5, -5))
            painter.restore()


class StartList(QListWidget):
    """Liste der Startseite. ``action(aktion, verbindungs_id)`` kommt bei einem Klick auf einen Schnellknopf."""

    action = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.hover_row = -1
        self.fit_height = False  # True: so hoch wie der Inhalt (Favoriten), sonst füllt die Liste den Platz
        self._pressed: tuple[int, str] | None = None
        self.setMouseTracking(True)
        self.setItemDelegate(StartTileDelegate(self))

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        if not self.fit_height:
            return base
        height = sum(self.sizeHintForRow(i) for i in range(self.count())) + 2 * self.frameWidth()
        return QSize(base.width(), height)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint() if self.fit_height else super().minimumSizeHint()

    def _hit(self, pos: QPoint) -> tuple[QListWidgetItem, str] | None:
        """Schnellknopf unter dem Zeiger (nur in der überfahrenen Kachel sichtbar)."""
        item = self.itemAt(pos)
        if item is None or self.row(item) != self.hover_row or not item.data(BUTTONS_ROLE):
            return None
        delegate = self.itemDelegate()
        for action, box in delegate.button_rects(self.visualItemRect(item), item.data(os_badge.OS_ROLE) or "", self.font()):
            if box.contains(pos.x(), pos.y()):
                return item, action
        return None

    def _set_hover(self, row: int) -> None:
        if row != self.hover_row:
            self.hover_row = row
            self.viewport().update()

    def mouseMoveEvent(self, event) -> None:
        item = self.itemAt(event.position().toPoint())
        self._set_hover(self.row(item) if item is not None else -1)
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self._set_hover(-1)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        hit = self._hit(event.position().toPoint()) if event.button() == Qt.MouseButton.LeftButton else None
        if hit is not None:
            self._pressed = (self.row(hit[0]), hit[1])
            event.accept()
            return
        self._pressed = None
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        pressed, self._pressed = self._pressed, None
        if pressed is not None:
            hit = self._hit(event.position().toPoint())
            if hit is not None and (self.row(hit[0]), hit[1]) == pressed:
                self.action.emit(hit[1], hit[0].data(ID_ROLE))
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if self._hit(event.position().toPoint()) is not None:  # Doppelklick auf einen Knopf öffnet nicht zusätzlich die Sitzung
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def viewportEvent(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            hit = self._hit(event.pos())
            if hit is not None:
                QToolTip.showText(event.globalPos(), action_label(hit[1]), self)
                return True
        return super().viewportEvent(event)
