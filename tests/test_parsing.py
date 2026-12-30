import json
import os
import socket
import tempfile
import unittest
from unittest import mock

from support import load

vpn = load()


class Parsing(unittest.TestCase):
    def test_data_keeps_escaped_commas_and_equals(self):
        self.assertEqual(vpn.parse_data(r"ca = /a\,b.pem, remote = x:443, username = a = b"),
                         {"ca": "/a,b.pem", "remote": "x:443", "username": "a = b"})
        self.assertEqual(vpn.parse_data(""), {})

    def test_data_reads_backslashes_as_nmcli_writes_them(self):
        for shown, value in ((r"a\b", r"a\b"), (r"a\\\,b", r"a\\,b".replace("\\\\", "\\")), (r"a\\\b", r"a\\b")):
            self.assertEqual(vpn.parse_data("username = " + shown + ", x = 1"), {"username": value, "x": "1"})

    def test_secrets_survive_nmcli(self):
        self.assertEqual(vpn.escape_secret(" a\\b c "), "\\040a\\134b c\\040")

    def test_profiles_keep_only_openvpn(self):
        text = ("connection.id:Work: EU\nconnection.uuid:1\nvpn.service-type:%s\nvpn.data:remote = a\n"
                "connection.id:Cisco\nconnection.uuid:2\nvpn.service-type:org.freedesktop.NetworkManager.vpnc\n") % vpn.SERVICE
        self.assertEqual([p["connection.id"] for p in vpn.parse_profiles(text)], ["Work: EU"])

    def describe(self, **fields):
        return vpn.describe({"connection.id": "a", "connection.uuid": "1", "vpn.data": "connection-type = password-tls", **fields},
                            {"since": {"1": {"path": "/active/3", "at": 99}}})

    def test_connecting_is_not_connected(self):
        shown = self.describe(**{"GENERAL.STATE": "activating", "IP4.ADDRESS": "192.168.1.5/24"})
        self.assertEqual((shown["state"], shown["ip"], shown["since"]), ("connecting", "", 0))

    def test_connected_time_belongs_to_that_connection_only(self):
        self.assertEqual(self.describe(**{"GENERAL.STATE": "activated", "GENERAL.DBUS-PATH": "/active/3"})["since"], 99)
        self.assertEqual(self.describe(**{"GENERAL.STATE": "activated", "GENERAL.DBUS-PATH": "/active/4"})["since"], 0)

    def test_log_lines(self):
        for line, code in (("AUTH: Received control message: AUTH_FAILED", "auth"),
                           ("AUTH: Received control message: AUTH_FAILED,CRV1:R,E:x:y:Code", "challenge"),
                           ("TLS Error: TLS key negotiation failed to occur within 60 seconds", "no-answer"),
                           ("RESOLVE: Cannot resolve host address: x:443 (Name or service not known)", "no-host"),
                           ("Initialization Sequence Completed", None)):
            self.assertEqual(vpn.classify(line), code)


    def test_nmcli_giving_up(self):
        self.assertEqual(vpn.explain("Error: Timeout expired (75 seconds)", False), "no-answer")
        self.assertEqual(vpn.explain("Error: Connection activation failed: The connection attempt timed out", True), "failed")
        self.assertEqual(vpn.explain("Error: Connection activation failed: Disconnected by user", False), "cancelled")
        self.assertIsNone(vpn.explain("Error: Connection activation failed: Unknown reason", False))

    def test_only_the_new_openvpn_is_listened_to(self):
        ours = set()
        say = lambda pid, text: vpn.log_message(json.dumps({"_PID": pid, "MESSAGE": text}), ours)
        self.assertEqual(say("1", "AUTH: Received control message: AUTH_FAILED"), "")
        self.assertEqual(say("2", "OpenVPN 2.7.9 x86_64"), "OpenVPN 2.7.9 x86_64")
        self.assertEqual(say("2", "AUTH_FAILED"), "AUTH_FAILED")
        self.assertEqual(vpn.log_message(b"not json", ours), "")


class Targets(unittest.TestCase):
    def code(self, text):
        with self.assertRaises(vpn.Failure) as caught:
            vpn.clean_target(text)
        return caught.exception.code

    def test_addresses(self):
        for text, network in ((" 172.20.89.26 ", "172.20.89.26/32"), ("172.20.89.26/16", "172.20.0.0/16"),
                              ("http://10.0.0.5:8080/x", "10.0.0.5/32")):
            self.assertEqual(vpn.clean_target(text), ([network], ""))

    def test_refusals(self):
        for text, code in (("0.0.0.0/0", "everything"), ("2001:db8::1", "ipv6"), ("1.2.3", "bad-address"), ("", "bad-address"),
                           ("10.0.0.0/33", "bad-address"), ("a b", "bad-address"), ("--help", "bad-address"), ("localhost", "bad-address")):
            self.assertEqual(self.code(text), code, text)

    def test_domains(self):
        answers = [(0, 0, 0, "", ("10.0.0.2", 0)), (0, 0, 0, "", ("10.0.0.1", 0)), (0, 0, 0, "", ("10.0.0.2", 0))]
        with mock.patch.object(socket, "getaddrinfo", return_value=answers):
            self.assertEqual(vpn.clean_target("https://user@Git.Example.org:8443/a?b"), (["10.0.0.1/32", "10.0.0.2/32"], "git.example.org"))
        with mock.patch.object(socket, "getaddrinfo", side_effect=socket.gaierror):
            self.assertEqual(self.code("nowhere.example"), "no-such-domain")


class Keyring(unittest.TestCase):
    def answers(self, *lookups):
        found = iter(lookups)
        return lambda *command, **_: mock.Mock(returncode=0, stderr="", stdout=next(found) if command[1] == "lookup" else "")

    def test_a_secret_that_was_not_kept_is_stored_again(self):
        with mock.patch.object(vpn, "run", side_effect=self.answers("", "word")) as run:
            vpn.keyring("store", "1", "password", "word")
        self.assertEqual([call.args[1] for call in run.call_args_list], ["store", "lookup"] * 2)

    def test_a_keyring_that_never_keeps_it_is_reported(self):
        with mock.patch.object(vpn, "run", side_effect=self.answers("", "", "", "")):
            with self.assertRaises(vpn.Failure) as caught:
                vpn.keyring("store", "1", "password", "word")
        self.assertEqual(caught.exception.code, "keyring")


class Configs(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        for name in ("ca.crt", "my key.pem", "ta.key"):
            with open(os.path.join(self.folder, name), "w") as file:
                file.write("BODY " + name + "\n")

    def test_files_beside_the_config_are_written_into_it(self):
        text, blocks = vpn.inline_config("client\r\nca ca.crt\nkey \"my key.pem\"\ntls-auth ta.key 1\nauth-user-pass login.txt\n", self.folder)
        self.assertEqual(text, "client\n<ca>\nBODY ca.crt\n</ca>\n<key>\nBODY my key.pem\n</key>\n"
                               "<tls-auth>\nBODY ta.key\n</tls-auth>\nauth-user-pass\nkey-direction 1\n")
        self.assertEqual(blocks, {"ca", "key", "tls-auth"})

    def test_inline_blocks_stay_as_they_are(self):
        source = "client\n<ca>\nca ca.crt\n</ca>\nremote a 443\n"
        self.assertEqual(vpn.inline_config(source, self.folder), (source, {"ca"}))

    def test_problems_are_named(self):
        for source, code in (("ca lost.crt", "missing-file"), ("pkcs12 lost.p12", "missing-file"), ("<ca>\nx", "not-a-config"), ("ca .", "not-a-config")):
            with self.assertRaises(vpn.Failure) as caught:
                vpn.inline_config(source, self.folder)
            self.assertEqual(caught.exception.code, code, source)

    def test_only_plain_text_files_are_read(self):
        pipe, binary = os.path.join(self.folder, "pipe"), os.path.join(self.folder, "binary")
        os.mkfifo(pipe)
        with open(binary, "wb") as file:
            file.write(b"\xff\xfe\x00")
        for path in (pipe, binary):
            with self.assertRaises(vpn.Failure) as caught:
                vpn.read_text(path)
            self.assertEqual(caught.exception.code, "not-a-config")


if __name__ == "__main__":
    unittest.main()
