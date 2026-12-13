from __future__ import annotations

import json
import math
import os
import sys
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .i18n import normalize as _normalize_language
from .i18n import tr
from . import schemes
from .models import COLUMN_KEYS, DEFAULT_COLUMN_ORDER, DEFAULT_HIDDEN_COLUMNS, FONT_SCALE_MAX, FONT_SCALE_MIN, ColorScheme, Config, Connection, Identity, SshKey, Snippet, SyncSettings, Terminal, Viewer
from .terminals import default_terminals, ensure_integrated
from .viewers import BUILTIN_COMMAND, BUILTIN_ID, builtin_viewer, default_viewers, is_builtin


class ConfigError(Exception):
    """Die Konfigurationsdatei existiert, ist aber unbrauchbar (kein gültiges JSON oder falsche Struktur)."""

    def __init__(self, path: Path, reason: str):
        super().__init__(f"{path}: {reason}")
        self.path = path
        self.reason = reason


def config_dir() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "sesam"


def config_path() -> Path:
    return config_dir() / "config.json"


def load(path: Path | None = None) -> Config:
    path = path or config_path()
    if not path.exists():
        terminals = default_terminals()
        cfg = Config(terminals=terminals, default_terminal_id=terminals[0].id if terminals else "")
        _ensure_viewers(cfg)
        return cfg
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(tr("die Datei enthält kein JSON-Objekt"))
        cfg = _from_data(data)
    except json.JSONDecodeError as exc:  # vor ValueError, da eine Unterklasse davon
        raise ConfigError(path, tr("kein gültiges JSON (Zeile {lineno}, Spalte {colno}: {msg})", lineno=exc.lineno, colno=exc.colno, msg=exc.msg)) from exc
    except UnicodeDecodeError as exc:
        raise ConfigError(path, tr("keine gültige UTF-8-Datei ({reason})", reason=exc.reason)) from exc
    except (TypeError, KeyError, ValueError, AttributeError, OverflowError, RecursionError) as exc:
        raise ConfigError(path, tr("unerwarteter Inhalt ({kind}: {exc})", kind=type(exc).__name__, exc=exc)) from exc
    if not cfg.terminals:
        cfg.terminals = default_terminals()
    ensure_integrated(cfg.terminals)
    if not cfg.terminal_by_id(cfg.default_terminal_id) and cfg.terminals:
        cfg.default_terminal_id = cfg.terminals[0].id
    _ensure_viewers(cfg)
    return cfg


def _ensure_viewers(cfg: Config) -> None:
    """Je Protokoll mindestens ein Viewer und ein gültiger Standard (wie bei den Terminals); alte Konfigurationen bekommen so auch RDP-Viewer."""
    builtin = next((v for v in cfg.viewers if v.id == BUILTIN_ID or is_builtin(v)), None)
    for protocol in ("vnc", "rdp"):
        if not any(v.protocol == protocol for v in cfg.viewers):
            if protocol == "vnc" and builtin is None:  # neue Konfiguration: der eingebaute Viewer steht vorn und ist der Standard
                builtin = builtin_viewer()
                cfg.viewers.append(builtin)
            cfg.viewers.extend(default_viewers(protocol))
    if builtin is None:  # bestehende Konfiguration: der Standard-Viewer bleibt unverändert
        cfg.viewers.append(builtin_viewer())
    else:
        builtin.id, builtin.command, builtin.protocol, builtin.platform = BUILTIN_ID, BUILTIN_COMMAND, "vnc", "all"
        builtin.name = tr("Sesam (eingebaut)")
    for protocol in ("vnc", "rdp"):
        current = cfg.viewer_by_id(cfg.default_viewer_for(protocol))
        if current is None or current.protocol != protocol:
            first = next(v for v in cfg.viewers if v.protocol == protocol)
            if protocol == "rdp":
                cfg.default_rdp_viewer_id = first.id
            else:
                cfg.default_viewer_id = first.id


def quarantine(path: Path) -> Path:
    """Legt eine unbrauchbare Konfigurationsdatei beiseite (sie wird nie gelöscht) und liefert den neuen Pfad."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = path.with_name(f"{path.name}.defekt-{stamp}")
    n = 1
    while target.exists():
        n += 1
        target = path.with_name(f"{path.name}.defekt-{stamp}-{n}")
    os.replace(path, target)
    return target


def _font_scale(value) -> int:
    """Reiner Anzeigewert: Unbrauchbares ergibt 100 %, Außergewöhnliches wird auf den erlaubten Bereich begrenzt."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return 100
    return max(FONT_SCALE_MIN, min(FONT_SCALE_MAX, int(value)))


def _group_colors(value) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {k: v for k, v in value.items() if isinstance(k, str) and k and isinstance(v, str) and v}


def _column_widths(value) -> list[int]:
    """Reiner Anzeigezustand: nur endliche Zahlen (JSON erlaubt auch ``Infinity`` und ``NaN``)."""
    if not isinstance(value, list):
        return []
    return [int(w) for w in value if isinstance(w, (int, float)) and not isinstance(w, bool) and math.isfinite(w)]


def _hidden_columns(value) -> list[str]:
    """Reiner Anzeigezustand: ohne gültigen Wert gilt der Standard (Betriebssystem ausgeblendet)."""
    if not isinstance(value, list):
        return list(DEFAULT_HIDDEN_COLUMNS)
    return [k for k in COLUMN_KEYS if k in value]


def _column_order(value) -> list[str]:
    """Reiner Anzeigezustand: gültige Schlüssel einmalig in gespeicherter Reihenfolge, fehlende folgen in Standardreihenfolge."""
    if not isinstance(value, list):
        return list(DEFAULT_COLUMN_ORDER)
    order: list[str] = []
    for key in value:
        if isinstance(key, str) and key in COLUMN_KEYS and key not in order:
            order.append(key)
    return order + [k for k in DEFAULT_COLUMN_ORDER if k not in order]


RECENT_MAX = 100


def _recent(value) -> dict[str, float]:
    """Reiner Anzeigezustand: nur ID → endliche Zeit; die jüngsten ``RECENT_MAX`` bleiben."""
    if not isinstance(value, dict):
        return {}
    items = [(k, float(v)) for k, v in value.items()
             if isinstance(k, str) and k and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0]
    return dict(sorted(items, key=lambda kv: kv[1], reverse=True)[:RECENT_MAX])


def _window_size(value) -> list[int]:
    """[Breite, Höhe] oder leer; ein beschädigter Wert darf den Start nie verhindern."""
    if (isinstance(value, list) and len(value) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
            and all(300 <= v <= 20000 for v in value)):
        return [int(value[0]), int(value[1])]
    return []


def _list_width(value) -> int:
    """Breite der Verbindungsliste oder 0 (Standard); ein beschädigter Wert darf den Start nie verhindern."""
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 200 <= value <= 20000:
        return int(value)
    return 0


def _color_schemes(value) -> list[ColorScheme]:
    """Eigene Farbschemas: Beschädigtes wird übersprungen, doppelte IDs und IDs mitgelieferter Schemas werden nicht übernommen."""
    if not isinstance(value, list):
        return []
    out: list[ColorScheme] = []
    seen = {s.id for s in schemes.BUILTIN}
    for entry in value:
        if not isinstance(entry, dict):
            continue
        try:
            scheme = ColorScheme.from_dict(entry)
        except (TypeError, ValueError):
            continue
        if scheme.id in seen:
            continue
        seen.add(scheme.id)
        out.append(scheme)
    return out


def _from_data(data: dict) -> Config:
    return Config(
        terminals=[Terminal.from_dict(t) for t in data.get("terminals", [])],
        connections=[Connection.from_dict(c) for c in data.get("connections", [])],
        default_terminal_id=data.get("default_terminal_id", ""),
        viewers=[Viewer.from_dict(v) for v in data["viewers"] if isinstance(v, dict)] if isinstance(data.get("viewers"), list) else [],
        default_viewer_id=data["default_viewer_id"] if isinstance(data.get("default_viewer_id"), str) else "",
        default_rdp_viewer_id=data["default_rdp_viewer_id"] if isinstance(data.get("default_rdp_viewer_id"), str) else "",
        groups=list(data.get("groups", [])),
        group_colors=_group_colors(data.get("group_colors")),
        # reiner Anzeigezustand: ein beschädigter Wert darf den Start nie verhindern
        collapsed_groups=[g for g in data["collapsed_groups"] if isinstance(g, str)] if isinstance(data.get("collapsed_groups"), list) else [],
        sync=SyncSettings.from_dict(data.get("sync", {})),
        theme=schemes.normalize_mode(data.get("theme")),
        terminal_scheme=data.get("terminal_scheme") is not False,  # ohne gültigen Wert (auch alte Konfiguration): an
        language=_normalize_language(data.get("language")),
        font_scale=_font_scale(data.get("font_scale")),
        wireguard=data.get("wireguard") is True,
        toasts=data.get("toasts") is True,
        tab_colors=data.get("tab_colors") is True,
        custom_titlebar=data.get("custom_titlebar") is True,
        show_hidden_files=data.get("show_hidden_files") is True,  # ohne gültigen Wert (auch alte Konfiguration): aus
        favorites=data.get("favorites") is not False,  # ohne gültigen Wert (auch alte Konfiguration): an
        window_size=_window_size(data.get("window_size")),
        window_maximized=data.get("window_maximized") is True,
        list_width=_list_width(data.get("list_width")),
        recent=_recent(data.get("recent")),
        hidden_columns=_hidden_columns(data.get("hidden_columns")),
        column_order=_column_order(data.get("column_order")),
        column_widths=_column_widths(data.get("column_widths")),
        identities=[Identity.from_dict(i) for i in data.get("identities", [])],
        snippets=[Snippet.from_dict(s) for s in data.get("snippets", []) if isinstance(s, dict)] if isinstance(data.get("snippets"), list) else [],
        ssh_keys=[SshKey.from_dict(k) for k in data.get("ssh_keys", []) if isinstance(k, dict)],
        color_schemes=_color_schemes(data.get("color_schemes")),
        version=data.get("version", 1),
    )


def save(cfg: Config, path: Path | None = None) -> None:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(cfg), indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
