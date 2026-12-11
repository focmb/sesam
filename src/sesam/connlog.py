"""Protokoll je Verbindung: Ereignisse des Wrappers (``connect_cli``) und Meldungen von ssh landen in einer Datei.

Stufen (``Connection.log``): ``""`` = aus, ``"normal"`` = Start, ssh-Meldungen, Exit-Code und Dauer,
``"verbose"`` = zusätzlich ``ssh -v`` (die ``debug1:``-Zeilen stehen nur in der Datei, nicht im Terminal).
Passwörter stehen nie im Protokoll: sie laufen über die Umgebung des ssh-Prozesses, nicht über die Argumente."""
from __future__ import annotations

import re
import time
from pathlib import Path

from . import storage

LEVELS = ("", "normal", "verbose")
MAX_BYTES = 1_000_000  # darüber wird die Datei zu ``….log.1`` rotiert (eine alte Datei bleibt erhalten)

# Zeilen, die ``ssh -v`` zusätzlich ausgibt und die im Terminal nur stören würden
_VERBOSE_NOISE = re.compile(r"^(debug[123]:|Authenticated to |Transferred: |Bytes per second: )")


def is_verbose_noise(line: str) -> bool:
    return bool(_VERBOSE_NOISE.match(line))


def log_dir() -> Path:
    return storage.config_dir() / "logs"


def log_path(conn) -> Path:
    safe = re.sub(r"[^\w.-]+", "_", conn.name or conn.host).strip("_")[:40] or "verbindung"
    return log_dir() / f"{safe}-{conn.id[:8]}.log"


def existing_logs(conn) -> list[Path]:
    """Alle Protokolldateien der Verbindung (auch die rotierte und die unter einem früheren Namen angelegten: gesucht wird nach der ID)."""
    try:
        return sorted(log_dir().glob(f"*-{conn.id[:8]}.log*"))
    except OSError:
        return []


def latest_log(conn) -> Path | None:
    """Die zuletzt beschriebene aktuelle Protokolldatei (ohne ``.1``) oder ``None``."""
    files = [p for p in existing_logs(conn) if p.suffix == ".log"]
    try:
        return max(files, key=lambda p: p.stat().st_mtime) if files else None
    except OSError:
        return None


class ConnLog:
    def __init__(self, path: Path):
        self.path = path
        self.started = time.time()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.stat().st_size > MAX_BYTES:
                path.replace(path.with_name(path.name + ".1"))
        except OSError:
            pass  # ein Protokollfehler darf die Verbindung nie stören

    def line(self, text: str) -> None:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        try:
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(f"{stamp}  {text.rstrip()}\n")
        except OSError:
            pass

    def finish(self, code: int) -> None:
        self.line(f"Sitzung beendet, Exit-Code {code}, Dauer {time.time() - self.started:.0f} s")
        self.line("-" * 40)


def open_for(conn) -> ConnLog | None:
    """Das Protokoll der Verbindung, oder ``None``, wenn es ausgeschaltet ist."""
    return ConnLog(log_path(conn)) if conn.log in ("normal", "verbose") else None
