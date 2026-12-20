# FAQ

**Does it record what people say?**
No. Audio never leaves the node's memory and is never saved. There are no voice classes. See [[Privacy and Legal]].

**Can it replace calling 911?**
No. It's informational only, unmonitored and sometimes wrong.

**How accurate is it?**
In the simulator, bangs are usually within about 1 m and sirens within about 3 m. Real deployments will be worse (metres to tens of metres) because of echoes, wind and onset-picking error. See [[How Location Works]].

**Why does it say "Fast vehicle" and not "speeding"?**
Acoustic speed is a rough estimate with no plates, and it is not evidence. See [[Siren and Vehicle Tracking]].

**Do I need GPS on every node?**
For pinpointing, yes, with PPS. Indoor nodes without GPS still help through the heatmap.

**How many nodes do I need?**
At least 3 synced nodes must hear a sound to pinpoint it, and 4 or more lets the server reject echoes. Aim for nodes 200–600 m apart around the area.

**Can my neighbour's server see my node's exact location?**
Only if your admin marks their server as trusted in [[Federation]].

**Can I turn off gunshot (or any) detection?**
Yes: *Settings → Sound types → Recognize*. See [[Sound Types]].

**Why is the map blank?**
Map tiles come from OpenStreetMap, so the viewer's browser needs internet access.

**Can my neighbour's node use my Wi-Fi?**
Only if you turn on relaying in the app, and then only other sensor nodes can, never phones or computers. See [[Relay Mesh]].

**Does the operator learn my Wi-Fi password?**
No. It goes from your phone to the node over Bluetooth only.

**How much power does a node use?**
About 0.7–0.9 W (about $1 a year), or 1–1.3 W as a relay. See [[Power and Placement]].

**Does the VPN work if my ISP is different from the server's?**
Yes. Only the server needs one reachable UDP port (and no CGNAT). See [[VPN]].

**Where's my data?**
In the Docker volume `tracker-data`. Detections and events are deleted after 6 hours.
