# Simulator

The simulator lets anyone test the full system with **4–20 virtual GPS-synced nodes**: TDOA maths, echo rejection, siren and vehicle tracking, federation and the map animations. No hardware needed.

![Simulator panel](images/admin-simulator-siren.png)

## Scenarios

| Scenario | What happens |
|---|---|
| `siren` | Emergency vehicle drives across the area at ~54 km/h with a 5 s wail |
| `gunshot` | One gunshot |
| `fireworks` | 6–12 bangs within ~150 m of one spot, 0.8–2.5 s apart |
| `backfire` | One car backfire |
| `flash_bang` | One flash bang |
| `explosion` | One explosion / transformer blast |
| `crash` | 4 s of squealing tires, then a crash impact |
| `street_racing` | Car at ~120 km/h with loud exhaust, squealing tires and 2 backfires |
| `car_alarm` | Parked car alarm for 30 s |
| `construction` | Jackhammer for 30 s (hidden from public by default) |
| `thunder` | Thunder (should be recognized and kept off the public map) |

## Knobs

| Setting | Effect |
|---|---|
| Virtual nodes | 4–20 |
| Node spread | Radius of the node area (200–1400 m) |
| Fraction with GPS/PPS sync | Unsynced nodes can only feed the heatmap |
| Onset timing jitter | Random onset error per node (ms) |
| Echo probability | Chance a node hears only a late reflection (20–300 ms) |
| Packet loss | Chance a detection never arrives |
| Federation split | Half the nodes act as a neighbouring server |

## How it works

```mermaid
flowchart LR
    P["Physics model<br/>arrival = emit + d/c + jitter (+ echo)<br/>level = source dB - 20 log10 d"] --> Q[Time-ordered schedule]
    Q -->|real time| I["Engine.ingest()<br/>(same path as real nodes)"]
    Q -->|federation split| F["FederationService.receive()"]
    Q -->|ground truth| T["Admin map: yellow ✕"]
    I --> E[Solved events] --> S["Scoring vs truth<br/>(error table)"]
```

Sirens also get **pitch landmarks**. Each sweep top and bottom is "emitted" at the moving vehicle's position and timestamped at every node.

## Reading the error table

| Row | Meaning |
|---|---|
| TDOA pinpoint | Bang solved by TDOA |
| Heatmap fallback | Bang with too few synced nodes |
| Siren: pitch-landmark TDOA | Method 1 for sirens |
| Siren: loudness fit | Method 2 for sirens and vehicles |
| Smoothed track | Position after the tracking filter |

For moving sources, the error is the distance to the closest point on the true path during the event's time window.

## Using it in development

```bash
cd server
pytest -q                       # includes a real-time gunshot scenario
```

Before and after a change to `tdoa.py`, `siren.py` or `grouping.py`, run the same scenario with a fixed `seed` (API: `POST /api/admin/simulator/start`) and put both error tables in your pull request.
