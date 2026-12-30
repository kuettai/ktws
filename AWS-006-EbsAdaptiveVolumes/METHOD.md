# Method: how we measured

One instance, fresh blank volumes, five tests. All scripts are in [scripts/](scripts/setup.sh).
Same method and lessons as [AWS-004](../AWS-004-EbsTrimSnapshots/METHOD.md): no inbound ports,
SSM through VPC endpoints, devices picked by NVMe serial, a new volume for every test.

What you need: a sandbox account, a Region with Adaptive Volumes, AWS CLI v2 (2.43 knows
`gp3a` and `--trim-on-attach`), `jq`. The instance installs `fio` itself.

## Limits we checked first (AWS docs, 30 Dec 2026)

| Limit | gp3a | Source |
|---|---|---|
| Size | up to 64 TiB, same as gp3 | [General Purpose volumes](https://docs.aws.amazon.com/ebs/latest/userguide/general-purpose.html) |
| IOPS | 1,000 to 80,000; **no free baseline** | same page; `aws ec2 create-volume help` |
| Throughput | 125 to 2,000 MiB/s; **no free baseline** | same page |
| TRIM | on by default; on when you change gp3 to gp3a, but only after one detach and reattach | [TRIM support](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-trim.html) |
| Bill | data stored, as `VolumeConsumedBytes`, sent **once an hour**, peak of the hour, 512 KiB blocks | [CloudWatch metrics](https://docs.aws.amazon.com/ebs/latest/userguide/using_cloudwatch_ebs.html) |
| Changes | one at a time, wait for `completed`; at most 4 per volume in 24 h | [Modify a volume](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-modify-volume.html) |
| Not offered | Multi-AZ volumes, Outposts, Local Zones, Wavelength; UAE, Bahrain, ESC Germany, China Regions | [Volume types](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-volume-types.html) |

## S1. The kit

```bash
REGION=us-east-1 AZ=us-east-1a ./scripts/setup.sh | tee kit.env
```

[setup.sh](scripts/setup.sh) makes an SSM-only instance role, two security groups (no inbound on
the instance; 443 from the instance to the endpoints), interface endpoints for `ssm`,
`ssmmessages`, `ec2messages`, an `s3` gateway endpoint (for `dnf install fio`), and one
c7g.12xlarge (Amazon Linux 2023 arm64, kernel 6.18.65). Its EBS limit (60,000 IOPS, about 1,875 MB/s)
is above any one test volume, so the instance is not the bottleneck. Everything is tagged
`Project=ktws-live-aws006`. If SSM stays offline, reboot the instance once the endpoints are `available`.

Then the volumes, all in the same AZ:

| Name | Test | Type | Size GiB | IOPS | MiB/s |
|---|---|---|---|---|---|
| t1 | 1 bill | gp3a | 1000 | 16,000 | 1,000 |
| t2 | 2 live change | gp3 (then gp3a) | 500 | 16,000 | 1,000 |
| t3-gp3 | 3 speed | gp3 | 500 | 16,000 | 1,000 |
| t3-gp3a | 3 speed | gp3a | 500 | 16,000 | 1,000 |
| t4 | 4 snapshot | gp3a | 500 | 3,000 | 125 |

```bash
aws ec2 create-volume --region us-east-1 --availability-zone us-east-1a \
  --volume-type gp3a --size 1000 --iops 16000 --throughput 1000 \
  --tag-specifications 'ResourceType=volume,Tags=[{Key=Project,Value=ktws-live-aws006},{Key=Name,Value=aws006-t1-gp3a}]'
```

Attach each one (`aws ec2 attach-volume ... --device /dev/sdf` and so on). Run scripts on the
instance with [ssm-run.sh](scripts/ssm-run.sh), or in a Session Manager shell.

## Test 1. Does the bill follow the data?

1. [t1-fill.sh](scripts/t1-fill.sh): default `mkfs.ext4` (it discards the whole device first), then 30 files of 10 GiB, random data, one writer.
2. [t1-trim.sh](scripts/t1-trim.sh): delete 20 of the files (200 GiB), `fstrim`, and read the discard counter in `/sys/block/<dev>/stat`.
3. [consumed-bytes.sh](scripts/consumed-bytes.sh): read `VolumeConsumedBytes` each hour.

The metric is hourly and is the **peak** of each hour. So a delete shows up in the first full
hour after it, never in the same hour.

## Test 2. Live change gp3 to gp3a, and back

1. [t2-load.sh](scripts/t2-load.sh) `prefill`: write 64 GiB so the change has data to move.
2. `t2-load.sh start`: a fixed load on the raw device, 4 KiB random, 2,800 reads + 1,200 writes a second, logged each second.
3. [t2-modify.sh](scripts/t2-modify.sh) `vol gp3a`: `modify-volume --volume-type gp3a`, then the state every 10 s until `completed`.
4. `t2-modify.sh vol gp3`: try to change it back.
5. `t2-load.sh stop`: fio's own error count, p99 and max latency, plus `dmesg` for NVMe errors.

The per-second log (`steady_iops.log`, `steady_clat.log`) shows any dip against the timeline from step 3.

## Test 3. Speed, gp3 vs gp3a

[t3-speed.sh](scripts/t3-speed.sh) runs the same fio suite on the raw device of each volume
(no file system, direct I/O, a 64 GiB range), twice, in reverse order the second time:

| Test | Block | Queue |
|---|---|---|
| read never-written space | 4 KiB random | 1 |
| first write of the range | 1 MiB sequential | 32 |
| sequential write, sequential read | 1 MiB | 32 |
| random write, random read | 4 KiB | 4 jobs x 16 |
| random write, random read (latency) | 4 KiB | 1 |

The script prints IOPS, MB/s, p50 and p99 completion latency (µs) for each JSON.

## Test 4. Snapshot of gp3a, restore to gp3a and gp3

1. [t4-prep.sh](scripts/t4-prep.sh): ext4 on the t4 volume, write 5 x 10 GiB, delete 2, `fstrim`, save checksums of the 3 left (30 GiB), unmount.
2. `aws ec2 create-snapshot`, wait for `completed`.
3. [snap-blocks.sh](scripts/snap-blocks.sh): count the snapshot's blocks with `ListSnapshotBlocks`, next to `FullSnapshotSizeInBytes`.
4. Create two volumes from the snapshot, one gp3a, one gp3, both 3,000 IOPS and 125 MiB/s. Attach them.
5. [t4-verify.sh](scripts/t4-verify.sh): first read of the 3 files (this is the restore speed), then `sha256sum -c`.
6. Compare the snapshot size with `VolumeConsumedBytes` of the source and of the restored gp3a.

## Test 5. Cost break-even

[cost-model.py](scripts/cost-model.py) uses list prices and the measured stored bytes.
Prices from the AWS Price List API for us-east-1 (also on the [EBS pricing page](https://aws.amazon.com/ebs/pricing/)):

```bash
aws pricing get-products --region us-east-1 --service-code AmazonEC2 \
  --filters Type=TERM_MATCH,Field=location,Value="US East (N. Virginia)" Type=TERM_MATCH,Field=productFamily,Value=Storage
```

## S9. Teardown

```bash
REGION=us-east-1 ./scripts/teardown.sh
```

[teardown.sh](scripts/teardown.sh) finds everything by the tag, deletes it in order (instance,
volumes, snapshots, endpoints, security groups, role), then lists the tag again. In our run we deleted
the same items by hand in the same order, keeping the t1 volume until its last hourly point came in.
The endpoints' security group can be deleted only after AWS removes the endpoint network interfaces
(about 10 minutes). The Resource Groups Tagging API kept listing deleted resources for a while, so
check with each service's `describe-*` call or by ID.
