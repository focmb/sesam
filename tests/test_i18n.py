"""Sprachumschaltung: tr(), Katalog-Vollständigkeit, Konfiguration, Einstellungsdialog, englische Oberfläche."""
import ast
import json
import os
import re
import string
import unittest
from pathlib import Path
from unittest import mock

from gui_base import GuiTestCase

from sesam import i18n, storage
from sesam.i18n import tr
from sesam.models import Config, Connection
from sesam.translations import NAMES, catalog

CODES = [c for c in NAMES if c != "de"]  # Deutsch ist die Quellsprache und hat keinen Katalog
EN = catalog("en")
SRC = Path(__file__).resolve().parent.parent / "src" / "sesam"
# im Englischen gleich geschrieben: bewusst nicht im Katalog
SAME_IN_ENGLISH = {"Login", "Name*", "Host*", "Port", "Jump-Host", "Docker", "Proxmox", "Cisco", "root", "VM", "Tags", "Terminal", "Shell", "Branch", "Orange", "Monokai", "Dracula", "Nord", "One Dark", "Tokyo Night"}


def _dialog_labels() -> list[str]:
    from sesam.gui import schemes_dialog as sd

    return [*sd.UI_LABELS.values(), *sd.TERMINAL_LABELS.values(), *sd.ANSI_NAMES]


def _fields(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def _literal_keys() -> dict[str, str]:
    """Alle Texte, die als Zeichenkette direkt an ``tr()`` übergeben werden → Fundstelle."""
    found = {}
    for path in sorted(SRC.rglob("*.py")):
        if path.parent.name == "translations":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "tr" and node.args:
                arg = node.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    found.setdefault(arg.value, f"{path.name}:{node.lineno}")
    return found


class LanguageCase(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.set_language, "de")
        i18n.set_language("de")


class TrTests(LanguageCase):
    def test_german_is_the_source_text(self):
        self.assertEqual(tr("Löschen"), "Löschen")
        self.assertEqual(tr("{count} Verbindung(en)", count=3), "3 Verbindung(en)")

    def test_english_translation_and_fallback(self):
        i18n.set_language("en")
        self.assertEqual(tr("Löschen"), "Delete")
        self.assertEqual(tr("{count} Verbindung(en)", count=3), "3 connection(s)")
        self.assertEqual(tr("Ein Text, den es nicht gibt"), "Ein Text, den es nicht gibt")  # ohne Übersetzung bleibt das Original
        self.assertEqual(tr("Ein Text mit {text}", text="Wert"), "Ein Text mit Wert")  # „text“ ist als Platzhalter erlaubt

    def test_switching_back_to_german(self):
        i18n.set_language("en")
        i18n.set_language("de")
        self.assertEqual(tr("Löschen"), "Löschen")

    def test_unknown_setting_means_system(self):
        self.assertEqual(i18n.normalize("xx"), "system")
        self.assertEqual(i18n.normalize(None), "system")
        self.assertEqual(i18n.normalize("en"), "en")
        for code in NAMES:
            self.assertEqual(i18n.normalize(code), code)

    def test_system_language_follows_environment(self):
        for lang, expected in (("de_DE.UTF-8", "de"), ("de_AT", "de"), ("en_US.UTF-8", "en"), ("fr_FR.UTF-8", "fr"), ("es_MX.UTF-8", "es"), ("it_CH", "it"),
                               ("pt_BR.UTF-8", "pt"), ("pt_PT", "pt"), ("ja_JP.UTF-8", "en"), ("C", "en")):
            with self.subTest(lang=lang), mock.patch.dict(os.environ, {"LANGUAGE": "", "LC_ALL": lang, "LC_MESSAGES": "", "LANG": ""}):
                self.assertEqual(i18n.resolve("system"), expected)
        self.assertEqual(i18n.resolve("de"), "de")
        self.assertEqual(i18n.resolve("en"), "en")

    def test_language_list_picks_the_first_available_language(self):
        with mock.patch.dict(os.environ, {"LANGUAGE": "ja:fr:de", "LC_ALL": "", "LC_MESSAGES": "", "LANG": "en_US.UTF-8"}):
            self.assertEqual(i18n.resolve("system"), "fr")

    def test_every_language_has_a_name_and_is_selectable(self):
        self.assertEqual(i18n.LANGUAGES, ("system", *NAMES))
        self.assertEqual(i18n.LANGUAGE_NAMES["pt"], "Português (Brasil)")

    def test_formats_follow_the_language(self):
        for code, comma, example in (("de", True, "31.12.2025 23:59"), ("en", False, "2025-12-31 23:59"), ("fr", True, "31/12/2025 23:59"), ("pt", True, "31/12/2025 23:59")):
            with self.subTest(code=code):
                i18n.set_language(code)
                self.assertEqual(i18n.decimal_comma(), comma)
                import datetime

                self.assertEqual(datetime.datetime(2025, 12, 31, 23, 59).strftime(i18n.date_format()), example)

    def test_retarget_converts_a_displayed_text_to_the_new_language(self):
        i18n.set_language("en")  # vorher Deutsch
        self.assertEqual(i18n.retarget("Löschen"), "Delete")
        self.assertEqual(i18n.retarget("3 Verbindung(en)"), "3 connection(s)")  # Platzhalter bleiben erhalten
        self.assertEqual(i18n.retarget("Version 5.8.0"), "Version 5.8.0")
        self.assertIsNone(i18n.retarget("mein-server"))  # eigene Namen gehören keinem Schlüssel
        i18n.set_language("de")  # vorher Englisch
        self.assertEqual(i18n.retarget("Delete"), "Löschen")
        self.assertEqual(i18n.retarget("3 connection(s)"), "3 Verbindung(en)")
        self.assertEqual(i18n.retarget("Das Paket „pyte“ ist nicht installiert (pip install pyte)."), None)

    def test_retarget_between_two_foreign_languages_goes_through_the_german_key(self):
        i18n.set_language("en")
        i18n.set_language("fr")
        self.assertEqual(i18n.retarget("Delete"), catalog("fr").get("Löschen", "Löschen"))

    def test_listeners_run_once_per_change(self):
        seen = []
        count = len(i18n._listeners)
        self.addCleanup(lambda: i18n._listeners.__delitem__(slice(count, None)))
        i18n.on_change(lambda: seen.append(i18n.language()))
        i18n.set_language("en")
        i18n.set_language("en")  # unverändert: kein Rückruf
        i18n.set_language("de")
        self.assertEqual(seen, ["en", "de"])

    def test_saved_language_is_read_without_gui(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp, "APPDATA": tmp}):
                path = storage.config_path()
                self.assertIn(i18n.load_saved_language(), NAMES)  # keine Datei: Systemsprache
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"language": "en"}), encoding="utf-8")
                self.assertEqual(i18n.load_saved_language(), "en")
                path.write_text("kein json", encoding="utf-8")
                self.assertIn(i18n.load_saved_language(), NAMES)  # beschädigt: kein Absturz


class CatalogTests(unittest.TestCase):
    def test_every_text_has_a_translation(self):
        keys = _literal_keys()
        for code in CODES:
            with self.subTest(language=code):
                cat = catalog(code)
                missing = {k: where for k, where in keys.items() if k not in cat and k not in SAME_IN_ENGLISH}
                self.assertEqual(missing, {}, f"Diese Texte fehlen in translations/{code}.py")

    def test_translations_keep_the_placeholders_and_tags(self):
        tag = re.compile(r"</?[a-zA-Z][^>]*>")
        for code in CODES:
            with self.subTest(language=code):
                cat = catalog(code)
                self.assertEqual([k for k, v in cat.items() if _fields(k) != _fields(v)], [])
                self.assertEqual([k for k, v in cat.items() if sorted(tag.findall(k)) != sorted(tag.findall(v))], [])
                self.assertEqual([k for k, v in cat.items() if k.count("\n") != v.count("\n")], [])

    def test_no_ambiguous_translations(self):
        """Zwei deutsche Texte mit gleicher Übersetzung ließen sich beim Sprachwechsel nicht mehr auseinanderhalten."""
        for code in CODES:
            with self.subTest(language=code):
                self.assertEqual(i18n.collisions(code), {})

    def test_no_empty_translations(self):
        for code in CODES:
            with self.subTest(language=code):
                self.assertEqual([k for k, v in catalog(code).items() if not v.strip()], [])

    def test_every_language_translates_the_same_texts(self):
        for code in CODES:
            with self.subTest(language=code):
                self.assertEqual(set(catalog(code)) ^ set(EN), set())

    def test_no_unused_entries(self):
        from sesam.gui import sync_dialog, terminals_dialog, snippets_dialog, main_window, quick_dialog, viewers_dialog
        from sesam import colors, schemes

        used = set(_literal_keys())
        used |= {sync_dialog.HELP, terminals_dialog.HELP, viewers_dialog.HELP, *snippets_dialog.AFTER_LABELS.values(), *main_window.MainWindow.THEME_TIPS.values(),
                 *(name for name, _ in colors.PALETTE.values()), "Eingabeaufforderung (cmd)", *quick_dialog.SECTION_TITLES.values(),
                 *(s.name for s in schemes.BUILTIN), *_dialog_labels()}
        self.assertEqual([k for k in EN if k not in used], [])

    def test_texts_assembled_from_constants_are_translated(self):
        from sesam import colors, schemes
        from sesam.gui import main_window, quick_dialog, snippets_dialog, sync_dialog, terminals_dialog, viewers_dialog

        constants = [sync_dialog.HELP, terminals_dialog.HELP, viewers_dialog.HELP, *snippets_dialog.AFTER_LABELS.values(),
                     *main_window.MainWindow.THEME_TIPS.values(), *(name for name, _ in colors.PALETTE.values()),
                     "Eingabeaufforderung (cmd)", *quick_dialog.SECTION_TITLES.values(), *(s.name for s in schemes.BUILTIN), *_dialog_labels()]
        for code in CODES:
            with self.subTest(language=code):
                cat = catalog(code)
                self.assertEqual([c for c in constants if c not in cat and c not in SAME_IN_ENGLISH], [])

    def test_translations_have_no_german_leftovers(self):
        umlauts = re.compile(r"[äöüÄÖÜß]")
        for code in CODES:
            with self.subTest(language=code):
                self.assertEqual([v for v in catalog(code).values() if umlauts.search(v)], [])

    def test_catalog_keys_are_unique_texts(self):
        self.assertEqual(len(EN), len(set(EN)))


class ConfigTests(unittest.TestCase):
    def test_language_defaults_to_system_and_is_saved(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "c.json"
            self.assertEqual(Config().language, "system")
            cfg = Config(language="en")
            storage.save(cfg, p)
            self.assertEqual(storage.load(p).language, "en")
            data = json.loads(p.read_text(encoding="utf-8"))
            for raw in ("xx", 5, None, ["en"]):
                data["language"] = raw
                p.write_text(json.dumps(data), encoding="utf-8")
                self.assertEqual(storage.load(p).language, "system", raw)
            del data["language"]  # alte Konfiguration
            p.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(storage.load(p).language, "system")


class EnglishUiTests(GuiTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(i18n.set_language, "de")
        storage.save(Config(connections=[Connection("a", "h")]), self.path)

    def test_settings_dialog_changes_font_size_and_language(self):
        from sesam.gui.settings_dialog import SettingsDialog

        w = self._window()
        dlg = SettingsDialog(w.cfg.font_scale, w.cfg.language, w.set_font_scale, w.set_language, w)
        self.assertEqual(dlg.windowTitle(), "Einstellungen")
        self.assertEqual([dlg.size_box.itemData(i) for i in range(dlg.size_box.count())], list(__import__("sesam.gui.theme", fromlist=["x"]).SCALE_STEPS))
        self.assertEqual(dlg.language_box.currentData(), "system")
        dlg.size_box.setCurrentIndex(dlg.size_box.findData(150))
        self.assertEqual(w.cfg.font_scale, 150)
        self.assertEqual(storage.load(self.path).font_scale, 150)
        dlg.language_box.setCurrentIndex(dlg.language_box.findData("en"))
        self.assertEqual(w.cfg.language, "en")
        self.assertEqual(storage.load(self.path).language, "en")
        self.assertEqual(i18n.language(), "en")  # die Sprache gilt sofort
        self.assertEqual(dlg.windowTitle(), "Settings")  # auch der offene Dialog wechselt
        self.assertEqual(dlg.language_box.itemText(0), "System default")
        dlg.language_box.setCurrentIndex(dlg.language_box.findData("de"))
        self.assertEqual(dlg.windowTitle(), "Einstellungen")
        dlg.language_box.setCurrentIndex(dlg.language_box.findData("system"))
        dlg.size_box.setCurrentIndex(dlg.size_box.findData(100))
        self.assertEqual(w.cfg.font_scale, 100)

    def test_settings_dialog_reset_button_and_unusual_scale(self):
        from sesam.gui.settings_dialog import SettingsDialog

        seen = []
        dlg = SettingsDialog(119, "de", seen.append, lambda c: None)
        self.assertEqual(dlg.size_box.currentData(), 119)  # ungewöhnlicher Wert bleibt auswählbar
        self.assertEqual(dlg.language_box.currentData(), "de")
        dlg.findChildren(__import__("PySide6.QtWidgets", fromlist=["x"]).QPushButton)[0].click()
        self.assertEqual(seen[-1], 100)

    def test_main_window_switches_language_live(self):
        w = self._window()
        self.assertEqual(w.tool_buttons["a_connect"].text(), "Verbinden")
        w.set_language("en")
        self.assertEqual(w.tool_buttons["a_connect"].text(), "Connect")
        self.assertEqual(w.tool_buttons["a_connect"].toolTip().split(" (")[0], "Connect")
        self.assertEqual(w.tree.headerItem().text(1), "Target")
        self.assertEqual(w.search.placeholderText(), "Search (name, host, user, group) …")
        self.assertEqual(w.theme_actions["system"].text(), "Same as system")
        self.assertIn("Version", w.version_label.text())
        w.set_language("de")
        self.assertEqual(w.tool_buttons["a_connect"].text(), "Verbinden")
        self.assertEqual(w.tree.headerItem().text(1), "Ziel")
        self.assertEqual(w.search.placeholderText(), "Suchen (Name, Host, Benutzer, Gruppe) …")
        self.assertEqual(w.cfg.language, "de")
        self.assertEqual(storage.load(self.path).language, "de")

    def test_own_names_survive_a_language_switch(self):
        storage.save(Config(connections=[Connection("Lokal", "h", group="Favoriten")]), self.path)
        w = self._window()
        w.set_language("en")
        w.set_language("de")
        self.assertEqual(w.cfg.connections[0].name, "Lokal")
        self.assertEqual(w.cfg.connections[0].group, "Favoriten")

    def test_main_window_speaks_english(self):
        i18n.set_language("en")
        w = self._window()
        self.assertEqual(w.tool_buttons["a_connect"].text(), "Connect")
        self.assertEqual(w.tool_buttons["a_new"].text(), "New connection")
        self.assertEqual(w.tool_buttons["a_del"].text(), "Delete")
        self.assertEqual(w.settings_button.text(), "Settings")
        self.assertEqual(w.theme_actions["light"].text(), "Light")
        self.assertEqual(w.theme_actions["dark"].text(), "Dark")
        self.assertEqual(w.theme_actions["system"].text(), "Same as system")
        self.assertEqual(w.tree.headerItem().text(1), "Target")
        self.assertEqual(w.search.placeholderText(), "Search (name, host, user, group) …")
        self.assertIn("Version", w.version_label.text())

    def test_dialogs_speak_english(self):
        from sesam.gui.connection_dialog import ConnectionDialog
        from sesam.gui.keys_dialog import KeysDialog
        from sesam.gui.settings_dialog import SettingsDialog
        from sesam.gui.snippets_dialog import SnippetsDialog
        from sesam.gui.sync_dialog import SyncDialog
        from sesam.gui.terminals_dialog import TerminalsDialog

        i18n.set_language("en")
        cfg = storage.load(self.path)
        dlgs = [ConnectionDialog(cfg), SyncDialog(cfg), TerminalsDialog(cfg), SettingsDialog(100, "system", lambda v: None, lambda c: None),
                KeysDialog(cfg, lambda: None), SnippetsDialog(cfg, lambda: None, lambda *a: None, [])]
        umlauts = re.compile(r"[äöüÄÖÜß]")
        from PySide6.QtWidgets import QAbstractButton, QLabel
        for dlg in dlgs:
            texts = [dlg.windowTitle(), *(w.text() for w in dlg.findChildren(QLabel)), *(w.text() for w in dlg.findChildren(QAbstractButton))]
            for text in texts:
                self.assertIsNone(umlauts.search(text), f"{type(dlg).__name__}: {text!r}")

    def test_english_formats_for_sizes_and_dates(self):
        from sesam.gui import sftp_window

        self.assertEqual(sftp_window.format_size(1536), "1,5 KB")
        i18n.set_language("en")
        self.assertEqual(sftp_window.format_size(1536), "1.5 KB")
        self.assertRegex(sftp_window.format_time(86400 * 365), r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")

    def test_error_messages_follow_the_language(self):
        from sesam import groups

        cfg = Config()
        with self.assertRaises(ValueError) as ctx:
            groups.rename_group(cfg, "x", "")
        self.assertEqual(str(ctx.exception), "Der Gruppenname darf nicht leer sein.")
        i18n.set_language("en")
        with self.assertRaises(ValueError) as ctx_en:
            groups.rename_group(cfg, "x", "")
        self.assertNotEqual(str(ctx.exception), str(ctx_en.exception))
        self.assertEqual(str(ctx_en.exception), "The group name must not be empty.")


if __name__ == "__main__":
    unittest.main()
