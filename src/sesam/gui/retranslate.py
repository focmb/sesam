"""Sprachwechsel zur Laufzeit: setzt die Texte aller offenen Fenster in der neuen Sprache neu.

Die Fenster bauen ihre Beschriftungen einmal beim Öffnen mit ``tr()`` auf. Beim Wechsel geht dieses Modul durch alle
Widgets und Aktionen und lässt jeden Text, der aus ``tr()`` stammt, von ``i18n.retarget()`` neu übersetzen. Eigene
Texte der Nutzer (Namen, Pfade, Eingaben) passen auf keinen Schlüssel und bleiben unberührt. Neue Fenster müssen
dafür nichts tun – es genügt, wie bisher ``tr("deutscher Text")`` zu schreiben.

Was sich nicht aus einem einzelnen Text ableiten lässt (zusammengesetzte Texte, neu zu zeichnende Listen), melden die
Fenster selbst über ``i18n.on_change()`` an.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QGroupBox, QHeaderView, QLabel, QLineEdit, QMenu, QPlainTextEdit,
                               QProgressBar, QTabBar, QTextEdit, QWidget)

from .. import i18n

_installed = False


def install() -> None:
    """Meldet den Sprachwechsel bei ``i18n`` an (mehrfaches Aufrufen schadet nicht)."""
    global _installed
    if not _installed:
        i18n.on_change(retranslate_all)
        _installed = True


def _new(text: str) -> str | None:
    """Der neue Text, wenn sich etwas ändert."""
    if not text:
        return None
    new = i18n.retarget(text)
    return new if new is not None and new != text else None


def _retranslate_widget(w: QWidget) -> None:
    if w.isWindow():
        new = _new(w.windowTitle())
        if new:
            w.setWindowTitle(new)
    new = _new(w.toolTip())
    if new:
        w.setToolTip(new)
    new = _new(w.accessibleName())
    if new:
        w.setAccessibleName(new)
    if isinstance(w, QMenu):
        new = _new(w.title())
        if new:
            w.setTitle(new)
    if isinstance(w, QAbstractButton):
        new = _new(w.text())
        if new:
            w.setText(new)
    elif isinstance(w, QLabel):
        new = _new(w.text())
        if new:
            w.setText(new)
    elif isinstance(w, QGroupBox):
        new = _new(w.title())
        if new:
            w.setTitle(new)
    elif isinstance(w, QLineEdit | QTextEdit | QPlainTextEdit):
        new = _new(w.placeholderText())
        if new:
            w.setPlaceholderText(new)
    elif isinstance(w, QProgressBar):
        new = _new(w.format())
        if new:
            w.setFormat(new)
    elif isinstance(w, QComboBox):
        for i in range(w.count()):
            new = _new(w.itemText(i))
            if new:
                w.setItemText(i, new)
    elif isinstance(w, QTabBar):
        for i in range(w.count()):
            new = _new(w.tabText(i))
            if new:
                w.setTabText(i, new)
            new = _new(w.tabToolTip(i))
            if new:
                w.setTabToolTip(i, new)
    elif isinstance(w, QHeaderView):
        model = w.model()
        if model is not None:
            role = Qt.ItemDataRole.DisplayRole
            for i in range(w.count()):
                value = model.headerData(i, w.orientation(), role)
                new = _new(value) if isinstance(value, str) else None
                if new:
                    model.setHeaderData(i, w.orientation(), new, role)


def _retranslate_action(a: QAction) -> None:
    new = _new(a.text())
    if new:
        a.setText(new)
    new = _new(a.toolTip())
    if new:
        a.setToolTip(new)


def retranslate_all() -> None:
    app = QApplication.instance()
    if app is None:
        return
    actions: dict[int, QAction] = {}
    for w in QApplication.allWidgets():
        try:
            _retranslate_widget(w)
            for a in w.actions():
                actions[id(a)] = a
            if w.isWindow():
                for a in w.findChildren(QAction):
                    actions[id(a)] = a
        except RuntimeError:  # das Widget wird gerade gelöscht
            continue
    for a in actions.values():
        try:
            _retranslate_action(a)
        except RuntimeError:
            continue
