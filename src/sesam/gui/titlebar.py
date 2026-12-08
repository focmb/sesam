"""Eigener Titelbalken für das Hauptfenster (Einstellung „Eigener Titelbalken“, standardmäßig aus).

Das Fenster verliert dann den Rahmen des Systems und bekommt einen Balken im Stil von Sesam. Sonst zeichnet unter Wayland (GNOME)
Qt selbst den Rahmen und unter X11 der Fenstermanager, und beide sehen verschieden aus. Verschieben, Größe ändern und das
Fenstermenü erledigt das Fenstersystem über ``startSystemMove`` / ``startSystemResize``; Sesam zeichnet nur die Oberfläche.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QWidget

from ..i18n import tr
from . import style, theme

BAR_HEIGHT = 38
EDGE = 5  # Breite der Streifen am Fensterrand, in denen sich die Größe ändern lässt
CORNER = 8  # Kantenlänge der Eckflächen
DANGER_HOVER = "#e5484d"  # Hintergrund von „Schließen“ unter der Maus


def _color(value: str) -> QColor:
    """QColor kennt keine CSS-Schreibweise ``rgba(r, g, b, a)``, wie sie die Farbwerte der Oberfläche teils haben."""
    if value.startswith("rgba(") and value.endswith(")"):
        r, g, b, a = (float(part) for part in value[5:-1].split(","))
        return QColor(int(r), int(g), int(b), round(a * 255))
    return QColor(value)


class CaptionButton(QToolButton):
    """Minimieren, Maximieren/Wiederherstellen und Schließen. Mit Linien gezeichnet: unabhängig von Schrift und Icon-Theme."""

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self.kind = kind  # "min", "max", "restore" oder "close"
        self._hot = False
        self.setFixedSize(46, BAR_HEIGHT)
        self.setAutoRaise(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def set_kind(self, kind: str) -> None:
        if kind != self.kind:
            self.kind = kind
            self.update()

    def enterEvent(self, event):
        self._hot = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hot = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event):
        t = theme.colors()
        danger = self.kind == "close"
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._hot:
            p.fillRect(self.rect(), QColor(DANGER_HOVER) if danger else _color(t["hover"]))
        glyph = QColor("white") if (self._hot and danger) else _color(t["text" if self._hot else "muted"])
        p.setPen(QPen(glyph, 1.2))
        c = QPointF(self.width() / 2, self.height() / 2)
        if self.kind == "min":
            p.drawLine(QPointF(c.x() - 5, c.y() + 0.5), QPointF(c.x() + 5, c.y() + 0.5))
        elif self.kind == "max":
            p.drawRect(QRectF(c.x() - 5, c.y() - 5, 10, 10))
        elif self.kind == "restore":
            p.drawRect(QRectF(c.x() - 5, c.y() - 2, 7.5, 7.5))
            p.drawPolyline(QPolygonF([QPointF(c.x() - 2.5, c.y() - 2), QPointF(c.x() - 2.5, c.y() - 5), QPointF(c.x() + 5, c.y() - 5),
                                      QPointF(c.x() + 5, c.y() + 2.5), QPointF(c.x() + 2.5, c.y() + 2.5)]))
        else:
            p.drawLine(QPointF(c.x() - 5, c.y() - 5), QPointF(c.x() + 5, c.y() + 5))
            p.drawLine(QPointF(c.x() - 5, c.y() + 5), QPointF(c.x() + 5, c.y() - 5))


class TitleBar(QWidget):
    """Balken oben im Hauptfenster: Symbol, Titel und die drei Schaltflächen."""

    def __init__(self, window: QWidget):
        super().__init__(window)
        self._window = window
        self.setFixedHeight(BAR_HEIGHT)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 0, 0)
        layout.setSpacing(8)
        self.icon = QLabel()
        self.icon.setPixmap(style.app_icon().pixmap(18, 18))
        self.title = QLabel(window.windowTitle() or "Sesam")
        for label in (self.icon, self.title):  # Ziehen und Doppelklick gelten für den ganzen Balken
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(self.icon)
        layout.addWidget(self.title)
        layout.addStretch(1)
        self.minimize_button = CaptionButton("min")
        self.maximize_button = CaptionButton("max")
        self.close_button = CaptionButton("close")
        self.minimize_button.setToolTip(tr("Minimieren"))
        self.close_button.setToolTip(tr("Schließen"))
        self.minimize_button.clicked.connect(lambda *_: window.showMinimized())
        self.maximize_button.clicked.connect(self.toggle_maximized)
        self.close_button.clicked.connect(lambda *_: window.close())
        for button in (self.minimize_button, self.maximize_button, self.close_button):
            layout.addWidget(button)
        window.windowTitleChanged.connect(self.title.setText)
        theme.notifier().changed.connect(self._restyle)
        self._restyle()
        self.sync_state()

    def _restyle(self, *_):
        self.title.setStyleSheet(f"color: {theme.colors()['text']}; font-weight: 600; background: transparent;")
        self.update()

    def toggle_maximized(self) -> None:
        if self._window.isMaximized():
            self._window.showNormal()
        else:
            self._window.showMaximized()

    def sync_state(self) -> None:
        maximized = self._window.isMaximized()
        self.maximize_button.set_kind("restore" if maximized else "max")
        self.maximize_button.setToolTip(tr("Wiederherstellen") if maximized else tr("Maximieren"))

    def paintEvent(self, _event):
        t = theme.colors()
        p = QPainter(self)
        p.fillRect(self.rect(), _color(t["surface"]))
        p.setPen(_color(t["border"]))
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)

    def mousePressEvent(self, event):
        handle = self._window.windowHandle()
        if event.button() == Qt.MouseButton.LeftButton and handle is not None:
            handle.startSystemMove()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_maximized()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        handle = self._window.windowHandle()
        if handle is not None and hasattr(handle, "showSystemMenu"):  # Fenstermenü des Systems (ab Qt 6.5)
            handle.showSystemMenu(self.mapTo(self._window, event.pos()))
            event.accept()


class _Grip(QWidget):
    """Unsichtbarer Streifen am Fensterrand: der Mauszeiger ändert sich, ein Klick startet das Größenändern des Fenstersystems."""

    def __init__(self, window: QWidget, edges: Qt.Edge, cursor: Qt.CursorShape):
        super().__init__(window)
        self._edges = edges
        self.setCursor(cursor)

    def mousePressEvent(self, event):
        handle = self.window().windowHandle()
        if event.button() == Qt.MouseButton.LeftButton and handle is not None:
            handle.startSystemResize(self._edges)
            event.accept()
        else:
            super().mousePressEvent(event)


class _Border(QWidget):
    """Dünner Rand um das Fenster (ein Fenster ohne Rahmen hebt sich sonst nicht vom Hintergrund ab)."""

    def __init__(self, window: QWidget):
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        theme.notifier().changed.connect(self.update)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setPen(QPen(_color(theme.colors()["border"]), 1))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))


class CustomFrame(QObject):
    """Schaltet das Hauptfenster zwischen dem Rahmen des Systems und dem eigenen Titelbalken um."""

    def __init__(self, window: QWidget):
        super().__init__(window)
        self._window = window
        self._bar: TitleBar | None = None
        self._border: _Border | None = None
        self._grips: list[tuple[_Grip, str]] = []

    @property
    def active(self) -> bool:
        return self._bar is not None

    def set_enabled(self, enabled: bool) -> None:
        """Stellt um; ein bereits angezeigtes Fenster wird dafür kurz neu angezeigt (Fensterflags lassen sich nicht im Betrieb ändern)."""
        enabled = bool(enabled)
        if enabled == self.active:
            return
        window = self._window
        visible = window.isVisible()
        if enabled:
            self._enable()
        else:
            self._disable()
        if visible:
            window.show()

    def _enable(self) -> None:
        w = self._window
        w.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self._bar = TitleBar(w)
        w.setMenuWidget(self._bar)
        self._border = _Border(w)
        edge = Qt.Edge
        cursors = Qt.CursorShape
        for name, edges, cursor in (
                ("left", edge.LeftEdge, cursors.SizeHorCursor), ("right", edge.RightEdge, cursors.SizeHorCursor),
                ("top", edge.TopEdge, cursors.SizeVerCursor), ("bottom", edge.BottomEdge, cursors.SizeVerCursor),
                ("topleft", edge.TopEdge | edge.LeftEdge, cursors.SizeFDiagCursor),
                ("bottomright", edge.BottomEdge | edge.RightEdge, cursors.SizeFDiagCursor),
                ("topright", edge.TopEdge | edge.RightEdge, cursors.SizeBDiagCursor),
                ("bottomleft", edge.BottomEdge | edge.LeftEdge, cursors.SizeBDiagCursor)):
            self._grips.append((_Grip(w, edges, cursor), name))
        w.installEventFilter(self)
        self._layout()

    def _disable(self) -> None:
        w = self._window
        w.removeEventFilter(self)
        w.setMenuWidget(None)
        for widget in [self._bar, self._border, *(g for g, _name in self._grips)]:
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self._bar = self._border = None
        self._grips = []
        w.setWindowFlag(Qt.WindowType.FramelessWindowHint, False)

    def eventFilter(self, obj, event):
        if obj is self._window and self._bar is not None:
            kind = event.type()
            if kind == QEvent.Type.WindowStateChange:
                self._bar.sync_state()
                self._layout()
            elif kind in (QEvent.Type.Resize, QEvent.Type.Show):
                self._layout()
        return False

    def _layout(self) -> None:
        w = self._window
        width, height = w.width(), w.height()
        full = w.isMaximized() or w.isFullScreen()
        e, c = EDGE, CORNER
        rects = {"left": (0, c, e, height - 2 * c), "right": (width - e, c, e, height - 2 * c),
                 "top": (c, 0, width - 2 * c, e - 1), "bottom": (c, height - e, width - 2 * c, e),
                 "topleft": (0, 0, c, c), "topright": (width - c, 0, c, c),
                 "bottomleft": (0, height - c, c, c), "bottomright": (width - c, height - c, c, c)}
        for grip, name in self._grips:
            grip.setGeometry(*rects[name])
            grip.setVisible(not full)
            grip.raise_()
        if self._border is not None:
            self._border.setGeometry(0, 0, width, height)
            self._border.setVisible(not full)
            self._border.raise_()
