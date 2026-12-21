# How Location Works

Bangs (gunshots, fireworks, backfires, flash bangs, explosions, crash impacts) have a sharp onset that every node can timestamp. That makes them ideal for **TDOA**: Time Difference of Arrival.

## 1. Microsecond time from GPS

Each node's GPS module outputs a **PPS** (pulse-per-second) signal, exactly aligned to UTC. The firmware uses it to keep a microsecond clock that agrees with every other node. So when two nodes say "I heard it at 12:00:03.412 518", those times are directly comparable.

> The clock is accurate to about a microsecond, which is 0.3 mm of sound travel. The real limit is how precisely the onset is picked out of noisy, echoey audio: usually 0.1 to 2 ms, which is 3 cm to 70 cm per node.

## 2. Hyperbolas

Sound travels at about 343 m/s (it depends on temperature; set yours in [[Configuration]]). If node 2 hears a bang 0.5 s after node 1, the source is 171 m closer to node 1 than to node 2. All points with that distance difference form a **hyperbola**. Each extra node adds another hyperbola, and the source is where they cross.

![TDOA hyperbolas](images/tdoa-hyperbolas.svg)

In code (`tdoa.py`) we solve the equivalent, easier problem: find the position *and* the emission time that best explain every arrival time, using SciPy least squares.

| Nodes heard it | Result |
|---|---|
| 3 synced | Exact fit. Can't detect bad data, so confidence is reduced. |
| 4+ synced | Over-determined. Outliers can be detected and removed. |
| fewer than 3 synced | Heatmap fallback (section 5) |

## 3. Throwing out echoes (RANSAC / MSAC)

In a city, a node may only hear a **reflection** off a building. Its arrival is late by tens of milliseconds, which is tens of metres of error. One bad node can wreck a plain fit.

![RANSAC rejecting an echo](images/ransac-echo.svg)

The solver:

1. Fits many 4-node subsets.
2. Scores each fit with **MSAC**: an agreeing node costs its squared miss, a disagreeing node costs a flat penalty. A tight fit on 4 nodes beats a sloppy fit that barely includes 5.
3. Keeps the best fit's agreeing nodes and refits on those.
4. Prunes any remaining node that misses by more than a few metres.

Admins see which nodes were inliers and outliers in the event details.

## 4. Grouping, duplicates and echo leftovers

Before solving, `grouping.py` decides which detections belong to the same sound:

- within **1.5 km** and **4.5 s** of the cluster's first detection (4.5 s is how long sound takes to cross 1.5 km);
- one detection per node per bang;
- **physical consistency:** two nodes can't hear the same bang further apart in time than sound needs to travel between them. A detection must pass this against at least half the cluster.

After solving, the engine also:

- **merges duplicates:** two solutions with the same emission time (within 0.3 s) and position are one bang;
- **drops echo leftovers:** a tiny 1–2 node cluster right after a well-solved bang is its echo.

## 5. Heatmap fallback

With fewer than 3 synced nodes (or indoor nodes with no GPS), the server estimates a rough **range** from loudness using the inverse square law (about 6 dB quieter for each doubling of distance) and draws a translucent circle per node. The event is placed at the loudness-weighted centre. Treat it as "somewhere around here".

With only one or two nodes, that centre is built from the nodes' exact positions (with one node it *is* the node's position). So the public map and the app place these events at the centre of the nodes' **fuzzed** positions instead, with an uncertainty of at least the privacy radius, and leave out the per-method breakdown. Admins still see the exact estimate.

## Measured accuracy (simulator)

| Scenario (12 nodes, 0.5 ms jitter, 10–15 % echoes) | Median error |
|---|---|
| Single gunshot / backfire | 0.1–0.4 m |
| Fireworks show | 0.1–0.3 m |
| Same with 2 echo nodes out of 6 | usually < 1 m, occasionally wrong |

Real-world numbers will be worse: onset picking, wind, wrong GPS fixes. Expect metres to tens of metres.
