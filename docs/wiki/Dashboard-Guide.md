# Dashboard Guide

## Public map

![Public map with fireworks](images/public-map-fireworks.png)

| Element | Meaning |
|---|---|
| 🚨 moving icon + fading trail | Siren track. The arrow shows heading. |
| 🚗 moving icon | Vehicle track (loud exhaust, tires, horn, fast vehicle…) |
| Expanding rings + dot | A bang: gunshot, firework, backfire, flash bang, explosion, crash |
| Dashed circle | Location uncertainty (about 1 sigma) |
| Soft discs | Heatmap fallback: roughly where the sound came from |
| Small dots | Sensors (positions shifted for privacy). Green = GPS synced, yellow = not synced, grey = offline. |
| Bottom slider | **1-hour replay.** Drag left to go back in time, press **Go live** to return. |
| Right panel | Recent events with confidence, node count and accuracy |

Viewers can install the map as an app (PWA): browser menu → *Install*.

## Admin console (`/admin`)

The admin map shows **exact** node positions, simulator ground truth, and both siren methods.

### Simulator
See [[Simulator]].

### Nodes
Create kits or register a node. For an indoor node without GPS, tick *Indoor* and click the map to set its fixed address. Each node has a **Flash** button that opens the Flash tab with that node picked.

### Flash
Flash an ESP32-S3 over USB from the browser. See [[Flashing Nodes]].

### Federation
See [[Federation]].

![Federation panel](images/admin-federation.png)

### App pairing
Shows a QR code containing the server URL and **guest key** for the Android app, plus a web link with the key for private maps. *Rotate guest key* invalidates old pairings.

![App pairing](images/admin-pairing.png)

### Settings
Server name, privacy radius, temperature, public access, [[Sound Types]], fast-vehicle threshold, default map centre and [[Automatic Updates]].

![Settings](images/admin-settings.png)
