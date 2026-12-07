"""Verbindungsliste links bleibt sichtbar; rechts Sitzungen oder (ohne Sitzung) die zuletzt verwendeten Verbindungen."""
import json
import time
import unittest

from gui_base import GuiTestCase

from sesam import storage
from sesam.models import Config, Connection


class StorageTests(unittest.TestCase):
    def test_invalid_list_width_is_ignored(self):
        for bad in ("x", None, True, 10, 999999, [300], {"a": 1}):
            self.assertEqual(storage._from_data({"list_width": bad}).list_width, 0, bad)
        self.assertEqual(storage._from_data({"list_width": 480.0}).list_width, 480)
        self.assertEqual(storage._from_data({}).list_width, 0)

    def test_roundtrip(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.json"
            storage.save(Config(list_width=512), path)
            self.assertEqual(storage.load(path).list_width, 512)
            self.assertIn("list_width", json.loads(path.read_text()))


class LayoutTests(GuiTestCase):
    def open(self, connections, recent=None, **kw):
        storage.save(Config(connections=connections, recent=recent or {}, **kw), self.path)
        w = self._window()
        self.addCleanup(w.close)
        return w

    def test_list_is_left_of_the_terminal_area(self):
        w = self.open([Connection("a", "h")])
        self.assertIs(w.splitter.widget(1), w.stack)
        self.assertTrue(w.tree.isVisible())
        self.assertEqual(w.tabs.count(), 0)  # in den Reitern stehen nur Sitzungen
        self.assertIs(w.stack.currentWidget(), w.start_page)

    def test_saved_width_is_restored_and_saved_on_close(self):
        w = self.open([Connection("a", "h")], list_width=450)
        self.assertEqual(w.splitter.sizes()[0], 450)
        w.splitter.setSizes([380, 620])
        self.app.processEvents()
        w.close()
        self.assertEqual(storage.load(self.path).list_width, w.splitter.sizes()[0])

    def test_start_page_shows_the_ten_latest_connections_newest_first(self):
        now = time.time()
        conns = [Connection(f"srv{i:02d}", f"h{i}") for i in range(14)]
        recent = {c.id: now - 100 * i for i, c in enumerate(conns)}
        recent["gelöscht"] = now  # unbekannte IDs werden übersprungen
        w = self.open(conns, recent)
        names = [w.start_list.item(i).text().splitlines()[0] for i in range(w.start_list.count())]
        self.assertEqual(names, [f"srv{i:02d}" for i in range(10)])

    def test_start_page_hint_without_history(self):
        w = self.open([Connection("a", "h")])
        self.assertEqual(w.start_list.count(), 0)
        self.assertFalse(w.start_hint.isHidden())

    def test_activating_an_entry_opens_that_connection(self):
        from unittest import mock

        conn = Connection("a", "h")
        w = self.open([conn], {conn.id: time.time()})
        with mock.patch.object(w, "_open_connection") as opened, mock.patch("sesam.launcher.is_open", return_value=False):
            w._start_item_activated(w.start_list.item(0))
        opened.assert_called_once()
        self.assertEqual(opened.call_args.args[0].id, conn.id)

    def test_start_page_badge_shows_the_short_operating_system(self):
        from sesam.gui import os_badge

        known = Connection("a", "h", os_info="Debian GNU/Linux 12 (bookworm)")
        unknown = Connection("b", "h2")
        now = time.time()
        w = self.open([known, unknown], {known.id: now, unknown.id: now - 10})
        self.assertEqual(w.start_list.item(0).data(os_badge.OS_ROLE), "Debian 12")
        self.assertIn("Debian GNU/Linux 12 (bookworm)", w.start_list.item(0).toolTip())
        self.assertEqual(w.start_list.item(1).data(os_badge.OS_ROLE), "")

    def test_start_page_favorites_section_above_the_recent_ones_without_duplicates(self):
        now = time.time()
        fav = Connection("fav", "f", favorite=True)
        other = Connection("other", "o")
        w = self.open([fav, other], {fav.id: now - 500, other.id: now - 100})
        texts = lambda lst: [lst.item(i).text().splitlines()[0] for i in range(lst.count())]  # noqa: E731
        self.assertEqual(texts(w.start_favs_list), ["fav"])
        self.assertEqual(texts(w.start_list), ["other"])  # der Favorit steht nicht doppelt
        self.assertFalse(w.start_favs_list.isHidden())
        self.assertFalse(w.start_favs_title.isHidden())

    def test_start_page_favorites_without_history_and_only_favorites(self):
        fav = Connection("fav", "f", favorite=True)
        w = self.open([fav, Connection("x", "x")])
        self.assertEqual(w.start_favs_list.count(), 1)  # auch ohne Verlauf
        self.assertEqual(w.start_favs_list.item(0).text(), "fav\nf")  # ohne „vor …“, weil nie benutzt
        self.assertTrue(w.start_list.isHidden())
        self.assertTrue(w.start_title.isHidden())  # kein leerer Titel
        self.assertTrue(w.start_hint.isHidden())

    def test_start_page_favorites_can_be_switched_off(self):
        now = time.time()
        fav = Connection("fav", "f", favorite=True)
        w = self.open([fav], {fav.id: now}, favorites=False)
        self.assertTrue(w.start_favs_list.isHidden())
        self.assertEqual(w.start_favs_list.count(), 0)
        self.assertEqual(w.start_list.count(), 1)  # dann steht er wie jede andere Verbindung unter „Zuletzt verwendet“

    def test_start_page_tiles_carry_color_and_buttons(self):
        from sesam.gui import start_tiles

        plain = Connection("plain", "p", color="red")
        direct = Connection("tv", "t", remote="vnc", remote_mode="direct")
        now = time.time()
        w = self.open([plain, direct], {plain.id: now, direct.id: now - 5})
        item = w.start_list.item(0)
        self.assertTrue(item.data(start_tiles.COLOR_ROLE).startswith("#"))
        self.assertTrue(item.data(start_tiles.BUTTONS_ROLE))
        self.assertFalse(w.start_list.item(1).data(start_tiles.BUTTONS_ROLE))  # reines VNC-Ziel: kein Terminal, kein SFTP

    def test_start_page_quick_buttons(self):
        from unittest import mock

        conn = Connection("a", "h")
        w = self.open([conn], {conn.id: time.time()})
        with mock.patch.object(w, "_open_files") as files, mock.patch.object(w, "_connect") as connect:
            w._start_tile_action("sftp", conn.id)
            w._start_tile_action("terminal", conn.id)
            w._start_tile_action("terminal", "gelöscht")  # unbekannte ID: nichts tun
        files.assert_called_once()
        self.assertEqual(files.call_args.args[0].id, conn.id)
        connect.assert_called_once()
        self.assertTrue(connect.call_args.kwargs["new"])  # eine weitere Sitzung, auch wenn schon eine offen ist

    def test_start_list_hit_testing_and_action_signal(self):
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QMouseEvent

        conn = Connection("a", "h")
        w = self.open([conn], {conn.id: time.time()})
        w.resize(1100, 700)
        w.show()
        self.app.processEvents()
        lst = w.start_list
        item = lst.item(0)
        rect = lst.visualItemRect(item)
        self.assertIsNone(lst._hit(rect.center()))  # ohne Überfahren keine Knöpfe
        lst.hover_row = 0
        boxes = dict(lst.itemDelegate().button_rects(rect, "", lst.font()))
        self.assertEqual(list(boxes), ["terminal", "sftp"])
        got = []
        lst.action.connect(lambda action, cid: got.append((action, cid)))
        point = boxes["sftp"].center().toPoint()
        for kind in (QMouseEvent.Type.MouseButtonPress, QMouseEvent.Type.MouseButtonRelease):
            lst.viewport().update()
            event = QMouseEvent(kind, QPointF(point), QPointF(lst.viewport().mapToGlobal(point)), Qt.MouseButton.LeftButton,
                                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            (lst.mousePressEvent if kind == QMouseEvent.Type.MouseButtonPress else lst.mouseReleaseEvent)(event)
        self.assertEqual(got, [("sftp", conn.id)])

    def test_tree_shows_os_as_badge_with_full_text_in_the_tooltip(self):
        from sesam.gui import os_badge

        conn = Connection("a", "h", os_info="Debian GNU/Linux 12 (bookworm)")
        w = self.open([conn])
        self.assertIsInstance(w.tree.itemDelegateForColumn(w.COLUMN_INDEX["os"]), os_badge.OsColumnDelegate)
        item = w._find_item(conn.id)
        self.assertEqual(item.text(w.COLUMN_INDEX["os"]), "Debian GNU/Linux 12 (bookworm)")  # Sortierung und Suche bleiben beim Volltext
        self.assertIn("bookworm", item.toolTip(w.COLUMN_INDEX["os"]))

    def test_touch_updates_the_start_page(self):
        a, b = Connection("a", "h"), Connection("b", "h2")
        w = self.open([a, b], {a.id: time.time() - 500})
        self.assertEqual(w.start_list.count(), 1)
        w._touch(b)
        self.assertEqual([w.start_list.item(i).text().splitlines()[0] for i in range(w.start_list.count())], ["b", "a"])


if __name__ == "__main__":
    unittest.main()
