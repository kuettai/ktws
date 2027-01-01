# ktws - hands-on workshops

Self-paced and instructor-led workshops, each with guides, starter code, reference solutions and
deployment templates. Every workshop lives in its own folder, named `{CATEGORY}-{###}-{TITLE}`.

The website has the same two groups as top tabs: **Workshops** and **Explainers and benchmarks**.

### Workshops

| Workshop | Level | Duration | Status |
|---|---|---|---|
| [AWS-001 Agentic from Scratch](AWS-001-AgenticFromScratch/README.md) - build, secure and deploy MCP servers, then AI agents, on AWS | Beginner to intermediate (SQL background, no Python needed) | 3 days | Day 1 tested end to end; Days 2-3 preview |
| [AWS-002 Hot and Cold Data](AWS-002-HotColdData/README.md) - keep 7 days in Aurora PostgreSQL, move history to S3 Tables (Iceberg), read both through one view | Intermediate (SQL and PostgreSQL) | 1 day | Tested end to end on AWS |
| [AWS-003 Retail Deals with GenAI](AWS-003-RetailDealsGenAI/README.md) - personalized app picks, manager-approved deals, nearby deals and test-vs-control results, with Amazon Bedrock | Intermediate (reads Python) | 1-2 days | Preview: guides written, local tests pass, not yet deployed end to end |

### Explainers and benchmarks

| Explainer | Level | Duration | Status |
|---|---|---|---|
| [AWS-004 EBS TRIM and snapshot size](AWS-004-EbsTrimSnapshots/README.md) - short explainer: how much EBS TRIM shrinks snapshots, and how to measure it | Intermediate (Linux, AWS CLI) | 15 min read; about 2 h to repeat | Explainer: results from Dec 2026 test runs |
| [AWS-005 Amazon Quick in another Region](AWS-005-QuickMultiRegionIdC/README.md) - short explainer: run Quick in a Region other than your IAM Identity Center home Region, with multi-Region Identity Center | Intermediate (IAM Identity Center, AWS CLI) | 15 min read | Explainer: validated against AWS docs and a read-only account check, not run end to end |
| [AWS-006 EBS Adaptive Volumes (gp3a)](AWS-006-EbsAdaptiveVolumes/README.md) - live benchmark: does the bill follow the data, is a live gp3 to gp3a change safe, speed vs gp3, snapshots, and when gp3a costs less | Intermediate (Linux, AWS CLI) | 15 min read; about 3 h to repeat | Benchmark: live run on 30 Dec 2026, us-east-1 |
| [AWS-007 re:Invent 2026 data benchmarks](AWS-007-ReInvent2026DataBenchmarks/README.md) - short explainer: S3 Tables PutRows, S3 Files from outside a VPC, Aurora PostgreSQL to S3 Tables, and Athena powered by DuckDB, each measured against the old way | Intermediate (AWS CLI, SQL) | 15 min read; about 3 h to repeat | Explainer: results from 7 Dec 2026 test runs, us-east-1 |
| [AWS-008 EBS multi-AZ volumes](AWS-008-EbsMultiAzVolumes/README.md) - short explainer: write latency, zero-loss failover and cost of EBS volumes that write to two Availability Zones | Intermediate (Linux, AWS CLI) | 15 min read; about 1.5 h to repeat | Explainer: live test run on 30 Dec 2026, us-east-1 |
| [AWS-009 Aurora PostgreSQL branching](AWS-009-AuroraPgBranching/README.md) - short explainer: live test of database branching (preview): time to branch at 11 and 106 GB, isolation, masking, cost, branch per pull request | Intermediate (PostgreSQL, AWS CLI) | 15 min read; about 2 h to repeat | Explainer: results from a 30 Dec 2026 test run in us-east-2 |
| [AWS-011 Greenlight deal guard](AWS-011-GreenlightDealGuard/README.md) - short explainer with a live test: AWS Greenlight (preview) writes and proves deal rules for the AWS-003 deal agent, enforced on an AgentCore gateway | Intermediate (AWS CLI, reads Python) | 15 min read; about 1 h to repeat | Tested live on AWS (Dec 2026): 22/22 bad deals blocked, 0/22 good blocked |
| [AWS-012 Quick password users to Entra SAML + MFA](AWS-012-QuickEntraMfaMigration/README.md) - short explainer with a live test: keep the Quick account, add Entra ID SAML with MFA, and move each user's assets by script before deleting the password user | Intermediate (AWS CLI, Entra admin) | 15 min read; about 3 h to repeat | Tested live on AWS (Jan 2027), per-user MFA: C1, C3, C4, C5 pass; console delete-and-transfer failed |

## Using a workshop

Open its folder and start with its README. Each workshop's guides are also published as a website
at [kuettai.github.io/ktws](https://kuettai.github.io/ktws/).

## Disclaimer

These are personal sample workshops, not official AWS training. They deploy real, billable AWS
resources: use a sandbox account, and delete the stacks when you finish.

## License

[MIT-0](LICENSE): use, copy and modify freely, no attribution required.
