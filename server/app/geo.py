"""
Geometry helpers: distances, a local metric frame, and privacy fuzzing.

NOTE FOR CONTRIBUTORS
---------------------
* All solver maths happens in a *local flat frame* (metres east `x`, metres
  north `y`) centred on the event's nodes. At a 1.5 km scale the flat-earth
  (equirectangular) approximation is off by well under 1 cm, far below
  acoustic timing error, so we avoid heavier geodesy libraries.
* Privacy fuzzing gives each node a *fixed* offset derived from a server
  secret and the node id (an HMAC). This matters: if we added fresh random
  noise every time, someone could average many map snapshots and recover
  the true position. A stable offset can't be averaged away.
"""
from __future__ import annotations

import hashlib
import hmac
import math
from dataclasses import dataclass

EARTH_RADIUS_M = 6_371_008.8


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def offset_latlon(lat: float, lon: float, east_m: float, north_m: float) -> tuple[float, float]:
    """Move a point by (east, north) metres."""
    dlat = math.degrees(north_m / EARTH_RADIUS_M)
    dlon = math.degrees(east_m / (EARTH_RADIUS_M * math.cos(math.radians(lat))))
    return lat + dlat, lon + dlon


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial compass bearing from point 1 to point 2 (0 = north, 90 = east)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


@dataclass(frozen=True)
class LocalFrame:
    """Flat east/north metre frame centred on (lat0, lon0)."""

    lat0: float
    lon0: float

    @property
    def _kx(self) -> float:  # metres per degree of longitude here
        return math.radians(1) * EARTH_RADIUS_M * math.cos(math.radians(self.lat0))

    @property
    def _ky(self) -> float:  # metres per degree of latitude
        return math.radians(1) * EARTH_RADIUS_M

    def to_xy(self, lat: float, lon: float) -> tuple[float, float]:
        return (lon - self.lon0) * self._kx, (lat - self.lat0) * self._ky

    def to_latlon(self, x: float, y: float) -> tuple[float, float]:
        return self.lat0 + y / self._ky, self.lon0 + x / self._kx

    @classmethod
    def around(cls, points: list[tuple[float, float]]) -> "LocalFrame":
        """Frame centred on the mean of (lat, lon) points."""
        lat = sum(p[0] for p in points) / len(points)
        lon = sum(p[1] for p in points) / len(points)
        return cls(lat, lon)


def fuzz_point(secret: bytes, node_id: str, lat: float, lon: float, radius_m: float) -> tuple[float, float]:
    """Return a privacy-fuzzed position for a node.

    The offset is deterministic per (secret, node_id), so the public marker
    stays still and can't be averaged back to the true spot. Its distance is
    between 35% and 100% of `radius_m`, which avoids offsets so small that
    the marker sits on the real house.
    """
    digest = hmac.new(secret, node_id.encode(), hashlib.sha256).digest()
    u1 = int.from_bytes(digest[0:8], "big") / 2**64
    u2 = int.from_bytes(digest[8:16], "big") / 2**64
    angle = 2 * math.pi * u1
    # sqrt keeps points uniform over the ring's *area*, not bunched inward.
    rmin = 0.35
    dist = radius_m * math.sqrt(rmin**2 + (1 - rmin**2) * u2)
    return offset_latlon(lat, lon, dist * math.sin(angle), dist * math.cos(angle))
