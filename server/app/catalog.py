"""
Sound catalogue: every event type the system knows, in one place.

NOTE FOR CONTRIBUTORS
---------------------
To add a sound type:
  1. Add an entry below (pick the right `kind`).
  2. Add the same key to `EVENT_LABELS` / `EVENT_COLORS` in
     server/frontend/src/api.ts.
  3. Add it to firmware/src/catalog.c (same order), teach the firmware
     classifier to emit it (firmware/src/classifier.c), and add a simulator
     scenario if useful.

`kind` decides how the engine locates the sound:

* ``impulse`` : a sharp onset that every node can timestamp, so it can be
                pinpointed with TDOA (3+ synced nodes) or falls back to heatmap.
* ``siren``   : a continuous sweeping tone, located with pitch-landmark TDOA
                plus a loudness fit, then tracked as it moves.
* ``vehicle`` : continuous vehicle noise (exhaust, tires, horn, alarm, pass-by).
                Located with a loudness fit and tracked, which gives an
                approximate speed for the "fast vehicle" and "street racing"
                tags.
* ``ambient`` : stationary or background sound (construction, barking) or
                sounds we mainly want to *filter out* (thunder, trains,
                aircraft) so they don't trigger false bang alerts.

`source_db` is a rough sound level at 1 m, used by the heatmap fallback and
the loudness fit (see heatmap.py). `public` is whether the type is shown on
public maps by default; admins can change this in Settings.

Human voices (speech, screams, shouting) are deliberately NOT in this
catalogue. Detecting them would move the project into audio-surveillance
territory that privacy and interception laws restrict. Do not add them.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SoundType:
    key: str
    kind: str          # impulse | siren | vehicle | ambient
    label: str
    source_db: float
    public: bool = True


CATALOG: dict[str, SoundType] = {s.key: s for s in [
    # --- impulses (TDOA) ---------------------------------------------------
    SoundType("gunshot", "impulse", "Gunshot", 150),
    SoundType("firework", "impulse", "Firework", 140),
    SoundType("backfire", "impulse", "Car backfire", 135),
    SoundType("flash_bang", "impulse", "Flash bang", 170),
    SoundType("explosion", "impulse", "Explosion / transformer", 160),
    SoundType("crash", "impulse", "Crash impact", 130),
    SoundType("impulsive_bang", "impulse", "Bang (unclassified)", 135),
    # --- sirens --------------------------------------------------------------
    SoundType("siren", "siren", "Emergency siren", 120),
    # --- vehicles (tracked) -----------------------------------------------------
    SoundType("loud_exhaust", "vehicle", "Loud muffler / revving", 110),
    SoundType("tire_squeal", "vehicle", "Squealing tires", 105),
    SoundType("car_horn", "vehicle", "Car horn", 110),
    SoundType("car_alarm", "vehicle", "Car alarm", 115),
    SoundType("vehicle_passby", "vehicle", "Vehicle", 90, public=False),  # public only when tagged fast
    # --- ambient / filters ------------------------------------------------------
    SoundType("construction", "ambient", "Construction noise", 115, public=False),
    SoundType("dog_bark", "ambient", "Dog barking", 100, public=False),
    SoundType("thunder", "ambient", "Thunder", 120, public=False),
    SoundType("train", "ambient", "Train", 110, public=False),
    SoundType("aircraft", "ambient", "Aircraft", 120, public=False),
    SoundType("helicopter", "ambient", "Helicopter", 115, public=False),
]}

KINDS = ("impulse", "siren", "vehicle", "ambient")


def kind_of(event_type: str) -> str:
    st = CATALOG.get(event_type)
    return st.kind if st else "impulse"


def types_of(kind: str) -> set[str]:
    return {k for k, s in CATALOG.items() if s.kind == kind}


# Types the server ignores until an admin turns them on (Settings -> Sound types).
DISABLED_BY_DEFAULT = {"dog_bark"}


def default_enabled() -> list[str]:
    return sorted(k for k in CATALOG if k not in DISABLED_BY_DEFAULT)


def default_hidden_public() -> list[str]:
    return sorted(k for k, s in CATALOG.items() if not s.public)


# Regex used by the API to validate incoming event_type values.
EVENT_TYPE_PATTERN = "^(" + "|".join(sorted(CATALOG)) + ")$"
