from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from .. import i18n, schemes
from ..i18n import tr
from . import theme


class SettingsDialog(QDialog):
    """Allgemeine Einstellungen: Schriftgröße, Farbschema, WireGuard-Anzeige, Meldungen als Einblendung und Favoriten (wirken sofort), Sprache (wirkt nach einem Neustart)."""

    def __init__(self, font_scale: int, language: str, set_font_scale, set_language, parent=None, *,
                 wireguard: bool = False, set_wireguard=None, toasts: bool = False, set_toasts=None,
                 favorites: bool = True, set_favorites=None, tab_colors: bool = False, set_tab_colors=None,
                 custom_titlebar: bool = False, set_custom_titlebar=None,
                 theme_mode: str = "system", set_theme=None, terminal_scheme: bool = True, set_terminal_scheme=None,
                 open_terminals=None, open_viewers=None, open_sync=None, open_schemes=None, get_theme=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Einstellungen"))
        self.setMinimumWidth(420)
        self._set_font_scale = set_font_scale
        self._set_language = set_language
        self._initial_language = i18n.normalize(language)

        self.size_box = QComboBox()
        steps = list(theme.SCALE_STEPS)
        if font_scale not in steps:  # ungewöhnlicher Wert aus der Konfiguration bleibt auswählbar
            steps = sorted([*steps, font_scale])
        for pct in steps:
            self.size_box.addItem(f"{pct} %", pct)
        self.size_box.setCurrentIndex(self.size_box.findData(font_scale))
        self.size_box.setToolTip(tr("Schriftgröße der ganzen Oberfläche (Strg + Plus/Minus, Strg + 0 setzt auf 100 % zurück)"))
        self.size_box.currentIndexChanged.connect(lambda *_: self._set_font_scale(self.size_box.currentData()))
        reset = QPushButton(tr("Zurücksetzen (100 %)"))
        reset.setAutoDefault(False)  # „Schließen“ bleibt die Standardschaltfläche (und nicht blau hervorgehoben)
        reset.clicked.connect(lambda: self.size_box.setCurrentIndex(self.size_box.findData(100)))
        size_row = QHBoxLayout()
        size_row.addWidget(self.size_box, 1)
        size_row.addWidget(reset, 0)

        self.language_box = QComboBox()
        self.language_box.addItem(tr("Systemvorgabe"), "system")
        for code, name in i18n.LANGUAGE_NAMES.items():
            self.language_box.addItem(name, code)
        self.language_box.setCurrentIndex(max(0, self.language_box.findData(self._initial_language)))
        self.language_box.currentIndexChanged.connect(self._language_changed)
        self.restart_hint = QLabel(tr("Die Sprache wird beim nächsten Start von Sesam übernommen."))
        self.restart_hint.setWordWrap(True)
        self.restart_hint.setObjectName("hint")
        self.restart_hint.setVisible(False)

        # Farbschema: „Systemvorgabe“ folgt dem Betriebssystem, die beiden Sesam-Schemas heißen weiter hell/dunkel (Config.theme)
        self._open_schemes = open_schemes
        self._get_theme = get_theme
        self.scheme_box = QComboBox()
        self._fill_schemes(theme_mode)
        self.scheme_box.setToolTip(tr("Farben der Oberfläche und des integrierten Terminals. „Systemvorgabe“ folgt dem Hell/Dunkel-Wechsel des Betriebssystems."))
        if set_theme is not None:
            self.scheme_box.currentIndexChanged.connect(lambda *_: set_theme(self.scheme_box.currentData()))
        else:
            self.scheme_box.setEnabled(False)
        self.schemes_button = QPushButton(tr("Verwalten …"))
        self.schemes_button.setAutoDefault(False)
        self.schemes_button.setToolTip(tr("Eigene Farbschemas anlegen, bearbeiten, importieren und exportieren"))
        if open_schemes is not None:
            self.schemes_button.clicked.connect(self._manage_schemes)
        else:
            self.schemes_button.setEnabled(False)
        scheme_row = QHBoxLayout()
        scheme_row.addWidget(self.scheme_box, 1)
        scheme_row.addWidget(self.schemes_button, 0)

        self.terminal_scheme_box = QCheckBox(tr("Farbschema im Terminal verwenden"))
        self.terminal_scheme_box.setToolTip(tr("Das integrierte Terminal übernimmt die Farben des gewählten Farbschemas. Ausgeschaltet behält es die Standardfarben von Sesam (hell oder dunkel)."))
        self.terminal_scheme_box.setChecked(bool(terminal_scheme))
        if set_terminal_scheme is not None:
            self.terminal_scheme_box.toggled.connect(lambda checked: set_terminal_scheme(checked))
        else:
            self.terminal_scheme_box.setEnabled(False)

        self.wireguard_box = QCheckBox(tr("Verbindungsstatus in der Statuszeile anzeigen"))
        self.wireguard_box.setToolTip(tr("Zeigt unten rechts, ob dieser Rechner mit einem WireGuard-Tunnel verbunden ist."))
        self.wireguard_box.setChecked(bool(wireguard))
        if set_wireguard is not None:
            self.wireguard_box.toggled.connect(lambda checked: set_wireguard(checked))
        else:
            self.wireguard_box.setEnabled(False)

        self.toasts_box = QCheckBox(tr("Meldungen als Einblendung anzeigen"))
        self.toasts_box.setToolTip(tr("Zeigt Meldungen (z. B. Synchronisation, Dateiübertragung, Fehler) als kleine Einblendung unten rechts statt in der Statuszeile. Version und WireGuard-Anzeige bleiben in der Statuszeile."))
        self.toasts_box.setChecked(bool(toasts))
        if set_toasts is not None:
            self.toasts_box.toggled.connect(lambda checked: set_toasts(checked))
        else:
            self.toasts_box.setEnabled(False)

        self.favorites_box = QCheckBox(tr("Favoriten anzeigen"))
        self.favorites_box.setToolTip(tr("Zeigt den Abschnitt „Favoriten“ und den Stern im Baum. Ausgeschaltet bleiben die Markierungen erhalten und erscheinen wieder, sobald die Favoriten eingeschaltet werden."))
        self.favorites_box.setChecked(bool(favorites))
        if set_favorites is not None:
            self.favorites_box.toggled.connect(lambda checked: set_favorites(checked))
        else:
            self.favorites_box.setEnabled(False)

        self.tab_colors_box = QCheckBox(tr("Reiter in der Farbe der Verbindung einfärben"))
        self.tab_colors_box.setToolTip(tr("Hinterlegt jeden Terminal-Reiter mit der Farbe, die in der Verbindung ausgewählt ist. Verbindungen ohne Farbe bleiben unverändert."))
        self.tab_colors_box.setChecked(bool(tab_colors))
        if set_tab_colors is not None:
            self.tab_colors_box.toggled.connect(lambda checked: set_tab_colors(checked))
        else:
            self.tab_colors_box.setEnabled(False)

        self._initial_titlebar = bool(custom_titlebar)
        self.titlebar_box = QCheckBox(tr("Eigener Titelbalken statt Fensterrahmen des Systems"))
        self.titlebar_box.setToolTip(tr("Zeichnet den Titelbalken des Hauptfensters selbst, damit er auf jedem Rechner gleich aussieht. Verschieben, Größe ändern und Fenstermenü übernimmt das System. Gilt nur für das Hauptfenster und nur für diesen Rechner."))
        self.titlebar_box.setChecked(self._initial_titlebar)
        if set_custom_titlebar is not None:
            self.titlebar_box.toggled.connect(self._titlebar_toggled)
            self._set_custom_titlebar = set_custom_titlebar
        else:
            self.titlebar_box.setEnabled(False)
        self.titlebar_hint = QLabel(tr("Der Titelbalken wird umgestellt, sobald du die Einstellungen schließt."))
        self.titlebar_hint.setWordWrap(True)
        self.titlebar_hint.setObjectName("hint")
        self.titlebar_hint.setVisible(False)

        # Verwaltungsdialoge (früher in der Seitenleiste): jeder öffnet seinen Dialog mit diesem Fenster als Elternfenster
        manage_row = QHBoxLayout()
        self.manage_buttons: dict[str, QPushButton] = {}
        for key, text, opener in (("terminals", tr("Terminals …"), open_terminals), ("viewers", tr("Viewer …"), open_viewers),
                                  ("sync", tr("Synchronisation …"), open_sync)):
            button = QPushButton(text)
            button.setAutoDefault(False)
            if opener is not None:
                button.clicked.connect(lambda _=False, f=opener: f(self))
            else:
                button.setEnabled(False)
            manage_row.addWidget(button)
            self.manage_buttons[key] = button

        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.addRow(tr("Schriftgröße"), size_row)
        form.addRow(tr("Sprache"), self.language_box)
        form.addRow(tr("Farbschema"), scheme_row)
        form.addRow(tr("Terminal"), self.terminal_scheme_box)
        form.addRow(tr("WireGuard"), self.wireguard_box)
        form.addRow(tr("Meldungen"), self.toasts_box)
        form.addRow(tr("Favoriten"), self.favorites_box)
        form.addRow(tr("Reiter"), self.tab_colors_box)
        form.addRow(tr("Fenster"), self.titlebar_box)
        form.addRow(tr("Verwalten"), manage_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close = buttons.button(QDialogButtonBox.StandardButton.Close)
        close.setText(tr("Schließen"))
        close.setDefault(True)
        buttons.rejected.connect(self.accept)
        buttons.accepted.connect(self.accept)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.addLayout(form)
        layout.addWidget(self.restart_hint)
        layout.addWidget(self.titlebar_hint)
        layout.addWidget(buttons)

    def _fill_schemes(self, mode: str) -> None:
        """Füllt die Liste (Systemvorgabe, mitgelieferte, dann eigene Schemas) und wählt ``mode``, ohne ``set_theme`` auszulösen."""
        box = self.scheme_box
        blocked = box.blockSignals(True)
        try:
            box.clear()
            box.addItem(tr("Systemvorgabe"), "system")
            for index, scheme in enumerate(schemes.BUILTIN):
                if index == 2:
                    box.insertSeparator(box.count())
                box.addItem(tr(scheme.name), schemes.mode_for(scheme))
            custom = schemes.custom()
            if custom:
                box.insertSeparator(box.count())
            for scheme in custom:
                box.addItem(scheme.name, schemes.mode_for(scheme))
            box.setCurrentIndex(max(0, box.findData(mode)))
        finally:
            box.blockSignals(blocked)

    def _manage_schemes(self):
        self._open_schemes(self)
        mode = self._get_theme() if self._get_theme is not None else self.scheme_box.currentData()
        self._fill_schemes(mode)

    def _titlebar_toggled(self, checked: bool):
        self._set_custom_titlebar(checked)
        self.titlebar_hint.setVisible(checked != self._initial_titlebar)

    def _language_changed(self, *_):
        code = self.language_box.currentData()
        self._set_language(code)
        self.restart_hint.setVisible(code != self._initial_language)
