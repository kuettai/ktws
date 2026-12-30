# EBS Adaptive Volumes (gp3a): a live benchmark

A short benchmark, not a workshop. It shows what we measured on Amazon EBS General Purpose Adaptive
volumes (gp3a), and how to repeat the test in your own account.

gp3a went GA on 30 November 2026
([announcement](https://aws.amazon.com/about-aws/whats-new/2026/11/ebs-adaptive-volumes/),
[user guide](https://docs.aws.amazon.com/ebs/latest/userguide/general-purpose.html)).
You pay for the data on the volume, not its size. TRIM is on by default. You pay for every IOPS and
MB/s you provision, because gp3a has no free baseline. You can change gp3 to gp3a with no downtime.

We asked five questions and tested each one live in us-east-1 on 30 December 2026.

## Architecture

![Test rig in us-east-1a. A laptop with AWS CLI 2.43.7 runs the scripts and reaches one c7g.12xlarge (Amazon Linux 2023 arm64, no inbound ports) through SSM Run Command and VPC endpoints for ssm, ssmmessages and ec2messages, plus an S3 gateway endpoint for dnf. On the instance, fio and ext4 write to five fresh test volumes picked by NVMe serial: t1 gp3a 1000 GiB for the bill, t2 500 GiB changed live from gp3 to gp3a, t3 gp3 and t3 gp3a 500 GiB for speed, t4 gp3a 500 GiB for the snapshot. From the laptop the scripts call the EC2 API (create, attach, modify-volume, create-snapshot), read VolumeConsumedBytes from CloudWatch once an hour (what gp3a bills: 304.58, 116.88, 216.88 GiB in test 1), count snapshot blocks with the EBS direct API (32.05 GiB) and read list prices from the Price List API for cost-model.py](img/arch-overview.svg)

*One instance and five fresh volumes; the bill is read from CloudWatch and the prices from the Price List API.*

## How gp3a works

Each cube is 100 GiB of data. Steps 1 to 6 follow our test 1 volume (1000 GiB gp3a) through one
morning, with the bill we measured. Steps 7 and 8 show the monthly cost from
[RESULTS.md](RESULTS.md#5-cost-break-even).

![Legend: 100 GiB of data, file system metadata, deleted but EBS not told, empty slot, gp3 bill, gp3a bill](img/gp3a-legend.svg)

**1.** gp3 bills the size you set. gp3a bills only what is stored.

![Step 1: an empty 1000 GiB volume, gp3 bills 1000 GiB, gp3a bills only stored data](img/gp3a-step-1.svg)

**2.** Write 300 GiB: gp3a bills 304.58 GiB that hour.

![Step 2: files A, B and C written, gp3a bills 304.58 GiB, gp3 bills 1000 GiB](img/gp3a-step-2.svg)

**3.** Delete 200 GiB: the blocks still hold data until EBS is told.

![Step 3: B and C deleted but still stored, gp3a still bills them](img/gp3a-step-3.svg)

**4.** `fstrim` tells EBS. The hour still bills its peak.

![Step 4: after fstrim B and C are empty, the 09:00 hour stays at 304.58 GiB](img/gp3a-step-4.svg)

**5.** Next hour the bill drops to 116.88 GiB.

![Step 5: gp3a bills 116.88 GiB, 100 GiB of files plus 16.88 GiB ext4 metadata](img/gp3a-step-5.svg)

**6.** Write 100 GiB more: exactly 100.00 GiB more on the bill.

![Step 6: file D added, gp3a bills 216.88 GiB](img/gp3a-step-6.svg)

**7.** Lots of empty space: gp3a costs less.

![Step 7: 100 GB stored on 1000 GB, gp3 $80 a month, gp3a $28 a month](img/gp3a-step-7.svg)

**8.** Little empty space: gp3 costs less.

![Step 8: 100 GB stored on 100 GB, gp3 $8 a month, gp3a $28 a month](img/gp3a-step-8.svg)

## The answers

| Question | Answer |
|---|---|
| 1. Does the bill follow the data? | Yes. 304.58 GiB billed, then 116.88 after deleting 200 GiB with TRIM, then 216.88 after adding 100. It shows hourly, about 1.5 h late. ext4 metadata counts (16.88 GiB here). |
| 2. Is a live gp3 to gp3a change safe? | Yes. No I/O errors under load. Reads 2-8% slower while it ran. 41 min for 64 GiB on 500 GiB. Back to gp3 is allowed (5 min). |
| 3. Is gp3a as fast as gp3? | Yes. Same IOPS, MB/s and latency, within 1%. No first-touch cost. |
| 4. Is the snapshot the size of the data? | Yes. 32.05 GiB snapshot for 32.05 GiB stored. Restores to gp3a start at that size. |
| 5. When is gp3a cheaper? | When the volume has more than **250 GB empty** (at 3,000 IOPS, 125 MB/s). AWS's claim checks out. |

Full tables: [RESULTS.md](RESULTS.md). How we measured: [METHOD.md](METHOD.md).

## What to do

1. **Check first.** `VolumeConsumedBytes` is reported for gp3 too. Compare it with the volume size.
   More than 250 GB empty: gp3a costs less. Less than that, or a small boot volume: keep gp3.

    ```bash
    aws cloudwatch get-metric-statistics --region us-east-1 --namespace AWS/EBS \
      --metric-name VolumeConsumedBytes --dimensions Name=VolumeId,Value=vol-xxxx \
      --start-time 2026-12-29T00:00:00Z --end-time 2026-12-30T00:00:00Z --period 3600 --statistics Maximum
    ```

2. **Change the type.** No downtime. Set IOPS and throughput to what you need: below 3,000 IOPS,
   gp3a can go as low as 1,000 and save more.

    ```bash
    aws ec2 modify-volume --region us-east-1 --volume-id vol-xxxx --volume-type gp3a
    ```

3. **Reattach once, in a quiet window.** TRIM turns on only after one detach and reattach (for a root volume: stop the instance). Until then, deletes stay on the bill.
4. **Make Linux send TRIM.** `fstrim.timer` or the `discard` mount option (see [AWS-004](../AWS-004-EbsTrimSnapshots/README.md)). Check `lsblk -D`: `DISC-MAX` must not be `0B`.
5. **Expect the bill to lag.** The metric is hourly, the peak of each hour, and shows up about 30-40 minutes after the hour.

## Gotchas

- No free baseline. A 100 GB gp3a at 3,000 IOPS costs $28 a month; as gp3 it costs $8.
- Changes take time: 41 minutes for 64 GiB written, both times. One change at a time, at most 4 a day.
- A restore from snapshot is slow on first read on both gp3 and gp3a (about 30 MiB/s here).
- Not for Multi-AZ volumes, Outposts, Local Zones or Wavelength.

## How to repeat

See [METHOD.md](METHOD.md). In short: one Nitro instance reached by SSM, five fresh volumes,
the scripts in [scripts/](scripts/setup.sh), then `teardown.sh`. About 3 hours, mostly waiting for the
hourly metric and the volume changes.

## Cost and safety

| Run | What | Cost (us-east-1 list price) |
|---|---|---|
| This run, about 3.5 h | 1 x c7g.12xlarge, 7 volumes (5 test, 2 restored), 1 snapshot, 3 VPC endpoints | about $7.60 |

Most of it is the instance. A c7g.4xlarge (EBS limit about 1,250 MB/s) is enough if you run one speed test at a time.

- The scripts **overwrite** the test volumes (`mkfs`, raw fio writes). They find each device by its NVMe serial (the volume ID). Never point them at a volume with data.
- Use a sandbox account. No inbound ports: reach the instance through SSM Session Manager.
- Everything is tagged. `teardown.sh` deletes by the tag and then lists what is left.

## Disclaimer

A personal test, not official AWS guidance. One Region, one instance, one kernel, synthetic data.
Prices change: check the [EBS pricing page](https://aws.amazon.com/ebs/pricing/) for your Region.

## License

[MIT-0](../LICENSE): use, copy and modify freely, no attribution required.
