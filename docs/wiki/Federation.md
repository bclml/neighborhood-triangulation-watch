# Federation

A siren crossing from one neighbourhood into the next is heard by nodes on **two servers**. Federation lets servers share their nodes' detections, never audio, so boundary events are triangulated with every node that heard them.

## Topologies

```mermaid
flowchart TB
    subgraph P2P["Peer-to-peer"]
        A1[Server A] <--> B1[Server B]
        B1 <--> C1[Server C]
        A1 <--> C1
    end
    subgraph HUB["Hub-and-spoke"]
        S1[Spoke: North] --> H[Hub: area-wide map]
        S2[Spoke: South] --> H
        S3[Spoke: East] --> H
    end
```

| Role (as seen from *this* server) | We send to them | We accept from them |
|---|---|---|
| **peer** | ✅ | ✅ |
| **hub** (they are the master map) | ✅ | — |
| **spoke** (we are their hub) | — | ✅ |

## Connecting two servers (peer)

1. **Server A** admin → *Federation* → add *peer* "Server B". A shows an **inbound key** once. Send it to B's admin privately.
2. **Server B** admin → add *peer* "Server A" with A's URL and that key. B shows its own inbound key. Send it back.
3. **Server A** admin → edit the peer to set B's URL and B's key.
4. Tick **Trusted: share exact coordinates** only if you have an agreement with that host.

![Federation panel](images/admin-federation.png)

## What is sent

```mermaid
sequenceDiagram
    participant N as Node on A
    participant A as Server A
    participant B as Server B
    N->>A: detection
    A->>A: ingest locally
    A->>B: POST /api/federation/ingest (X-Federation-Key)<br/>{origin_server_id, hop, detections[...]}
    B->>B: skip if already seen (origin, detection_id)
    B->>B: ingest as node "peer:A:node-x"
    B->>B: solve jointly with its own nodes
```

| Peer trusted? | Coordinates sent | Joint TDOA? |
|---|---|---|
| Yes | exact, `precise: true` | ✅ |
| No | fuzzed, `precise: false` | heatmap only |

Fuzzing would ruin TDOA: 300 m of position error equals about 0.9 s of timing error.

## Over the VPN (optional)

Each peer can be switched to **WireGuard**: batches then travel through an encrypted tunnel between the two servers instead of the public URL. Exchange `ntwvpn1:…` strings in the Federation panel. See [[VPN#server-to-server]].

## Loops and duplicates

- Every detection carries `(origin_server_id, detection_id)` and a **hop count**.
- Receivers drop anything already seen, never send it back to the sender, and stop after **2 hops**.
- Simulated nodes are never forwarded to real peers.

## Testing without a second server

In the [[Simulator]], tick **"Half the nodes belong to a simulated neighbouring server"**. Their detections enter through the real federation receive path.
