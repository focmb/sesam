"""Betriebssystem als kleines Abzeichen (Startseite: rechts in der Kachel, Hauptliste: Spalte „Betriebssystem“)."""
from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionViewItem

from .. import osinfo
from . import theme

OS_ROLE = int(Qt.ItemDataRole.UserRole) + 30  # Kurzform des Betriebssystems (leer: kein Abzeichen)
PAD_X, PAD_Y, MARGIN, MAX_WIDTH = 10, 3, 14, 200


def badge_font(base: QFont) -> QFont:
    font = QFont(base)
    font.setPointSizeF(max(7.0, font.pointSizeF() - 1))
    font.setWeight(QFont.Weight.DemiBold)
    return font


def badge_size(label: str, base: QFont, max_width: int = MAX_WIDTH) -> tuple[str, float, float]:
    """Gekürzter Text samt Breite und Höhe des Abzeichens; lange Namen (Cisco IOS) laufen nicht aus dem Rahmen."""
    metrics = QFontMetrics(badge_font(base))
    label = metrics.elidedText(label, Qt.TextElideMode.ElideRight, max(20, max_width - 2 * PAD_X))
    return label, metrics.horizontalAdvance(label) + 2 * PAD_X, metrics.height() + 2 * PAD_Y


def tile_badge_rect(tile: QRect, label: str, base: QFont) -> QRectF:
    """Ort des Abzeichens rechts in einer Kachel (vertikal zentriert)."""
    _text, width, height = badge_size(label, base)
    return QRectF(tile.right() - MARGIN - width, tile.top() + (tile.height() - height) / 2, width, height)


def draw_pill(painter: QPainter, box: QRectF, label: str, base: QFont) -> None:
    c = theme.colors()
    color = QColor(c["muted"])
    fill, edge = QColor(color), QColor(color)
    fill.setAlpha(36)
    edge.setAlpha(120)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setFont(badge_font(base))
    painter.setBrush(fill)
    painter.setPen(edge)
    painter.drawRoundedRect(box, box.height() / 2, box.height() / 2)
    painter.setPen(QColor(c["text"]))
    painter.drawText(box, int(Qt.AlignmentFlag.AlignCenter), label)
    painter.restore()


class OsColumnDelegate(QStyledItemDelegate):
    """Spalte „Betriebssystem“ der Hauptliste: statt des langen Textes die Kurzform als Abzeichen (der volle Text steht im Tooltip)."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        full = opt.text
        opt.text = ""  # Hintergrund und Auswahl zeichnet der Stil, das Abzeichen kommt darüber
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        short = osinfo.short(full)
        if not short:
            return
        label, width, height = badge_size(short, opt.font, opt.rect.width() - 8)
        box = QRectF(opt.rect.left() + 4, opt.rect.top() + (opt.rect.height() - height) / 2, width, min(height, opt.rect.height() - 2))
        draw_pill(painter, box, label, opt.font)
