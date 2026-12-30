# Results

One live run on 30 December 2026 in us-east-1. Active zone `use1-az1`, standby zone `use1-az2`.
Two m7i.2xlarge instances (one per zone), Amazon Linux 2023, kernel 6.18.65. How we measured:
[METHOD.md](METHOD.md). Raw fio output, one JSON line per test: [results/](results/perf-main.jsonl).

## How a multi-AZ volume works, and what we tested

Steps 1 to 4 show how the volume handles writes and reads
([user guide](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-multi-az-volumes.html)).
Steps 5 to 8 follow our round 1 failover test. The numbers are the ones measured below.

![Legend: EC2 instance with the app running, EC2 instance idle, active copy, standby copy, data moves, the I/O fails](img/maz-legend.svg)

![Step 1: zone 1 holds the active copy and a running instance, zone 2 the standby copy and an idle instance](img/maz-step-1.svg)

**1.** One volume ID, two copies, attached to an instance in each zone.

![Step 2: the instance writes, EBS copies the write to zone 2, then acknowledges it](img/maz-step-2.svg)

**2.** A write is acknowledged only after zone 2 has it: 1.06 ms on gp3, 1.42 ms here.

![Step 3: the instance reads from the active copy in its own zone](img/maz-step-3.svg)

**3.** Reads stay in zone 1, so they are as fast as gp3.

![Step 4: the zone 2 instance tries to read the standby copy and gets a Remote I/O error](img/maz-step-4.svg)

**4.** Before failover the standby side cannot read; every read fails at once.

![Step 5: the writer appends records with fsync, each copied to zone 2, and logs each ack](img/maz-step-5.svg)

**5.** Our writer logs every acknowledged record, about 138 a second.

![Step 6: FailoverVolumes makes zone 2 active; the zone 1 writer gets an I/O error](img/maz-step-6.svg)

**6.** `FailoverVolumes` swaps the roles; the old side gets an I/O error.

![Step 7: the zone 2 instance mounts the disk and writes the next record, copied back to zone 1](img/maz-step-7.svg)

**7.** Zone 2 mounts and writes on, 8.44 s after the call, from the last acknowledged record.

![Step 8: 0 of 41,121 records lost after three failovers](img/maz-step-8.svg)

**8.** Nothing acknowledged was lost; you pay with slower small writes and twice the price.

## Speed: multi-AZ gp3 vs plain gp3

Two new 100 GiB gp3 volumes, both 16,000 IOPS and 1,000 MB/s, on the same instance. One plain,
one multi-AZ. fio on the raw device, 16 GiB range written first, direct I/O, 60 s per test after
5 s ramp. Two rounds, arms alternated; the numbers are the mean of both rounds.
MB/s is 10^6 bytes per second. Latency is completion latency in microseconds.

![Multi-AZ as a share of plain gp3: 75% for 4 KiB writes at QD 1, the same for reads and at the limits](img/speed-share.svg)

*Only small writes below the limit are slower: 695 vs 929 IOPS. Everything else matched.*

| Test | Volume | IOPS | MB/s | p50 µs | p99 µs | p99.9 µs |
|---|---|---|---|---|---|---|
| 4 KiB random write, QD 1 | gp3 | 929 | 3.8 | 1,058 | 1,286 | 1,646 |
| | multi-AZ | 695 | 2.8 | 1,417 | 1,679 | 2,818 |
| 4 KiB random write, QD 32 | gp3 | 16,000 | 65.5 | 1,982 | 2,310 | 2,523 |
| | multi-AZ | 16,000 | 65.5 | 1,990 | 2,342 | 3,162 |
| 4 KiB random read, QD 1 | gp3 | 1,519 | 6.2 | 634 | 987 | 1,474 |
| | multi-AZ | 1,522 | 6.2 | 626 | 974 | 1,368 |
| 4 KiB random read, QD 32 | gp3 | 16,000 | 65.5 | 1,990 | 2,375 | 2,867 |
| | multi-AZ | 16,000 | 65.5 | 1,990 | 2,359 | 2,785 |
| 1 MiB sequential write, QD 16 | gp3 | 1,005 | 1,054.9 | 15,532 | 16,580 | 16,908 |
| | multi-AZ | 1,005 | 1,054.9 | 15,532 | 16,580 | 17,301 |

![Latency at QD 1: writes p50 1.06 vs 1.42 ms, p99 1.29 vs 1.68, p99.9 1.65 vs 2.82; reads about the same](img/latency-qd1.svg)

*At queue depth 1, writes wait for zone 2 and reads do not.*

At QD 32 and for 1 MiB writes, both volumes sit at their provisioned limit (16,000 IOPS,
1,000 MiB/s), so the latency there is mostly the limit, not the disk. To see the write gap
below the limit we ran a second pass (2 rounds, same method,
[results/perf-qd.jsonl](results/perf-qd.jsonl)):

| 4 KiB random write | gp3 IOPS | multi-AZ IOPS | gp3 p50 / p99.9 µs | multi-AZ p50 / p99.9 µs |
|---|---|---|---|---|
| QD 1 | 929 | 695 | 1,058 / 1,646 | 1,417 / 2,818 |
| QD 4 | 3,986 | 2,790 | 991 / 1,490 | 1,409 / 2,916 |
| QD 8 | 8,143 | 5,715 | 974 / 1,490 | 1,384 / 2,785 |
| QD 16 | 16,226 | 11,730 | 978 / 1,482 | 1,343 / 2,899 |
| QD 32 | 16,000 | 16,000 | 1,982 / 2,523 | 1,990 / 3,162 |

![Write IOPS by queue depth: multi-AZ gives 70 to 75% of gp3 below the 16,000 IOPS limit, 100% at it](img/write-iops-qd.svg)

*Below the IOPS limit, multi-AZ writes run at about 70% of gp3.*

What this says:

- Each small write took about 0.36 to 0.43 ms longer at p50, and about 1.2 to 1.4 ms longer at p99.9.
- Write IOPS follow queue depth divided by latency, as the
  [user guide](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-multi-az-volumes.html#ebs-maz-performance)
  says: 8 / 1.384 ms = 5,780; we saw 5,715. Below the IOPS limit, multi-AZ gave about 70% of gp3.

- Reads were the same. EBS reads from the active copy only.
- ICMP ping between the two instances (`use1-az1` to `use1-az2`) averaged 0.86 ms (min 0.68, 200
  pings). The extra write latency we measured was smaller than that, so ping between your own
  instances is only a rough upper guide.

## Zero data loss and failover time

![Three failover rounds on one multi-AZ volume; the receiving side is armed first and tries to mount every 0.2 s. 1 Live, az1 to az2: the writer keeps running, FailoverVolumes by volume ID returns in 2.61 s, the az1 write fails with EIO at 2.48 s, az2 mounts at 8.36 s after one journal retry and writes at 8.44 s. 2 Zone loss drill, az2 to az1: the az2 instance is force-stopped (34.4 s to stopped), FailoverVolumes by volume ID returns in 2.76 s, az1 mounts at 4.24 s and writes at 4.34 s. 3 Planned, az1 to az2: stop the writer and unmount, FailoverVolumes by instance ID returns in 2.07 s, az2 mounts at 3.64 s and writes at 3.75 s. 0 acknowledged records lost in every round](img/flow-1-failover-rounds.svg)

*What changes between the three rounds: the state of the old side and how the call names the volume.*

A third new volume: 100 GiB gp3 multi-AZ, 3,000 IOPS, 125 MB/s, ext4. It was attached to the
instance in `use1-az1` and, in advance, to the standby instance in `use1-az2` (same volume ID).
[scripts/seqwriter.py](scripts/seqwriter.py) appended 64-byte records with a sequence number and
CRC, `fsync` after each, and logged each acknowledged number (also fsync'd) on the root volume.
It wrote about 138 records a second. The standby side tried to mount every 0.2 s and, once the
mount worked, checked the file with [scripts/seqcheck.py](scripts/seqcheck.py) and went on
writing at the next number.

| Round | What we did | Last ack before | On disk after | Lost acked |
|---|---|---|---|---|
| 1 live | writer running on az1, `FailoverVolumes --volume-id`, az1 to az2 | 4,710 | 4,710 | 0 |
| 2 zone loss drill | writer running on az2, `stop-instances --force`, wait until stopped, `FailoverVolumes --volume-id`, az2 to az1 | 19,348 | 19,349 | 0 |
| 3 planned | stop writer, `umount` on az1, `FailoverVolumes --instance-id`, az1 to az2 | 32,590 | 32,590 | 0 |
| end | final check of the whole file | 41,121 | 41,121 records, 0 gaps, 0 duplicates, 0 bad | 0 |

In round 2, record 19,349 was on disk but not in the ack log: the instance stopped after the
data `fsync` returned and before the log `fsync` did. That is the expected direction (disk ahead
of the log), not a loss.

Times in seconds after the `FailoverVolumes` call (instance and laptop clocks are NTP-synced):

| Round | API returned | Old side got I/O error | Swap seen in `describe-volumes` | Mounted on new side | First new write acked |
|---|---|---|---|---|---|
| 1 live | 2.61 | 2.48 | 4.07 | 8.36 | 8.44 |
| 2 zone loss drill | 2.76 | (instance stopped) | 4.44 | 4.24 | 4.34 |
| 3 planned | 2.07 | (unmounted) | 3.67 | 3.64 | 3.75 |

![Failover: first new write 8.44 s after the call when live, 4.34 s after a force-stop, 3.75 s planned; 0 of 41,121 records lost](img/failover-time.svg)

*Each failover took 2 to 3 s of API time, then the mount; no acknowledged record was lost.*

- Round 1: the last write on the old side was acked 2.38 s after the call, and the next one failed
  with `EIO` at 2.48 s. Writes were down for 6.05 s in total. The mount took longer than in the
  other rounds: the first try failed with `error loading journal`, the retry 4 s later replayed the
  journal (`recovery complete`). The file system was still mounted on the old side.

- Round 2: the force-stop took 34.4 s to reach `stopped`, and the writer kept writing for 9.7 s of
  that. The outage from the last ack to the first new ack was 29.0 s, nearly all of it the stop.
  If the zone is really gone you would not wait for a stop; you would call `FailoverVolumes` right away.

- Round 3: from the call to the first new write was 3.75 s. Our own SSM steps between the clean stop
  and the call added another 9.8 s.

- After each round `ReplicationDataState` was back to `in-sync` and `FailoverReadiness` to `ready`
  by the time we checked, 1 to 2 minutes later.

- The standby instance could see the device before failover, but every read failed at once with
  `Remote I/O error` (NVMe status `0x82`). Nothing hung.

What we did not test: a real zone impairment (it cannot be made on demand, and Fault Injection
Service does not support these volumes), io2 multi-AZ, Windows, and changing the standby zone.

## Cost

List prices, us-east-1, from the AWS Price List API and the
[EBS pricing page](https://aws.amazon.com/ebs/pricing/), 30-day month:

| Item | gp3 | gp3 multi-AZ |
|---|---|---|
| Storage per GB-month | $0.08 | $0.16 |
| IOPS above 3,000, per IOPS-month | $0.005 | $0.010 |
| Throughput above 125 MB/s, per MB/s-month | $0.04 | $0.08 |
| Cross-zone replication traffic | n/a | included |
| Change standby zone | n/a | $0.005 per GB copied |

io2 multi-AZ is $0.25 per GB-month, with IOPS at $0.130 / $0.091 / $0.0637 per IOPS-month by tier.

Monthly cost at 100 GB and 500 GB:

| Setup | 100 GB, 3,000 IOPS, 125 MB/s | 500 GB, 3,000 IOPS, 125 MB/s | 100 GB, 16,000 IOPS, 1,000 MB/s | 500 GB, 16,000 IOPS, 1,000 MB/s |
|---|---|---|---|---|
| gp3 | $8.00 | $40.00 | $108.00 | $140.00 |
| gp3 multi-AZ | $16.00 | $80.00 | $216.00 | $280.00 |
| DIY: two gp3 | $16.00 | $80.00 | $216.00 | $280.00 |
| DIY: plus replica t4g.medium | +$24.53 | +$24.53 | +$24.53 | +$24.53 |
| DIY: plus cross-zone traffic | +$0.02 per GB written | +$0.02 per GB written | +$0.02 per GB written | +$0.02 per GB written |

![Monthly cost: multi-AZ is twice one gp3 and equal to two gp3; DIY adds a $24.53 replica instance](img/monthly-cost.svg)

*Multi-AZ costs twice a gp3 volume; doing it yourself costs more once you add the replica.*

- The multi-AZ volume costs exactly twice a gp3 with the same settings.
- Two gp3 volumes cost the same as one multi-AZ volume. Do-it-yourself adds the replica instance
  ($0.0336 an hour for t4g.medium, 730 hours a month; a bigger replica costs more: m7i.large is $73.58)
  and $0.01 per GB in each direction for every replicated write: 10 GB a day is $6 a month,
  100 GB a day is $60.

- Do-it-yourself also costs your time: building, testing and running the replication and the
  promote step. That is not in the table.

Our test run: about 1 hour of 2 x m7i.2xlarge ($0.4032 an hour each), the three test volumes
(about $0.47 for the hour, mostly the 16,000 IOPS and 1,000 MB/s settings), and 3 interface
endpoints in 2 zones (about $0.06). About $1.30 in total, estimated from list prices; Cost
Explorer shows it a day later.
