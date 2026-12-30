"""Against the NetworkManager on this machine, with a throwaway profile. It never connects."""

import os
import shutil
import subprocess
import tempfile
import unittest

from support import load

vpn = load()


@unittest.skipUnless(shutil.which("nmcli") and shutil.which("openssl") and vpn.installed(), "needs NetworkManager with OpenVPN")
class RealProfiles(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        vpn.STATE = os.path.join(self.folder, "state.json")
        vpn.keyring = lambda *_: ""
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", "1",
                        "-subj", "/CN=test", "-keyout", self.folder + "/k.pem", "-out", self.folder + "/c.pem"], check=True, capture_output=True)
        self.config = os.path.join(self.folder, "openvpn-panel-test.ovpn")
        with open(self.config, "w") as file:
            file.write("client\ndev tun\nremote 192.0.2.1 1194\nca c.pem\ncert c.pem\nkey k.pem\nauth-user-pass\n")
        self.made = []
        self.addCleanup(lambda: [subprocess.run(["nmcli", "con", "delete", uuid], capture_output=True) for uuid in self.made])

    def add(self):
        uuid = vpn.import_config(self.config)["uuid"]
        self.made.append(uuid)
        return uuid

    def certificates(self):
        return [name for name in os.listdir(vpn.CERTIFICATES) if name.startswith("openvpn-panel-test")]

    def test_whole_life_of_a_profile(self):
        first, second = self.add(), self.add()
        one, two = vpn.find(first), vpn.find(second)
        self.assertEqual((one["name"], two["name"]), ("openvpn-panel-test", "openvpn-panel-test (2)"))
        self.assertEqual((one["state"], one["needsPassword"], one["needsKeyPassword"], one["split"], one["routes"], one["mtu"]),
                         ("disconnected", True, False, False, [], 0))
        self.assertEqual(len(self.certificates()), 6)

        vpn.set_mode(first, "split")
        self.assertTrue(vpn.route_add(first, "10.9.0.7/16")["changed"])
        self.assertFalse(vpn.route_add(first, "10.9.0.0/16")["changed"])
        self.assertTrue(vpn.route_add(first, "192.0.2.8")["changed"])
        self.assertFalse(vpn.route_add(first, "192.0.2.8")["changed"])
        vpn.set_mtu(first, "1300")
        one = vpn.find(first)
        self.assertTrue(one["split"])
        self.assertEqual(len(one["routes"]), 2)
        self.assertEqual(one["mtu"], 1300)
        for route in one["routes"]:
            vpn.route_remove(first, route["address"])
        vpn.set_mtu(first, "")
        vpn.set_mode(first, "all")
        one = vpn.find(first)
        self.assertEqual((one["split"], one["routes"], one["mtu"]), (False, [], 0))
        for bad in ("575", "1501", "abc", "-1"):
            with self.assertRaises(vpn.Failure):
                vpn.set_mtu(first, bad)

        with self.assertRaises(vpn.Failure) as caught:
            vpn.connect(first, {})
        self.assertEqual(caught.exception.code, "login")

        vpn.delete(first)
        self.assertEqual(len(self.certificates()), 3)
        vpn.delete(second)
        self.assertEqual(self.certificates(), [])

    def test_a_file_that_is_no_config_leaves_nothing(self):
        before = vpn.openvpn_uuids()
        with open(self.config, "w") as file:
            file.write("hello\n")
        with self.assertRaises(vpn.Failure) as caught:
            vpn.import_config(self.config)
        self.assertEqual(caught.exception.code, "not-a-config")
        self.assertEqual(vpn.openvpn_uuids(), before)


if __name__ == "__main__":
    unittest.main()
