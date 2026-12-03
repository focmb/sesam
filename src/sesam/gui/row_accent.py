"""Zeilen der Verbindungsliste: Akzentbalken links (Auswahl) und Farbstreifen der Gruppe."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from . import theme

GROUP_COLOR_ROLE = int(Qt.ItemDataRole.UserRole) + 30  # Farbwert (Hex) der Gruppe; leer = keine Farbe
BAR_WIDTH = 3


def group_color(item) -> QColor | None:
    """Farbe der nächsten Gruppe mit Farbe über dem Eintrag (oder des Eintrags selbst); sonst ``None``."""
    while item is not None:
        value = item.data(0, GROUP_COLOR_ROLE)
        if value:
            return QColor(value)
        item = item.parent()
    return None


class RowAccentDelegate(QStyledItemDelegate):
    """Zeichnet in der ersten Spalte einen schmalen Balken am linken Rand der Zeile.

    Ausgewählte Zeilen bekommen einen Balken in der Akzentfarbe, Zeilen innerhalb einer farbigen Gruppe einen dezenteren
    Streifen in deren Farbe. Alles andere zeichnet der Stil wie bisher.
    """

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        super().paint(painter, option, index)
        if index.column() != 0:
            return
        view = option.widget
        item = view.itemFromIndex(index) if hasattr(view, "itemFromIndex") else None
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        color = QColor(theme.colors()["accent"]) if selected else group_color(item)
        if color is None:
            return
        if not selected:
            color.setAlpha(170)
        inset = 5 if selected else 7
        rect = QRectF(1, option.rect.top() + inset, BAR_WIDTH, option.rect.height() - 2 * inset)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(rect, BAR_WIDTH / 2, BAR_WIDTH / 2)
        painter.restore()
