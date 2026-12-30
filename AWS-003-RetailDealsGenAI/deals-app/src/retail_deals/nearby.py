"""Module 05: deals at stores near the customer.

Privacy first: the app sends the location only when the customer turns it on, and the
server rounds it to about 1 km (COARSE_DECIMALS) before using it. The location is never
stored or logged, and it never goes to the model.
"""
import math

from . import engine

COARSE_DECIMALS = 2      # 0.01 degree is about 1.1 km
DEFAULT_RADIUS_KM = 3.0
MAX_STORES = 5


def coarse(lat, lon):
    """Round a location to about 1 km. Refuses values that are not a place on Earth."""
    lat, lon = float(lat), float(lon)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or math.isnan(lat) or math.isnan(lon):
        raise ValueError("lat must be -90..90 and lon -180..180")
    return round(lat, COARSE_DECIMALS), round(lon, COARSE_DECIMALS)


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in km."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearby_deals(world, rules, lat, lon, now, radius_km=DEFAULT_RADIUS_KM, limit=MAX_STORES, usage=None):
    """Stores within radius_km of the (coarse) location that have a live deal now.

    Returns [{store_id, name, distance_km, deals: [pushed items + teasers]}], nearest first,
    ties by store_id, at most `limit` stores. Stores with no live deal are left out.
    """
    # TODO (Module 05 lab). Follow these steps:
    # 1. lat, lon = coarse(lat, lon) FIRST, so the exact location is never used.
    # 2. Cap the radius: radius_km = min(float(radius_km), 10.0).
    # 3. For each store (sorted by store_id), d = haversine_km(...); skip it when d > radius_km.
    # 4. deals = engine.pushed_items(...) as {"type": "price", ...} plus engine.teasers(...)
    #    as {"type": "combo", ...}, with stock = world.store_stock(sid). Skip stores with none.
    # 5. Sort by (distance_km rounded to 0.1, store_id) and return the first `limit`.
    raise NotImplementedError("Module 05: nearby_deals")
