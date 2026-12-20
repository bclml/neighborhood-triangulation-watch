# Relay Mesh (Wi-Fi Extension Between Nodes)

A node with good Wi-Fi can **extend the connection for nodes that can't reach any home network**, such as a node on a fence post at the edge of a yard.

```mermaid
flowchart LR
    R1((Home router)) --- A["Node A<br/>Wi-Fi + relay"]
    A -. hidden relay network .- B["Node B<br/>1 hop"]
    B -. relay .- C["Node C<br/>2 hops"]
    A ==>|"internet / VPN"| S[(Server)]
```

## How it works

- Built on Espressif **ESP-Mesh-Lite** (Phase 2 firmware). Each node runs its Wi-Fi client and a small hidden access point at the same time.
- A node with no home Wi-Fi joins the best nearby relay automatically, and switches if that relay goes offline.
- Up to **3 hops** by default (1–6 configurable).
- Each relayed node still runs **its own VPN tunnel** to the server. The relay only forwards encrypted packets.
- **Accuracy unaffected:** timing comes from each node's GPS clock, so network hops add delay but no location error.

## Who can use it

| | |
|---|---|
| ✅ Nodes of the same server | They receive the hidden network's key in their heartbeat |
| ❌ Phones, laptops, other devices | They don't have the key, and the network is hidden |
| ❌ Nodes of other servers | Different key |

A relay's own home Wi-Fi password is never passed to the nodes behind it.

## Consent

A node relays only if **both**:

1. the **admin** allows it (server default, with a per-node override), **and**
2. its **owner** turned on *"Let other nodes connect through mine"* in the app.

## Power and data

Relaying keeps the Wi-Fi radio fully awake: about **1–1.3 W** instead of about 0.8 W. Data use is tiny (a few KB per detection plus heartbeats).

## Admin view

*Nodes* shows each node's link: **Wi-Fi**, **Wi-Fi · relaying 2**, or **via node-ab12 (1 hop)**. The admin map draws dashed green lines from each relayed node to its relay.

## Settings

*Settings → Relay mesh*: on/off, default per node, max hops.
