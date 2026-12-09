"""WireGuard-Server: Clients (Gegenstellen) eines Servers per SSH abfragen und mit Namen, Zustand und Datenmenge anzeigen.

Eine einzige Abfrage liefert ``wg show all dump`` (ohne private und Preshared-Schlüssel) und die Kommentare der Konfigurationsdateien
unter ``/etc/wireguard`` (für die Namen der Clients; auch hier ohne ``PrivateKey`` und ``PresharedKey``). Geheimnisse verlassen den
Server also nie. ``wg`` braucht root: Ist der Benutzer nicht root, läuft die Abfrage über ``sudo -S``; das Passwort kommt aus dem
Schlüsselbund und geht nur über die Standardeingabe, nie als Argument.

Rein lesend: Sesam legt keine Clients an, ändert und löscht keine.
"""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path

from . import launcher, passwords, sftp
from .i18n import tr
from .models import Config, Connection
from .wireguard import CONNECTED, OFF, STALE, STALE_AFTER

EXEC_TIMEOUT = 20  # Sekunden für die Abfrage selbst (der Verbindungsaufbau hat einen eigenen Timeout)
CONF_MARKER = "---CONF---"
_IFNAME = re.compile(r"[A-Za-z0-9_=+.][A-Za-z0-9_=+.-]{0,14}")  # Linux-Schnittstellennamen

# Läuft auf dem Host (POSIX-sh). Die Zeilen der Ausgabe: ``T`` Serverzeit, ``I`` Schnittstelle (ohne privaten Schlüssel),
# ``P`` Gegenstelle (ohne Preshared-Schlüssel), nach ``---CONF---`` die Konfigurationen ohne Schlüssel.
_AWK = (
    "NF==5 {print \"I\\t\"$1\"\\t\"$3\"\\t\"$4} "
    "NF>=9 {print \"P\\t\"$1\"\\t\"$2\"\\t\"$4\"\\t\"$5\"\\t\"$6\"\\t\"$7\"\\t\"$8}"
)
_SCRIPT = (
    "now=$(date +%s); "
    "out=$(wg show all dump) || exit $?; "
    "printf 'T\\t%s\\n' \"$now\"; "
    f"printf '%s\\n' \"$out\" | awk -F'\\t' {shlex.quote(_AWK)}; "
    f"echo '{CONF_MARKER}'; "
    "for f in /etc/wireguard/*.conf; do "
    "[ -r \"$f\" ] && { echo \"#FILE $(basename \"$f\" .conf)\"; "
    "grep -v -i -E '^[[:space:]]*(PrivateKey|PresharedKey)' \"$f\"; }; "
    "done; exit 0"
)
# Als root direkt, sonst über sudo; das Passwort steht in der ersten Zeile der Standardeingabe.
COMMAND = f"if [ \"$(id -u)\" = 0 ]; then sh -c {shlex.quote(_SCRIPT)}; else sudo -S -p '' sh -c {shlex.quote(_SCRIPT)}; fi"


class WgServerError(Exception):
    """Fehler mit einer für Anwender lesbaren Meldung."""


@dataclass(frozen=True)
class Peer:
    interface: str
    public_key: str
    name: str  # aus den Kommentaren der Konfiguration, sonst leer
    endpoint: str = ""  # öffentliche Adresse des Clients (leer = noch nie verbunden)
    allowed_ips: str = ""
    handshake_age: float | None = None  # Sekunden seit dem letzten Handshake; ``None`` = noch nie
    rx: int = 0  # vom Client empfangen (Server-Sicht)
    tx: int = 0  # zum Client gesendet

    @property
    def state(self) -> str:
        if self.handshake_age is None:
            return OFF
        return STALE if self.handshake_age > STALE_AFTER else CONNECTED

    @property
    def display_name(self) -> str:
        return self.name or short_key(self.public_key)


@dataclass(frozen=True)
class Interface:
    name: str
    port: int = 0
    public_key: str = ""


@dataclass
class Snapshot:
    interfaces: list[Interface] = field(default_factory=list)
    peers: list[Peer] = field(default_factory=list)

    @property
    def online(self) -> int:
        return sum(1 for p in self.peers if p.state == CONNECTED)


def short_key(key: str) -> str:
    return key[:8] + "…" if len(key) > 8 else key


# --- Namen aus der Konfiguration ---
_END = re.compile(r"^#+\s*(end\b|end_peer\b)", re.IGNORECASE)
_NAME_PATTERNS = (
    re.compile(r"^#+\s*begin\s+(.+?)\s*#*$", re.IGNORECASE),  # PiVPN: ### begin laptop ###
    re.compile(r"^#\s*begin_peer\s+(.+?)\s*$", re.IGNORECASE),  # angristan: # BEGIN_PEER name
    re.compile(r"^#+\s*(?:client|name|peer|friendly[ _]?name)\s*[:=]\s*(.+?)\s*$", re.IGNORECASE),  # wg-easy: # Client: name
)
_PUBLIC_KEY = re.compile(r"^\s*PublicKey\s*=\s*(\S+)", re.IGNORECASE)


def _comment_name(line: str) -> str:
    """Name aus einer Kommentarzeile oder ``""``."""
    if _END.match(line):
        return ""
    for pattern in _NAME_PATTERNS:
        match = pattern.match(line)
        if match:
            return match.group(1).strip()
    generic = re.match(r"^#+\s*(.+?)\s*#*$", line)  # ein anderer Kommentar direkt vor [Peer] gilt als Name
    return generic.group(1).strip() if generic else ""


def parse_names(text: str) -> dict[str, str]:
    """Öffentlicher Schlüssel → Name, aus den Kommentaren vor oder in den ``[Peer]``-Abschnitten."""
    names: dict[str, str] = {}
    pending = ""  # letzter Kommentar vor dem nächsten Abschnitt
    in_peer = False
    block_name = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            found = _comment_name(line)
            if found:
                if in_peer and not block_name:
                    block_name = found
                else:
                    pending = found
            continue
        if line.lower() == "[peer]":
            in_peer, block_name, pending = True, pending, ""
            continue
        if line.startswith("["):
            in_peer, block_name, pending = False, "", ""
            continue
        key = _PUBLIC_KEY.match(line)
        if key and in_peer and block_name:
            names[key.group(1)] = block_name
    return names


# --- Ausgabe lesen ---
def parse_output(text: str) -> Snapshot:
    """Liest die Ausgabe von ``COMMAND``. Unlesbare Zeilen werden übergangen."""
    head, _sep, conf = text.partition(CONF_MARKER)
    names = parse_names(conf)
    now = 0.0
    snapshot = Snapshot()
    for line in head.splitlines():
        fields = line.rstrip("\r").split("\t")
        kind = fields[0] if fields else ""
        try:
            if kind == "T" and len(fields) >= 2:
                now = float(fields[1])
            elif kind == "I" and len(fields) >= 4:
                snapshot.interfaces.append(Interface(fields[1], int(fields[3] or 0), fields[2]))
            elif kind == "P" and len(fields) >= 8:
                stamp = int(fields[5])
                snapshot.peers.append(Peer(
                    interface=fields[1], public_key=fields[2], name=names.get(fields[2], ""),
                    endpoint="" if fields[3] == "(none)" else fields[3],
                    allowed_ips="" if fields[4] == "(none)" else fields[4].replace(",", ", "),
                    handshake_age=None if stamp == 0 else max(0.0, now - stamp),
                    rx=int(fields[6]), tx=int(fields[7])))
        except ValueError:
            continue
    return snapshot


def describe_error(status: int, stderr: str) -> str:
    """Macht aus dem Fehler der Abfrage eine verständliche Meldung."""
    text = stderr.strip()
    low = text.lower()
    if status == 127 or "wg: command not found" in low or "wg: not found" in low:
        return tr("WireGuard (Befehl „wg“) ist auf dem Host nicht installiert.")
    if "not in the sudoers" in low or "may not run sudo" in low:
        return tr("Der Benutzer darf auf dem Host kein sudo verwenden.")
    if "password is required" in low or "no password was provided" in low or "incorrect password" in low or "sorry, try again" in low:
        return tr("sudo auf dem Host verlangt ein Passwort: Das gespeicherte Passwort fehlt oder ist falsch.")
    if "sudo: command not found" in low or "sudo: not found" in low:
        return tr("Auf dem Host ist weder root noch sudo verfügbar; WireGuard lässt sich nicht abfragen.")
    if "operation not permitted" in low or "permission denied" in low:
        return tr("Kein Zugriff auf WireGuard: Die Abfrage braucht root-Rechte.")
    first = text.splitlines()[0] if text else tr("Fehlercode {status}", status=status)
    return tr("WireGuard meldet: {first}", first=first)


def _sudo_password(cfg: Config, conn: Connection, password: str | None) -> str | None:
    """Passwort für sudo: das nachgefragte, sonst das gespeicherte der Verbindung (wenn es für sudo verwendet werden darf)."""
    if password:
        return password
    eff, key = launcher.resolve(cfg, conn)
    if not (eff.use_password and conn.sudo_use_password):
        return None
    try:
        return passwords.get_password(key)
    except passwords.PasswordError:
        return None


def list_peers(cfg: Config, conn: Connection, password: str | None = None, known_hosts: Path | None = None,
               timeout: float = 10.0) -> Snapshot:
    """Fragt den Server nach seinen WireGuard-Clients. Blockiert, gehört in einen Hintergrund-Thread.

    Wirft ``sftp.SftpAuthError`` bei abgelehnter Anmeldung, sonst ``sftp.SftpError`` oder ``WgServerError``.
    """
    sudo_pw = _sudo_password(cfg, conn, password)
    client, _eff = sftp.open_client(cfg, conn, password=password, known_hosts=known_hosts, timeout=timeout,
                                    purpose=tr("die WireGuard-Anzeige"))
    try:
        try:
            stdin, out, err = client.exec_command(COMMAND, timeout=EXEC_TIMEOUT)
            if sudo_pw is not None:
                stdin.write(sudo_pw + "\n")
                stdin.flush()
            stdin.channel.shutdown_write()
            stdout = out.read().decode("utf-8", "replace")
            stderr = err.read().decode("utf-8", "replace")
            status = out.channel.recv_exit_status()
        except (OSError, EOFError, sftp._paramiko().SSHException) as exc:
            raise WgServerError(tr("Abfrage der WireGuard-Clients fehlgeschlagen: {exc}", exc=exc)) from exc
    finally:
        client.close()
    if status != 0:
        raise WgServerError(describe_error(status, stderr))
    snapshot = parse_output(stdout)
    wanted = conn.wg_interface.strip()
    if wanted:
        snapshot.interfaces = [i for i in snapshot.interfaces if i.name == wanted]
        snapshot.peers = [p for p in snapshot.peers if p.interface == wanted]
    if not snapshot.interfaces:
        raise WgServerError(tr("Auf dem Host läuft keine WireGuard-Schnittstelle.") if not wanted
                            else tr("Die Schnittstelle „{name}“ läuft auf dem Host nicht.", name=wanted))
    return snapshot
