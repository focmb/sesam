"""Sprachumschaltung: Die Quelltexte sind deutsch, ``tr()`` liefert bei Bedarf die Fassung der gewählten Sprache.

Der deutsche Originaltext dient als Schlüssel (siehe ``translations``). Fehlt eine Übersetzung, bleibt der
deutsche Text stehen – die Oberfläche bleibt dadurch immer benutzbar. Platzhalter ``{name}`` werden über
Schlüsselwörter eingesetzt: ``tr("Verbindung {name} löschen?", name=...)``.

Beim Sprachwechsel zur Laufzeit setzen ``bind()`` und ``on_change()`` die Oberfläche sofort um (siehe dort).
"""
from __future__ import annotations

import json
import locale
import os
import re
import weakref

from .translations import NAMES, catalog

LANGUAGE_NAMES = NAMES  # jede Sprache in ihrer eigenen Sprache
LANGUAGES = ("system", *NAMES)

_language = "de"
_catalog: dict[str, str] | None = None
_bound: dict[tuple, tuple] = {}  # (id(Objekt), Setter, feste Argumente) → (weakref, Text, Platzhalter)
_listeners: list = []  # Rückrufe, die nach jedem Sprachwechsel laufen (WeakMethod bzw. Funktion)


def normalize(value) -> str:
    """Unbrauchbare Werte ergeben „system“."""
    return value if value in LANGUAGES else "system"


def _language_of(entry: str) -> str:
    """„fr_FR.UTF-8“ → „fr“; leer für C/POSIX und Leeres."""
    entry = entry.strip().lower()
    if entry in ("", "c", "posix"):
        return ""
    return re.split(r"[_.@\-]", entry, maxsplit=1)[0]


def system_language() -> str:
    """Die Sprache des Systems, wenn es dafür einen Katalog gibt (oder Deutsch), sonst „en“."""
    candidates = [os.environ.get(v, "") for v in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG")]
    try:
        candidates.append(locale.getlocale()[0] or "")
    except (ValueError, TypeError):  # noqa: PERF203
        pass
    try:
        from PySide6.QtCore import QLocale

        candidates.append(QLocale.system().name())
    except Exception:  # noqa: BLE001 – ohne Qt (z. B. connect_cli) reichen die Umgebungsvariablen
        pass
    for value in candidates:
        codes = [c for c in map(_language_of, value.split(":")) if c]  # LANGUAGE darf eine Liste „de:en“ sein
        if not codes:
            continue
        return next((c for c in codes if c in NAMES), "en")  # die erste Variable mit Inhalt entscheidet
    return "en"


def resolve(setting: str) -> str:
    setting = normalize(setting)
    return system_language() if setting == "system" else setting


def set_language(setting: str) -> str:
    """Stellt die Sprache ein (``system`` oder ein Sprachcode) und liefert die tatsächlich genutzte.

    Bereits gebundene Texte (``bind``) werden neu gesetzt, danach laufen die Rückrufe von ``on_change``.
    """
    global _language, _catalog
    _language = resolve(setting)
    _catalog = None
    _retranslate()
    return _language


def language() -> str:
    return _language


DATE_FORMATS = {"de": "%d.%m.%Y %H:%M", "en": "%Y-%m-%d %H:%M"}  # alles andere: Tag/Monat/Jahr
_DEFAULT_DATE_FORMAT = "%d/%m/%Y %H:%M"


def date_format() -> str:
    """strftime-Format für Datum und Uhrzeit in der gewählten Sprache."""
    return DATE_FORMATS.get(_language, _DEFAULT_DATE_FORMAT)


def decimal_comma() -> bool:
    """Dezimalkomma statt Dezimalpunkt (alle Sprachen außer Englisch)."""
    return _language != "en"


def bind(owner, setter: str, text: str, /, *args, **values) -> None:
    """Setzt ``owner.<setter>(*args, tr(text))`` und merkt sich das für spätere Sprachwechsel.

    Nur für feste Texte gedacht (Beschriftungen, Tooltips, Titel). Ein erneutes ``bind`` mit demselben Objekt, Setter und
    denselben festen Argumenten ersetzt den alten Eintrag; wer den Text später selbst setzt, nutzt wieder ``bind``.
    """
    getattr(owner, setter)(*args, tr(text, **values))
    key = (id(owner), setter, args)
    _bound[key] = (weakref.ref(owner, lambda _r, k=key: _bound.pop(k, None)), text, values)


def on_change(callback) -> None:
    """Ruft ``callback()`` nach jedem Sprachwechsel auf (für Dinge, die neu aufgebaut werden müssen). Methoden nur schwach."""
    _listeners.append(weakref.WeakMethod(callback) if hasattr(callback, "__self__") else (lambda: callback))


def _retranslate() -> None:
    for key, (ref, text, values) in list(_bound.items()):
        owner = ref()
        if owner is None:
            _bound.pop(key, None)
            continue
        try:
            getattr(owner, key[1])(*key[2], tr(text, **values))
        except RuntimeError:  # das Qt-Objekt unter dem Python-Objekt ist schon gelöscht
            _bound.pop(key, None)
    for ref in list(_listeners):
        callback = ref()
        if callback is None:
            _listeners.remove(ref)
            continue
        try:
            callback()
        except RuntimeError:  # Fenster schon gelöscht
            _listeners.remove(ref)


def load_saved_language() -> str:
    """Liest nur die Spracheinstellung aus der Konfiguration (für Programmteile ohne GUI, z. B. ``--connect``)."""
    from . import storage

    try:
        data = json.loads(storage.config_path().read_text(encoding="utf-8"))
        setting = data.get("language") if isinstance(data, dict) else None
    except (OSError, ValueError, RecursionError):
        setting = None
    return set_language(setting)


def tr(text: str, /, **values) -> str:
    """Übersetzt ``text`` (deutscher Originaltext) in die eingestellte Sprache und setzt Platzhalter ein."""
    global _catalog
    if _language != "de":
        if _catalog is None:
            _catalog = catalog(_language)
        text = _catalog.get(text, text)
    return text.format(**values) if values else text
