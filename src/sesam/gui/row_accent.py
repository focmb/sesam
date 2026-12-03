"""Zeilen der Verbindungsliste: Akzentbalken links bei der Auswahl."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from . import theme

BAR_WIDTH = 3


class RowAccentDelegate(QStyledItemDelegate):
    """Zeichnet bei ausgewählten Zeilen in der ersten Spalte einen schmalen Balken in der Akzentfarbe am linken Rand.

    Alles andere zeichnet der Stil wie bisher.
    """

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        super().paint(painter, option, index)
        if index.column() != 0 or not option.state & QStyle.StateFlag.State_Selected:
            return
        rect = QRectF(1, option.rect.top() + 5, BAR_WIDTH, option.rect.height() - 10)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.colors()["accent"]))
        painter.drawRoundedRect(rect, BAR_WIDTH / 2, BAR_WIDTH / 2)
        painter.restore()
