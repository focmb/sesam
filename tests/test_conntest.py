"""Verbindungstest (Login, Zugang, sudo) und der Knopf im Bearbeiten-Dialog."""
import unittest
from unittest import mock

from gui_base import GuiTestCase

from sesam import conntest, passwords, sftp
from sesam.models import Config, Connection


class FakeChannel:
    def __init__(self, status=0, ready=True):
        self.status, self.ready, self.write_closed = status, ready, False

    def exit_status_ready(self):
        return self.ready

    def recv_exit_status(self):
        return self.status

    def shutdown_write(self):
        self.write_closed = True


class FakeStdin:
    def __init__(self, channel):
        self.channel, self.written = channel, ""

    def write(self, text):
        self.written += text

    def flush(self):
        pass


class FakeOut:
    def __init__(self, channel):
        self.channel = channel


class FakeErr:
    def __init__(self, text):
        self._text = text

    def read(self):
        return self._text.encode()


class FakeClient:
    def __init__(self, status=0, stderr="", ready=True):
        self.status, self.stderr, self.ready = status, stderr, ready
        self.commands, self.stdin, self.closed = [], None, False

    def exec_command(self, command, timeout=None):
        self.commands.append(command)
        channel = FakeChannel(self.status, self.ready)
        self.stdin = FakeStdin(channel)
        return self.stdin, FakeOut(channel), FakeErr(self.stderr)

    def close(self):
        self.closed = True


def run(conn, client=None, password=None, cfg=None, raises=None):
    client = client or FakeClient()
    cfg = cfg or Config(connections=[conn])

    def fake_open(cfg_, conn_, **kw):
        if raises is not None:
            raise raises
        return client, conn_

    with mock.patch.object(sftp, "open_client", fake_open), \
            mock.patch.object(passwords, "get_password", lambda _i: None):
        return conntest.run(cfg, conn, password=password), client


def states(steps):
    return [(s.key, s.state) for s in steps]


class SudoCommandTests(unittest.TestCase):
    def test_commands(self):
        conn = Connection("a", "h", sudo_mode="login")
        self.assertEqual(conntest.sudo_command(conn, True), "sudo -S -p '' -v")
        self.assertEqual(conntest.sudo_command(conn, False), "sudo -n -v")
        conn.sudo_user = "postgres"
        self.assertEqual(conntest.sudo_command(conn, False), "sudo -n -u postgres -v")
        conn.sudo_user = "x; reboot"  # nie als Shell-Text auswerten
        self.assertEqual(conntest.sudo_command(conn, True), "sudo -S -p '' -u 'x; reboot' -v")


class RunTests(unittest.TestCase):
    def test_login_and_key(self):
        steps, client = run(Connection("a", "h", identity_file="/home/u/.ssh/id_ed25519"))
        self.assertEqual(states(steps), [("login", "ok"), ("auth", "ok")])
        self.assertIn("id_ed25519", steps[1].text)
        self.assertTrue(client.closed)
        self.assertEqual(client.commands, [])  # ohne sudo wird nichts auf dem Host ausgeführt

    def test_auth_texts(self):
        self.assertIn("Passwort", run(Connection("a", "h"), password="geheim")[0][1].text)
        self.assertIn("Agent", run(Connection("a", "h"))[0][1].text)
        both = run(Connection("a", "h", identity_file="/k/id_rsa"), password="x")[0][1].text
        self.assertIn("id_rsa", both)
        self.assertIn("Passwort", both)

    def test_sudo_with_password_sends_it_on_stdin_not_in_the_command(self):
        conn = Connection("a", "h", sudo_mode="login", sudo_user="postgres")
        steps, client = run(conn, password="geheim")
        self.assertEqual(states(steps), [("login", "ok"), ("auth", "ok"), ("sudo", "ok")])
        self.assertEqual(client.commands, ["sudo -S -p '' -u postgres -v"])
        self.assertNotIn("geheim", client.commands[0])
        self.assertEqual(client.stdin.written, "geheim\n")
        self.assertTrue(client.stdin.channel.write_closed)
        self.assertIn("postgres", steps[2].text)

    def test_sudo_uses_the_stored_password(self):
        conn = Connection("a", "h", sudo_mode="login", use_password=True)
        client = FakeClient()
        with mock.patch.object(sftp, "open_client", lambda *a, **k: (client, conn)), \
                mock.patch.object(passwords, "get_password", lambda _i: "gespeichert"):
            steps = conntest.run(Config(connections=[conn]), conn)
        self.assertEqual(client.stdin.written, "gespeichert\n")
        self.assertEqual(states(steps)[-1], ("sudo", "ok"))

    def test_sudo_without_password_asks_for_none(self):
        conn = Connection("a", "h", sudo_mode="login")
        steps, client = run(conn, FakeClient(1, "sudo: a password is required\n"))
        self.assertEqual(client.commands, ["sudo -n -v"])
        self.assertEqual(states(steps)[-1], ("sudo", "warn"))  # kein Fehler: das Terminal fragt später

    def test_sudo_refused_and_missing(self):
        conn = Connection("a", "h", sudo_mode="login")
        steps, _ = run(conn, FakeClient(1, "sudo: sorry, user x is not in the sudoers file\n"), password="p")
        self.assertEqual(states(steps)[-1], ("sudo", "fail"))
        self.assertIn("sudoers", steps[-1].text)
        steps, _ = run(conn, FakeClient(127, "sh: 1: sudo: not found\n"), password="p")
        self.assertEqual(states(steps)[-1], ("sudo", "fail"))
        self.assertIn("nicht installiert", steps[-1].text)

    def test_sudo_timeout(self):
        conn = Connection("a", "h", sudo_mode="login")
        with mock.patch.object(conntest, "EXEC_TIMEOUT", 0.1):
            steps, _ = run(conn, FakeClient(0, ready=False), password="p")
        self.assertEqual(states(steps)[-1], ("sudo", "fail"))

    def test_sudo_is_not_tested_when_switched_off(self):
        steps, client = run(Connection("a", "h"))
        self.assertEqual(client.commands, [])
        self.assertNotIn("sudo", [s.key for s in steps])

    def test_failures_are_steps_not_exceptions(self):
        conn = Connection("a", "h")
        steps, _ = run(conn, raises=sftp.SftpAuthError("Anmeldung abgelehnt"))
        self.assertEqual(states(steps), [("login", "fail")])
        self.assertIn("abgelehnt", steps[0].text)
        steps, _ = run(conn, raises=sftp.SftpUnknownHostKey("x"))
        self.assertEqual(states(steps), [("login", "warn")])
        self.assertIn("Terminal", steps[0].text)
        steps, _ = run(conn, raises=ValueError("kaputt"))
        self.assertEqual(states(steps), [("login", "fail")])

    def test_unknown_host_keys_are_never_accepted(self):
        conn = Connection("a", "h")
        seen = {}

        def fake_open(cfg, conn_, **kw):
            seen.update(kw)
            return FakeClient(), conn_

        with mock.patch.object(sftp, "open_client", fake_open):
            conntest.run(Config(connections=[conn]), conn)
        self.assertTrue(seen["strict_host_keys"])


class DialogTests(GuiTestCase):
    def dialog(self, conn=None):
        from sesam.gui.connection_dialog import ConnectionDialog

        conn = conn or Connection("web", "h.example.com", user="admin")
        dlg = ConnectionDialog(Config(connections=[conn]), conn)
        self.addCleanup(dlg.close)
        return dlg, conn

    def test_snapshot_uses_the_unsaved_entries_and_leaves_the_connection_alone(self):
        dlg, conn = self.dialog()
        dlg.host.setText("neu.example.com")
        dlg.user.setText("root")
        dlg.port.setValue(2222)
        dlg.password.setText("tippfehler")
        dlg.sudo_mode.setCurrentIndex(dlg.sudo_mode.findData("login"))
        snap, password = dlg._test_snapshot()
        self.assertEqual((snap.host, snap.user, snap.port, snap.sudo_mode), ("neu.example.com", "root", 2222, "login"))
        self.assertEqual(password, "tippfehler")
        self.assertEqual((conn.host, conn.user, conn.port, conn.sudo_mode), ("h.example.com", "admin", 22, ""))

    def test_clearing_the_stored_password_switches_it_off_for_the_test(self):
        dlg, conn = self.dialog(Connection("web", "h", use_password=True))
        self.assertIsNone(dlg._test_snapshot()[1])
        dlg.clear_password.setChecked(True)
        self.assertEqual(dlg._test_snapshot()[1], "")

    def test_button_runs_the_test_in_the_background_and_shows_the_steps(self):
        import time

        from PySide6.QtWidgets import QApplication

        dlg, _ = self.dialog()
        calls = []

        def fake_run(cfg, conn, password=None, **kw):
            calls.append((conn.host, password))
            return [conntest.Step("login", conntest.OK, "Verbunden in 5 ms"), conntest.Step("sudo", conntest.WARN, "Hinweis <b>x</b>")]

        with mock.patch.object(conntest, "run", fake_run):
            dlg.password.setText("pw")
            dlg._run_test()
            self.assertFalse(dlg.test_button.isEnabled())  # während des Tests gesperrt
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and not dlg.test_button.isEnabled():
                QApplication.processEvents()
                time.sleep(0.01)
        self.assertEqual(calls, [("h.example.com", "pw")])
        self.assertTrue(dlg.test_button.isEnabled())
        self.assertFalse(dlg.test_box.isHidden())
        self.assertEqual([s.key for s in dlg.test_steps], ["login", "sudo"])
        self.assertEqual(dlg.test_box.layout().count(), 2)

    def test_empty_host_is_reported_without_connecting(self):
        dlg, _ = self.dialog()
        dlg.host.setText("")
        with mock.patch.object(conntest, "run", side_effect=AssertionError("kein Test ohne Host")):
            dlg._run_test()
        self.assertEqual(dlg.test_steps[0].state, conntest.FAIL)
        self.assertTrue(dlg.test_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
