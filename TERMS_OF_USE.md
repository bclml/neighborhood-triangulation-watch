# Terms of Use

Version 2026-12-20. These terms apply to anyone who runs ("hosts") an Neighborhood Triangulation Watch server, installs a sensor node, connects servers through federation, or views a live map or the companion app.

**This document is a template written by open-source contributors, not legal advice.** Laws differ by country, province, state and city. If you host a server, check these terms against the laws where you operate, and get qualified legal advice before any large or public deployment.

## 1. Not an emergency service

- This system is **informational only**. It is not monitored, not connected to police, fire or ambulance services, and may be offline at any time.
- **In an emergency, call 911** (or your local emergency number). Never wait for, or rely on, this system to report or confirm an emergency.
- Do not use the map to chase, follow, block or interfere with emergency vehicles.

## 2. Accuracy and classification

- Sound classification (siren, firework, gunshot, bang) is automatic and **can be wrong**. A "gunshot" label is a statistical guess from a small microcontroller, not proof that a firearm was used.
- Locations are estimates. Echoes, wind, traffic, buildings and clock errors can put an event tens or hundreds of metres away from where it happened. Heatmap circles are approximate areas, not positions.
- Never accuse, confront or report any person based only on this system's output.

## 3. Privacy by design (what the official software does)

- Audio is processed **only in the volatile memory (RAM) of each sensor node**. Raw audio is never saved, recorded or transmitted off the device.
- Nodes send only derived numbers: event type, confidence, loudness, timing, GPS position and sync status.
- Exact node positions are used inside the server for location maths only. Public and guest views show node positions shifted by a fixed 150 to 300 metre privacy offset, and never show node names or ids.
- Event history is kept for a limited time (6 hours by default in the official build) and then deleted automatically.

## 4. Responsibilities of hosts

If you run a server or install nodes, **you** are responsible for the deployment, and you agree to:

- **Follow privacy and data-protection laws** that apply to you. Examples include Canada's PIPEDA, British Columbia's PIPA, Quebec's Law 25, the EU and UK GDPR, and US state privacy laws. Depending on where you are, you may be the "controller" or "organization" responsible for the data your server holds.
- **Follow audio interception and recording laws.** Many places restrict capturing private conversations, for example Part VI of Canada's Criminal Code, the US federal Wiretap Act, and US state "all-party consent" laws. The official firmware never records or transmits audio. You must not modify or configure your deployment to record, store, stream or transcribe audio, or to capture speech, unless that is clearly lawful where you operate and everyone affected has given any consent the law requires.
- **Get permission** from the owner or occupant before installing a node on any property, window or building that isn't yours.
- **Tell your community.** Publish who runs the server, what it detects, what it stores, how long data is kept, and how to contact you. A notice on the map page or a community post is a good start.
- **Respond to people's privacy requests** (access, correction, deletion) as your local law requires.
- **Hand out nodes responsibly.** Tell each neighbour who runs the server and what it does before giving them a node, keep printed stickers private until handed out (a sticker lets its holder claim the node), and set a master Bluetooth password so you can recover nodes.
- **Secure your server.** Use a strong admin password, keep the software updated, protect the data volume and the `server.secret` file, and use HTTPS when exposing the server to the internet.
- **Follow local bylaws** on mounting equipment, and electrical and radio safety rules for any hardware you build.

## 4a. Neighbours who look after a node ("node owners")

If someone gives you a sensor node to run at your home:

- You choose your home's Wi-Fi in the app over Bluetooth. **Your Wi-Fi password goes only to the node, never to the server or its operator.** Your Bluetooth password likewise stays on the node.
- The server stores a random owner token for your app. It does not store your name, email or phone number.
- You can choose which sound types your node reports, let other nodes extend their Wi-Fi through yours (relay), and give the node back at any time.
- If you allow relaying, only other sensor nodes of the same server can connect through your node, using very little data. Phones and computers cannot.
- Only install the node where you have the right to, and keep it away from places where people expect privacy (for example, don't aim it into a neighbour's yard or window).
- The server's operator (not the open-source contributors) is responsible for that server and its data. Contact them with questions or privacy requests.

## 5. Prohibited uses

You must not use this software, its data, or any deployment of it to:

- identify, track, profile, monitor or surveil any individual person, household or vehicle occupant;
- harass, intimidate, threaten, stalk or discriminate against anyone;
- organise vigilante action, or confront people based on detections;
- present detections as evidence of a crime without independent verification by the proper authorities;
- record, reconstruct or infer speech or private conversations;
- publish exact sensor locations of other people's nodes without their consent;
- break any law, or help anyone else break one.

## 6. Federation (connecting servers)

- Connect only to servers whose hosts you know and who have agreed to these terms.
- Share **exact** node coordinates only with peers you trust and have an agreement with. Untrusted peers receive privacy-fuzzed positions only.
- Each host remains responsible for the data their own server stores, including data received from peers.

## 7. Contributors and community audio samples

- Calibration audio submitted to the project must be recorded lawfully, with the consent of anyone recorded, and must contain **no speech or identifiable people**.
- By contributing code or samples you agree to license them under the project's MIT License.

## 8. Viewers

- By viewing a live map or using the companion app, you accept sections 1, 2 and 5.
- Location alerts in the app use your phone's GPS on your phone only. The official app does not send your location to the server.

## 9. No warranty and limitation of liability

- The software is provided **"as is", without warranty of any kind**, as stated in the MIT License included with it.
- To the fullest extent the law allows, the contributors are not liable for any damage, injury, loss or legal consequence arising from using, hosting or relying on this software or its output.

## 10. Changes

- These terms may be updated in new releases. The version date is at the top. Hosts are asked to accept the current version when setting up a server.
- Questions about a specific deployment go to that server's host, not to the open-source contributors.
