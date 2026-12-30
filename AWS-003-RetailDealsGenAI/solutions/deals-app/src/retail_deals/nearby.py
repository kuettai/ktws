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
    lat, lon = coarse(lat, lon)
    radius_km = min(float(radius_km), 10.0)
    out = []
    for sid, s in sorted(world.stores.items()):
        d = haversine_km(lat, lon, s["lat"], s["lon"])
        if d > radius_km:
            continue
        stock = world.store_stock(sid)
        deals = [{"type": "price", **p} for p in engine.pushed_items(sid, now, rules, stock, world.guardrails, usage)]
        deals += [{"type": "combo", **t} for t in engine.teasers(sid, now, rules, stock, world.guardrails, usage)]
        if deals:
            out.append({"store_id": sid, "name": s["name"], "distance_km": round(d, 1), "deals": deals})
    out.sort(key=lambda x: (x["distance_km"], x["store_id"]))
    return out[:limit]
