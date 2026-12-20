# Privacy and Legal

> This page explains the design and points to laws hosts should check. **It is not legal advice.** The binding text for hosts is [TERMS_OF_USE.md](../blob/main/TERMS_OF_USE.md), which every new server must accept during setup.

## What the system never does

- **Never records audio.** Audio exists only in the node's RAM for a moment and is overwritten continuously.
- **Never transmits audio.** Nodes send only numbers: type, confidence, loudness, timing and position.
- **Never detects voices.** There are no speech, scream or shout classes.
- **Never shows exact node locations publicly.**

## Neighbours who host a node

- Their **Wi-Fi password** goes from the phone to the node over Bluetooth, never to the server.
- Their **Bluetooth password** stays on the node.
- The server knows an owner only by a random token (hashed), an optional nickname and their settings.
- Relaying (opt-in) carries only other sensor nodes' encrypted traffic, never phones or computers.

## Location privacy for node owners

![Privacy fuzzing](images/privacy-fuzz.svg)

- Exact coordinates are used **inside the server** for TDOA maths, and shown only to **admins**.
- Public and guest views show each node moved by a **fixed secret offset**: 150–300 m, default 200 m, set in *Settings*.
- The offset is derived from a per-server secret and the node id, so it never changes and can't be averaged away by watching the map over time.
- Public views also hide node names and ids.
- [[Federation]] peers get exact coordinates **only** if the admin marks them as trusted.

## Data kept

| Data | Where | How long |
|---|---|---|
| Detections and events | SQLite in the Docker volume | 6 hours (auto-pruned) |
| Node positions | SQLite | Until the node is deleted |
| Admin sessions | SQLite | 12 hours |
| `server.secret` | Docker volume | Forever. Back it up, never share it. |

## Laws hosts should check (examples)

| Area | Examples |
|---|---|
| Privacy / personal data | Canada: PIPEDA, BC PIPA, Quebec Law 25 · EU/UK: GDPR · US state privacy laws |
| Audio interception | Canada: Criminal Code Part VI · US: federal Wiretap Act and state "all-party consent" laws |
| Mounting equipment | Local bylaws, strata or HOA rules, landlord permission |

The official firmware doesn't record or transmit audio. **Modifying it to do so** may make a deployment illegal where you live.

## Safety features in the UI

- Every public screen shows **"Not an emergency service. Call 911."**
- Gunshot labels are presented as classifications, never facts. Admins can show every bang as just "Bang" publicly.
- Speed is shown as **"Fast vehicle (~N km/h)"**, never "speeding".
- Setup is blocked until the host accepts the Terms.

## Prohibited uses (summary)

Tracking or profiling individuals, harassment, vigilante action, presenting detections as evidence, reconstructing speech, and publishing other people's node locations. The full list is in the Terms, section 5.
