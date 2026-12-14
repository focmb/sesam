from __future__ import annotations

import uuid
from dataclasses import MISSING, dataclass, field, fields
from typing import Any

from . import schemes


def new_id() -> str:
    return uuid.uuid4().hex


def _default_of(f):
    if f.default is not MISSING:
        return f.default
    if f.default_factory is not MISSING:
        return f.default_factory()
    return ""  # Pflichtfelder (name, host, command) sind Texte


def _from_dict(cls, data: dict[str, Any]):
    """Baut das Objekt aus einem Wörterbuch. Werte mit falschem Typ (``null``, Zahl statt Text …) fallen auf den Standard zurück,
    damit ein beschädigter Eintrag später nicht an jeder Stelle (Sortieren, ``.strip()``) einen Absturz auslöst."""
    if not isinstance(data, dict):
        raise TypeError(f"Objekt erwartet, {type(data).__name__} gefunden")
    fs = {f.name: f for f in fields(cls)}
    values = {}
    for k, v in data.items():
        f = fs.get(k)
        if f is None:
            continue
        kind = f.type
        if (kind == "str" and not isinstance(v, str)) or (kind == "bool" and not isinstance(v, bool)):
            v = _default_of(f)
        elif kind == "int" and (isinstance(v, bool) or not isinstance(v, int)):
            v = _default_of(f)
        values[k] = v
    return cls(**values)


COLUMN_KEYS = ("type", "target", "terminal", "tags", "os")  # ausblendbare Spalten der Hauptansicht (der Name bleibt immer sichtbar)
DEFAULT_HIDDEN_COLUMNS = ("os",)
DEFAULT_COLUMN_ORDER = ("type", "target", "os", "terminal", "tags")  # Standardreihenfolge hinter dem Namen (der Name steht immer vorn)
FONT_SCALE_MIN, FONT_SCALE_MAX = 70, 200  # erlaubter Bereich der Schriftgröße in Prozent


def _clean_tags(value) -> list[str]:
    """Beschädigte Werte (kein Listentyp, Nicht-Texte) ergeben eine saubere Liste statt eines Absturzes."""
    if not isinstance(value, list):
        return []
    seen: set[str] = set()
    out: list[str] = []
    for item in value:
        tag = " ".join(item.split()) if isinstance(item, str) else ""
        if tag and tag.casefold() not in seen:
            seen.add(tag.casefold())
            out.append(tag)
    return out


@dataclass
class Terminal:
    """Ein Terminal-Programm, definiert über eine Befehlsvorlage.

    Platzhalter in ``command``:
      {ssh_args}     -> ssh-Befehl als einzelne Argumente (eigenes Token)
      {ssh_command}  -> kompletter ssh-Befehl als ein String
      {title} {host} {user} {port} {destination}
    """

    name: str
    command: str
    id: str = field(default_factory=new_id)
    platform: str = "all"  # "all", "linux", "windows"
    new_console: bool = False  # Windows: eigenes Konsolenfenster (cmd, powershell)
    embedded: bool = False  # integriertes Terminal: öffnet einen Tab in Sesam, die Befehlsvorlage entfällt

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Terminal":
        return _from_dict(cls, data)


@dataclass
class Viewer:
    """Ein Viewer für den Fernzugriff (VNC oder RDP), definiert über eine Befehlsvorlage.

    Platzhalter in ``command``:
      {host} {port} {display} {url} {title}   Ziel (beim SSH-Tunnel: lokaler Tunnelendpunkt 127.0.0.1)
      {user} {domain}  nur RDP; fehlt der Wert, entfällt das Argument
      {profile}        Remmina-Profildatei (wird von Sesam erzeugt, samt gespeichertem Passwort)
      {password_file}  VNC: Passwortdatei im Format von ``vncpasswd`` (z. B. für TigerVNC ``-passwd``); ohne gespeichertes Passwort entfällt das Argument
      {rdp_file}       RDP: .rdp-Datei (z. B. für mstsc)
      ``/from-stdin``  RDP (xfreerdp): das Passwort wird über die Standardeingabe übergeben
    """

    name: str
    command: str
    id: str = field(default_factory=new_id)
    platform: str = "all"  # "all", "linux", "windows"
    protocol: str = "vnc"  # "vnc" oder "rdp"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Viewer":
        viewer = _from_dict(cls, data)
        if viewer.protocol not in ("vnc", "rdp"):
            viewer.protocol = "vnc"
        return viewer


REMOTE_PROTOCOLS = ("", "vnc", "rdp")  # aus, VNC, RDP
REMOTE_MODES = ("tunnel", "direct")  # über SSH-Tunnel, direkt (Gerät spricht nur VNC/RDP)
REMOTE_DEFAULT_PORTS = {"vnc": 5900, "rdp": 3389}


@dataclass
class Identity:
    """Wiederverwendbare Anmeldedaten: Benutzer, Schlüsseldatei und Passwort (im Schlüsselbund)."""

    name: str
    id: str = field(default_factory=new_id)
    user: str = ""
    identity_file: str = ""
    use_password: bool = False  # Passwort liegt im Schlüsselbund unter der Identitäts-ID
    notes: str = ""
    key_id: str = ""  # gespeicherter SSH-Schlüssel (SshKey); ersetzt dann die Schlüsseldatei

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Identity":
        return _from_dict(cls, data)


@dataclass
class SshKey:
    """Ein von Sesam verwalteter SSH-Schlüssel. Der private Teil liegt in einer Datei im Sesam-Ordner (nicht in der Konfiguration)
    und wird bei eingeschaltetem Passwort-Abgleich verschlüsselt mit synchronisiert."""

    name: str
    id: str = field(default_factory=new_id)
    type: str = ""  # "ed25519", "rsa", "ecdsa", ...
    public_key: str = ""  # eine Zeile im authorized_keys-Format, ohne Kommentar
    comment: str = ""
    fingerprint: str = ""  # SHA256:…
    encrypted: bool = False  # privater Schlüssel ist durch eine Passphrase geschützt
    created: str = ""  # Datum der Erzeugung bzw. des Imports (JJJJ-MM-TT)
    notes: str = ""
    use_password: bool = False  # der private Schlüssel liegt auf diesem Gerät (lokal abgeleitet, nicht Teil des Abgleichs)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SshKey":
        return _from_dict(cls, data)

    @property
    def authorized_line(self) -> str:
        """Zeile für authorized_keys (öffentlicher Schlüssel samt Kommentar)."""
        return f"{self.public_key} {self.comment}".strip()


SNIPPET_AFTER = ("shell", "wait", "close")  # nach dem Befehl: Shell offen lassen / auf Taste warten / Terminal schließen


@dataclass
class Snippet:
    """Ein gespeicherter Befehl, der auf einem oder mehreren Hosts im Terminal ausgeführt wird."""

    name: str
    id: str = field(default_factory=new_id)
    command: str = ""  # Shell-Befehl (auch mehrzeilig) für das Zielsystem
    category: str = ""  # Ordnerpfad mit „/“, leer = ohne Kategorie
    sudo: bool = False  # mit sudo ausführen (Benutzer und Passwort-Verhalten wie bei der Verbindung)
    after: str = "shell"
    notes: str = ""
    use_password: bool = False  # ohne Bedeutung, nur damit der Abgleich Snippets wie andere Einträge behandeln kann

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Snippet":
        s = _from_dict(cls, data)
        if s.after not in SNIPPET_AFTER:
            s.after = "shell"
        for name in ("name", "command", "category", "notes"):
            if not isinstance(getattr(s, name), str):
                setattr(s, name, "")
        s.sudo = s.sudo is True
        s.use_password = False
        return s


@dataclass
class ColorScheme:
    """Ein eigenes Farbschema (Oberfläche und Terminal); die mitgelieferten Schemas stehen in :mod:`sesam.schemes`.

    ``ui``: die Grundfarben der Oberfläche (``schemes.UI_KEYS``), ``terminal``: ``bg``, ``fg``, ``cursor``, ``selection`` und
    ``ansi`` (16 Farben). Fehlende oder ungültige Farben werden beim Laden durch die von Sesam hell bzw. dunkel ersetzt.
    """

    name: str
    id: str = field(default_factory=new_id)
    base: str = "dark"  # "light" oder "dark"
    ui: dict = field(default_factory=dict)
    terminal: dict = field(default_factory=dict)
    use_password: bool = False  # ohne Bedeutung, nur damit der Abgleich Farbschemas wie andere Einträge behandeln kann

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ColorScheme":
        if not isinstance(data, dict):
            raise TypeError(f"Objekt erwartet, {type(data).__name__} gefunden")
        base = data.get("base") if data.get("base") in ("light", "dark") else "dark"
        default = schemes.SESAM_LIGHT if base == "light" else schemes.SESAM_DARK
        name = data.get("name")
        name = " ".join(name.split())[:schemes.NAME_MAX] if isinstance(name, str) else ""
        ident = data.get("id")
        ui_in = data.get("ui") if isinstance(data.get("ui"), dict) else {}
        term_in = data.get("terminal") if isinstance(data.get("terminal"), dict) else {}
        ansi = term_in.get("ansi")
        if not (isinstance(ansi, list) and len(ansi) == schemes.ANSI_COUNT and all(schemes.is_hex(c) for c in ansi)):
            ansi = default.terminal["ansi"]
        return cls(
            name=name or "Farbschema",
            id=ident if isinstance(ident, str) and ident else new_id(),
            base=base,
            ui={**{k: ui_in[k].lower() if schemes.is_hex(ui_in.get(k)) else default.ui[k] for k in schemes.UI_KEYS},
                **{k: ui_in[k].lower() for k in schemes.OPTIONAL_UI_KEYS if schemes.is_hex(ui_in.get(k))}},
            terminal={**{k: term_in[k].lower() if schemes.is_hex(term_in.get(k)) else default.terminal[k] for k in schemes.TERMINAL_KEYS},
                      "ansi": [c.lower() for c in ansi]},
        )

    @classmethod
    def from_scheme(cls, scheme: "schemes.Scheme", name: str | None = None) -> "ColorScheme":
        """Kopie eines (mitgelieferten oder eigenen) Schemas mit neuer ID."""
        return cls(name=name or scheme.name, base=scheme.base, ui=dict(scheme.ui),
                   terminal={**{k: scheme.terminal[k] for k in schemes.TERMINAL_KEYS}, "ansi": list(scheme.terminal["ansi"])})

    def to_scheme(self) -> "schemes.Scheme":
        return schemes.Scheme(self.id, self.name, self.base, dict(self.ui),
                              {**{k: self.terminal[k] for k in schemes.TERMINAL_KEYS}, "ansi": list(self.terminal["ansi"])}, builtin=False)


FORWARD_KINDS = ("local", "remote", "dynamic")  # ssh -L / -R / -D


@dataclass
class Forward:
    """Eine Port-Weiterleitung (SSH-Tunnel) einer Verbindung.

    ``local`` (-L): ``listen_port`` auf diesem Rechner führt zu ``dest_host:dest_port`` (vom Server aus gesehen).
    ``remote`` (-R): ``listen_port`` auf dem Server führt zu ``dest_host:dest_port`` (von diesem Rechner aus gesehen).
    ``dynamic`` (-D): ``listen_port`` auf diesem Rechner ist ein SOCKS-Proxy; ein Ziel gibt es nicht.
    ``listen_host`` leer = nur Loopback (127.0.0.1 bzw. auf dem Server localhost).
    """

    kind: str = "local"
    listen_port: int = 0
    id: str = field(default_factory=new_id)
    name: str = ""
    listen_host: str = ""
    dest_host: str = "localhost"
    dest_port: int = 0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Forward":
        f = _from_dict(cls, data)
        if f.kind not in FORWARD_KINDS:
            f.kind = "local"
        for name in ("listen_port", "dest_port"):
            if not 0 <= getattr(f, name) <= 65535:
                setattr(f, name, 0)
        return f


def _clean_forwards(value) -> list[Forward]:
    """Beschädigte Werte (kein Listentyp, Nicht-Objekte) ergeben eine saubere Liste statt eines Absturzes."""
    if not isinstance(value, list):
        return []
    return [f if isinstance(f, Forward) else Forward.from_dict(f) for f in value if isinstance(f, (dict, Forward))]


@dataclass
class Connection:
    name: str
    host: str
    id: str = field(default_factory=new_id)
    user: str = ""
    identity_id: str = ""  # gewählte Identität; ersetzt dann Benutzer, Schlüsseldatei und Passwort
    port: int = 22
    identity_file: str = ""
    use_password: bool = False  # Passwort liegt im Schlüsselbund des Betriebssystems
    jump_host: str = ""
    extra_args: str = ""
    remote_command: str = ""
    sudo_mode: str = ""  # "" = aus, "login" = sudo -i, "shell" = sudo -s
    sudo_user: str = ""  # Zielbenutzer, leer = root
    sudo_use_password: bool = True  # gespeichertes Passwort auch für sudo verwenden
    key_id: str = ""  # gespeicherter SSH-Schlüssel (SshKey); ersetzt dann die Schlüsseldatei
    docker: bool = False  # laufende Docker-Container des Hosts als Unterelemente im Baum anzeigen
    docker_shell: str = ""  # Shell im Container, leer = bash, sonst sh
    docker_user: str = ""  # Benutzer im Container (docker exec -u), leer = Standard des Containers
    proxmox: bool = False  # Gäste (VMs, LXC) des Proxmox-Hosts als Unterelemente im Baum anzeigen (ersetzt Docker)
    cisco: bool = False  # Ports eines Cisco-Geräts (IOS, IOS-XE, NX-OS) als Unterelemente im Baum anzeigen (ersetzt Docker/Proxmox)
    proxmox_vm_user: str = ""  # Benutzer für den SSH-Sprung in eine VM, leer = root
    wg_server: bool = False  # Verbindung ist ein WireGuard-Server: „WireGuard-Clients anzeigen“ im Kontextmenü (rein lesend, per SSH)
    wg_interface: str = ""  # nur diese WireGuard-Schnittstelle zeigen, leer = alle
    group: str = ""
    terminal_id: str = ""  # leer = Standardterminal
    notes: str = ""
    os_info: str = ""  # Betriebssystem des Hosts, bei der ersten Verbindung ermittelt (siehe sesam.osinfo)
    os_checked: float = 0.0  # Zeitpunkt der letzten erfolgreichen Abfrage (Unix-Zeit); danach alle 7 Tage beim Verbinden erneuert
    color: str = ""  # Schlüssel aus sesam.colors.PALETTE, leer = keine Farbe
    tags: list[str] = field(default_factory=list)
    forwards: list[Forward] = field(default_factory=list)  # gespeicherte Port-Weiterleitungen (Tunnel)
    remote: str = ""  # Fernzugriff: "" = aus, "vnc" oder "rdp"
    remote_mode: str = "tunnel"  # "tunnel" = über einen SSH-Tunnel, "direct" = direkt zum Host (Gerät ohne SSH)
    remote_port: int = 0  # 0 = Standard des Protokolls (VNC 5900, RDP 3389)
    remote_host: str = ""  # Ziel vom Server aus gesehen (nur bei "tunnel"), leer = localhost
    remote_viewer_id: str = ""  # leer = Standard-Viewer des Protokolls
    remote_use_password: bool = False  # Passwort liegt im Schlüsselbund (wird nicht synchronisiert)
    remote_user: str = ""  # nur RDP
    remote_domain: str = ""  # nur RDP
    remote_args: str = ""  # nur RDP: zusätzliche Argumente für den Viewer
    favorite: bool = False  # Favorit: steht zusätzlich oben im Baum und im Schnellstarter (wird synchronisiert)
    log: str = ""  # Protokoll der Verbindung: "" = aus, "normal" oder "verbose" (siehe sesam.connlog)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Connection":
        if isinstance(data, dict) and "remote" not in data and "vnc" in data:  # Version 3.0: nur VNC, Modus im Feld „vnc“
            data = dict(data)
            old = data.pop("vnc")
            if old in ("tunnel", "direct"):
                data.update(remote="vnc", remote_mode=old)
            for new, legacy in (("remote_port", "vnc_port"), ("remote_host", "vnc_host"), ("remote_viewer_id", "vnc_viewer_id"),
                                ("remote_use_password", "vnc_use_password")):
                if legacy in data:
                    data[new] = data[legacy]
        conn = _from_dict(cls, data)
        if not 1 <= conn.port <= 65535:
            conn.port = 22
        if not isinstance(conn.color, str):
            conn.color = ""
        conn.tags = _clean_tags(conn.tags)
        conn.forwards = _clean_forwards(conn.forwards)
        if conn.remote not in REMOTE_PROTOCOLS:
            conn.remote = ""
        if conn.remote_mode not in REMOTE_MODES:
            conn.remote_mode = "tunnel"
        if not 0 <= conn.remote_port <= 65535:
            conn.remote_port = 0
        if conn.log not in ("", "normal", "verbose"):
            conn.log = ""
        if not isinstance(conn.os_info, str):
            conn.os_info = ""
        if isinstance(conn.os_checked, bool) or not isinstance(conn.os_checked, (int, float)):
            conn.os_checked = 0.0
        return conn


@dataclass
class SyncSettings:
    """Einstellungen für die Synchronisation über ein Git-Repository (nur lokal, nicht synchronisiert)."""

    enabled: bool = False
    url: str = ""
    branch: str = "main"
    auto: bool = True  # beim Start abgleichen und nach jeder Änderung
    passwords: bool = True  # Passwörter verschlüsselt mitsynchronisieren
    passphrase_saved: bool = False  # Sync-Passwort liegt im Schlüsselbund
    username: str = ""  # Benutzername für HTTPS-Repositories (leer: SSH-Schlüssel bzw. vorhandene Git-Zugangsdaten)
    git_password_saved: bool = False  # Passwort bzw. Token für das Repository liegt im Schlüsselbund
    last_sync: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SyncSettings":
        return _from_dict(cls, data)


@dataclass
class Config:
    terminals: list[Terminal] = field(default_factory=list)
    connections: list[Connection] = field(default_factory=list)
    identities: list[Identity] = field(default_factory=list)
    ssh_keys: list[SshKey] = field(default_factory=list)
    snippets: list[Snippet] = field(default_factory=list)
    color_schemes: list[ColorScheme] = field(default_factory=list)  # eigene Farbschemas (werden mit synchronisiert)
    default_terminal_id: str = ""
    viewers: list[Viewer] = field(default_factory=list)  # Viewer für VNC und RDP (nur lokal, wird nicht synchronisiert)
    default_viewer_id: str = ""  # Standard-Viewer für VNC
    default_rdp_viewer_id: str = ""  # Standard-Viewer für RDP
    sync: SyncSettings = field(default_factory=SyncSettings)
    theme: str = "system"  # "system", "light", "dark" oder "scheme:<id>" (ein Farbschema aus sesam.schemes; nur lokal, wird nicht synchronisiert)
    terminal_scheme: bool = True  # das integrierte Terminal übernimmt die Farben des Farbschemas (nur lokal, wird nicht synchronisiert)
    language: str = "system"  # Oberflächensprache: "system", "de" oder "en" (nur lokal, wird nicht synchronisiert)
    font_scale: int = 100  # Schriftgröße der Oberfläche in Prozent (nur lokal, wird nicht synchronisiert)
    wireguard: bool = False  # WireGuard-Anzeige in der Statuszeile; aus = gar nicht abfragen und nicht anzeigen (nur lokal, wird nicht synchronisiert)
    toasts: bool = False  # Meldungen als Einblendung statt in der Statuszeile (nur lokal, wird nicht synchronisiert)
    tab_colors: bool = False  # Terminal-Reiter in der Farbe der Verbindung einfärben (nur lokal, wird nicht synchronisiert)
    custom_titlebar: bool = False  # eigener Titelbalken statt Rahmen des Systems im Hauptfenster (nur lokal, wird nicht synchronisiert)
    show_hidden_files: bool = False  # Dateibrowser: Dateien mit führendem Punkt anzeigen (nur lokal, wird nicht synchronisiert)
    favorites: bool = True  # Favoriten in der Hauptansicht anzeigen und bedienen; aus = Abschnitt, ★ und Menüeinträge ausgeblendet (die Markierungen bleiben erhalten; nur lokal, wird nicht synchronisiert)
    column_widths: list[int] = field(default_factory=list)  # Spaltenbreiten der Hauptansicht
    hidden_columns: list[str] = field(default_factory=lambda: list(DEFAULT_HIDDEN_COLUMNS))  # ausgeblendete Spalten (nur lokal, wird nicht synchronisiert)
    column_order: list[str] = field(default_factory=lambda: list(DEFAULT_COLUMN_ORDER))  # Reihenfolge der Spalten hinter dem Namen (nur lokal, wird nicht synchronisiert)
    window_size: list[int] = field(default_factory=list)  # [Breite, Höhe] des Hauptfensters beim Beenden (nur lokal)
    window_maximized: bool = False  # Hauptfenster war beim Beenden maximiert (nur lokal)
    list_width: int = 0  # Breite der Verbindungsliste links neben den Terminals in Pixeln; 0 = Standard (nur lokal)
    recent: dict[str, float] = field(default_factory=dict)  # Verbindungs-ID → Zeitpunkt der letzten Nutzung (Unix-Zeit; nur lokal, wird nicht synchronisiert)
    groups: list[str] = field(default_factory=list)  # explizit angelegte Gruppen (auch leere)
    group_colors: dict[str, str] = field(default_factory=dict)  # Gruppenpfad -> Farbschlüssel (sesam.colors)
    collapsed_groups: list[str] = field(default_factory=list)  # zugeklappte Gruppen der Hauptansicht (nur lokal, wird nicht synchronisiert)
    version: int = 1

    def terminal_by_id(self, terminal_id: str) -> Terminal | None:
        return next((t for t in self.terminals if t.id == terminal_id), None)

    def viewer_by_id(self, viewer_id: str) -> Viewer | None:
        return next((v for v in self.viewers if v.id == viewer_id), None)

    def default_viewer_for(self, protocol: str) -> str:
        return self.default_rdp_viewer_id if protocol == "rdp" else self.default_viewer_id

    def snippet_by_id(self, snippet_id: str) -> Snippet | None:
        return next((s for s in self.snippets if s.id == snippet_id), None)

    def identity_by_id(self, identity_id: str) -> Identity | None:
        return next((i for i in self.identities if i.id == identity_id), None)

    def ssh_key_by_id(self, key_id: str) -> SshKey | None:
        return next((k for k in self.ssh_keys if k.id == key_id), None)

    def connection_by_id(self, connection_id: str) -> Connection | None:
        return next((c for c in self.connections if c.id == connection_id), None)
