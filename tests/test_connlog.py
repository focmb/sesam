"""Protokoll je Verbindung: Pfad, Rotation, Stufen, ssh -v und die Ausgabe von run_ssh."""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

from sesam import connect_cli, connlog
from sesam.models import Config, Connection


class PathAndLevelTests(unittest.TestCase):
    def test_path_is_safe_and_unique_per_connection(self):
        conn = Connection("Kunde A / Prod: db", "h")
        path = connlog.log_path(conn)
        self.assertEqual(path.parent.name, "logs")
        self.assertRegex(path.name, r"^Kunde_A_Prod_db-[0-9a-f]{8}\.log$")
        self.assertNotEqual(path, connlog.log_path(Connection("Kunde A / Prod: db", "h")))

    def test_empty_name_falls_back_to_host(self):
        self.assertTrue(connlog.log_path(Connection("", "10.0.0.5")).name.startswith("10.0.0.5-"))

    def test_open_for_respects_the_level(self):
        self.assertIsNone(connlog.open_for(Connection("n", "h")))
        with mock.patch.object(connlog, "log_dir", return_value=Path(tempfile.gettempdir()) / "sesam-test-logs"):
            self.assertIsNotNone(connlog.open_for(Connection("n", "h", log="normal")))
            self.assertIsNotNone(connlog.open_for(Connection("n", "h", log="verbose")))

    def test_unknown_level_in_the_config_means_off(self):
        self.assertEqual(Connection.from_dict({"name": "n", "host": "h", "log": "alles"}).log, "")
        self.assertEqual(Connection.from_dict({"name": "n", "host": "h", "log": "verbose"}).log, "verbose")
        self.assertEqual(Connection.from_dict({"name": "n", "host": "h"}).log, "")


class FindLogsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.object(connlog, "log_dir", return_value=Path(tmp.name))
        patch.start()
        self.addCleanup(patch.stop)
        self.dir = Path(tmp.name)

    def test_no_logs(self):
        conn = Connection("n", "h")
        self.assertEqual(connlog.existing_logs(conn), [])
        self.assertIsNone(connlog.latest_log(conn))

    def test_logs_are_found_by_id_even_after_a_rename(self):
        conn = Connection("Alt", "h")
        old_path = connlog.log_path(conn)
        connlog.ConnLog(old_path).line("alt")
        os.utime(old_path, (1_000_000_000, 1_000_000_000))  # eindeutig älter: schnelle Schreibvorgänge bekommen sonst oft denselben Zeitstempel
        conn.name = "Neu"
        connlog.ConnLog(connlog.log_path(conn)).line("neu")
        other = Connection("Andere", "h")
        connlog.ConnLog(connlog.log_path(other)).line("fremd")
        found = connlog.existing_logs(conn)
        self.assertEqual(len(found), 2)
        self.assertTrue(all(conn.id[:8] in p.name for p in found))
        self.assertEqual(connlog.latest_log(conn), connlog.log_path(conn))  # die zuletzt beschriebene Datei

    def test_rotated_file_is_listed_but_never_opened(self):
        conn = Connection("n", "h")
        rotated = connlog.log_path(conn).with_name(connlog.log_path(conn).name + ".1")
        rotated.write_text("alt", encoding="utf-8")
        self.assertEqual(connlog.existing_logs(conn), [rotated])
        self.assertIsNone(connlog.latest_log(conn))


class FileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "logs" / "x.log"

    def test_lines_are_appended_with_a_timestamp(self):
        log = connlog.ConnLog(self.path)
        log.line("eins")
        log.line("zwei\n")
        lines = self.path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        self.assertRegex(lines[0], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d  eins$")
        self.assertTrue(lines[1].endswith("  zwei"))

    def test_finish_writes_exit_code(self):
        log = connlog.ConnLog(self.path)
        log.finish(255)
        self.assertIn("Exit-Code 255", self.path.read_text(encoding="utf-8"))

    def test_big_file_is_rotated_once(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("x" * (connlog.MAX_BYTES + 1), encoding="utf-8")
        connlog.ConnLog(self.path).line("neu")
        self.assertTrue(self.path.with_name("x.log.1").exists())
        self.assertEqual(len(self.path.read_text(encoding="utf-8").splitlines()), 1)

    def test_unwritable_location_does_not_raise(self):
        blocker = self.path.parent.parent / "datei"
        blocker.parent.mkdir(parents=True, exist_ok=True)
        blocker.write_text("ist eine Datei", encoding="utf-8")
        log = connlog.ConnLog(blocker / "x.log")  # „Ordner“ ist eine Datei: Anlegen und Schreiben schlagen fehl
        log.line("geht ins Leere")  # darf die Verbindung nie stören
        log.finish(0)


class RunSshLoggingTests(unittest.TestCase):
    PROG = ("import sys; sys.stderr.write('debug1: Reading configuration\\nWarning: etwas\\n"
            "debug2: noch ein Detail\\nssh: connect to host h port 22: Connection timed out\\n'); sys.exit(255)")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = connlog.ConnLog(Path(tmp.name) / "x.log")

    def run_ssh(self, hide_debug):
        err = io.StringIO()
        with redirect_stderr(err):
            code, captured = connect_cli.run_ssh([sys.executable, "-c", self.PROG], {}, self.log, hide_debug)
        return code, captured, err.getvalue(), self.log.path.read_text(encoding="utf-8")

    def test_normal_level_shows_everything_and_logs_it(self):
        code, captured, shown, logged = self.run_ssh(False)
        self.assertEqual(code, 255)
        for text in ("debug1: Reading configuration", "Warning: etwas", "Connection timed out"):
            self.assertIn(text, shown)
            self.assertIn(text, logged)
        self.assertIn("Connection timed out", captured)

    def test_verbose_level_keeps_debug_lines_out_of_the_terminal_and_the_capture(self):
        code, captured, shown, logged = self.run_ssh(True)
        self.assertEqual(code, 255)
        self.assertNotIn("debug", shown)
        self.assertNotIn("debug", captured)  # sonst könnte die Host-Key-Meldung am Capture-Limit scheitern
        self.assertIn("debug1: Reading configuration", logged)
        self.assertIn("debug2: noch ein Detail", logged)
        self.assertIn("Warning: etwas", shown)
        self.assertIn("Connection timed out", captured)

    def test_last_line_without_newline_is_not_lost(self):
        prog = "import sys; sys.stderr.write('ohne Zeilenende')"
        err = io.StringIO()
        with redirect_stderr(err):
            connect_cli.run_ssh([sys.executable, "-c", prog], {}, self.log, False)
        self.assertIn("ohne Zeilenende", err.getvalue())
        self.assertIn("ohne Zeilenende", self.log.path.read_text(encoding="utf-8"))


class RunWithLogTests(unittest.TestCase):
    def setUp(self):
        self.conn = Connection("Server", "10.0.0.5", user="u", log="normal")
        self.cfg = Config(connections=[self.conn])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for target in (mock.patch.object(connect_cli.storage, "load", return_value=self.cfg),
                       mock.patch.object(connlog, "log_dir", return_value=self.dir),
                       mock.patch.object(connect_cli, "run_ssh"),
                       mock.patch("builtins.input", return_value="")):
            mocked = target.start()
            self.addCleanup(target.stop)
            if getattr(target, "attribute", "") == "run_ssh":
                self.run_ssh = mocked
        self.run_ssh.return_value = (0, "")

    def text(self):
        return connlog.log_path(self.conn).read_text(encoding="utf-8") if connlog.log_path(self.conn).exists() else ""

    def wrapper(self):
        with redirect_stderr(io.StringIO()):
            return connect_cli.run(self.conn.id)

    def test_off_writes_nothing(self):
        self.conn.log = ""
        self.assertEqual(self.wrapper(), 0)
        self.assertEqual(list(self.dir.iterdir()), [])
        self.assertEqual(self.run_ssh.call_args.kwargs, {"log": None, "hide_debug": False})

    def test_normal_logs_start_and_end_without_v(self):
        self.run_ssh.return_value = (3, "")
        self.assertEqual(self.wrapper(), 3)
        text = self.text()
        self.assertIn("Start: ssh", text)
        self.assertIn("u@10.0.0.5", text)
        self.assertIn("Exit-Code 3", text)
        self.assertNotIn("-v", self.run_ssh.call_args.args[0])
        self.assertFalse(self.run_ssh.call_args.kwargs["hide_debug"])

    def test_verbose_adds_v_right_after_ssh(self):
        self.conn.log = "verbose"
        self.wrapper()
        args = self.run_ssh.call_args.args[0]
        self.assertEqual(args[:2], ["ssh", "-v"])
        self.assertTrue(self.run_ssh.call_args.kwargs["hide_debug"])
        self.assertIn("Start: ssh -v", self.text())

    def test_error_before_ssh_is_logged(self):
        self.cfg.connections.clear()
        self.cfg.connections.append(Connection("Server", "-oProxyCommand=x", id=self.conn.id, log="normal"))
        self.conn = self.cfg.connections[0]
        self.assertEqual(self.wrapper(), 1)
        self.assertIn("Fehler:", self.text())

    def test_password_is_never_in_the_log(self):
        self.conn.use_password = True
        with mock.patch.object(connect_cli.passwords, "get_password", return_value="geheim123"), \
                mock.patch.object(connect_cli, "ensure_known_hosts", return_value=True):
            self.wrapper()
        self.assertNotIn("geheim123", self.text())
        self.assertIn("Start:", self.text())


if __name__ == "__main__":
    unittest.main()
