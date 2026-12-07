"""Startseite: Betriebssystem der Verbindung als kleines Abzeichen rechts in der Kachel."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QStyledItemDelegate, QStyleOptionViewItem

from . import theme

OS_ROLE = int(Qt.ItemDataRole.UserRole) + 30  # Kurzform des Betriebssystems (leer: kein Abzeichen)
PAD_X, MARGIN, MAX_WIDTH = 10, 14, 200


class OsBadgeDelegate(QStyledItemDelegate):
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        super().paint(painter, option, index)
        label = index.data(OS_ROLE)
        if not label:
            return
        c = theme.colors()
        font = QFont(option.font)
        font.setPointSizeF(max(7.0, font.pointSizeF() - 1))
        font.setWeight(QFont.Weight.DemiBold)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        label = metrics.elidedText(label, Qt.TextElideMode.ElideRight, MAX_WIDTH)  # lange Namen (Cisco IOS) nicht ausufern lassen
        height = metrics.height() + 6
        width = metrics.horizontalAdvance(label) + 2 * PAD_X
        box = QRectF(option.rect.right() - MARGIN - width, option.rect.top() + (option.rect.height() - height) / 2, width, height)
        color = QColor(c["muted"])
        fill = QColor(color)
        fill.setAlpha(36)
        edge = QColor(color)
        edge.setAlpha(120)
        painter.setBrush(fill)
        painter.setPen(edge)
        painter.drawRoundedRect(box, height / 2, height / 2)
        painter.setPen(QColor(c["text"]))
        painter.drawText(box, int(Qt.AlignmentFlag.AlignCenter), label)
        painter.restore()
