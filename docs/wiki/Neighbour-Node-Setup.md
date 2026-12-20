# Neighbour Node Setup (Bluetooth)

The person running the server (the **operator**) can hand ready-made nodes to neighbours (the **owners**). Owners set their own Wi-Fi from the Android app over Bluetooth, with no computer and no flashing. **Their Wi-Fi password goes straight from the phone to the node and never reaches the server.**

## The whole flow

```mermaid
sequenceDiagram
    autonumber
    actor Op as Operator
    participant S as Server
    participant N as Node (ESP32)
    actor Nb as Neighbour (app)

    Op->>S: Nodes → Create kits (N)
    S-->>Op: device tokens (once) + stickers
    Op->>N: flash firmware + token (browser flasher, Phase 2)
    Op->>Nb: hands over node with QR sticker
    Nb->>N: plugs it in
    Nb->>Nb: scans sticker (BLE name, Bluetooth code, claim code)
    Nb->>N: BLE connect (pairing window or sticker code)
    Nb->>N: home Wi-Fi name + password (stays on the node)
    N->>S: joins Wi-Fi, heartbeat (gets rules, VPN, relay config)
    Nb->>S: claim(node, claim code) → owner token
    Nb->>S: choose sound types, relay opt-in, nickname
```

## 1. Operator: create kits and stickers

*Admin → Nodes → Create kits for neighbours.* Pick how many and a name prefix (for example "Maple St"). Each kit gets:

| Item | Where it lives |
|---|---|
| Device token (shown once) | Written to the node by the flasher |
| Bluetooth name, e.g. `EST-B9BFC` | Sticker + node |
| Bluetooth code (8 characters) | Sticker + node (default Bluetooth password) |
| Claim code (10 characters) | Inside the sticker's QR |
| WireGuard keys + tunnel address | Node (see [[VPN]]) |

Print with **Print stickers** (`/admin/stickers`), about 6 cm square each:

![Printable stickers](images/stickers.png)

> Keep stickers private until handed out: whoever holds a sticker can claim that node.

The QR follows Espressif's provisioning format (`ver`, `name`, `pop`, `transport`) plus our `node`, `server` and `claim` fields, so Espressif's free *ESP BLE Provisioning* app can also set up Wi-Fi in a pinch.

## 2. Bluetooth access rules

```mermaid
stateDiagram-v2
    [*] --> Window: power on
    Window: Pairing window (default 10 s)
    Window --> Locked: window ends
    Locked: Normal operation
    note right of Window
      "open" mode: no password
      "master" mode: master password
    end note
    note right of Locked
      accepts: owner's Bluetooth password
      (sticker code until changed)
      or the operator's master password
    end note
```

| Admin setting | Options | Default |
|---|---|---|
| Pairing window | 0–60 s | 10 s |
| During the window | no password / master password | no password |
| Open pairing applies | on every power-on / only until the node has an owner | every power-on |
| Master Bluetooth password | operator's recovery password (stored as a salted hash only) | not set |

- **Owners can change the Bluetooth password** in the app. It stays on the node, and the server never sees it.
- **Forgot it?** Power-cycle the node and use the window (if open), or ask the operator to use the master password.
- **Risk to know about:** with "no password, every power-on", anyone in Bluetooth range at power-up (including after unplugging an outdoor node) can reconfigure it. Choose "only until the node has an owner" to prevent that.

## 3. What the owner can do in the app

| Feature | How |
|---|---|
| Set or change Wi-Fi | Over Bluetooth, directly to the node |
| Change the Bluetooth password | Over Bluetooth |
| See status | Online, GPS / PPS, firmware, last detection, detections by type (6 h), how it connects, VPN |
| **Choose which sounds trigger triangulation** | Pick from the types the server recognizes. The node only reports those. |
| Let other nodes relay through mine | Opt-in, see [[Relay Mesh]] |
| Give it back | Releases ownership on the server, and **Reset node** over Bluetooth erases Wi-Fi and the Bluetooth password |

An owner's choices can only *narrow* what the server allows. If the operator turns a type off server-wide, no node reports it.

## What the server stores about owners

Only a random **owner token** (hashed), an optional nickname, and the owner's choices. No names, emails, phone numbers, Wi-Fi details or Bluetooth passwords.

## Operator tools

*Nodes → (click a node)*: reprint the sticker, **New codes** (new sticker and claim code, then reprint), **Release owner**, per-node VPN and relay overrides, and download the node's VPN config.

![Nodes panel](images/admin-nodes-kits.png)
