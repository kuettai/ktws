#!/usr/bin/env python3
"""Test 2: split fio's per-second logs into phases and print IOPS and latency for each.

    python3 t2-analyze.py /opt/aws006/t2 2026-12-30T09:27:11Z \
        baseline=09:27:11 to-gp3a=09:29:41 after=10:10:35 to-gp3=10:12:10 ...

The first time is when the load started (fio's time 0). Each NAME=HH:MM:SS starts a phase that
runs until the next one. Latency values are per-second averages of completion latency.
"""
import csv
import statistics
import sys
from datetime import datetime, timezone

d, start = sys.argv[1], datetime.strptime(sys.argv[2], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
day = start.strftime("%Y-%m-%d")
phases = []
for arg in sys.argv[3:]:
    name, t = arg.split("=")
    at = datetime.strptime(f"{day}T{t}Z", "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    phases.append((name, (at - start).total_seconds()))


def load(kind):
    rows = {0: [], 1: []}
    with open(f"{d}/steady_{kind}.log") as f:
        for r in csv.reader(f):
            rows[int(r[2])].append((int(r[0]) / 1000, int(r[1])))
    return rows


iops, clat = load("iops"), load("clat")


def pick(rows, a, b):
    return [v for t, v in rows if a <= t < b]


def p(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else 0


print("| Phase | Seconds | Read IOPS avg / min | Write IOPS avg / min | Read lat avg / p99 / max (µs) | Write lat avg / p99 / max (µs) |")
print("|---|---|---|---|---|---|")
ends = [t for _, t in phases[1:]] + [1e12]
for (name, a), b in zip(phases, ends):
    ri, wi = pick(iops[0], a, b), pick(iops[1], a, b)
    rl, wl = [x / 1000 for x in pick(clat[0], a, b)], [x / 1000 for x in pick(clat[1], a, b)]
    if not ri:
        continue
    print(f"| {name} | {len(ri)} | {statistics.mean(ri):.0f} / {min(ri)} | {statistics.mean(wi):.0f} / {min(wi)} | "
          f"{statistics.mean(rl):.0f} / {p(rl, .99):.0f} / {max(rl):.0f} | {statistics.mean(wl):.0f} / {p(wl, .99):.0f} / {max(wl):.0f} |")
