# Siren and Vehicle Tracking

Sirens and vehicles make **continuous** sound, with no single sharp onset to timestamp. Classic TDOA would cross-correlate the raw audio from different nodes, but **raw audio never leaves a node** ([[Privacy and Legal]]). So we use features instead.

## Method 1: pitch-landmark TDOA (sirens)

A "wail" or "hi-lo" siren sweeps its pitch up and down on a steady cycle. The node marks the **top** and **bottom** of each sweep with its GPS microsecond clock and sends just those times: a few numbers per 2 seconds.

![Siren pitch landmarks](images/siren-landmarks.svg)

The server takes the loudest node as the reference, matches each of its landmarks with the same kind of landmark at other nodes (only if the time gap is physically possible), and runs normal TDOA on each matched set.

**Limits:** fast "yelp" sirens sweep faster than sound crosses the node area, so matching can become ambiguous. RANSAC absorbs most mismatches.

## Method 2: loudness fit (sirens, vehicles, ambient)

Fit a position *and* a source loudness so that every node's measured dB fits the inverse square law. It needs no clock sync, but buildings and vehicles block sound, so it is much rougher.

## Both, compared

The server computes both for every siren and reports both. The admin map shows them as cyan (landmark) and orange (loudness) dots, and the [[Simulator]] scores each one against ground truth:

| Method (simulated, 12 nodes) | Median error |
|---|---|
| Pitch-landmark TDOA | **~3 m** |
| Loudness fit | ~30–60 m |
| Smoothed track | ~4 m |

The map uses landmark TDOA when it's available and confident, otherwise the loudness fit.

## Tracking, heading and the trail

Successive fixes are chained into **tracks** with an **alpha-beta filter**, a simple constant-gain Kalman filter. It predicts where the vehicle should be, then nudges the position and velocity toward each new fix. The map shows:

- a moving icon (🚨 siren, 🚗 vehicle) with a **heading arrow**;
- a **fading trail** of recent positions;
- for vehicles, a **rough speed**.

## Fast vehicles and street racing

| Tag | Rule |
|---|---|
| `fast_vehicle` | Tracked speed ≥ the admin's threshold (default 70 km/h) |
| `street_racing` | `fast_vehicle`, and the track has had loud exhaust or squealing tires |

The UI says **"Fast vehicle (~85 km/h)"** or **"Possible street racing"**, **never "speeding"**. Acoustic speed is rough (often ±30 %), there are no licence plates, and it is not evidence. Admins can hide these tags from the public map.

![Possible street racing on the public map](images/public-map-street-racing.png)
