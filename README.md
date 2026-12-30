# OpenVPN Panel

An Omarchy bar widget that takes an `.ovpn` file to a working VPN: import it, log in, and choose what goes through it, all from the bar.

![OpenVPN Panel](preview.png)

![See flows](preview-flows.png)

- **Set up from nothing.** Installs OpenVPN support if it is missing, imports the file, and checks that every certificate and key arrived.
- **An honest status.** “Connected” appears only when NetworkManager says the tunnel is up, not while it is still trying.
- **Errors that say what to do.** A rejected password and a server that does not answer are told apart. A rejected password is never sent a second time.
- **Choose what uses the VPN.** Everything, or only the addresses, networks and domains you list.
- **See flows.** A live picture of which app talks to what, and whether it goes through the VPN or straight out. Dots move with the data; more traffic is faster and thicker. Right-click the shield to go straight there. The button beside **Back** keeps it on screen in a small window, on every workspace. A flow that ends stays for five seconds, faint, so short ones are not missed.
- **Packet size**, for networks where pages hang behind a VPN, such as phone hotspots.
- English and Indonesian; follows the Omarchy language setting live.

## Requirements

- Omarchy with the Quickshell-based shell (plugin `schemaVersion` 1), with NetworkManager and `/usr/bin/python3`
- `networkmanager-openvpn`, which the panel offers to install

## Install

```bash
omarchy plugin add https://github.com/xdn27/omarchy-openvpn-panel.git --enable
```

Then click the shield in the bar and choose **Import .ovpn**.

## Good to know

- **Profiles are ordinary NetworkManager profiles.** They also work with `nmcli` and other tools, and existing OpenVPN profiles show up here.
- **Passwords** go to your login keyring, and only if you leave **Save password** on. They never appear in a command line or on disk.
- **Domains** are turned into addresses when you add them. If a server moves, remove the domain and add it again.
- **Everything / Listed addresses:** networks that the server itself announces use the VPN in both cases.
- **Settings apply on the next connection**, so the panel offers a reconnect after a change.
- **Failure reasons** come from the system journal. Accounts that may not read it see a general message.
- **See flows** reads connections once a second, only while that page is open, and forgets a flow five seconds after it ends. To name the destinations it asks your DNS server about their addresses. Speeds per connection exist for TCP only; UDP, which browsers use a lot, is drawn dashed. The totals for each path include both; the one for Direct is worked out by taking the tunnel's own traffic off, so it is approximate. Containers' own connections are not listed.
- Apart from those DNS questions nothing is sent to third parties; the panel does not look up your public address.

Not supported: WireGuard, kill switches, servers that ask for a second code, and IPv6 addresses in the list.

## Tests

```bash
./run-tests            # also imports and deletes a throwaway NetworkManager profile
./run-tests --docker   # also logs in to a throwaway OpenVPN server
tests/preview.sh DIR   # draws the panel in each state
```

## License

MIT
