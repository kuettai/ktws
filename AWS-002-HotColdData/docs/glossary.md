# Glossary

| Term | Meaning here |
|---|---|
| Hot data | Rows people still read and change often: the last 7 business days, in Aurora |
| Cold data | Older rows: rarely changed, scanned for reports, in S3 Tables |
| T-7 | 7 days before today. Aurora keeps today-6 .. today; T-7 and older move to the lake |
| Business date | The date a row belongs to (`sale_date`, `move_date`), in local time. The partition key |
| Version | A number from the source that goes up with every change. Higher version wins |
| Soft delete | A delete kept as a row with `deleted = true`, so it can be replayed and audited |
| Watermark | The highest version the puller has committed for a table |
| Margin | How far below the watermark the next pull starts, to catch late commits at the source |
| Run lock | `etl.watermark.locked_by` with a lease: one puller or tier-move run per table at a time |
| Late change | A change to a row older than the boundary; parked in `etl.<t>_late` until the tier move |
| Partition | One day of one table in Aurora: `hot.<t>_pYYYYMMDD` |
| Tier move | The nightly job: merge old days into the lake, verify, drop them from Aurora |
| Boundary (`hot_from`) | The first business date in Aurora. The view reads newer days from Aurora, older from the lake |
| Apache Iceberg | An open table format for big tables on object storage: snapshots, schema changes, MERGE |
| Amazon S3 Tables | S3 storage for Iceberg tables, with an Iceberg REST catalog endpoint |
| Lake queries | Aurora PostgreSQL reading Iceberg tables in S3 Tables through foreign tables (`aurora_analytics`) |
| Foreign table | A table in PostgreSQL whose rows live somewhere else (here, in S3 Tables) |
| Pruning | The planner skipping partitions or a UNION branch that cannot match the query |
| IAM database authentication | Signing in to Aurora with a short-lived token from IAM instead of a password |
| Serverless v2 | Aurora capacity that scales in ACUs (Aurora capacity units); 0.5 ACU idle here |
