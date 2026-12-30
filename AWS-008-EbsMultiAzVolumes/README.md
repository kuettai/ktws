# EBS multi-AZ volumes: what do they cost in speed and money?

A short explainer, not a workshop. It shows what we measured when we ran Amazon EBS multi-AZ
volumes live, and how to repeat the test in your own account.

Since 30 November 2026, a gp3 or io2 volume can keep a second, synchronous copy in another
Availability Zone ([announcement](https://aws.amazon.com/about-aws/whats-new/2026/11/ebs-multi-az-volumes/),
[user guide](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-multi-az-volumes.html)).
EBS acknowledges a write only after both copies have it. When you call `FailoverVolumes`, the
standby copy becomes the active one. AWS Elastic Disaster Recovery supports these volumes too
([DRS announcement](https://aws.amazon.com/about-aws/whats-new/2026/11/aws-drs-supports-ebs-multi-az/),
[DRS guide](https://docs.aws.amazon.com/drs/latest/userguide/ebs-multi-az.html)).

## The struggle without it

An EBS volume used to live in one Availability Zone. If that zone had a bad day, the disk and
everything on it was out of reach until the zone came back.

| To survive losing a zone | Before | With multi-AZ volumes |
|---|---|---|
| Copies of the data | you build them | EBS keeps two, one per zone |
| Lost writes on failover | depends on your replication | 0 of 41,121 in our test |
| Switch to the other zone | promote a replica, remount, fix the app | one API call, then mount |
| Extra servers | a replica instance that is always on | none needed |
| Cross-zone traffic bill | $0.01/GB each way for every write | included in the volume price |

- **Snapshots are not zero data loss.** A snapshot holds the volume as it was when you took it. Restore one in another zone and you lose every write since. The fastest built-in schedule is one snapshot every 15 minutes ([multi-AZ snapshot policies](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-multi-az-volumes.html#ebs-maz-snapshots)).
- **Do-it-yourself replication is a second system to run.** DRBD, database replicas or app-level copies need a second instance in the other zone, a second volume, monitoring, and a tested promote step. Every replicated byte pays cross-zone data transfer, $0.01 per GB in each direction ([data transfer](https://aws.amazon.com/blogs/networking-and-content-delivery/optimizing-data-transfer-costs-when-using-aws-network-load-balancer/)).
- **Asynchronous copies lose the tail.** If the copy is behind when the zone goes, the writes in flight are gone. Making it synchronous yourself is hard to get right.
- **Many apps cannot replicate at all.** A plain file server or an old app that writes to one disk has no replica mode. Before, the only answers were snapshots or a rewrite.

## Architecture

![The test rig in us-east-1. A laptop runs the AWS CLI: EC2 API calls create and attach the volumes, call FailoverVolumes and force-stop instances; SSM Run Command reaches the instances through SSM endpoints, with no internet gateway. One VPC has a private subnet in use1-az1 and one in use1-az2, each with an m7i.2xlarge. The az1 instance has a plain gp3 and a multi-AZ gp3 (100 GiB, 16,000 IOPS, 1,000 MB/s) for fio, and a multi-AZ gp3 failover volume (3,000 IOPS, 125 MB/s, ext4) where seqwriter.py appends records and logs acks to the root volume. Both multi-AZ volumes keep a synchronous standby copy in az2. The failover volume is also attached to the az2 instance, which waits to mount it and checks the records. Measured: 4 KiB write p50 1.06 ms vs 1.42 ms; 0 of 41,121 records lost](img/arch-overview.svg)

*What we built: two instances, three test volumes, and the laptop calls that drive them.*

## Status

| Part | State |
|---|---|
| Results | Live test run on 30 December 2026, us-east-1, use1-az1 (active) and use1-az2 (standby), gp3, m7i.2xlarge, Amazon Linux 2023, kernel 6.18.65 |
| Scripts | [scripts/](scripts/infra-up.sh): build the kit, fio benchmark, failover test, teardown. All ran end to end in this test. |
| Cost of our run | About $1.30, estimated from list prices (about 1 hour of 2 instances, 3 volumes and 3 SSM endpoints) |

## The answer

Reads and big writes: no change. Small writes: about 0.36 ms slower each. Failover lost nothing.

| Test (100 GiB gp3, 16,000 IOPS, 1,000 MB/s) | plain gp3 | multi-AZ gp3 |
|---|---|---|
| 4 KiB random write, queue depth 1: IOPS | 929 | 695 |
| same: latency p50 / p99 / p99.9 (µs) | 1,058 / 1,286 / 1,646 | 1,417 / 1,679 / 2,818 |
| 4 KiB random write, queue depth 8: IOPS | 8,143 | 5,715 |
| 4 KiB random write, queue depth 32: IOPS | 16,000 (cap) | 16,000 (cap) |
| 4 KiB random read, queue depth 1: IOPS | 1,519 | 1,522 |
| 1 MiB sequential write: MB/s | 1,055 (cap) | 1,055 (cap) |

| Failover test (writer fsyncs every record) | Acknowledged writes lost | Writes resumed after the API call |
|---|---|---|
| Live: writer running, fail over az1 to az2 | 0 | 8.4 s |
| Zone loss drill: force-stop the instance, fail back az2 to az1 | 0 | 4.3 s |
| Planned: stop app, unmount, instance-level failover az1 to az2 | 0 | 3.8 s |

- After all three failovers the file held 41,121 records: no gaps, no duplicates, no bad checksums.
- `FailoverVolumes` returned in 2.1 to 2.8 s. `describe-volumes` showed the zones swapped 3.7 to 4.4 s after the call.
- At queue depth 1 to 16, multi-AZ write IOPS were about 70% of gp3. At queue depth 32 both hit the 16,000 IOPS limit. More parallel writes hide the extra latency.

| Monthly price, us-east-1, 3,000 IOPS and 125 MB/s | 100 GB | 500 GB |
|---|---|---|
| gp3 | $8.00 | $40.00 |
| gp3 multi-AZ | $16.00 | $80.00 |
| Do it yourself: two gp3 + replica instance (t4g.medium) | $40.53 + transfer | $104.53 + transfer |

Cross-zone transfer for do-it-yourself adds $0.02 per GB written: $6 a month at 10 GB a day.
Full tables: [RESULTS.md](RESULTS.md). How we measured: [METHOD.md](METHOD.md). Clean up: [CLEANUP.md](CLEANUP.md).

## What to do

1. **Pick the zone pair.** Use zone IDs (`use1-az1`), not names. Latency differs per pair: check
   the inter-AZ latency in [Network Manager infrastructure performance](https://docs.aws.amazon.com/network-manager/latest/infrastructure-performance/how-nmip-works.html).

2. **Create the volume as multi-AZ.** You cannot turn it on later; copy through a snapshot instead.

    ```bash
    aws ec2 create-volume --region us-east-1 --availability-zone-id use1-az1 \
      --volume-type gp3 --size 100 \
      --multi-availability-zone-configuration 'ConfigurationType=multi-az-1,StandbyAvailabilityZones=[{AvailabilityZoneId=use1-az2}]'
    ```

3. **Attach a standby instance in advance (optional).** The same volume ID attaches in each zone.
   The standby sees the disk, but every read fails (`Remote I/O error`) until you fail over.

4. **Check before you fail over.** `describe-volume-status` shows `ReplicationDataState` (`in-sync`)
   and `FailoverReadiness` (`ready`). `FailoverVolumes --dry-run` checks only permissions.

5. **Fail over.** EBS never does it by itself.

    ```bash
    aws ec2 failover-volumes --region us-east-1 --volume-id vol-xxxx --source-active-availability-zone-id use1-az1
    # or every multi-AZ volume on one instance, crash-consistent together:
    aws ec2 failover-volumes --region us-east-1 --instance-id i-xxxx --source-active-availability-zone-id use1-az1
    ```

6. **Mount and start the app on the other side.** The old side gets I/O errors right away. ext4 replays
   its journal on mount. Point clients at the new instance (DNS, load balancer).

7. **Plan for the write latency.** Small sync writes (database commits, fsync loops) get slower.
   Raise queue depth or stripe volumes if you need the IOPS back.

## Limits worth knowing

From the [user guide](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-multi-az-volumes.html#ebs-maz-considerations):

| Item | Limit |
|---|---|
| Volume types | gp3 and io2 only; boot and data volumes |
| Regions | most; not US West (N. California), Middle East (Bahrain), Middle East (UAE), GovCloud, China |
| Instances | most Nitro instances; not `p6e-gb300`; up to 64 multi-AZ volumes per instance |
| Not supported | Multi-Attach, NVMe reservations, Fast Snapshot Restore, copy volume, Fault Injection Service, Auto Scaling groups, Spot, replace root volume |
| Failover | manual only (`FailoverVolumes`); designed for under 10 s, 99% of the time |
| Change standby zone | `ModifyVolume`, billed $0.005 per GB copied; no failover until the copy is done |
| Instance type change | detach multi-AZ volumes first |
