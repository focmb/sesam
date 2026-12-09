"""Tests für den Reiter „WireGuard-Clients“ (Ansicht und Hauptfenster); die Abfrage selbst ist durch eine Antwort ersetzt."""
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))

from gui_base import GuiTestCase

from sesam import storage, wgserver
from sesam.models import Config, Connection
from sesam.wireguard import CONNECTED, OFF, STALE

NOW = 1_800_000_000


def snapshot(two_interfaces=False):
    peers = [
        wgserver.Peer("wg0", "KEYA=", "laptop-anna", "84.12.40.7:51234", "10.8.0.2/32", 12, 1200, 310),
        wgserver.Peer("wg0", "KEYB=", "", "", "10.8.0.7/32", None, 0, 0),
        wgserver.Peer("wg0", "KEYC=", "tablet-carla", "46.223.8.9:38120", "10.8.0.5/32", 840, 4, 1),
    ]
    interfaces = [wgserver.Interface("wg0", 51820, "PUB=")]
    if two_interfaces:
        interfaces.append(wgserver.Interface("wg1", 51821, "PUB1="))
    return wgserver.Snapshot(interfaces, peers)


class WgViewCase(GuiTestCase):
    def setUp(self):
        super().setUp()
        self.conn = Connection(name="vpn", host="vpn.example.org", wg_server=True)
        self.cfg = Config(connections=[self.conn])
        storage.save(self.cfg, self.path)
        self.answer = (snapshot(), None)
        patcher = mock.patch.object(wgserver, "list_peers", self._fake_list)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _fake_list(self, cfg, conn, password=None, known_hosts=None, timeout=10.0):
        value, exc = self.answer
        if exc is not None:
            raise exc
        return value

    def wait(self, condition, timeout=8.0):
        deadline = time.monotonic() + timeout
        while not condition() and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertTrue(condition(), "Bedingung wurde nicht rechtzeitig erfüllt")


class ViewTests(WgViewCase):
    def make(self):
        from sesam.gui.wg_server_view import WgServerView

        view = WgServerView(self.cfg, self.conn.id)
        self.addCleanup(view.stop)
        self.addCleanup(view.deleteLater)
        return view

    def test_shows_clients_with_states_and_summary(self):
        view = self.make()
        self.wait(lambda: view.tree.topLevelItemCount() == 3)
        rows = {view.tree.topLevelItem(i).peer.public_key: view.tree.topLevelItem(i) for i in range(3)}
        self.assertEqual([rows[k].peer.state for k in ("KEYA=", "KEYB=", "KEYC=")], [CONNECTED, OFF, STALE])
        self.assertEqual(rows["KEYA="].text(0), "laptop-anna")
        self.assertEqual(rows["KEYB="].text(0), "KEYB=")  # ohne Namen: Schlüssel
        self.assertEqual(rows["KEYB="].text(3), "–")
        self.assertEqual(rows["KEYB="].text(4), "nie")
        self.assertIn("1 von 3", view.summary.text())
        self.assertIn("51820", view.summary.text())
        self.assertTrue(view.tree.isColumnHidden(1))  # eine Schnittstelle: keine Spalte dafür
        self.assertFalse(view.hint.isVisible())

    def test_interface_column_for_several_interfaces(self):
        self.answer = (snapshot(two_interfaces=True), None)
        view = self.make()
        self.wait(lambda: view.tree.topLevelItemCount() == 3)
        self.assertFalse(view.tree.isColumnHidden(1))
        self.assertNotIn("Port", view.summary.text())

    def test_filter_hides_rows(self):
        view = self.make()
        self.wait(lambda: view.tree.topLevelItemCount() == 3)
        view.filter.setText("carla")
        self.assertEqual(view.visible_names(), ["tablet-carla"])
        view.filter.setText("10.8.0.7")
        self.assertEqual(view.visible_names(), ["KEYB="])
        view.filter.setText("")
        self.assertEqual(len(view.visible_names()), 3)

    def test_sorts_handshake_by_age_not_text(self):
        from PySide6.QtCore import Qt

        view = self.make()
        self.wait(lambda: view.tree.topLevelItemCount() == 3)
        view.tree.sortByColumn(4, Qt.SortOrder.AscendingOrder)
        order = [view.tree.topLevelItem(i).peer.public_key for i in range(3)]
        self.assertEqual(order, ["KEYA=", "KEYC=", "KEYB="])  # 12 s, 14 min, nie

    def test_error_is_shown_and_cleared_on_next_success(self):
        self.answer = (None, wgserver.WgServerError("sudo verlangt ein Passwort"))
        view = self.make()
        self.wait(lambda: view.hint.isVisible() or view.error)
        self.assertIn("sudo verlangt", view.hint.text())
        self.answer = (snapshot(), None)
        view.refresh()
        self.wait(lambda: view.tree.topLevelItemCount() == 3)
        self.assertFalse(view.hint.isVisible())
        self.assertEqual(view.error, "")

    def test_stopped_view_does_not_query(self):
        calls = []
        self.answer = (snapshot(), None)
        view = self.make()
        self.wait(lambda: view.tree.topLevelItemCount() == 3)
        view.stop()
        with mock.patch.object(wgserver, "list_peers", lambda *a, **k: calls.append(1)):
            view.refresh()
            self.app.processEvents()
        self.assertEqual(calls, [])


class WindowTests(WgViewCase):
    def setUp(self):
        super().setUp()
        self.plain = Connection(name="Ohne", host="example.org")
        self.cfg.connections.append(self.plain)
        storage.save(self.cfg, self.path)
        self.w = self._window()
        self.addCleanup(self.w.close)

    def select(self, name):
        for i in range(self.w.tree.topLevelItemCount()):
            item = self.w.tree.topLevelItem(i)
            if item.text(0) == name:
                self.w.tree.setCurrentItem(item)
                return
        self.fail(name)

    def test_open_adds_one_tab_per_server_and_shows_it(self):
        self.select("vpn")
        self.w.open_wg_clients()
        self.assertEqual(self.w.tabs.count(), 1)
        self.assertIs(self.w.stack.currentWidget(), self.w.tabs)
        self.assertIn("vpn", self.w.tabs.tabText(0))
        self.w.open_wg_clients()  # derselbe Server: kein zweiter Reiter
        self.assertEqual(self.w.tabs.count(), 1)

    def test_only_wireguard_servers_open_a_tab(self):
        self.select("Ohne")
        self.w.open_wg_clients()
        self.assertEqual(self.w.tabs.count(), 0)

    def test_closing_the_tab_returns_to_start_page(self):
        self.select("vpn")
        self.w.open_wg_clients()
        self.w._close_terminal_tab(0)
        self.assertEqual(self.w.tabs.count(), 0)
        self.assertIs(self.w.stack.currentWidget(), self.w.start_page)
        self.assertEqual(self.w._wg_views, {})

    def test_tab_closes_when_the_flag_is_removed_and_follows_renames(self):
        self.select("vpn")
        self.w.open_wg_clients()
        self.w.cfg.connection_by_id(self.conn.id).name = "vpn-neu"
        self.w._sync_wg_tabs()
        self.assertIn("vpn-neu", self.w.tabs.tabText(0))
        self.w.cfg.connection_by_id(self.conn.id).wg_server = False
        self.w._sync_wg_tabs()
        self.assertEqual(self.w.tabs.count(), 0)

    def test_context_menu_entry_only_for_wireguard_servers(self):
        shown = []
        with mock.patch.object(self.w, "_popup", lambda menu, pos: shown.append([a.text() for a in menu.actions()])):
            for name in ("vpn", "Ohne"):
                self.select(name)
                self.w._context_menu(self.w.tree.visualItemRect(self.w.tree.currentItem()).center())
        self.assertIn("WireGuard-Clients anzeigen", shown[0])
        self.assertNotIn("WireGuard-Clients anzeigen", shown[1])


if __name__ == "__main__":
    unittest.main()
