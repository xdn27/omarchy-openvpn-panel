#!/usr/bin/python3 -I
"""Everything the panel asks of NetworkManager. Each command prints one JSON object.

Secrets arrive as JSON on stdin and reach nmcli through an in-memory file:
never as arguments, never on disk.
"""

import ipaddress
import json
import os
import re
import selectors
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time

SERVICE = "org.freedesktop.NetworkManager.openvpn"
PLUGIN_NAME = "/usr/lib/NetworkManager/VPN/nm-openvpn-service.name"
PACKAGE = "networkmanager-openvpn"
KEYRING = "omarchy-openvpn-panel"
STATE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "omarchy-openvpn-panel.json")
CERTIFICATES = os.path.expanduser("~/.local/share/networkmanagement/certificates/nm-openvpn")
MAX_CONFIG = 1024 * 1024
MAX_ADDRESSES = 8
MTU_RANGE = (576, 1500)
CONNECT_SECONDS = 75
INLINE = ("ca", "cert", "key", "extra-certs", "tls-auth", "tls-crypt", "tls-crypt-v2")
BY_PATH = ("pkcs12", "crl-verify")
FIELDS = "connection.id,connection.uuid,vpn.service-type,vpn.data,ipv4.never-default,ipv4.routes,GENERAL.STATE,GENERAL.DBUS-PATH,IP4.ADDRESS"


class Failure(Exception):
    """A problem the panel has words for; detail is the raw text behind it."""

    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code, self.detail = code, " ".join(str(detail).split())[:300]


def run(*command, **options):
    env = dict(os.environ, LC_ALL="C.UTF-8")
    try:
        return subprocess.run(command, capture_output=True, text=True, errors="replace", env=env,
                              timeout=options.pop("timeout", 30), **options)
    except subprocess.TimeoutExpired:
        raise Failure("failed", command[0] + " did not answer")
    except FileNotFoundError:
        raise Failure("missing-program", command[0])


def nmcli(*args):
    done = run("nmcli", *args)
    if done.returncode:
        raise Failure("failed", done.stderr or done.stdout)
    return done.stdout


# --- reading profiles ---------------------------------------------------------

def parse_data(text):
    """nmcli's `key = value, key = value`. It escapes commas, and backslashes only where they would mislead."""
    data = {}
    for part in re.findall(r"(?:\\[\\,]|[^,])+", text):
        key, found, value = part.partition(" = ")
        if found:
            data[key.strip()] = re.sub(r"\\([\\,])", r"\1", value)
    return data


def parse_profiles(text):
    profiles, current = [], None
    for line in text.splitlines():
        field, _, value = line.partition(":")
        if field == "connection.id":
            current = {}
            profiles.append(current)
        if current is not None:
            current.setdefault(re.sub(r"\[\d+\]$", "", field), value)
    return [profile for profile in profiles if profile.get("vpn.service-type") == SERVICE]


def key_is_encrypted(path):
    try:
        with open(path, errors="replace") as file:
            return "ENCRYPTED" in file.read(MAX_CONFIG)
    except OSError:
        return False


def describe(profile, state):
    data = parse_data(profile.get("vpn.data", ""))
    uuid = profile["connection.uuid"]
    kind = data.get("connection-type", "")
    phase = {"activated": "connected", "activating": "connecting", "deactivating": "disconnecting"}.get(
        profile.get("GENERAL.STATE", ""), "disconnected")
    since = state.get("since", {}).get(uuid, {})
    names = state.get("names", {}).get(uuid, {})
    routes = [route.strip() for route in profile.get("ipv4.routes", "").split(",") if route.strip()]
    mtu = data.get("tunnel-mtu", "")
    return {
        "uuid": uuid,
        "name": profile["connection.id"],
        "state": phase,
        "ip": profile.get("IP4.ADDRESS", "").split("/")[0] if phase == "connected" else "",
        "since": since.get("at", 0) if phase == "connected" and since.get("path") == profile.get("GENERAL.DBUS-PATH") else 0,
        "remote": data.get("remote", "").split(",")[0].strip(),
        "username": data.get("username", ""),
        "needsPassword": kind in ("password", "password-tls"),
        "needsKeyPassword": bool(data.get("key")) and key_is_encrypted(data["key"]),
        "split": profile.get("ipv4.never-default") == "yes",
        "routes": [{"address": route, "name": names.get(route, "")} for route in routes],
        "mtu": int(mtu) if mtu.isdigit() else 0,
    }


def installed():
    return os.path.exists(PLUGIN_NAME) and shutil.which("openvpn") is not None


def openvpn_uuids():
    lines = nmcli("-t", "-f", "UUID,TYPE", "connection", "show").splitlines()
    return [line.split(":")[0] for line in lines if line.endswith(":vpn")]


def show_all():
    """Every VPN profile as nmcli prints it."""
    for last in (False, True):
        uuids = openvpn_uuids()
        if not uuids:
            return ""
        try:
            return nmcli("-t", "-e", "no", "-m", "multiline", "-f", FIELDS, "connection", "show", *uuids)
        except Failure:
            # One deleted since the list was read fails the whole answer.
            if last:
                raise


def read_profiles():
    shown = show_all()
    state = load_state()
    return sorted((describe(profile, state) for profile in parse_profiles(shown)), key=lambda p: p["name"].lower())


def find(uuid):
    for profile in read_profiles():
        if profile["uuid"] == uuid:
            return profile
    raise Failure("gone")


# --- the plugin's own notes: when a tunnel came up, which domain an address was -

def load_state():
    try:
        with open(STATE) as file:
            state = json.load(file)
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(change):
    state = load_state()
    change(state)
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    handle, path = tempfile.mkstemp(dir=os.path.dirname(STATE), prefix=".openvpn-panel-")
    with os.fdopen(handle, "w") as file:
        json.dump(state, file)
    os.replace(path, STATE)


# --- importing ----------------------------------------------------------------

def inline_config(text, folder):
    """The config with the files it names written into it, so the profile owns its copies."""
    lines, inside, blocks, direction = [], None, set(), None
    for line in text.replace("\r\n", "\n").split("\n"):
        stripped = line.strip()
        if inside:
            lines.append(line)
            if stripped == "</%s>" % inside:
                inside = None
            continue
        opening = re.fullmatch(r"<([a-z0-9-]+)>", stripped)
        if opening:
            inside = opening[1]
            blocks.add(inside)
            lines.append(line)
            continue
        match = re.match(r"([a-z0-9-]+)\s+(?:\"([^\"]+)\"|'([^']+)'|(\S+))\s*(\S*)", stripped)
        option = match[1] if match else stripped
        if option == "auth-user-pass":
            lines.append("auth-user-pass")
            continue
        if not match or option not in INLINE + BY_PATH or (match[4] or "") == "[inline]":
            lines.append(line)
            continue
        named = match[2] or match[3] or match[4]
        path = os.path.join(folder, os.path.expanduser(named))
        if option in BY_PATH:
            if not os.path.isfile(path):
                raise Failure("missing-file", named)
            lines.append('%s "%s"%s' % (option, os.path.abspath(path), " " + match[5] if match[5] else ""))
            continue
        lines += ["<%s>" % option, read_text(path, named).strip("\n"), "</%s>" % option]
        blocks.add(option)
        if option == "tls-auth" and match[5] in ("0", "1"):
            direction = match[5]
    if inside:
        raise Failure("not-a-config", "<%s> is not closed" % inside)
    text = "\n".join(lines).rstrip("\n") + "\n"
    return text + ("key-direction %s\n" % direction if direction else ""), blocks


def read_text(path, named=None):
    try:
        # A pipe or device would hang or never end, so ask before opening.
        info = os.stat(path)
        if not stat.S_ISREG(info.st_mode):
            raise Failure("not-a-config", path)
        if info.st_size > MAX_CONFIG:
            raise Failure("too-big", path)
        with open(path, encoding="utf-8-sig") as file:
            return file.read()
    except OSError:
        raise Failure("missing-file", named or path)
    except UnicodeDecodeError:
        raise Failure("not-a-config", path)


def free_name(wanted):
    """A name no profile or saved certificate has: the importer overwrites files silently."""
    taken = set(nmcli("-t", "-e", "no", "-f", "NAME", "connection", "show").splitlines())
    files = os.listdir(CERTIFICATES) if os.path.isdir(CERTIFICATES) else []
    base = re.sub(r"[^\w .@()+-]", "-", wanted).strip(" .-")[:60] or "vpn"
    name, number = base, 1
    while name in taken or any(file.startswith(name + "-") for file in files):
        number += 1
        name = "%s (%d)" % (base, number)
    return name


def import_config(path):
    if not installed():
        raise Failure("not-installed")
    text, blocks = inline_config(read_text(path), os.path.dirname(os.path.abspath(path)))
    options = {line.split()[0] for line in text.splitlines() if line.split()}
    if "remote" not in options or not options & {"client", "tls-client", "<ca>", "ca", "pkcs12", "secret", "<secret>"}:
        raise Failure("not-a-config", path)
    name = free_name(os.path.splitext(os.path.basename(path))[0])
    with tempfile.TemporaryDirectory(dir=os.environ.get("XDG_RUNTIME_DIR")) as folder:
        copy = os.path.join(folder, name + ".ovpn")
        with open(copy, "w") as file:
            file.write(text)
        before = set(openvpn_uuids())
        done = run("nmcli", "connection", "import", "type", "openvpn", "file", copy)
    made = set(openvpn_uuids()) - before
    if done.returncode or len(made) != 1:
        raise Failure("import-failed", done.stderr or done.stdout)
    uuid = made.pop()
    try:
        data = parse_data(nmcli("-t", "-e", "no", "-g", "vpn.data", "connection", "show", uuid).strip())
        for block in ("ca", "cert", "key"):
            if block in blocks and not os.path.isfile(data.get(block, "")):
                raise Failure("incomplete", block)
        settings = ["connection.autoconnect", "no"]
        if data.get("connection-type") in ("password", "password-tls"):
            settings += ["+vpn.data", "password-flags=1"]
        if data.get("key"):
            settings += ["+vpn.data", "cert-pass-flags=%d" % (1 if key_is_encrypted(data["key"]) else 4)]
        nmcli("connection", "modify", uuid, *settings)
    except Failure:
        run("nmcli", "connection", "delete", uuid)
        raise
    return {"uuid": uuid}


# --- secrets --------------------------------------------------------------------

def keyring(action, uuid, key, secret=None):
    attributes = ["service", KEYRING, "uuid", uuid, "key", key]
    if action == "store":
        # The keyring now and then reports success and keeps an empty secret, so read it back.
        for _ in range(4):
            done = run("secret-tool", "store", "--label=OpenVPN Panel", *attributes, input=secret, timeout=120)
            if done.returncode:
                break
            if keyring("lookup", uuid, key) == secret:
                return None
        run("secret-tool", "clear", *attributes)
        raise Failure("keyring", done.stderr)
    done = run("secret-tool", action, *attributes, timeout=120)
    return done.stdout if done.returncode == 0 else ""


def forget(uuid):
    for key in ("password", "cert-pass"):
        keyring("clear", uuid, key)


def escape_secret(value):
    """nmcli trims the spaces around a value and reads backslash escapes in it."""
    return re.sub(r"\\|^\s|\s$", lambda found: "".join("\\%03o" % byte for byte in found[0].encode()), value)


def secret_file(secrets):
    """An in-memory file in the form nmcli reads, and the path a child finds it at."""
    handle = os.memfd_create("vpn", 0)
    for name, value in secrets.items():
        os.write(handle, ("vpn.secrets.%s:%s\n" % (name, escape_secret(value))).encode())
    os.set_inheritable(handle, True)
    return handle, "/proc/self/fd/%d" % handle


# --- connecting -----------------------------------------------------------------

def classify(line):
    """What a line of the OpenVPN log says went wrong, or None."""
    if "AUTH_FAILED,CRV1" in line:
        return "challenge"
    if "AUTH_FAILED" in line:
        return "auth"
    if "TLS key negotiation failed" in line:
        return "no-answer"
    if "Cannot resolve host address" in line:
        return "no-host"
    if re.search(r"private key password verification failed|bad decrypt", line, re.I):
        return "key-password"
    if re.search(r"certificate has expired", line, re.I):
        return "expired"
    return None


def log_message(line, ours):
    """The text of a journal line, if it is from an OpenVPN started since we began:
    the one before it may still be saying goodbye. ours collects those."""
    try:
        entry = json.loads(line)
        text, pid = entry["MESSAGE"], entry["_PID"]
    except (ValueError, KeyError, TypeError):
        return ""
    if not isinstance(text, str):
        return ""
    if text.startswith("OpenVPN "):
        ours.add(pid)
    return text if pid in ours else ""


def explain(output, peer):
    """What nmcli's own words mean when the log named nothing."""
    if "by user" in output:
        return "cancelled"
    if re.search(r"timed out|timeout", output, re.I):
        return "failed" if peer else "no-answer"
    return None


def watch(command, handle, seconds):
    """Run nmcli beside the OpenVPN log. The log names a failure long before nmcli gives up,
    and stopping there keeps a rejected password from being sent again."""
    env = dict(os.environ, LC_ALL="C.UTF-8")
    try:
        log = subprocess.Popen(["journalctl", "-f", "-n", "all", "--since", "@%.6f" % time.time(), "-t", "nm-openvpn", "-o", "json"],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except FileNotFoundError:
        log = None
    child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             env=env, pass_fds=(handle,))
    output, pending, problem, peer = b"", b"", None, False
    ours = set()
    deadline = time.monotonic() + seconds
    selector = selectors.DefaultSelector()
    selector.register(child.stdout, selectors.EVENT_READ)
    if log:
        selector.register(log.stdout, selectors.EVENT_READ)
    try:
        running = True
        while running and not problem and time.monotonic() < deadline:
            for key, _ in selector.select(1):
                chunk = os.read(key.fd, 65536)
                if key.fileobj is child.stdout:
                    output += chunk
                    running = bool(chunk)
                elif not chunk:
                    selector.unregister(key.fileobj)
                else:
                    *lines, pending = (pending + chunk).split(b"\n")
                    for line in lines:
                        text = log_message(line, ours)
                        peer = peer or "Peer Connection Initiated" in text
                        problem = problem or classify(text)
        if running:
            child.terminate()
            return None, problem or ("failed" if peer else "no-answer"), output.decode(errors="replace")
        code, said = child.wait(), output.decode(errors="replace")
        return code, problem or (explain(said, peer) if code else None), said
    finally:
        for process in (child, log):
            if process and process.poll() is None:
                process.kill()
            if process:
                process.wait()
                process.stdout.close()
        selector.close()


def connect(uuid, given):
    profile = find(uuid)
    if not installed():
        raise Failure("not-installed")
    wanted = [key for key, needed in (("password", profile["needsPassword"]), ("cert-pass", profile["needsKeyPassword"])) if needed]
    typed = {key: str(given.get(key) or "") for key in wanted}
    if any("\n" in value or "\r" in value or "\0" in value for value in typed.values()):
        raise Failure("bad-password")
    secrets = {key: typed[key] or keyring("lookup", uuid, key) for key in wanted}
    username = str(given.get("username") or profile["username"]).strip()
    if any(not value for value in secrets.values()) or (profile["needsPassword"] and not username):
        raise Failure("login")

    changes = []
    if profile["needsPassword"]:
        changes += ["+vpn.data", "password-flags=1"]
        if username != profile["username"]:
            if re.search(r"[\x00-\x1f]", username):
                raise Failure("bad-username")
            changes += ["+vpn.data", "username=" + username.replace("\\", "\\\\").replace(",", "\\,")]
    if profile["needsKeyPassword"]:
        changes += ["+vpn.data", "cert-pass-flags=1"]
    if changes:
        nmcli("connection", "modify", uuid, *changes)
    if profile["state"] != "disconnected":
        run("nmcli", "connection", "down", "uuid", uuid)

    handle, path = secret_file(secrets)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    try:
        code, problem, output = watch(
            ["nmcli", "--wait", str(CONNECT_SECONDS), "connection", "up", "uuid", uuid, "passwd-file", path],
            handle, CONNECT_SECONDS)
    except BaseException:
        run("nmcli", "connection", "down", "uuid", uuid)
        raise
    finally:
        os.close(handle)

    now = find(uuid)
    if code != 0 or now["state"] != "connected":
        run("nmcli", "connection", "down", "uuid", uuid)
        if problem in ("auth", "key-password") and not any(typed.values()):
            forget(uuid)
        raise Failure(problem or "failed", "" if problem else output)

    active = nmcli("-t", "-e", "no", "-g", "GENERAL.DBUS-PATH", "connection", "show", "uuid", uuid).strip()
    save_state(lambda state: state.setdefault("since", {}).update({uuid: {"path": active, "at": int(time.time())}}))
    result = {}
    if any(typed.values()):
        # The tunnel is up either way: a keyring that refuses is worth a word, not a failure.
        try:
            if given.get("remember"):
                for key, value in typed.items():
                    if value:
                        keyring("store", uuid, key, value)
            else:
                forget(uuid)
        except Failure:
            result["warning"] = "keyring"
    return result


def disconnect(uuid):
    if find(uuid)["state"] != "disconnected":
        nmcli("connection", "down", "uuid", uuid)
    return {}


# --- what goes through the tunnel -------------------------------------------------

def clean_target(text):
    """The networks a typed address, network, domain or link stands for, and the domain if it was one."""
    text = re.sub(r"^[a-z][a-z0-9+.-]*://", "", text.strip(), flags=re.I)
    network = re.fullmatch(r"([0-9.]+)/([0-9]+)", text)
    if not network:
        text = re.split(r"[/?#]", text)[0].rpartition("@")[2]
        if text.count(":") > 1:
            raise Failure("ipv6")
        text = text.split(":")[0]
    try:
        parsed = ipaddress.ip_network(text, strict=False)
        if parsed.version == 6:
            raise Failure("ipv6")
        if parsed.prefixlen == 0:
            raise Failure("everything")
        return [str(parsed)], ""
    except ValueError:
        pass
    host = text.rstrip(".").lower()
    if not re.search(r"[a-z]", host) or not re.fullmatch(r"(?=.{1,253}$)[a-z0-9_]([a-z0-9_-]{0,62})(\.[a-z0-9_-]{1,63})+", host):
        raise Failure("bad-address")
    try:
        found = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)
    except OSError:
        raise Failure("no-such-domain", host)
    return sorted({entry[4][0] + "/32" for entry in found})[:MAX_ADDRESSES], host


def route_key(route):
    """NetworkManager may write a single address without its /32."""
    return route if "/" in route or " " in route else route + "/32"


def route_add(uuid, text):
    profile = find(uuid)
    have = {route_key(route["address"]) for route in profile["routes"]}
    networks, host = clean_target(text)
    new = [network for network in networks if network not in have]
    if not new:
        return {"changed": False}
    nmcli("connection", "modify", uuid, "+ipv4.routes", ", ".join(new))
    if host:
        saved = {route["address"] for route in find(uuid)["routes"] if route_key(route["address"]) in new}
        save_state(lambda state: state.setdefault("names", {}).setdefault(uuid, {}).update({route: host for route in saved}))
    return {"changed": True}


def route_remove(uuid, address):
    if address not in [route["address"] for route in find(uuid)["routes"]]:
        raise Failure("gone")
    nmcli("connection", "modify", uuid, "-ipv4.routes", address)
    save_state(lambda state: state.get("names", {}).get(uuid, {}).pop(address, None))
    return {"changed": True}


def set_mode(uuid, mode):
    if mode not in ("split", "all"):
        raise Failure("failed", mode)
    value = "yes" if mode == "split" else "no"
    nmcli("connection", "modify", uuid, "ipv4.never-default", value, "ipv6.never-default", value)
    return {"changed": True}


def set_mtu(uuid, text):
    """Two settings: a recent server replaces tunnel-mtu with its own, but mssfix stays ours."""
    if text in ("", "0"):
        if find(uuid)["mtu"]:
            nmcli("connection", "modify", uuid, "-vpn.data", "tunnel-mtu", "-vpn.data", "mssfix")
        return {"changed": True}
    if not text.isascii() or not text.isdigit() or not MTU_RANGE[0] <= int(text) <= MTU_RANGE[1]:
        raise Failure("bad-mtu")
    nmcli("connection", "modify", uuid, "+vpn.data", "tunnel-mtu=%d" % int(text), "+vpn.data", "mssfix=%d" % int(text))
    return {"changed": True}


def delete(uuid):
    data = parse_data(nmcli("-t", "-e", "no", "-g", "vpn.data", "connection", "show", uuid).strip())
    find(uuid)
    nmcli("connection", "delete", "uuid", uuid)
    # Only the copies the importer made, and only when no other profile uses them.
    others = show_all()
    for key in ("ca", "cert", "key", "ta", "tls-crypt", "tls-crypt-v2", "extra-certs"):
        path = data.get(key, "")
        if os.path.dirname(path) == CERTIFICATES and path not in others:
            try:
                os.unlink(path)
            except OSError:
                pass
    forget(uuid)

    def drop(state):
        for part in state.values():
            part.pop(uuid, None)
    save_state(drop)
    return {}


# --- installing -------------------------------------------------------------------

def install(reason):
    command = ["pacman", "-S", "--needed", "--noconfirm", PACKAGE]
    if reason and shutil.which("omarchy-shell"):
        run("omarchy-shell", "-q", "omarchy.polkit", "expect", " ".join(command), reason)
    done = run("pkexec", *command, timeout=900)
    if done.returncode in (126, 127):
        raise Failure("cancelled")
    if done.returncode or not installed():
        raise Failure("install-failed", done.stderr[-300:])
    return {}


def status():
    return {"installed": installed(), "profiles": read_profiles()}


def main(argv):
    commands = {
        "status": (0, status), "install": (1, install), "import": (1, import_config),
        "connect": (1, lambda uuid: connect(uuid, json.loads(sys.stdin.readline() or "{}"))),
        "disconnect": (1, disconnect), "route-add": (2, route_add), "route-remove": (2, route_remove),
        "mode": (2, set_mode), "mtu": (2, set_mtu), "forget": (1, lambda uuid: forget(uuid) or {}), "delete": (1, delete),
    }
    count, command = commands.get(argv[0] if argv else "", (None, None))
    if count is None or len(argv) - 1 != count:
        print("usage: vpn.py " + "|".join(commands), file=sys.stderr)
        return 2
    try:
        print(json.dumps({"ok": True, **command(*argv[1:])}))
        return 0
    except Failure as failure:
        print(json.dumps({"ok": False, "error": failure.code, "detail": failure.detail}))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
