"""Eigener Titelbalken im Hauptfenster (Einstellung, standardmäßig aus; nur lokal gespeichert)."""
import json
import unittest
from unittest import mock

from gui_base import GuiTestCase

from sesam import storage
from sesam.models import Config, Connection


class StorageTests(unittest.TestCase):
    def test_default_is_off_and_junk_means_off(self):
        self.assertFalse(Config().custom_titlebar)
        self.assertFalse(storage._from_data({}).custom_titlebar)
        for junk in ("ja", 1, None, [True], {"a": 1}):
            self.assertFalse(storage._from_data({"custom_titlebar": junk}).custom_titlebar, junk)
        self.assertTrue(storage._from_data({"custom_titlebar": True}).custom_titlebar)

    def test_color_helper_reads_css_rgba(self):
        from sesam.gui.titlebar import _color

        self.assertEqual(_color("#102030").getRgb()[:3], (16, 32, 48))
        c = _color("rgba(255, 255, 255, 0.07)")
        self.assertEqual(c.getRgb()[:3], (255, 255, 255))
        self.assertEqual(c.alpha(), 18)


class TitleBarTests(GuiTestCase):
    def setUp(self):
        super().setUp()
        storage.save(Config(connections=[Connection("web", "web.example.com")]), self.path)

    def _frameless(self, w):
        from PySide6.QtCore import Qt

        return bool(w.windowFlags() & Qt.WindowType.FramelessWindowHint)

    def test_off_by_default_keeps_the_system_frame(self):
        w = self._window()
        self.addCleanup(w.close)
        self.assertFalse(w.cfg.custom_titlebar)
        self.assertFalse(w._frame.active)
        self.assertFalse(self._frameless(w))
        self.assertIsNone(w.menuWidget())

    def test_enable_shows_bar_and_edge_grips_and_disable_restores_everything(self):
        from sesam.gui.titlebar import TitleBar

        w = self._window()
        self.addCleanup(w.close)
        w.set_custom_titlebar(True)
        self.assertFalse(w._frame.active)  # gespeichert, aber erst `_apply_titlebar` stellt um
        self.assertTrue(storage.load(self.path).custom_titlebar)
        w._apply_titlebar()
        self.app.processEvents()
        self.assertTrue(w._frame.active)
        self.assertTrue(self._frameless(w))
        self.assertTrue(w.isVisible())  # das Fenster wird wieder angezeigt
        bar = w.menuWidget()
        self.assertIsInstance(bar, TitleBar)
        self.assertEqual(bar.title.text(), "Sesam")
        self.assertEqual(len(w._frame._grips), 8)
        self.assertTrue(all(g.isVisible() for g, _n in w._frame._grips))
        w.setWindowTitle("Sesam - Test")
        self.assertEqual(bar.title.text(), "Sesam - Test")  # der Titel folgt dem Fenstertitel
        w.set_custom_titlebar(False)
        w._apply_titlebar()
        self.app.processEvents()
        self.assertFalse(w._frame.active)
        self.assertFalse(self._frameless(w))
        self.assertIsNone(w.menuWidget())
        self.assertEqual(w._frame._grips, [])
        self.assertFalse(storage.load(self.path).custom_titlebar)

    def test_choice_survives_a_restart(self):
        w = self._window()
        w.set_custom_titlebar(True)
        w.close()
        w2 = self._window()
        self.addCleanup(w2.close)
        self.assertTrue(w2._frame.active)
        self.assertTrue(self._frameless(w2))

    def test_buttons_follow_the_window_state(self):
        w = self._window()
        self.addCleanup(w.close)
        w.set_custom_titlebar(True)
        w._apply_titlebar()
        bar = w.menuWidget()
        self.assertEqual(bar.maximize_button.kind, "max")
        with mock.patch.object(w, "isMaximized", return_value=True):
            bar.sync_state()
            self.assertEqual(bar.maximize_button.kind, "restore")  # maximiert: Wiederherstellen anbieten
            self.assertEqual(bar.maximize_button.toolTip(), "Wiederherstellen")
            w._frame._layout()
            self.assertFalse(any(g.isVisible() for g, _n in w._frame._grips))  # maximiert: keine Ränder zum Größenändern
            with mock.patch.object(w, "showNormal") as normal:
                bar.toggle_maximized()
                normal.assert_called_once()
        bar.sync_state()
        self.assertEqual(bar.maximize_button.kind, "max")
        self.assertEqual(bar.maximize_button.toolTip(), "Maximieren")
        with mock.patch.object(w, "showMaximized") as maximize:
            bar.toggle_maximized()
            maximize.assert_called_once()
        self.assertEqual(bar.minimize_button.toolTip(), "Minimieren")
        self.assertEqual(bar.close_button.toolTip(), "Schließen")

    def test_close_and_minimize_buttons_act_on_the_window(self):
        w = self._window()
        self.addCleanup(w.close)
        w.set_custom_titlebar(True)
        w._apply_titlebar()
        bar = w.menuWidget()
        with mock.patch.object(w, "showMinimized") as minimized:
            bar.minimize_button.click()
            minimized.assert_called_once()
        w.setProperty("closed", False)
        bar.close_button.click()
        self.assertFalse(w.isVisible())

    def test_dragging_the_bar_and_the_edges_hands_over_to_the_window_system(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        w = self._window()
        self.addCleanup(w.close)
        w.set_custom_titlebar(True)
        w._apply_titlebar()
        self.app.processEvents()
        bar = w.menuWidget()
        fake = mock.MagicMock()  # das echte Fenster des Systems fehlt im Test: nur prüfen, dass die Übergabe erfolgt
        with mock.patch.object(w, "windowHandle", return_value=fake):
            QTest.mousePress(bar, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(200, 18))
            fake.startSystemMove.assert_called_once_with()
            grips = dict((n, g) for g, n in w._frame._grips)
            QTest.mousePress(grips["bottomright"], Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(2, 2))
            fake.startSystemResize.assert_called_once_with(Qt.Edge.BottomEdge | Qt.Edge.RightEdge)

    def test_settings_dialog_sets_the_option_and_the_window_follows_after_closing(self):
        from sesam.gui.settings_dialog import SettingsDialog

        w = self._window()
        self.addCleanup(w.close)

        def fake_exec(dlg):
            self.assertFalse(dlg.titlebar_box.isChecked())  # Standard: aus
            self.assertTrue(dlg.titlebar_hint.isHidden())
            dlg.titlebar_box.setChecked(True)
            self.assertFalse(dlg.titlebar_hint.isHidden())  # Hinweis: gilt nach dem Schließen
            self.assertFalse(w._frame.active)  # noch nicht umgestellt, solange der Dialog offen ist
            dlg.titlebar_box.setChecked(False)
            self.assertTrue(dlg.titlebar_hint.isHidden())
            dlg.titlebar_box.setChecked(True)
            return 0

        with mock.patch.object(SettingsDialog, "exec", fake_exec):
            w.edit_settings()
        self.assertTrue(w._frame.active)
        self.assertTrue(storage.load(self.path).custom_titlebar)

    def test_option_is_stored_locally_only(self):
        w = self._window()
        self.addCleanup(w.close)
        w.set_custom_titlebar(True)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertIs(data["custom_titlebar"], True)
        self.assertEqual(w.cfg.connections[0].name, "web")  # die Verbindungen bleiben unberührt


if __name__ == "__main__":
    unittest.main()
