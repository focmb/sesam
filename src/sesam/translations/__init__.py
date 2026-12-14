"""Kataloge der Oberflächensprachen. Deutsch ist die Quellsprache (die Texte im Code) und hat keinen Katalog.

Eine neue Sprache braucht eine Datei ``<code>.py`` mit einem Dict ``CATALOG`` (deutscher Originaltext → Übersetzung),
einen Eintrag in ``NAMES`` und eine Zeile in ``catalog()``. Die Importe stehen bewusst ausgeschrieben, damit auch
PyInstaller alle Kataloge findet.
"""
from __future__ import annotations

# Reihenfolge = Reihenfolge im Einstellungsdialog; jede Sprache steht in ihrer eigenen Sprache
NAMES = {
    "de": "Deutsch",
    "en": "English",
    "es": "Español",
    "fr": "Français",
    "it": "Italiano",
    "pt": "Português (Brasil)",
}


def catalog(code: str) -> dict[str, str]:
    """Der Katalog einer Sprache; für ``de`` und Unbekanntes leer (der deutsche Text bleibt stehen)."""
    if code == "en":
        from .en import CATALOG
    elif code == "es":
        from .es import CATALOG
    elif code == "fr":
        from .fr import CATALOG
    elif code == "it":
        from .it import CATALOG
    elif code == "pt":
        from .pt import CATALOG
    else:
        return {}
    return CATALOG
