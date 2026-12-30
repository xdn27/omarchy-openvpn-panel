# Flow view: design

**Why.** See at a glance which app talks to what, and whether it goes through the VPN or straight out.

## Goals
- A **See flows** button opens a wider page in the same panel: apps, then paths (VPN, direct), then destinations.
- Light dots move with the data: upload to the right, download to the left. More traffic is faster and thicker.
- The VPN path has the accent color and a heavier line; direct is dimmer. Never color alone.
- Pointing at a node lights only its flows and shows address, port and speed.
- The 6 busiest apps and 8 busiest destinations; the rest become "others". Loopback and local container traffic is hidden.
- Updated every second, only while the page is open. A flow that ended stays for five seconds, faint and marked "just now"; no other history is kept.
- A button beside Back keeps the picture on screen in a small window that can be moved and resized, like a video's picture-in-picture.
- With the VPN down everything shows as direct. With animations off the picture is still, and still updates.
- Destination names: listed domains first, then reverse DNS; the address when there is none.

## Limits
Per-connection speed exists for TCP only; UDP flows show without a number. Path totals come from the interfaces and include UDP; the direct total is the real network minus the tunnel it carries, so it is approximate. Processes of other users have no name.

## Must not happen
Needing root. Sampling while the page is closed. A slow DNS answer holding up the picture. Names from DNS rendered as markup.

## Approaches
1. **`ss` sampled by a Python helper, drawn in QML (picked).** Works without root, no new dependency.
2. Packet capture or eBPF: exact UDP numbers, but needs root.
3. A browser page with a graph library: outside the panel and the theme.

## Builder's calls
- One long-running helper prints a JSON line a second, so rates are differences between its own samples.
- The path is decided by the interface the kernel routes the address through.
- The small window carries the title Omarchy's own picture-in-picture rule looks for, so it floats and is pinned without any Hyprland settings of ours. It shows fewer rows, at half the frame rate.
- Reverse DNS asks the system's resolver, only while the page is open; the README says so.
