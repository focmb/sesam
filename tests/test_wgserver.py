"""Tests für die WireGuard-Server-Anzeige: Ausgabe lesen, Namen aus der Konfiguration, Befehl, Abfrage per SSH (ohne echten Server)."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))

from sesam import wgserver
from sesam.models import Config, Connection
from sesam.wireguard import CONNECTED, OFF, STALE

KEY_A = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
KEY_B = "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB="
KEY_C = "CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC="
NOW = 1_800_000_000

OUTPUT = (
    f"T\t{NOW}\n"
    "I\twg0\tSERVERPUB=\t51820\n"
    f"P\twg0\t{KEY_A}\t84.12.40.7:51234\t10.8.0.2/32\t{NOW - 12}\t1200\t310\n"
    f"P\twg0\t{KEY_B}\t(none)\t10.8.0.7/32,192.168.7.0/24\t0\t0\t0\n"
    f"P\twg0\t{KEY_C}\t46.223.8.9:38120\t10.8.0.5/32\t{NOW - 840}\t4\t1\n"
    f"{wgserver.CONF_MARKER}\n"
    "#FILE wg0\n"
    "[Interface]\nAddress = 10.8.0.1/24\nListenPort = 51820\n\n"
    f"### begin laptop-anna ###\n[Peer]\nPublicKey = {KEY_A}\nAllowedIPs = 10.8.0.2/32\n### end laptop-anna ###\n\n"
    f"# Client: tablet-carla\n[Peer]\nPublicKey = {KEY_C}\nAllowedIPs = 10.8.0.5/32\n"
)


class ParseTests(unittest.TestCase):
    def test_peers_states_and_values(self):
        snap = wgserver.parse_output(OUTPUT)
        self.assertEqual([(i.name, i.port) for i in snap.interfaces], [("wg0", 51820)])
        a, b, c = snap.peers
        self.assertEqual((a.name, a.state, a.handshake_age, a.endpoint, a.rx, a.tx), ("laptop-anna", CONNECTED, 12, "84.12.40.7:51234", 1200, 310))
        self.assertEqual((b.state, b.endpoint, b.handshake_age), (OFF, "", None))  # nie verbunden
        self.assertEqual(b.allowed_ips, "10.8.0.7/32, 192.168.7.0/24")
        self.assertEqual((c.name, c.state), ("tablet-carla", STALE))
        self.assertEqual(snap.online, 1)

    def test_unnamed_peer_shows_short_key(self):
        b = wgserver.parse_output(OUTPUT).peers[1]
        self.assertEqual(b.name, "")
        self.assertEqual(b.display_name, "BBBBBBBB…")

    def test_junk_and_empty(self):
        self.assertEqual(wgserver.parse_output("").peers, [])
        snap = wgserver.parse_output(f"T\t{NOW}\nkaputt\nP\twg0\tK\tx\ty\tabc\t1\t2\nP\tzu\tkurz\n")
        self.assertEqual(snap.peers, [])

    def test_age_is_never_negative(self):
        snap = wgserver.parse_output(f"T\t{NOW}\nP\twg0\tK=\t1.2.3.4:5\t10.0.0.2/32\t{NOW + 30}\t0\t0\n")
        self.assertEqual(snap.peers[0].handshake_age, 0)

    def test_several_interfaces(self):
        text = f"T\t{NOW}\nI\twg0\tP0=\t51820\nI\twg1\tP1=\t51821\nP\twg1\tK=\t(none)\t10.9.0.2/32\t0\t0\t0\n"
        snap = wgserver.parse_output(text)
        self.assertEqual([i.name for i in snap.interfaces], ["wg0", "wg1"])
        self.assertEqual(snap.peers[0].interface, "wg1")


class NameTests(unittest.TestCase):
    def test_formats(self):
        conf = (
            "[Interface]\nAddress = 10.0.0.1/24\n\n"
            "### begin pivpn-client ###\n[Peer]\nPublicKey = K1\nAllowedIPs = 10.0.0.2/32\n### end pivpn-client ###\n\n"
            "# BEGIN_PEER angristan\n[Peer]\nPublicKey = K2\n# END_PEER angristan\n\n"
            "# Client: wg-easy-client (1234-uuid)\n[Peer]\nPublicKey = K3\n\n"
            "[Peer]\n# Name = in-block\nPublicKey = K4\n\n"
            "# irgendein Kommentar\n[Peer]\nPublicKey = K5\n\n"
            "[Peer]\nPublicKey = K6\n"
        )
        names = wgserver.parse_names(conf)
        self.assertEqual(names["K1"], "pivpn-client")
        self.assertEqual(names["K2"], "angristan")
        self.assertEqual(names["K3"], "wg-easy-client (1234-uuid)")
        self.assertEqual(names["K4"], "in-block")
        self.assertEqual(names["K5"], "irgendein Kommentar")
        self.assertNotIn("K6", names)

    def test_comment_does_not_leak_into_next_section(self):
        names = wgserver.parse_names("# Name: a\n[Interface]\nAddress = 1\n[Peer]\nPublicKey = K\n")
        self.assertNotIn("K", names)


class CommandTests(unittest.TestCase):
    def test_command_drops_secrets_and_uses_stdin_for_sudo(self):
        cmd = wgserver.COMMAND
        self.assertIn("PrivateKey|PresharedKey", cmd)  # aus den Konfigurationen entfernt
        self.assertIn("sudo -S -p ''", cmd)  # Passwort über die Standardeingabe
        self.assertIn('"$(id -u)" = 0', cmd)  # als root ohne sudo
        self.assertNotIn("$2\"\\t\"$3", cmd)

    @unittest.skipUnless(shutil.which("sh") and shutil.which("awk") and os.name == "posix", "braucht POSIX-sh und awk")
    def test_script_filters_dump_like_the_server_would(self):
        """Der Befehl läuft hier mit einem falschen ``wg``: private und Preshared-Schlüssel dürfen nicht in der Ausgabe stehen."""
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "wg"
            fake.write_text(
                "#!/bin/sh\n"
                "printf 'wg0\\tSECRETPRIVATE=\\tSERVERPUB=\\t51820\\toff\\n'\n"
                f"printf 'wg0\\t{KEY_A}\\tSECRETPSK=\\t84.12.40.7:51234\\t10.8.0.2/32\\t{NOW - 5}\\t100\\t200\\t25\\n'\n")
            fake.chmod(0o755)
            env = dict(os.environ, PATH=f"{tmp}{os.pathsep}{os.environ['PATH']}")
            proc = subprocess.run(["sh", "-c", wgserver._SCRIPT], capture_output=True, text=True, env=env, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("SECRET", proc.stdout)
        snap = wgserver.parse_output(proc.stdout)
        self.assertEqual([(i.name, i.port, i.public_key) for i in snap.interfaces], [("wg0", 51820, "SERVERPUB=")])
        self.assertEqual((snap.peers[0].public_key, snap.peers[0].rx, snap.peers[0].tx), (KEY_A, 100, 200))

    @unittest.skipUnless(shutil.which("sh") and os.name == "posix", "braucht POSIX-sh")
    def test_script_passes_on_wg_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "wg"
            fake.write_text("#!/bin/sh\necho 'Unable to access interface: Operation not permitted' >&2\nexit 1\n")
            fake.chmod(0o755)
            env = dict(os.environ, PATH=f"{tmp}{os.pathsep}{os.environ['PATH']}")
            proc = subprocess.run(["sh", "-c", wgserver._SCRIPT], capture_output=True, text=True, env=env, timeout=20)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("Operation not permitted", proc.stderr)


class ErrorTests(unittest.TestCase):
    def test_describe_error(self):
        d = wgserver.describe_error
        self.assertIn("nicht installiert", d(127, "sh: 1: wg: not found"))
        self.assertIn("kein sudo", d(1, "user is not in the sudoers file."))
        self.assertIn("Passwort", d(1, "sudo: no password was provided"))
        self.assertIn("Passwort", d(1, "Sorry, try again."))
        self.assertIn("root", d(1, "Unable to access interface: Operation not permitted"))
        self.assertEqual(d(2, "irgendwas\nzweite"), "WireGuard meldet: irgendwas")
        self.assertEqual(d(3, ""), "WireGuard meldet: Fehlercode 3")


class FakeStream:
    def __init__(self, data=b"", status=0, sink=None):
        self._data, self._status, self.sink = data, status, sink
        self.channel = self

    def read(self):
        return self._data

    def recv_exit_status(self):
        return self._status

    def write(self, text):
        self.sink.append(text)

    def flush(self):
        pass

    def shutdown_write(self):
        pass


class FakeClient:
    def __init__(self, stdout="", stderr="", status=0):
        self.stdout, self.stderr, self.status = stdout, stderr, status
        self.commands, self.stdin_data, self.closed = [], [], False

    def exec_command(self, command, timeout=None):
        self.commands.append(command)
        return FakeStream(sink=self.stdin_data), FakeStream(self.stdout.encode(), self.status), FakeStream(self.stderr.encode())

    def close(self):
        self.closed = True


class ListPeersTests(unittest.TestCase):
    def run_list(self, client, conn=None, password=None, sudo_password=None):
        conn = conn or Connection(name="vpn", host="vpn.example.org")
        with mock.patch.object(wgserver.sftp, "open_client", return_value=(client, conn)), \
                mock.patch.object(wgserver, "_sudo_password", return_value=sudo_password):
            return wgserver.list_peers(Config(), conn, password=password)

    def test_returns_snapshot_and_closes_client(self):
        client = FakeClient(OUTPUT)
        snap = self.run_list(client)
        self.assertEqual(len(snap.peers), 3)
        self.assertTrue(client.closed)
        self.assertEqual(client.commands, [wgserver.COMMAND])

    def test_sudo_password_goes_through_stdin_only(self):
        client = FakeClient(OUTPUT)
        self.run_list(client, sudo_password="geheim")
        self.assertEqual(client.stdin_data, ["geheim\n"])
        self.assertNotIn("geheim", client.commands[0])

    def test_no_password_no_stdin(self):
        client = FakeClient(OUTPUT)
        self.run_list(client)
        self.assertEqual(client.stdin_data, [])

    def test_failure_becomes_readable_error_and_closes(self):
        client = FakeClient("", "sudo: a password is required", status=1)
        with self.assertRaises(wgserver.WgServerError) as ctx:
            self.run_list(client)
        self.assertIn("Passwort", str(ctx.exception))
        self.assertTrue(client.closed)

    def test_interface_filter(self):
        text = (f"T\t{NOW}\nI\twg0\tP0=\t51820\nI\twg1\tP1=\t51821\n"
                f"P\twg0\tK0=\t(none)\t10.8.0.2/32\t0\t0\t0\nP\twg1\tK1=\t(none)\t10.9.0.2/32\t0\t0\t0\n")
        conn = Connection(name="vpn", host="h", wg_interface="wg1")
        snap = self.run_list(FakeClient(text), conn=conn)
        self.assertEqual([i.name for i in snap.interfaces], ["wg1"])
        self.assertEqual([p.public_key for p in snap.peers], ["K1="])

    def test_missing_interface_is_an_error(self):
        with self.assertRaises(wgserver.WgServerError):
            self.run_list(FakeClient(f"T\t{NOW}\n"))
        conn = Connection(name="vpn", host="h", wg_interface="wg9")
        with self.assertRaises(wgserver.WgServerError) as ctx:
            self.run_list(FakeClient(OUTPUT), conn=conn)
        self.assertIn("wg9", str(ctx.exception))


class ModelTests(unittest.TestCase):
    def test_fields_roundtrip_and_defaults(self):
        conn = Connection(name="vpn", host="h", wg_server=True, wg_interface="wg0")
        back = Connection.from_dict(conn.to_dict() if hasattr(conn, "to_dict") else __import__("dataclasses").asdict(conn))
        self.assertTrue(back.wg_server)
        self.assertEqual(back.wg_interface, "wg0")
        old = Connection.from_dict({"name": "alt", "host": "h"})
        self.assertFalse(old.wg_server)
        self.assertEqual(old.wg_interface, "")


if __name__ == "__main__":
    unittest.main()
