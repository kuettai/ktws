#!/usr/bin/env python3
"""seqcheck.py - read the record file written by seqwriter.py and report what is on disk.

Usage: seqcheck.py <data-file> [--last-ack N]

Prints JSON: records with a good CRC, first and last sequence number, gaps, duplicates, bad
records, and a torn tail (bytes after the last good record). With --last-ack it also prints
"lost_acked": acknowledged sequence numbers (<= N) that are not on disk with a good CRC.
"""
import argparse, json, zlib

ap = argparse.ArgumentParser()
ap.add_argument("data"); ap.add_argument("--last-ack", type=int)
a = ap.parse_args()

buf = open(a.data, "rb").read()
good, bad, seen = [], 0, set()
dups = 0
n = len(buf) // 64
for i in range(n):
    rec = buf[i * 64:(i + 1) * 64]
    try:
        s = rec.decode()
        body, crc = s[:54], s[55:63]
        ok = s[63] == "\n" and f"{zlib.crc32(body.encode()):08x}" == crc
    except (UnicodeDecodeError, IndexError):
        ok = False
    if not ok:
        bad += 1
        continue
    q = int(body[:12])
    if q in seen:
        dups += 1
    seen.add(q); good.append(q)
out = {"bytes": len(buf), "records_good": len(good), "records_bad": bad,
       "torn_tail_bytes": len(buf) - n * 64, "duplicates": dups}
if good:
    lo, hi = min(seen), max(seen)
    out.update(first=lo, last=hi, gaps=hi - lo + 1 - len(seen))
if a.last_ack is not None:
    out["last_ack"] = a.last_ack
    out["lost_acked"] = sum(1 for q in range(out.get("first", 1), a.last_ack + 1) if q not in seen)
print(json.dumps(out))
