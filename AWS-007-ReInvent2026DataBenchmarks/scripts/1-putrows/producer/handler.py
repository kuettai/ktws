"""Bench 1 producer Lambda. Generates N synthetic store sales events (fixed seed, no real people),
then sends them either with S3 Tables PutRows (new path) or Firehose PutRecordBatch into an
Iceberg table in S3 Tables (old path). Row generation happens before the clock starts.
event: {"mode": "putrows"|"firehose", "rows": 1000000, "seed": 1, "table_arn": "...", "stream": "..."}"""
import json, random, time, uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import boto3
from botocore.config import Config

TYPES = ["sale", "sale", "sale", "return", "void"]
T0 = datetime(2026, 12, 1)


def gen(n, seed):
    rnd = random.Random(seed)
    out = []
    for _ in range(n):
        out.append(json.dumps({
            "event_id": str(uuid.UUID(int=rnd.getrandbits(128), version=4)),
            "store_id": rnd.randint(1, 1000),
            "customer_id": rnd.randint(1, 2_000_000),
            "sku": f"SKU-{rnd.randint(1, 5000):05d}",
            "qty": rnd.randint(1, 5),
            "amount": f"{rnd.uniform(0.5, 80):.2f}",
            "event_type": rnd.choice(TYPES),
            "event_ts": (T0 + timedelta(seconds=rnd.randint(0, 6 * 86400))).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }, separators=(",", ":")).encode())
    return out


def putrows(lines, arn, per=100_000, threads=10):
    c = boto3.client("s3tables", config=Config(retries={"max_attempts": 1}, read_timeout=300, max_pool_connections=threads))
    chunks = [b"\n".join(lines[i:i + per]) + b"\n" for i in range(0, len(lines), per)]
    stats = {"retries": 0}

    def send(body):
        for a in range(10):
            try:
                c.put_rows(tableARN=arn, payload=body, payloadFormat="JSON")
                return
            except c.exceptions.ClientError as e:
                if e.response["Error"]["Code"] in ("ValidationException", "BadRequestException", "AccessDeniedException"):
                    raise
                stats["retries"] += 1
                time.sleep(min(2 ** a, 20))
        raise RuntimeError("PutRows gave up")

    t = time.time()
    with ThreadPoolExecutor(threads) as ex:
        list(ex.map(send, chunks))
    return t, time.time(), len(chunks), sum(len(b) for b in chunks), stats["retries"]


def firehose(lines, stream, threads=16):
    c = boto3.client("firehose", config=Config(retries={"max_attempts": 3}, max_pool_connections=threads))
    batches, cur, size = [], [], 0
    for l in lines:
        if len(cur) == 500 or size + len(l) > 3_900_000:
            batches.append(cur); cur, size = [], 0
        cur.append(l); size += len(l)
    batches.append(cur)
    stats = {"retries": 0, "calls": 0}

    def send(batch):
        recs = [{"Data": l + b"\n"} for l in batch]
        for a in range(12):
            stats["calls"] += 1
            r = c.put_record_batch(DeliveryStreamName=stream, Records=recs)
            if r["FailedPutCount"] == 0:
                return
            recs = [rec for rec, res in zip(recs, r["RequestResponses"]) if "ErrorCode" in res]
            stats["retries"] += 1
            time.sleep(min(0.2 * 2 ** a, 10))
        raise RuntimeError("Firehose gave up")

    t = time.time()
    with ThreadPoolExecutor(threads) as ex:
        list(ex.map(send, batches))
    return t, time.time(), stats["calls"], sum(len(l) + 1 for l in lines), stats["retries"]


def handler(ev, ctx):
    lines = gen(int(ev.get("rows", 1_000_000)), int(ev.get("seed", 1)))
    if ev["mode"] == "putrows":
        t0, t1, reqs, nbytes, retries = putrows(lines, ev["table_arn"])
    else:
        t0, t1, reqs, nbytes, retries = firehose(lines, ev["stream"])
    return {"mode": ev["mode"], "rows": len(lines), "bytes": nbytes, "requests": reqs, "retries": retries,
            "send_start_epoch": t0, "send_end_epoch": t1, "send_s": round(t1 - t0, 2)}
