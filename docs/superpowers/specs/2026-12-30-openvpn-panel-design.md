# OpenVPN Panel: design

**Why.** Setting up a campus or office OpenVPN on Omarchy takes a terminal, and existing bar plugins show "connected" while NetworkManager is still trying. This plugin takes a laptop from no VPN to a working tunnel from the bar, and tells the truth about its state.

**For** anyone with an `.ovpn` file. No provider or campus data in the code.

## Goals
- Install the OpenVPN support when it is missing.
- Import an `.ovpn`, with certificates and keys checked to have arrived.
- Log in from the panel; saving the password in the login keyring is optional.
- States: disconnected, connecting, connected, failed. "Connected" only when NetworkManager says `activated`.
- Tell "password rejected" from "server not answering". Never retry after a rejection.
- Choose what goes through the VPN: everything, or listed addresses. A domain is resolved when it is added.
- Set the packet size (tunnel MTU).
- A changed setting is saved, then a reconnect is offered.
- English and Indonesian.

## Not included
WireGuard, kill switch, commercial VPN clients, two-factor challenges (reported as unsupported).

## Must not happen
A password in argv, on disk, or in a log. A profile left half imported. A saved profile's certificates overwritten by a second import.

## Approaches
1. **NetworkManager through `nmcli`, Python helper, QML panel (picked).** Same shape as Print Share; other tools see the same profiles.
2. Running `openvpn` directly: full control, but needs root and hides the VPN from NetworkManager.
3. Extending an existing plugin: none covers routes and MTU, and their status model is the part to replace.

## Builder's calls
- The login form is a page inside the panel, because the panel already takes the keyboard.
- Secrets reach `nmcli` through an in-memory file (`memfd`).
- Failures are read from the `nm-openvpn` journal; without journal access the panel reports a plain failure.
- No public-address lookup: nothing is sent to third parties.
