"""Verbindungstest: prüft Login, Zugang (Schlüssel oder Passwort) und sudo einer Verbindung, ohne ein Terminal zu öffnen.

Läuft über eine eigene SSH-Verbindung im Hintergrund (paramiko, wie ``sesam.osinfo``). Unbekannte Host-Schlüssel werden nie
übernommen: Die Bestätigung gehört in das Terminal. Das Ergebnis ist eine Liste von ``Step`` für die Anzeige im Dialog.
"""
from __future__ import annotations

import os
import shlex
import time
from dataclasses import dataclass
from pathlib import Path

from . import launcher, passwords, sftp
from .i18n import tr
from .models import Config, Connection

OK, WARN, FAIL = "ok", "warn", "fail"
EXEC_TIMEOUT = 20  # Sekunden für den sudo-Test (ein falsches Passwort bremst sudo um einige Sekunden)
MAX_REASON = 160


@dataclass
class Step:
    key: str  # "login", "auth" oder "sudo"
    state: str  # OK, WARN oder FAIL
    text: str


def sudo_command(conn: Connection, with_password: bool) -> str:
    """Prüfbefehl für sudo: mit Passwort über stdin (``-S``), sonst ohne Rückfrage (``-n``). ``-v`` ändert nichts auf dem Host."""
    parts = ["sudo", "-S", "-p", ""] if with_password else ["sudo", "-n"]
    if conn.sudo_user.strip():
        parts += ["-u", conn.sudo_user.strip()]
    parts.append("-v")
    return shlex.join(parts)  # Zielsystem ist POSIX


def _first_line(text: str) -> str:
    for line in text.splitlines():
        line = " ".join(line.split())
        if line:
            return line[:MAX_REASON]
    return ""


def _key_name(cfg: Config, eff: Connection) -> str:
    key = cfg.ssh_key_by_id(eff.key_id) if eff.key_id else None
    return key.name if key is not None else os.path.basename(eff.identity_file.replace("\\", "/"))


def _auth_step(cfg: Config, eff: Connection, password: str | None) -> Step:
    if eff.identity_file and password:
        text = tr("Schlüssel {name} oder Passwort akzeptiert", name=_key_name(cfg, eff))
    elif eff.identity_file:
        text = tr("Schlüssel {name} akzeptiert", name=_key_name(cfg, eff))
    elif password:
        text = tr("Passwort akzeptiert")
    else:
        text = tr("Anmeldung über Agent oder Standardschlüssel akzeptiert")
    return Step("auth", OK, text)


def _wait_exit(channel, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while not channel.exit_status_ready():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


def _sudo_step(client, eff: Connection, password: str | None) -> Step:
    with_password = launcher.wants_sudo_password(eff, password)
    target = eff.sudo_user.strip() or "root"
    stdin, out, err = client.exec_command(sudo_command(eff, with_password), timeout=EXEC_TIMEOUT)
    if with_password:
        stdin.write(password + "\n")
        stdin.flush()
    stdin.channel.shutdown_write()
    if not _wait_exit(out.channel, EXEC_TIMEOUT):
        return Step("sudo", FAIL, tr("Zeitüberschreitung beim Test von sudo."))
    status = out.channel.recv_exit_status()
    if status == 0:
        text = tr("Wechsel zu {user} funktioniert (mit Passwort)", user=target) if with_password \
            else tr("Wechsel zu {user} funktioniert", user=target)
        return Step("sudo", OK, text)
    reason = _first_line(err.read().decode("utf-8", "replace"))
    low = reason.lower()
    if status == 127 or "command not found" in low or ("not found" in low and "sudo" in low):
        return Step("sudo", FAIL, tr("sudo ist auf dem Host nicht installiert."))
    if not with_password and ("password" in low or "passwort" in low):
        return Step("sudo", WARN, tr("sudo verlangt ein Passwort, es ist keines für sudo hinterlegt. Im Terminal wirst du danach gefragt."))
    return Step("sudo", FAIL, tr("sudo wurde abgelehnt: {reason}", reason=reason or f"status {status}"))


def run(cfg: Config, conn: Connection, password: str | None = None, known_hosts: Path | None = None,
        timeout: float = 10.0) -> list[Step]:
    """Testet die Verbindung. Blockiert, gehört in einen Hintergrund-Thread.

    ``password``: überschreibt das gespeicherte Passwort (z. B. das gerade im Dialog eingetragene); ein leerer Text schaltet das
    Passwort ganz ab, ``None`` nimmt das gespeicherte. Fehler werden als Schritte gemeldet, nicht als Ausnahme.
    """
    started = time.monotonic()
    try:
        client, eff = sftp.open_client(cfg, conn, password=password, known_hosts=known_hosts, timeout=timeout,
                                       purpose=tr("den Verbindungstest"), strict_host_keys=True)
    except sftp.SftpUnknownHostKey:
        return [Step("login", WARN, tr("Der Host {host} ist noch nicht bekannt. Verbinde einmal im Terminal und bestätige den "
                                       "Host-Schlüssel, dann den Test wiederholen.", host=conn.host.strip()))]
    except sftp.SftpError as exc:  # auch SftpAuthError
        return [Step("login", FAIL, str(exc))]
    except Exception as exc:  # unerwartet: nie ohne Ergebnis enden
        return [Step("login", FAIL, tr("Test fehlgeschlagen: {exc}", exc=exc))]
    try:
        steps = [Step("login", OK, tr("Verbunden in {ms} ms", ms=round((time.monotonic() - started) * 1000)))]
        if password is None and eff.use_password:  # gespeichertes Passwort (Verbindung oder Identität), wie bei open_client
            try:
                password = passwords.get_password(launcher.resolve(cfg, conn)[1])
            except passwords.PasswordError:
                password = None
        steps.append(_auth_step(cfg, eff, password))
        if eff.sudo_mode:
            try:
                steps.append(_sudo_step(client, eff, password))
            except Exception as exc:
                steps.append(Step("sudo", FAIL, tr("Test fehlgeschlagen: {exc}", exc=exc)))
        return steps
    finally:
        client.close()
