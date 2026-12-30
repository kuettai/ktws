"""M01: the generator is repeatable, synthetic, and holds both scenarios."""
import json


def test_same_seed_same_files(gen, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    gen.write(*gen.generate(seed=7), a)
    gen.write(*gen.generate(seed=7), b)
    for f in a.iterdir():
        assert f.read_bytes() == (b / f.name).read_bytes(), f.name


def test_twenty_test_twenty_control(world):
    groups = [s["group"] for s in world.stores.values()]
    assert groups.count("test") == 20 and groups.count("control") == 20


def test_no_personal_data_columns(data_dir):
    header = (data_dir / "customers.csv").read_text().splitlines()[0]
    assert header == "customer_id,home_store,habit,joined"
    assert json.loads((data_dir / "manifest.json").read_text())["data_class"] == "synthetic"


def test_scenarios_in_stock(world, scenarios):
    over = world.stock["S01"][scenarios["overstock"]["sku"]]
    assert over["on_hand"] > over["room_units"]
    exp = world.stock["S02"][scenarios["near_expiry"]["sku"]]
    assert exp["on_hand"] == 24 and exp["expires"] > world.manifest["today"]


def test_starting_digital_share_near_15_percent(world):
    before = [b for b in world.baskets if b["day"] < world.manifest["pilot_start"]]
    share = sum(b["channel"] == "app" for b in before) / len(before)
    assert 0.12 <= share <= 0.20


def test_control_stores_never_have_deals(world):
    control = {s for s, v in world.stores.items() if v["group"] == "control"}
    for b in world.baskets:
        if b["store_id"] in control:
            assert not any(ln["rule_id"] for ln in b["lines"])
