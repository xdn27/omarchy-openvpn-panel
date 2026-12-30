# OpenVPN Panel Implementation Plan

**Goal:** an Omarchy bar plugin, `xdn27.openvpn-panel`, that sets up and runs OpenVPN profiles.
**Architecture:** `bin/vpn.py` prints one JSON object per command and is the only code that calls `nmcli`. `Service.qml` runs it and holds the state; `BarWidget.qml` draws one widget per monitor.
**Spec:** `../specs/2026-12-30-openvpn-panel-design.md`

## Global constraints
Python standard library only. Every external text is drawn as `PlainText`. Secrets only over stdin and memfd.

## Review focus
- Passwords with backslashes, colons, `#`, or spaces reach the server unchanged.
- An `.ovpn` that names certificate files next to it.
- Importing the same file twice.
- A network typed with host bits, as a URL, or as `0.0.0.0/0`.
- Cancelling while connecting.

## Tasks
- [x] 1. `vpn.py` parsing: `parse_data`, `parse_profiles`, `inline_config`, `clean_target`, `classify`; unit tests.
- [x] 2. `vpn.py` commands: `status`, `install`, `import`, `connect`, `disconnect`, `route-add`, `route-remove`, `mode`, `mtu`, `forget`, `delete`; tests with fake programs.
- [x] 3. `Model.js`, `Service.qml`, `BarWidget.qml`, `i18n`; `node --test`, rendered previews.
- [x] 4. End-to-end against a throwaway OpenVPN server: right password, wrong password, silent server, cancel.
- [x] 5. README, preview image, install into the bar.
