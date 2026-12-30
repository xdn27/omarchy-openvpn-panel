#!/usr/bin/python3 -I
"""Which app talks to what, and through which path. Prints one JSON sample a second until it is stopped.

Reads only what any user may read: `ss`, `ip`, and the interface counters.
"""

import ipaddress
import json
import os
import queue
import re
import socket
import subprocess
import sys
import threading
import time

INTERVAL = 1.0
MAX_FLOWS = 400
MAX_NAMES = 2000
TUNNELS = ("tun", "ovpn", "wireguard")
VIRTUAL = ("bridge", "veth", "dummy", "ifb")
# What OpenVPN over UDP adds to each packet: Ethernet, IP, UDP, its own header and tag.
OVERHEAD = 66
# Programs whose threads carry a name that says nothing about the program.
VAGUE = ("MainThread", "Socket Process", "node-MainThread")
HOST_NAME = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,252}")


def run(*command, given=None):
    return subprocess.run(command, input=given, capture_output=True, text=True, errors="replace",
                          env=dict(os.environ, LC_ALL="C.UTF-8"), timeout=10).stdout


# --- connections --------------------------------------------------------------

def split_address(text):
    """`1.2.3.4%dev:5`, `[::1]%dev:5` as address, device, port."""
    host, _, port = text.rpartition(":")
    host, _, device = host.replace("[", "").replace("]", "").partition("%")
    address = ipaddress.ip_address(host)
    return str(getattr(address, "ipv4_mapped", None) or address), device, int(port)


def program(name, pid):
    if name in VAGUE:
        try:
            return os.path.basename(os.readlink("/proc/%d/exe" % pid)) or name
        except OSError:
            pass
    return name


def parse_sockets(text):
    found = []
    for line in text.splitlines():
        parts = line.split(None, 5)
        if len(parts) < 5 or parts[0] not in ("tcp", "udp"):
            continue
        rest = parts[5] if len(parts) > 5 else ""
        try:
            source, device, _ = split_address(parts[3])
            address, _, port = split_address(parts[4])
        except ValueError:
            continue
        owner = re.search(r'users:\(\("(.*?)",pid=(\d+)', rest)
        pid = int(owner[2]) if owner else 0

        def count(field):
            number = re.search(r"\b%s:(\d+)" % field, rest)
            return int(number[1]) if number else 0
        tcp = parts[0] == "tcp"
        found.append({"proto": parts[0], "local": parts[3], "source": source, "device": device, "address": address,
                      "port": port, "app": program(owner[1], pid)[:64] if owner else "", "pid": pid,
                      "sent": count("bytes_acked") if tcp else None, "received": count("bytes_received") if tcp else None})
    return found


# --- paths ----------------------------------------------------------------------

def classify_links(links, leading_out):
    """Each interface as vpn, direct, or local. leading_out holds those with a default route."""
    kinds = {}
    for link in links:
        name, kind = link["ifname"], link.get("linkinfo", {}).get("info_kind", "")
        if link.get("link_type") == "loopback" or link.get("master"):
            kinds[name] = "local"
        elif kind in TUNNELS:
            kinds[name] = "vpn"
        elif kind in VIRTUAL and name not in leading_out:
            kinds[name] = "local"
        else:
            kinds[name] = "direct"
    return kinds


def route_devices(wanted):
    """The interface for each (address, source), as the kernel would choose it now."""
    wanted = list(wanted)
    if not wanted:
        return {}
    lines = "".join("route get %s from %s\n" % pair for pair in wanted)
    found = {}
    # One array a line; an address without a route has none.
    for line in run("ip", "-j", "-force", "-batch", "-", given=lines).splitlines():
        try:
            for route in json.loads(line):
                found[(route["dst"], route.get("from", ""))] = route.get("dev")
        except (ValueError, KeyError, TypeError):
            continue
    return {pair: found.get(pair) for pair in wanted}


def read_paths():
    links = json.loads(run("ip", "-j", "-d", "link", "show") or "[]")
    routes = json.loads(run("ip", "-j", "route", "show") or "[]") + json.loads(run("ip", "-j", "-6", "route", "show") or "[]")
    kinds = classify_links(links, {route.get("dev") for route in routes if route.get("dst") == "default"})
    # NetworkManager pins the VPN server to the real network with a route of its own.
    carriers = {route["dst"] for route in routes if route.get("protocol") == "static" and "/" not in route["dst"]
                and route["dst"] != "default" and kinds.get(route.get("dev")) == "direct"}
    stacked = {link["ifname"] for link in links if link.get("linkinfo", {}).get("info_kind") == "vlan"}
    return kinds, carriers if "vpn" in kinds.values() else set(), stacked


def read_counters(names):
    counters = {}
    for name in names:
        try:
            values = []
            for field in ("tx_bytes", "rx_bytes", "tx_packets", "rx_packets"):
                with open("/sys/class/net/%s/statistics/%s" % (name, field)) as file:
                    values.append(int(file.read()))
            counters[name] = tuple(values)
        except (OSError, ValueError):
            continue
    return counters


def totals(before, after, kinds, seconds):
    """Bytes per second by path. The tunnel also crosses the real network, so it is taken off there."""
    moved = {"vpn": [0, 0, 0, 0], "direct": [0, 0, 0, 0]}
    for name, now in after.items():
        kind = kinds.get(name)
        if kind in moved:
            for index, (old, new) in enumerate(zip(before.get(name, now), now)):
                moved[kind][index] += max(0, new - old)
    vpn, direct = moved["vpn"], moved["direct"]
    carried = [vpn[index] + OVERHEAD * vpn[index + 2] for index in (0, 1)]
    return {"vpn": {"up": round(vpn[0] / seconds), "down": round(vpn[1] / seconds)},
            "direct": {"up": round(max(0, direct[0] - carried[0]) / seconds),
                       "down": round(max(0, direct[1] - carried[1]) / seconds)}}


# --- one sample -------------------------------------------------------------------

def collect(sockets, before, kinds, carriers, names, seconds):
    """Connections as flows, and their counters for next time. before is None for the first sample."""
    devices = route_devices({(item["address"], item["source"]) for item in sockets if not item["device"]})
    counters, flows = {}, {}
    for item in sockets:
        path = kinds.get(item["device"] or devices.get((item["address"], item["source"])), "local")
        if path == "local" or (item["app"] == "" and item["address"] in carriers):
            continue
        flow = flows.setdefault((item["app"], path, item["address"], item["port"], item["proto"]), {
            "app": item["app"], "path": path, "address": item["address"], "port": item["port"], "proto": item["proto"],
            "name": names.get(item["address"], ""), "up": None, "down": None})
        if item["sent"] is None:
            continue
        key = (item["proto"], item["local"], item["address"], item["port"])
        now = counters[key] = (item["sent"], item["received"])
        # A connection that is new since the last sample moved all its bytes in between.
        old = now if before is None else before.get(key, (0, 0))
        for field, was, value in zip(("up", "down"), old, now):
            flow[field] = (flow[field] or 0) + max(0, value - was) / seconds
    for flow in flows.values():
        for field in ("up", "down"):
            if flow[field] is not None:
                flow[field] = round(flow[field])
    busiest = sorted(flows.values(), key=lambda flow: -((flow["up"] or 0) + (flow["down"] or 0)))
    return busiest[:MAX_FLOWS], counters


# --- names --------------------------------------------------------------------------

def look_up(address):
    try:
        name = socket.gethostbyaddr(address)[0]
    except (OSError, UnicodeError):
        return ""
    return name if HOST_NAME.fullmatch(name) and name != address else ""


class Names:
    """Reverse DNS beside the sampling, so a slow answer only arrives later."""

    def __init__(self):
        self.known, self.asked, self.waiting = {}, set(), queue.Queue()
        for _ in range(4):
            threading.Thread(target=self.work, daemon=True).start()

    def work(self):
        while True:
            address = self.waiting.get()
            self.known[address] = look_up(address)

    def ask(self, addresses):
        for address in addresses:
            if address not in self.asked and len(self.asked) < MAX_NAMES:
                self.asked.add(address)
                self.waiting.put(address)


def main():
    names, sockets_before, counters_before, then = Names(), None, {}, time.monotonic()
    while True:
        try:
            kinds, carriers, stacked = read_paths()
            sockets = parse_sockets(run("ss", "-HOtunpi", "state", "established"))
            counters = read_counters(name for name, kind in kinds.items() if kind != "local" and name not in stacked)
            now = time.monotonic()
            seconds = max(0.1, now - then)
            flows, sockets_before = collect(sockets, sockets_before, kinds, carriers, names.known, seconds)
            names.ask(flow["address"] for flow in flows)
            sample = {"ok": True, "flows": flows, "paths": totals(counters_before, counters, kinds, seconds)}
            counters_before, then = counters, now
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as problem:
            sample = {"ok": False, "error": "flows", "detail": str(problem)[:300]}
        try:
            print(json.dumps(sample), flush=True)
        except BrokenPipeError:
            os._exit(0)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
