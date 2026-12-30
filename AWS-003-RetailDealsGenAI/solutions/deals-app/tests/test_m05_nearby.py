"""M05: nearby-store deals."""
import pytest

from retail_deals import nearby


def test_haversine_known_distance():
    # 0.01 degree of latitude is about 1.11 km anywhere
    assert nearby.haversine_km(10.0, 100.0, 10.01, 100.0) == pytest.approx(1.112, abs=0.01)
    assert nearby.haversine_km(10.0, 100.0, 10.0, 100.0) == 0


def test_location_is_rounded_to_about_1km():
    assert nearby.coarse(10.123456, 100.076543) == (10.12, 100.08)


@pytest.mark.parametrize("lat, lon", [(91, 0), (0, 181), (float("nan"), 0), ("x", 0)])
def test_bad_location_refused(lat, lon):
    with pytest.raises(ValueError):
        nearby.coarse(lat, lon)


def test_nearby_finds_s01_first(world, store, today):
    s = world.stores["S01"]
    out = nearby.nearby_deals(world, store.all(), s["lat"], s["lon"], f"{today}T09:00", radius_km=8)
    assert out[0]["store_id"] == "S01" and out[0]["distance_km"] <= 1.0
    assert [d["distance_km"] for d in out] == sorted(d["distance_km"] for d in out)
    assert all(st["deals"] for st in out)


def test_nearby_leaves_out_far_and_dealless_stores(world, store, today):
    s = world.stores["S01"]
    out = nearby.nearby_deals(world, store.all(), s["lat"], s["lon"], f"{today}T09:00", radius_km=0.5)
    assert all(st["distance_km"] <= 1.0 for st in out)  # rounding can add up to ~0.8 km
    # after 11:00 the S01 morning combo is off: S01 drops out
    later = nearby.nearby_deals(world, store.all(), s["lat"], s["lon"], f"{today}T12:00", radius_km=8)
    assert "S01" not in [st["store_id"] for st in later]


def test_radius_is_capped(world, store, today):
    out = nearby.nearby_deals(world, store.all(), 10.09, 100.09, f"{today}T09:00", radius_km=10_000, limit=50)
    assert all(st["distance_km"] <= 10.0 for st in out)
