import unittest
from unittest import mock

from support import load

flows = load("flows")

LINKS = [
    {"ifname": "lo", "link_type": "loopback"},
    {"ifname": "wlan0", "link_type": "ether"},
    {"ifname": "tun0", "link_type": "none", "linkinfo": {"info_kind": "tun"}},
    {"ifname": "docker0", "link_type": "ether", "linkinfo": {"info_kind": "bridge"}},
    {"ifname": "veth1", "link_type": "ether", "master": "docker0", "linkinfo": {"info_kind": "veth"}},
    {"ifname": "vnet0", "link_type": "ether", "master": "docker0", "linkinfo": {"info_kind": "tun"}},
]


class Sockets(unittest.TestCase):
    def test_tcp_line(self):
        line = ('tcp 0 0 192.168.1.2:4000 [::ffff:140.82.1.2]:443 users:(("my app",pid=7,fd=2),("b",pid=8,fd=2)) '
                'bbr bytes_sent:90 bytes_acked:80 bytes_received:700 segs_out:1')
        self.assertEqual(flows.parse_sockets(line), [{
            "proto": "tcp", "local": "192.168.1.2:4000", "source": "192.168.1.2", "device": "", "address": "140.82.1.2",
            "port": 443, "app": "my app", "pid": 7, "sent": 80, "received": 700}])

    def test_udp_bound_to_a_device_has_no_numbers(self):
        found = flows.parse_sockets("udp 0 0 [fe80::1]%wlan0:68 [2001:db8::1]:67")[0]
        self.assertEqual((found["source"], found["device"], found["address"], found["app"], found["sent"]),
                         ("fe80::1", "wlan0", "2001:db8::1", "", None))

    def test_a_silent_tcp_connection_counts_zero(self):
        self.assertEqual(flows.parse_sockets("tcp 0 0 1.1.1.1:1 2.2.2.2:2 bbr")[0]["sent"], 0)

    def test_noise_is_left_out(self):
        self.assertEqual(flows.parse_sockets("\nx\ntcp 0 0 a b\n"), [])


class Devices(unittest.TestCase):
    def test_each_device_has_a_path(self):
        self.assertEqual(flows.classify_links(LINKS, {"wlan0"}),
                         {"lo": "local", "wlan0": "direct", "tun0": "vpn", "docker0": "local", "veth1": "local", "vnet0": "local"})

    def test_a_bridge_that_leads_out_is_direct(self):
        self.assertEqual(flows.classify_links(LINKS, {"docker0"})["docker0"], "direct")


class Totals(unittest.TestCase):
    def test_the_tunnel_is_not_counted_twice(self):
        before = {"tun0": (0, 0, 0, 0), "wlan0": (0, 0, 0, 0)}
        after = {"tun0": (1000, 10000, 1, 10), "wlan0": (1000 + 66 + 50, 10000 + 660, 2, 10)}
        self.assertEqual(flows.totals(before, after, {"tun0": "vpn", "wlan0": "direct"}, 1),
                         {"vpn": {"up": 1000, "down": 10000}, "direct": {"up": 50, "down": 0}})

    def test_counters_that_restart_or_appear(self):
        kinds = {"tun0": "vpn", "tun1": "vpn"}
        self.assertEqual(flows.totals({"tun0": (900, 900, 9, 9)}, {"tun0": (5, 5, 1, 1), "tun1": (70, 70, 1, 1)}, kinds, 1)["vpn"],
                         {"up": 0, "down": 0})


class Flows(unittest.TestCase):
    def sample(self, sockets, before, first=False):
        kinds = {"tun0": "vpn", "wlan0": "direct", "lo": "local"}
        routes = {"10.0.0.1": "tun0", "8.8.8.8": "wlan0", "127.0.0.1": "lo", "9.9.9.9": "wlan0"}
        with mock.patch.object(flows, "route_devices", lambda wanted: {pair: routes.get(pair[0]) for pair in wanted}):
            return flows.collect(sockets, None if first else before, kinds, {"9.9.9.9"}, {"10.0.0.1": "git.example.org"}, 2)

    def socket(self, address, sent, received, app="ssh", local="1.1.1.1:1", proto="tcp"):
        return {"proto": proto, "local": local, "source": "1.1.1.1", "device": "", "address": address, "port": 22,
                "app": app, "pid": 0, "sent": sent, "received": received}

    def test_rates_add_up_per_app_and_destination(self):
        found, _ = self.sample([self.socket("10.0.0.1", 300, 100), self.socket("10.0.0.1", 40, 0, local="1.1.1.1:2")],
                               {("tcp", "1.1.1.1:1", "10.0.0.1", 22): (100, 100)})
        self.assertEqual(found, [{"app": "ssh", "path": "vpn", "address": "10.0.0.1", "port": 22, "proto": "tcp",
                                  "name": "git.example.org", "up": 120, "down": 0}])

    def test_the_first_sample_has_no_rates(self):
        self.assertEqual(self.sample([self.socket("8.8.8.8", 5000, 5000)], {}, first=True)[0][0]["up"], 0)

    def test_udp_has_unknown_rates(self):
        self.assertIsNone(self.sample([self.socket("8.8.8.8", None, None, proto="udp")], {})[0][0]["up"])

    def test_local_unroutable_and_tunnel_carrier_are_hidden(self):
        found, _ = self.sample([self.socket("127.0.0.1", 1, 1), self.socket("7.7.7.7", 1, 1), self.socket("9.9.9.9", 1, 1, app="")], {})
        self.assertEqual(found, [])
        self.assertEqual(len(self.sample([self.socket("9.9.9.9", 1, 1)], {})[0]), 1)


class Names(unittest.TestCase):
    def test_only_host_names_are_kept(self):
        for name, kept in (("a.example.org", "a.example.org"), ("<b>x</b>", ""), ("x" * 300, ""), ("a b", "")):
            with mock.patch.object(flows.socket, "gethostbyaddr", return_value=(name, [], [])):
                self.assertEqual(flows.look_up("192.0.2.1"), kept)
        with mock.patch.object(flows.socket, "gethostbyaddr", side_effect=OSError):
            self.assertEqual(flows.look_up("192.0.2.1"), "")
