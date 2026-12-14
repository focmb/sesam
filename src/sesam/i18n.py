"""Sprachumschaltung: Die Quelltexte sind deutsch, ``tr()`` liefert bei Bedarf die Fassung der gewählten Sprache.

Der deutsche Originaltext dient als Schlüssel (siehe ``translations``). Fehlt eine Übersetzung, bleibt der
deutsche Text stehen – die Oberfläche bleibt dadurch immer benutzbar. Platzhalter ``{name}`` werden über
Schlüsselwörter eingesetzt: ``tr("Verbindung {name} löschen?", name=...)``.

Beim Sprachwechsel zur Laufzeit führt ``retarget()`` einen schon angezeigten Text auf seinen deutschen Schlüssel zurück und
übersetzt ihn neu; ``on_change()`` meldet den Wechsel an Programmteile, die sich neu aufbauen müssen (siehe ``gui.retranslate``).
"""
from __future__ import annotations

import json
import locale
import os
import re
import string
import weakref

from .translations import NAMES, catalog

LANGUAGE_NAMES = NAMES  # jede Sprache in ihrer eigenen Sprache
LANGUAGES = ("system", *NAMES)

_language = "de"
_catalog: dict[str, str] | None = None
_previous = "de"  # die Sprache vor dem letzten Wechsel
_reverse_cache: dict[str, "_Reverse"] = {}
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

    Wechselt die Sprache, laufen danach die Rückrufe von ``on_change``.
    """
    global _language, _catalog, _previous
    new = resolve(setting)
    changed = new != _language
    if changed:
        _previous = _language
    _language = new
    _catalog = None
    if changed:
        _notify()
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


def on_change(callback) -> None:
    """Ruft ``callback()`` nach jedem Sprachwechsel auf (für Dinge, die neu aufgebaut werden müssen). Methoden nur schwach."""
    _listeners.append(weakref.WeakMethod(callback) if hasattr(callback, "__self__") else (lambda: callback))


def _notify() -> None:
    for ref in list(_listeners):
        callback = ref()
        if callback is None:
            _listeners.remove(ref)
            continue
        try:
            callback()
        except RuntimeError:  # Fenster schon gelöscht
            _listeners.remove(ref)


class _Reverse:
    """Führt Texte einer Sprache auf den deutschen Schlüssel zurück – genau, oder über die Vorlage mit Platzhaltern."""

    def __init__(self, code: str):
        cat = catalog(code)
        self.exact: dict[str, str] = {}
        self.collisions: dict[str, list[str]] = {}  # gleicher Text für verschiedene Schlüssel (der erste gewinnt)
        self.templates: list[tuple[re.Pattern, str]] = []
        for key in sorted(all_keys()):
            shown = cat.get(key, key)
            if self.exact.setdefault(shown, key) != key:
                self.collisions.setdefault(shown, [self.exact[shown]]).append(key)
            pattern = _template_pattern(shown)
            if pattern is not None:
                self.templates.append((pattern, key))
        self.templates.sort(key=lambda t: -len(t[0].pattern))  # die genaueste Vorlage zuerst

    def find(self, text: str) -> tuple[str, dict[str, str]] | None:
        key = self.exact.get(text)
        if key is not None:
            return key, {}
        for pattern, key in self.templates:
            match = pattern.fullmatch(text)
            if match:
                return key, match.groupdict()
        return None


_all_keys: frozenset[str] | None = None


def all_keys() -> frozenset[str]:
    """Alle deutschen Texte, die in irgendeinem Katalog stehen."""
    global _all_keys
    if _all_keys is None:
        _all_keys = frozenset(key for code in NAMES if code != "de" for key in catalog(code))
    return _all_keys


def _template_pattern(shown: str) -> re.Pattern | None:
    """Regulärer Ausdruck für einen Text mit ``{platzhaltern}``; ``None`` ohne brauchbare Platzhalter."""
    try:
        parts = list(string.Formatter().parse(shown))
    except ValueError:
        return None
    if not any(field for _, field, _, _ in parts):
        return None
    seen: set[str] = set()
    out = []
    literal_length = 0
    for literal, field, spec, conv in parts:
        out.append(re.escape(literal))
        literal_length += len(literal.strip())
        if field is None:
            continue
        if spec or conv or not field.isidentifier():
            return None
        out.append(f"(?P={field})" if field in seen else f"(?P<{field}>.*?)")
        seen.add(field)
    if literal_length < 3:  # nur Platzhalter: würde alles treffen
        return None
    return re.compile("".join(out), re.DOTALL)


_HARMLESS = (frozenset({"vor {n} Std.", "vor {n} h"}), frozenset({"vor {n} Min.", "vor {n} min"}))  # zwei Schreibweisen desselben Textes


def collisions(code: str) -> dict[str, list[str]]:
    """Texte, die in der Sprache ``code`` für mehrere deutsche Schlüssel gleich lauten (für Tests)."""
    return {text: keys for text, keys in _reverse(code).collisions.items() if frozenset(keys) not in _HARMLESS}


def _reverse(code: str) -> _Reverse:
    if code not in _reverse_cache:
        _reverse_cache[code] = _Reverse(code)
    return _reverse_cache[code]


def retarget(text: str) -> str | None:
    """Der neue Text zu einem Text, der vor dem letzten Sprachwechsel mit ``tr()`` entstand; ``None``, wenn er nicht daher stammt."""
    found = _reverse(_previous).find(text)
    if found is None:
        return None
    key, values = found
    try:
        return tr(key, **values) if values else tr(key)
    except (KeyError, IndexError, ValueError):
        return None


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
