# VPN (WireGuard)

The server can run its own **WireGuard** VPN, used for:

- **node ↔ server**: each node gets its own encrypted tunnel, switchable per node;
- **server ↔ server**: federation traffic goes through a tunnel, switchable per peer.

With the VPN off, everything uses HTTPS over the internet as before.

```mermaid
flowchart LR
    subgraph Homes["Neighbours' homes (any ISP)"]
        N1[Node] -->|"UDP, dials out"| I((Internet))
        N2[Node] --> I
    end
    I -->|"UDP 51820 forwarded"| R[Server's router]
    R --> W["vpn sidecar<br/>wg0 10.x.y.1"]
    W --- T["tracker API<br/>(same network namespace)"]
    T <-->|"tunnel, optional"| P[Neighbouring server]
```

## Does it work across different ISPs?

**Yes.** WireGuard is ordinary UDP over the internet.

- **Nodes** dial out from behind home routers. A 25-second keep-alive keeps the path open, so no router setup is needed at neighbours' homes.
- **The server** must be reachable on one UDP port (default **51820**). Forward it on the router, and use a DNS name (dynamic DNS if the home IP changes).
- **CGNAT exception:** some ISPs (many mobile, satellite and some fibre plans) put you behind carrier-grade NAT, so nothing can connect in. Options: ask the ISP for a public IPv4, use IPv6, or run the server (or just a WireGuard relay) on a small VPS.
- **Server to server:** at least one side must be reachable.

## Turning it on

1. Start the sidecar: `docker compose --profile vpn up -d` (or put `COMPOSE_PROFILES=vpn` in `.env`).
2. *Settings → WireGuard VPN*: tick **VPN on**, enter your **public address** (for example `sirens.example.org`) and the port.
3. Forward UDP 51820 on your router to the server machine.
4. Choose whether nodes use it **by default**, and override per node in *Nodes*.

The settings show whether the helper container is running. *Nodes* shows each node's tunnel: **up**, **waiting** (no handshake yet) or **stale**.

## Security model

- A node switched to VPN must send detections **from its tunnel address**. A copied device token is useless from anywhere else.
- **Heartbeats** are allowed outside the tunnel, so a node can always fetch its tunnel config after being switched to VPN.
- Nodes can reach **only the server** through the tunnel. IP forwarding is off, so nodes can't see each other or your LAN.
- The main server container stays unprivileged. Only the small `vpn` sidecar has `NET_ADMIN`.
- Each server uses a random private `/20` (for example `10.88.176.0/20`), so federated servers rarely collide.

## Server-to-server

1. Both servers turn the VPN on.
2. In *Federation*, each admin copies **This server's VPN details** (an `estvpn1:…` string) and sends it to the other.
3. When adding (or editing) the peer, tick **Connect through the VPN** and paste their string.

Federation batches then go to `http://<their tunnel IP>:8000` through the tunnel, and inbound batches from that peer must arrive through it.

## Files

| File | Written by | Purpose |
|---|---|---|
| `/data/wireguard/server.key` | tracker | Server private key (back it up, never share) |
| `/data/wireguard/wg0.conf` | tracker | Generated config (don't edit) |
| `/data/wireguard/status.txt` | sidecar | `wg show` output for the dashboard |

Code: `server/app/vpn.py` (config) and `vpn/run.sh` (applies it).
