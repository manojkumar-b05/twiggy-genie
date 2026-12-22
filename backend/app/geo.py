"""Distance and ETA helpers.

ETA rule from the dataset README:
    Delivery ETA = prep_minutes + travel time from the restaurant's lat/lng
                   to the user's address.

The user's "address" is their saved coordinates when present, otherwise the
centre of their city. Travel time uses the haversine distance and a fixed,
configurable average speed. There is no live GPS or traffic integration, and
none is claimed.
"""

from __future__ import annotations

import math

from .config import settings

# City centres used when the user has not saved exact coordinates.
CITY_CENTERS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}

EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in kilometres."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def travel_minutes(distance_km: float, speed_kmh: float | None = None) -> int:
    speed = speed_kmh or settings.avg_speed_kmh
    if distance_km <= 0:
        return 0
    minutes = distance_km / speed * 60.0
    return max(1, math.ceil(minutes))


def user_location(
    *,
    city: str | None,
    lat: float | None = None,
    lng: float | None = None,
) -> tuple[float, float, str]:
    """Return (lat, lng, source) for a user profile."""
    if lat is not None and lng is not None:
        return float(lat), float(lng), "saved_coordinates"
    if city and city in CITY_CENTERS:
        c_lat, c_lng = CITY_CENTERS[city]
        return c_lat, c_lng, f"city_center:{city}"
    c_lat, c_lng = CITY_CENTERS["Bengaluru"]
    return c_lat, c_lng, "default_city_center"


def estimate_eta_minutes(
    *,
    restaurant_lat: float,
    restaurant_lng: float,
    user_lat: float,
    user_lng: float,
    prep_minutes: int,
    speed_kmh: float | None = None,
) -> tuple[int, float]:
    """Return (eta_minutes, distance_km)."""
    distance = haversine_km(restaurant_lat, restaurant_lng, user_lat, user_lng)
    travel = travel_minutes(distance, speed_kmh)
    eta = int(prep_minutes) + travel + int(settings.pickup_buffer_minutes)
    return eta, round(distance, 2)
