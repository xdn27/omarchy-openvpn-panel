"""Real logins against a throwaway OpenVPN server in Docker. Opt in: OPENVPN_PANEL_E2E=1"""

import os
import socket
import subprocess
import tempfile
import threading
import time
import unittest

from support import ROOT, load

vpn = load()
SERVER = os.path.join(ROOT, "tests", "server.sh")
PASSWORD = "  a\\b\\n:#'\" $x,=%s é \\"
USER = "me,you=\\x@example.org"


@unittest.skipUnless(os.environ.get("OPENVPN_PANEL_E2E"), "needs Docker")
class Connection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.folder = cls.temporary.name
        os.chmod(cls.folder, 0o755)
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.write("user", USER)
        cls.write("password", PASSWORD)
        cls.addClassCleanup(subprocess.run, [SERVER, "stop"])
        subprocess.run([SERVER, "start", cls.folder], check=True)
        vpn.STATE = os.path.join(cls.folder, "state.json")
        cls.write("openvpn-panel-e2e.ovpn", "client\ndev tun\nproto udp\nremote 127.0.0.1 51194\nca ca.pem\ncert client.pem\nkey client.key\nauth-user-pass\n")
        cls.uuid = vpn.import_config(cls.folder + "/openvpn-panel-e2e.ovpn")["uuid"]
        cls.addClassCleanup(vpn.delete, cls.uuid)
        vpn.set_mode(cls.uuid, "split")
        vpn.set_mtu(cls.uuid, "1300")

    @classmethod
    def write(cls, name, text):
        with open(os.path.join(cls.folder, name), "w") as file:
            file.write(text)

    def attempts(self):
        with open(self.folder + "/attempts") as file:
            return len(file.readlines())

    def segment_size(self):
        """The largest piece of a TCP stream that crosses the tunnel."""
        subprocess.run(["docker", "exec", "-d", "openvpn-panel-test", "nc", "-l", "-p", "5000"], check=True)
        time.sleep(1)
        with socket.create_connection(("10.213.77.1", 5000), timeout=5) as link:
            return link.getsockopt(socket.IPPROTO_TCP, socket.TCP_MAXSEG)

    def failure(self, given):
        with self.assertRaises(vpn.Failure) as caught:
            vpn.connect(self.uuid, given)
        self.assertEqual(vpn.find(self.uuid)["state"], "disconnected")
        return caught.exception.code

    def test_1_wrong_password_is_sent_once(self):
        before = self.attempts()
        self.assertEqual(self.failure({"username": USER, "password": "wrong"}), "auth")
        time.sleep(4)
        self.assertEqual(self.attempts() - before, 1)

    def test_2_right_password_connects_and_is_remembered(self):
        self.assertEqual(vpn.connect(self.uuid, {"username": USER, "password": PASSWORD, "remember": True}), {})
        shown = vpn.find(self.uuid)
        self.assertEqual((shown["state"], shown["username"]), ("connected", USER))
        self.assertTrue(shown["ip"].startswith("10.213.77."))
        self.assertLess(time.time() - shown["since"], 10)
        self.assertLess(self.segment_size(), 1300)
        vpn.connect(self.uuid, {})  # reconnects with the saved password
        self.assertEqual(vpn.find(self.uuid)["state"], "connected")
        vpn.set_mtu(self.uuid, "")
        vpn.connect(self.uuid, {})
        self.assertGreater(self.segment_size(), 1300)
        vpn.disconnect(self.uuid)
        self.assertEqual(vpn.find(self.uuid)["state"], "disconnected")
        vpn.forget(self.uuid)
        self.assertEqual(self.failure({}), "login")

    def test_3_silent_server_and_cancel(self):
        subprocess.run(["docker", "pause", "openvpn-panel-test"], check=True, capture_output=True)
        self.addCleanup(subprocess.run, ["docker", "unpause", "openvpn-panel-test"], capture_output=True)
        started = time.monotonic()
        threading.Timer(3, vpn.disconnect, [self.uuid]).start()
        self.assertEqual(self.failure({"username": USER, "password": PASSWORD}), "cancelled")
        self.assertLess(time.monotonic() - started, 10)
        for seconds in (3, 4, 3):
            vpn.CONNECT_SECONDS = seconds
            self.assertEqual(self.failure({"username": USER, "password": PASSWORD}), "no-answer")


if __name__ == "__main__":
    unittest.main()
