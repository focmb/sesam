# Verbindungen verwalten

← [Zur README](../README.de.md) · *[English version](en/verbindungen.md)*

## Darstellung

Der Dialog *Verbindung bearbeiten* ist in vier Reiter gegliedert: *Allgemein* (Name, Host, Gruppe, Farbe, Tags, Terminal, Notizen), *Zugang* (Identität, Benutzer, Port, Schlüssel, Passwort), *Erweitert* (Jump-Host, zusätzliche Optionen, Remote-Befehl, sudo) und *Baum-Erweiterungen* (Docker, Proxmox, Cisco). So passt er auch auf kleine Bildschirme. Unter den Reitern prüft **Verbindung testen**, ob Login, Zugang und sudo mit den *gerade eingetragenen* Daten funktionieren (die Eingaben müssen nicht gespeichert sein): Sesam meldet sich im Hintergrund über eine zweite SSH-Verbindung an, ohne ein Terminal zu öffnen, und zeigt je Schritt ✓ (in Ordnung), ! (Hinweis) oder ✕ (Fehler). *Login* nennt die Dauer, *Zugang* ob Schlüssel oder Passwort akzeptiert wurde, *sudo* (nur wenn sudo eingestellt ist) ob der Wechsel zum Zielbenutzer klappt; das Passwort dafür geht über die Eingabe des Befehls (stdin), nie über seine Argumente. Ohne hinterlegtes Passwort meldet der Test nur einen Hinweis, denn das Terminal fragt später selbst. Ein unbekannter Host-Schlüssel wird nie vom Test übernommen: Verbinde einmal im Terminal und bestätige ihn. Verbindungen mit Jump-Host lassen sich noch nicht testen.

Es gibt keine Menüleiste: Alle Aktionen (Verbinden, Dateien, Neue Verbindung, Neue Gruppe, Bearbeiten, Duplizieren, Löschen, Synchronisieren, Synchronisation, Identitäten, Schlüssel, Terminals)
stehen als Symbolzeile direkt unter dem Suchfeld über der Verbindungsliste: Verbinden, Dateien (SFTP), Lokales Terminal, Neu, Bearbeiten, Duplizieren, Löschen und Favorit als Knöpfe, alles Weitere (Schnellstarter, Neue Gruppe, Synchronisieren, Identitäten, Schlüssel, Snippets, Zwischenablage) im Menü **⋯** („Weitere Aktionen“), ganz rechts die Einstellungen (Strg+Q beendet das Programm, *Aus ~/.ssh/config importieren* steht im Rechtsklick-Menü der Verbindungsliste); die Tastenkürzel (Enter, Strg+N, F2, Entf, Strg+D, F5 …) gelten im ganzen Fenster.
*Duplizieren* legt eine Kopie an und öffnet sie sofort zum Bearbeiten, der Name ist markiert und lässt sich gleich überschreiben; bricht man ab, bleibt die Kopie bestehen.

Im Menü **⋯** unter **Darstellung** schaltest du zwischen **Hell**, **Dunkel** und **Wie das System** um (wirkt sofort, wird gespeichert).
Darunter öffnet der Knopf **Einstellungen** den Einstellungsdialog (Schriftgröße, Sprache und WireGuard-Anzeige, siehe [WireGuard-Anzeige](geraete.md#wireguard-anzeige)).
Bei *Wie das System* folgt Sesam dem Hell/Dunkel-Wechsel des Betriebssystems, sofern Qt ihn meldet (Windows, macOS, Linux je nach Desktop);
andernfalls stellst du es manuell ein.

**Farbschema:** Im Dialog *Einstellungen* wählst du unter *Farbschema* die Farben der Oberfläche und des integrierten Terminals:
*Systemvorgabe* (folgt dem Betriebssystem), *Sesam hell*, *Sesam dunkel* oder eines der bekannten Schemas *Monokai*, *Dracula*, *Nord*, *Solarized hell/dunkel*, *Gruvbox dunkel*, *One Dark* und *Tokyo Night*.
Die Auswahl gilt sofort und wird lokal gespeichert (wird nicht per Git synchronisiert). Mit *Farbschema im Terminal verwenden* übernimmt das integrierte Terminal die Farben des Schemas (Hintergrund, Schrift, Cursor, Auswahl und die 16 ANSI-Farben);
ausgeschaltet behält es die Standardfarben von Sesam. Die Einträge *Hell*, *Dunkel* und *Wie das System* im Menü **⋯** bleiben als Kurzwahl bestehen.
**Eigene Farbschemas:** *Verwalten …* neben der Auswahl öffnet den Editor. Links stehen die mitgelieferten Schemas (nur lesbar) und deine eigenen; *Neu* und *Duplizieren* legen eine bearbeitbare Kopie an.
Mit *Eigene Farbe für das Dateifenster* bekommt das Dateifenster (SFTP) einen eigenen Hintergrund; ohne Häkchen gilt der Hintergrund des Schemas. Die Farbe wird mit dem Schema gespeichert, exportiert und synchronisiert.
Rechts stellst du Name, Grundlage (*Hell* oder *Dunkel*, bestimmt Titelleiste und native Elemente), die sieben Farben der Oberfläche, die vier Terminalfarben und die 16 ANSI-Farben ein, jeweils als Hex-Wert (`#rrggbb`) oder über den Farbdialog.
Alle Änderungen sind sofort in der ganzen Oberfläche zu sehen; *Abbrechen* stellt den vorherigen Zustand wieder her. Unter den Feldern warnt Sesam bei zu geringem Kontrast von Text und Hintergrund (auch im Terminal);
Erfolg, Warnung, Fehler und Akzent werden bei Bedarf automatisch lesbar gemacht. *Schema nach dem Speichern verwenden* wählt das bearbeitete Schema gleich aus. Wird das aktive eigene Schema gelöscht, gilt wieder *Systemvorgabe*.
*Exportieren …* schreibt das gewählte Schema als JSON-Datei, *Importieren …* liest eine solche Datei (höchstens 64 KiB, strenge Prüfung; der Import bekommt eine neue ID, ein schon vorhandener Name wird zu „Name (2)“).
Eigene Farbschemas werden mit dem Git-Repository synchronisiert (Ordner `schemes/`, siehe [Synchronisation](synchronisation.md)), die *Auswahl* des Schemas bleibt lokal. Fremde Formate (Windows Terminal, iTerm) werden nicht gelesen.
![Editor für eigene Farbschemas](screenshots/farbschemas.png)
Die mitgelieferten Farbschemas stehen in `src/sesam/schemes.py`: Jedes besteht aus sieben Grundfarben für die Oberfläche und den Terminalfarben, alle weiteren Werte (Rahmen, Hover, Auswahl, gedämpfter Text …) werden daraus berechnet und auf ausreichenden Kontrast geprüft.

**Schriftgröße:** im Dialog *Einstellungen* (80 bis 200 % der Systemschrift), oder per Tastatur **Strg + Plus** (größer), **Strg + Minus** (kleiner) und **Strg + 0** (zurück auf 100 %).
Icons und Werkzeugzeile wachsen mit. Die Einstellung gilt sofort, wird gespeichert und bleibt lokal (wird nicht per Git synchronisiert).

**Eigener Titelbalken:** Unter *Einstellungen › Fenster* ersetzt Sesam den Fensterrahmen des Systems im Hauptfenster durch einen eigenen Titelbalken (Symbol, Titel, Minimieren, Maximieren, Schließen), standardmäßig aus. Sinnvoll, wenn der Rahmen auf verschiedenen Rechnern verschieden aussieht, etwa unter GNOME mit Wayland (Qt zeichnet ihn selbst) und mit X11 (der Fenstermanager zeichnet ihn nach dem GTK-Theme). Die Farben folgen dem gewählten Farbschema; Verschieben, Größe ändern (an den Rändern), Doppelklick zum Maximieren und das Fenstermenü (Rechtsklick auf den Balken) übernimmt das Fenstersystem. Der Wechsel gilt, sobald du die Einstellungen schließt. Er betrifft nur das Hauptfenster (Dialoge und der Dateibrowser behalten den Rahmen des Systems) und nur diesen Rechner. Unter KDE und Windows ist der Rahmen des Systems meist die bessere Wahl.

**Sprache:** Sesam gibt es auf Deutsch, Englisch, Spanisch, Französisch, Italienisch und Portugiesisch (Brasilien). Im Dialog *Einstellungen* wählst du *Systemvorgabe* (die Sprache des Systems, sonst Englisch) oder eine der Sprachen.
Die Sprache wechselt sofort und wird lokal gespeichert (wird nicht per Git synchronisiert). Das gilt auch für den Befehlszeilenmodus (`sesam --connect`).
Die Quelltexte sind deutsch; `src/sesam/i18n.py` liefert über `tr("deutscher Text")` die Übersetzung aus den Katalogen in `src/sesam/translations/` (eine Datei je Sprache). Neue Texte trägst du in alle Kataloge ein –
der Test `tests/test_i18n.py` schlägt fehl, solange ein Text im Katalog fehlt. Eine weitere Sprache braucht eine neue Katalogdatei und einen Eintrag in `translations/__init__.py` (`NAMES` und `catalog()`).

Das Erscheinungsbild (Farben, Abstände, Icons) kommt aus `src/sesam/gui/style.py`: ein gemeinsames Stylesheet für Hell und Dunkel, das aus einer
Farbtabelle (`TOKENS`, aus den Sesam-Schemas in `src/sesam/schemes.py`) erzeugt wird. Farben änderst du dort an einer Stelle; Icons sind einfache Linienzeichnungen im gleichen Modul.
Sesam nutzt dafür überall den Qt-Stil „Fusion“, damit es unter Windows und Linux gleich aussieht.

## Gruppen

Verbindungen lassen sich in verschachtelten Gruppen ordnen (Pfad mit „/“, z. B. `Kunde A/Produktion`).
- *Neue Gruppe …* (Strg+Umschalt+N, Symbolzeile oder Kontextmenü) legt auch leere Gruppen an; im Kontextmenü einer Gruppe: Untergruppe, Umbenennen/Verschieben, Löschen.
- Per **Drag & Drop** verschiebst du Verbindungen und ganze Gruppen; Ablegen auf freier Fläche = oberste Ebene.
- **Mehrfachauswahl:** Mit Strg- bzw. Umschalt-Klick (oder Strg+A) wählst du mehrere Verbindungen. Im Kontextmenü (Rechtsklick in die Auswahl) setzt du allen gemeinsam eine *Farbe* oder löschst sie auf einmal; mit *Entf* geht das Löschen ebenfalls. Per Drag & Drop wandern alle ausgewählten Verbindungen zusammen in die Zielgruppe. Gruppen in der Auswahl bleiben bei diesen Aktionen unberührt; Verbinden, Bearbeiten und Duplizieren wirken weiterhin auf den zuletzt angeklickten Eintrag.
- Eine Gruppe zu löschen entfernt keine Verbindungen, sie rücken in die übergeordnete Gruppe.
- Neue Verbindungen landen in der aktuell ausgewählten Gruppe. Das Suchfeld filtert auch nach Gruppen.
- **Spalten:** Ein Rechtsklick auf die Spaltenköpfe blendet *Typ*, *Ziel*, *Terminal*, *Tags* und *Betriebssystem* ein oder aus (der Name bleibt immer sichtbar). Die Spalten lassen sich per Ziehen an den Köpfen umsortieren (der Name bleibt vorn). Auswahl und Reihenfolge bleiben lokal gespeichert. *Betriebssystem* ist zunächst ausgeblendet; eingeblendet steht es als kleines Abzeichen in Kurzform („Debian 12“, „Ubuntu 24.04“), der volle Name im Tooltip.
- **Art der Verbindung (Typ):** Die Spalte *Typ* hinter dem Namen zeigt kleine Abzeichen: **SSH**, **SSH · VNC** oder **SSH · RDP** (SSH mit [Fernzugriff](fernzugriff.md) über den Tunnel) sowie nur **VNC** oder **RDP** bei Geräten, die direkt angesprochen werden. Solche Direktverbindungen tragen einen Bildschirm statt des Server-Symbols, und die Spalte *Ziel* zeigt `vnc://host:port` bzw. `rdp://host:port`. Ein Tooltip auf dem Abzeichen erklärt die Art. Im Suchfeld zeigt `typ:vnc`, `typ:rdp` oder `typ:ssh` nur diese Verbindungen; mit weiteren Wörtern lässt sich das verbinden (`typ:vnc kiosk`).
- **Betriebssystem des Hosts:** Beim ersten Verbinden fragt Sesam im Hintergrund über eine zweite SSH-Verbindung das Betriebssystem ab (`/etc/os-release`, macOS, `uname`, Windows `ver`, bei Cisco-Switches `show version | include ^Cisco IOS`) und speichert es bei der Verbindung, sodass es bei jedem Start in der Spalte steht. Ist die letzte Abfrage älter als 7 Tage, erneuert Sesam den Wert beim nächsten Verbinden (schlägt das fehl, bleibt der alte stehen). Unbekannte Host-Schlüssel übernimmt diese Abfrage nie selbst: Sie wartet, bis du im Terminal bestätigt hast. Verbindungen mit Jump-Host werden nicht abgefragt. Im Kontextmenü der Verbindung ermittelt *Betriebssystem ermitteln* den Wert erneut, auch mit Passwortabfrage.
- Auf- und Zugeklapptes merkt sich Sesam: Beim nächsten Start sind genau die Gruppen zu, die beim Beenden zu waren. Dieser Zustand (wie die Spaltenbreiten und die Fenstergröße, auch maximiert) bleibt lokal und wird nicht per Git synchronisiert.

## Favoriten und Schnellstarter

- **Favoriten:** *Favorit* (Strg+B, Symbolzeile oder Kontextmenü) markiert Verbindungen. Sie stehen zusätzlich in einem Abschnitt *Favoriten* oben im Baum (ein-/ausklappbar) und tragen in ihrer Gruppe ein ★. Das Merkmal gehört zur Verbindung und wird deshalb **per Git mit synchronisiert**. Duplikate sind keine Favoriten. Unter **Einstellungen › Favoriten anzeigen** lassen sich die Favoriten abschalten: Abschnitt, ★ und die Favoriten-Einträge in den Menüs verschwinden dann im Hauptfenster, die Markierungen bleiben erhalten. Die Einstellung gilt nur für diesen Rechner.
- **Schnellstarter (Strg+K):** Ein Suchfenster über alle Verbindungen. Die Suche ist unscharf (`wbpd` findet `web-prod`), mehrere Wörter müssen alle passen, durchsucht werden Name, Host, Benutzer, Gruppe und Tags. Ohne Suchbegriff erscheinen *Favoriten*, *Zuletzt verwendet* (die jüngsten acht, mit „vor 5 Min.“ usw.) und *Alle Verbindungen*.
  - ↵ verbindet, Strg+↵ öffnet die Dateien (SFTP), Strg+B schaltet den Favoriten um, Esc schließt.
  - **Zuletzt verwendet** gibt es nur hier, nicht im Baum. Die Zeiten bleiben lokal (nicht synchronisiert) und zählen beim Verbinden, bei SFTP, Docker/Proxmox/Cisco und beim Starten eines Tunnels.

## Farben und Tags

- **Farbe:** Verbindungen und Gruppen können eine von acht Farben bekommen; sie färbt das Symbol im Baum (die Zeile selbst bleibt unverändert, auch im dunklen Design gut lesbar).
  Bei Verbindungen wählst du sie im Bearbeiten-Dialog (*Farbe*) oder per Rechtsklick → *Farbe*, bei Gruppen per Rechtsklick → *Farbe*. Eine Gruppenfarbe wandert beim Umbenennen und Verschieben mit.
  Die Farbe einer Verbindung kann auch die Reiter des integrierten Terminals einfärben (*Einstellungen › Reiter*, standardmäßig aus; siehe [Terminals und Snippets](terminals-snippets.md)).
- **Tags:** Eine Verbindung kann mehrere Tags tragen (*Tags* im Bearbeiten-Dialog, mit Komma trennen, z. B. `prod, kunde-a`). Der Dialog schlägt bereits vergebene Tags vor.
  Der Baum zeigt sie in der Spalte *Tags*, und das Suchfeld findet sie wie Namen, Hosts und Gruppen. Groß-/Kleinschreibung spielt keine Rolle.
- Farben und Tags werden mit synchronisiert (Gruppenfarben in `groups.json`). Bei widersprüchlichen Änderungen derselben Gruppenfarbe gewinnt die lokale.
- Die Spaltenbreiten der Hauptansicht werden einmalig auf die Standardwerte zurückgesetzt, weil eine Spalte dazukam.

## Offene Verbindungen

Eine Verbindung, die Sesam in einem Terminal geöffnet hat, zeigt am Server-Symbol einen **grünen Punkt** – auch wenn sie über ein Snippet gestartet wurde.
Der Punkt verschwindet, sobald das Terminal geschlossen wird.

- **Doppelklick oder Enter** auf eine bereits offene Verbindung öffnet kein zweites Terminal, sondern zeigt nur einen Hinweis.
- **Rechtsklick → *Neue Sitzung*** öffnet bewusst ein weiteres Terminal. *Als root verbinden* und *Verbinden mit …* öffnen ebenfalls immer ein neues.
- Sesam erkennt offene Verbindungen am laufenden Terminal-Prozess. Terminals, die sich sofort vom Startprozess lösen (z. B. GNOME Terminal), werden nicht erkannt; dort gibt es keinen Punkt und Doppelklick öffnet wie gewohnt ein neues Terminal.
- Sitzungen in Docker-Containern, Proxmox-Gästen und auf Cisco-Ports zählen nicht für den Host.
