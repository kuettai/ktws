"""Shared fixtures: fresh synthetic data in a temp folder, made once per test run. No AWS."""
import copy
import importlib.util

import pytest

from retail_deals import data
from retail_deals.rules import RuleStore


def _generator():
    path = data.WORKSHOP / "data" / "generate_data.py"
    spec = importlib.util.spec_from_file_location("generate_data", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="session")
def gen():
    return _generator()


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory, gen):
    out = tmp_path_factory.mktemp("data")
    tables, manifest = gen.generate()
    gen.write(tables, manifest, out)
    return out


@pytest.fixture(scope="session")
def world(data_dir):
    return data.load(data_dir)


@pytest.fixture
def store(world):
    return RuleStore(copy.deepcopy(world.seed_rules))


@pytest.fixture
def today(world):
    return world.manifest["today"]


@pytest.fixture
def scenarios(world):
    return world.manifest["scenarios"]
