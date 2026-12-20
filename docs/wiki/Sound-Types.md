# Sound Types

Every type is defined once in `server/app/catalog.py`. The server admin chooses which types to **recognize** and which to **show publicly**: *Admin → Settings → Sound types*.

![Sound type switches](images/admin-sound-types.png)

- **Recognize off:** the server discards that type, and nodes learn from their heartbeat reply to stop sending it.
- **Public off:** admins still see it, but the public map and app don't.

## Bangs: pinpointed by TDOA

| Type | Key | Notes |
|---|---|---|
| Gunshot | `gunshot` | Never treat as proof (see [[Privacy and Legal]]) |
| Firework | `firework` | |
| Car backfire | `backfire` | A separate class also cuts false gunshot alerts |
| Flash bang | `flash_bang` | Stun grenade |
| Explosion / transformer | `explosion` | Includes electrical transformer blowouts |
| Crash impact | `crash` | Collision or glass break |
| Bang (unclassified) | `impulsive_bang` | When the classifier isn't sure |

## Sirens

| Type | Key | Notes |
|---|---|---|
| Emergency siren | `siren` | Wail / yelp / hi-lo, see [[Siren and Vehicle Tracking]] |

## Vehicles: tracked while moving

| Type | Key | Public by default |
|---|---|---|
| Loud muffler / revving | `loud_exhaust` | yes |
| Squealing tires | `tire_squeal` | yes |
| Car horn | `car_horn` | yes |
| Car alarm | `car_alarm` | yes |
| Vehicle pass-by | `vehicle_passby` | only when tagged *fast vehicle* |

## Background and filters

| Type | Key | Recognized by default | Public by default |
|---|---|---|---|
| Construction noise | `construction` | yes | no |
| Dog barking | `dog_bark` | **no** | no |
| Thunder | `thunder` | yes | no |
| Train | `train` | yes | no |
| Aircraft | `aircraft` | yes | no |
| Helicopter | `helicopter` | yes | no |

Thunder, trains and aircraft are recognized mainly so the classifier has somewhere to put them instead of calling them "explosion" or "bang".

## Deliberately not supported

**Human voices**: speech, screaming, shouting. Detecting them moves into audio surveillance that interception and privacy laws restrict. Please don't add them.

## Adding a new type

1. Add a `SoundType(...)` line in `catalog.py` with its kind, label, rough source level at 1 m, and public default.
2. Add its label and colour in `server/frontend/src/api.ts`.
3. Add a simulator scenario if it helps testing.
4. Teach the firmware classifier (Phase 2) and add calibration samples.
