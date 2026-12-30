# Cost and cleanup

Prices differ by region. The numbers below are on-demand list prices in one Asia Pacific region,
read in November 2026, to show the size. Check the AWS Pricing Calculator for yours.

| Price | About |
|---|---|
| Aurora Serverless v2 | $0.18 per ACU-hour |
| Aurora storage | $0.10 per GB-month, plus I/O |
| Interface VPC endpoint | $0.012 per hour per AZ, plus $0.01 per GB |
| Glue Spark | $0.44 per DPU-hour, billed per second, 1 minute minimum |
| S3 gateway endpoint | free |

## While deployed

| Item | Size | Per hour |
|---|---|---|
| Aurora writer, Serverless v2, min 0.5 ACU | 0.5 ACU idle, up to 8 during a load | $0.09 idle |
| Aurora reader, Serverless v2, min 0.5 ACU | 0.5 ACU idle | $0.09 idle |
| Interface endpoints `s3tables`, `logs` (one AZ each) | 2 | $0.024 |
| **Idle total, cluster running** | | **about $0.20 an hour (about $5 a day)** |
| One puller run (Step Functions + 4 Lambda calls) | per run | under $0.001 |
| One Glue tier move | 2 x G.1X for about 2-3 minutes | about $0.05 |

A full workshop day, with the cluster running from M02 to M05, is a few US dollars.

## When Aurora is stopped

```bash
aws rds stop-db-cluster --db-cluster-identifier hcd-aurora --region <region>
```

Aurora compute stops for up to 7 days, then AWS starts it again by itself.

| Still costs | About |
|---|---|
| Interface endpoints (2) | $0.024 an hour. Deploy with `-c s3tablesEndpoint=false` to remove one while idle (lake queries then fail) |
| Aurora storage and backups (1-2 GB) | cents a day |
| S3 Tables and S3 (under 1 GB) | cents a day |
| Secrets Manager (1 secret) | $0.40 a month |

Nothing runs on its own: both schedules are created **disabled**.

## Cleanup

```bash
cd infra && npx cdk destroy --all && cd ..
docker compose down -v
```

This deletes the stack `HcdStack`: Aurora (no final snapshot; deletion protection is off for the
workshop), the VPC and endpoints, the Lambdas, Step Functions, the Glue job and connection, the
schedules, the S3 Tables bucket and tables, the data bucket (emptied first), IAM roles and log
groups. There is no undo.

Left on purpose:

- `CDKToolkit` (the CDK bootstrap stack; other work in the account may use it).
- Glue job log streams in `/aws-glue/jobs/*` (shared log groups).
- The log group of CDK's bucket-emptying helper, `/aws/lambda/HcdStack-CustomS3AutoDeleteObjects...` (a few KB). To delete it, find its name with `aws logs describe-log-groups --log-group-name-prefix /aws/lambda/HcdStack --region <region>`, then run `aws logs delete-log-group --log-group-name <name> --region <region>`.
- The Aurora admin secret goes into Secrets Manager's scheduled deletion (7-30 days).
- A deleted S3 Tables bucket name is reserved for a few minutes: a deploy right away can fail with `409`.
