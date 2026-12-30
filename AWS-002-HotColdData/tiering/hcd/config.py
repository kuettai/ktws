"""Workshop settings shared by the local lab, the Lambdas, the Glue job and the CDK stack
(through spec.json). Change them here, not in the code that uses them."""
import copy

from .mockgen import DEFAULT_CONFIG as MOCK

SETTINGS = {
    "prefix": "hcd",            # every AWS resource name starts with "hcd-"
    "tz": "+08:00",             # business dates and "today" are local dates in this offset
    "hot_days": 7,              # Aurora keeps today-6 .. today; T-7 and older go to the lake
    "seed_extra_hot_days": 2,   # the seed leaves 2 extra old days in Aurora, so the first move has work
    "future_partitions": 2,     # day partitions created ahead of today
    "lock_minutes": 15,         # run lock lease per table (puller)
    "mock": MOCK,
}


def settings() -> dict:
    s = copy.deepcopy(SETTINGS)
    s["margins"] = {t: int(v["margin"]) for t, v in s["mock"]["tables"].items()}
    return s
