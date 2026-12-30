#!/usr/bin/env python3
"""Monthly cost of one volume as gp3 vs gp3a, from list prices.

    python3 cost-model.py                       # the tables in RESULTS.md
    python3 cost-model.py --stored 300 --size 1000 --iops 3000 --mbps 125

Prices: us-east-1 list prices from the AWS Price List API (aws pricing get-products), 30 Dec 2026.
Check https://aws.amazon.com/ebs/pricing/ for your Region. "stored" is what VolumeConsumedBytes
reports; EBS bills it in GB-months.
"""
import argparse

GP3_GB, GP3_IOPS, GP3_MBPS = 0.08, 0.005, 0.04          # gp3: 3,000 IOPS and 125 MB/s included
GP3A_GB_T1, GP3A_GB_T2 = 0.08, 0.06                     # gp3a: first 500 GB stored, then the rest
GP3A_IOPS, GP3A_MBPS = 0.005, 0.04                      # gp3a: every provisioned IOPS and MB/s
GP3A_MIN_IOPS, GP3A_MIN_MBPS = 1000, 125


def gp3(size, iops, mbps):
    return GP3_GB * size + GP3_IOPS * max(0, iops - 3000) + GP3_MBPS * max(0, mbps - 125)


def gp3a(stored, iops, mbps):
    store = GP3A_GB_T1 * min(stored, 500) + GP3A_GB_T2 * max(0, stored - 500)
    return store + GP3A_IOPS * max(GP3A_MIN_IOPS, iops) + GP3A_MBPS * max(GP3A_MIN_MBPS, mbps)


def break_even_unused(stored, iops, mbps):
    """How much empty space a gp3 volume must have before gp3a costs less."""
    return (gp3a(stored, iops, mbps) - gp3(stored, iops, mbps)) / GP3_GB


def table(iops, mbps):
    print(f"\nPerformance {iops} IOPS, {mbps} MB/s. Monthly USD. gp3 is billed on size, gp3a on stored.")
    print("| Stored GB | Size GB | gp3 | gp3a | gp3a vs gp3 |")
    print("|---|---|---|---|---|")
    for stored in (100, 250, 500):
        for size in sorted({stored, stored + 250, 1000, 2000}):
            a, b = gp3(size, iops, mbps), gp3a(stored, iops, mbps)
            print(f"| {stored} | {size} | {a:.2f} | {b:.2f} | {100 * (b - a) / a:+.0f}% |")
    for stored in (100, 250, 500, 1000):
        print(f"Break-even at {stored} GB stored: gp3a wins with more than "
              f"{break_even_unused(stored, iops, mbps):.0f} GB empty")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--stored", type=float); p.add_argument("--size", type=float)
    p.add_argument("--iops", type=int, default=3000); p.add_argument("--mbps", type=int, default=125)
    a = p.parse_args()
    if a.stored is not None and a.size is not None:
        print(f"gp3 {gp3(a.size, a.iops, a.mbps):.2f}  gp3a {gp3a(a.stored, a.iops, a.mbps):.2f}  USD/month")
    else:
        table(3000, 125)
        table(16000, 1000)
        table(1000, 125)
