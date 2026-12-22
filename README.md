# TP-Link Festa SNMP Tracker for Home Assistant

Tracks Wi-Fi clients of a TP-Link Festa access point as `device_tracker` entities that you can assign to a Person. It asks the AP directly over your LAN with read-only SNMPv2c. No cloud, YAML or extra packages.

Client table confirmed on a **Festa F52-Outdoor**. Other Festa models may work if they expose the same table (`1.3.6.1.4.1.11863.10.1.1.2.1.2`).

## Before you start

1. In the Festa controller, open your site, then **Settings > Services > SNMP**. Turn on SNMPv1/v2c and set a community string.
2. Reserve a fixed IP address for the AP in your router.
3. Make sure each phone keeps the same MAC address on your home Wi-Fi. A random MAC that stays fixed per network also works; if you use several network names, track one MAC for each.

## Install

1. In HACS (**Settings > Marketplace** from Home Assistant 2026.11), open **Custom repositories**. Add this repository's URL with the type **Integration**.
2. Download **TP-Link Festa SNMP Tracker** and restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration** and search for **Festa**.
4. Enter the AP's IP address and community string.
5. The next screen lists the MACs connected right now. Enter the ones to track, one per line:

   ```text
   My phone Festa=AA:BB:CC:DD:EE:01
   Second phone Festa=AA:BB:CC:DD:EE:02
   ```

6. Go to **Settings > People** and add the new trackers next to each person's existing ones.

To change the tracked clients or timing later, click **Configure** on the integration. For another AP, add the integration again.

## How it behaves

| Situation | Tracker state |
| --- | --- |
| Client is on this AP | `home` |
| Client has been gone longer than the away delay (default 30 s) | `not_home` |
| AP does not answer for longer than the away delay | `unavailable`, which a Person ignores |

The AP is checked every 10 seconds by default.

SNMPv2c is not encrypted, so use it only on a network you trust.
