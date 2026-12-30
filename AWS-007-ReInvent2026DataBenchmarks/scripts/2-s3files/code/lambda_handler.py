"""Old path: Lambda function in a VPC with the S3 Files access point mounted at /mnt/data."""
import time
import fsbench

INIT_AT = time.time()


def handler(ev, ctx):
    out = fsbench.run(ev.get("action", "stat"), "/mnt/data", **ev.get("args", {}))
    out["since_init_s"] = round(time.time() - INIT_AT, 2)
    return out
