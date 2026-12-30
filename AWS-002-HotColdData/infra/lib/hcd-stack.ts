import * as fs from 'fs';
import * as path from 'path';
import { Annotations, CfnOutput, Duration, RemovalPolicy, Stack, StackProps, Tags } from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as glue from 'aws-cdk-lib/aws-glue';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as rds from 'aws-cdk-lib/aws-rds';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as assets from 'aws-cdk-lib/aws-s3-assets';
import * as s3t from 'aws-cdk-lib/aws-s3tables';
import * as scheduler from 'aws-cdk-lib/aws-scheduler';
import * as sfn from 'aws-cdk-lib/aws-stepfunctions';
import { Construct } from 'constructs';
import { pullerDefinition } from './puller-asl';

/** build/ is written by scripts/build.py (Lambda bundle, Glue files, spec.json). */
export const BUILD_DIR = path.join(__dirname, '../../build');

interface Field { id: number; name: string; type: string }
interface TableSpec { desc: string; bdate: string; bdate_field_id: number; fields: Field[] }
export interface Spec {
  tables: Record<string, TableSpec>;
  settings: { prefix: string; tz: string; hot_days: number; mock: { job_seconds: number } } & Record<string, unknown>;
}

export interface HcdStackProps extends StackProps {
  spec: Spec;
  /** Aurora PostgreSQL version with lake queries: 17.11+ or 18.6+ (check your region). */
  engineVersion: string;
  /** IANA time zone for the nightly Glue schedule, e.g. Asia/Singapore. Match `tz` in hcd/config.py. */
  scheduleTimezone: string;
  /** false (default): both schedules are created DISABLED, you run things on demand. */
  schedulesEnabled: boolean;
  /** s3tables interface endpoint. Needed: Aurora calls the S3 Tables API from the VPC. */
  s3tablesEndpoint: boolean;
  /** Value of the Project tag on every resource (default: the prefix, "hcd"). */
  projectTag?: string;
}

/**
 * Hot and cold data for Lumen Trading (fictional). SYNTHETIC data only.
 * VPC with private subnets only (no NAT, no internet gateway), Aurora PostgreSQL
 * Serverless v2 (writer + reader), S3 Tables lake, mock provider, puller (Step Functions +
 * Lambda), Glue tier move, read-only reader Lambda, schedules (DISABLED by default).
 */
export class HcdStack extends Stack {
  /** Two AZs named from the region, so synth makes no AWS lookup call. */
  override get availabilityZones(): string[] {
    return ['a', 'b'].map((z) => `${this.region}${z}`);
  }

  constructor(scope: Construct, id: string, props: HcdStackProps) {
    super(scope, id, props);
    const { spec } = props;
    const p = spec.settings.prefix;
    const tables = Object.keys(spec.tables);
    const namespace = 'history';
    const database = 'hcd';
    const settingsJson = JSON.stringify(spec.settings);
    Tags.of(this).add('Project', props.projectTag || p);
    Tags.of(this).add('DataClass', 'synthetic');
    Tags.of(this).add('ManagedBy', 'cdk');

    // ---- network: private isolated subnets only ---------------------------
    const vpc = new ec2.Vpc(this, 'Vpc', {
      // Aurora needs subnets in 2 AZs. Explicit AZs avoid a context lookup at synth.
      availabilityZones: this.availabilityZones,
      ipAddresses: ec2.IpAddresses.cidr('10.52.0.0/16'),
      natGateways: 0,
      subnetConfiguration: [{ name: 'private', subnetType: ec2.SubnetType.PRIVATE_ISOLATED, cidrMask: 24 }],
    });
    vpc.addGatewayEndpoint('S3Endpoint', { service: ec2.GatewayVpcEndpointAwsService.S3 });   // free

    const sg = (name: string, description: string, allowAllOutbound = false) =>
      new ec2.SecurityGroup(this, `Sg${name}`, { vpc, description, allowAllOutbound });
    const dbSg = sg('Db', 'Aurora: 5432 from the puller, the reader Lambda and Glue only', true);
    const pullerSg = sg('Puller', 'puller Lambda: to Aurora and S3');
    const readerSg = sg('Reader', 'reader Lambda: to Aurora only');
    const glueSg = sg('Glue', 'Glue job: self (Spark), Aurora, S3, endpoints');
    const epSg = sg('Endpoints', 'interface endpoints: 443 from Aurora, Glue, puller');
    for (const [src, label] of [[pullerSg, 'puller'], [readerSg, 'reader'], [glueSg, 'glue']] as const) {
      dbSg.addIngressRule(src, ec2.Port.tcp(5432), `postgres from ${label}`);
      src.addEgressRule(dbSg, ec2.Port.tcp(5432), 'postgres to Aurora');
    }
    for (const [src, label] of [[dbSg, 'aurora'], [glueSg, 'glue'], [pullerSg, 'puller']] as const) {
      epSg.addIngressRule(src, ec2.Port.tcp(443), `https from ${label}`);
    }
    // 443 to "anywhere" only reaches the VPC endpoints: the subnets have no internet route.
    for (const s of [pullerSg, glueSg]) {
      s.addEgressRule(ec2.Peer.anyIpv4(), ec2.Port.tcp(443), 'https to VPC endpoints (no internet route)');
    }
    glueSg.addIngressRule(glueSg, ec2.Port.allTcp(), 'Spark driver and executors');
    glueSg.addEgressRule(glueSg, ec2.Port.allTcp(), 'Spark driver and executors');
    const oneSubnet = { subnets: [vpc.isolatedSubnets[0]] };     // one AZ halves the endpoint cost
    const endpoints = [...(props.s3tablesEndpoint ? ['s3tables'] : []), 'logs'];
    for (const svc of endpoints) {
      new ec2.InterfaceVpcEndpoint(this, `Ep-${svc}`, {
        vpc, service: new ec2.InterfaceVpcEndpointAwsService(svc), subnets: oneSubnet,
        privateDnsEnabled: true, securityGroups: [epSg], open: false,
      });
    }

    // ---- data bucket: provider state, result pages, Glue temp -------------
    const bucket = new s3.Bucket(this, 'DataBucket', {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      objectOwnership: s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
      lifecycleRules: [
        { prefix: 'mock/results/', expiration: Duration.days(3) },
        { prefix: 'mock/jobs/', expiration: Duration.days(3) },
        { prefix: 'glue-temp/', expiration: Duration.days(3) },
        { abortIncompleteMultipartUploadAfter: Duration.days(1) },
      ],
      removalPolicy: RemovalPolicy.DESTROY,
      autoDeleteObjects: true,            // so `cdk destroy` can remove it
    });

    // ---- S3 Tables lake: namespace "history", one Iceberg table per source table
    // GOTCHA 2: this schema is the FIRST schema only. Changing it here makes CloudFormation
    // REPLACE the table, which deletes its data. Add columns in place instead (hcd/lake.py).
    const tableBucket = new s3t.CfnTableBucket(this, 'TableBucket', {
      tableBucketName: `${p}-lake`,
      encryptionConfiguration: { sseAlgorithm: 'AES256' },
    });
    tableBucket.applyRemovalPolicy(RemovalPolicy.DESTROY);
    const ns = new s3t.CfnNamespace(this, 'Namespace', { namespace, tableBucketArn: tableBucket.attrTableBucketArn });
    ns.applyRemovalPolicy(RemovalPolicy.DESTROY);
    const lakeTables: Record<string, s3t.CfnTable> = {};
    for (const t of tables) {
      const ts = spec.tables[t];
      const lt = new s3t.CfnTable(this, `Lake-${t}`, {
        tableBucketArn: tableBucket.attrTableBucketArn,
        namespace,
        tableName: t,
        openTableFormat: 'ICEBERG',
        icebergMetadata: {
          icebergSchema: { schemaFieldList: ts.fields.map((f) => ({ id: f.id, name: f.name, type: f.type, required: false })) },
          icebergPartitionSpec: {
            fields: [{ name: `${ts.bdate}_day`, sourceId: ts.bdate_field_id, transform: 'day', fieldId: 1000 }],
          },
          tableProperties: { data_class: 'synthetic', project: p, description: `SYNTHETIC ${ts.desc}` },
        },
      });
      lt.addResourceDependency(ns);
      lt.applyRemovalPolicy(RemovalPolicy.DESTROY);
      lakeTables[t] = lt;
    }
    const tbArn = tableBucket.attrTableBucketArn;
    const lakeRead = new iam.PolicyStatement({
      actions: ['s3tables:GetTableBucket', 's3tables:GetNamespace', 's3tables:GetTable',
        's3tables:GetTableMetadataLocation', 's3tables:GetTableData', 's3tables:ListTables'],
      resources: [tbArn, `${tbArn}/table/*`],
    });

    // ---- Aurora PostgreSQL -------------------------------------------------
    const major = props.engineVersion.split('.')[0];
    const engine = rds.DatabaseClusterEngine.auroraPostgres({
      version: rds.AuroraPostgresEngineVersion.of(props.engineVersion, major),
    });
    const params = new rds.ParameterGroup(this, 'ClusterParams', {
      engine,
      description: `${p}: lake queries on, TLS required`,
      parameters: { 'aurora_analytics.enabled': '1', 'rds.force_ssl': '1' },
    });
    const lakeRole = new iam.Role(this, 'AuroraLakeRole', {
      assumedBy: new iam.ServicePrincipal('rds.amazonaws.com', {
        conditions: { StringEquals: { 'aws:SourceAccount': this.account } },
      }),
      description: 'Aurora reads the S3 Tables lake (Iceberg lake queries)',
    });
    lakeRole.addToPrincipalPolicy(lakeRead);
    const cluster = new rds.DatabaseCluster(this, 'Aurora', {
      clusterIdentifier: `${p}-aurora`,
      engine,
      writer: rds.ClusterInstance.serverlessV2('Writer', { publiclyAccessible: false }),
      readers: [rds.ClusterInstance.serverlessV2('Reader', { scaleWithWriter: false, publiclyAccessible: false })],
      serverlessV2MinCapacity: 0.5,
      serverlessV2MaxCapacity: 8,
      vpc,
      vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_ISOLATED },
      securityGroups: [dbSg],
      parameterGroup: params,
      credentials: rds.Credentials.fromGeneratedSecret('hcdadmin'),   // into Secrets Manager, never printed
      defaultDatabaseName: database,
      storageEncrypted: true,
      iamAuthentication: true,
      enableDataApi: true,
      deletionProtection: false,          // workshop only, so `cdk destroy` can remove it
      backup: { retention: Duration.days(1) },
      removalPolicy: RemovalPolicy.DESTROY,
    });
    Annotations.of(cluster).acknowledgeWarning('@aws-cdk/aws-rds:noFailoverServerlessReaders',
      'Workshop: the reader scales on its own for lake queries');
    (cluster.node.defaultChild as rds.CfnDBCluster).addPropertyOverride('AssociatedRoles', [
      { RoleArn: lakeRole.roleArn, FeatureName: 'AuroraAnalytics' }]);
    const dbUser = (u: string) =>
      `arn:${this.partition}:rds-db:${this.region}:${this.account}:dbuser:${cluster.clusterResourceIdentifier}/${u}`;

    // ---- Lambdas -----------------------------------------------------------
    const code = lambda.Code.fromAsset(path.join(BUILD_DIR, 'lambda'));
    const fn = (name: string, handler: string, memorySize: number, timeoutSec: number,
      environment: Record<string, string>, vpcSg?: ec2.SecurityGroup) => {
      const logGroup = new logs.LogGroup(this, `${name}Logs`, {
        retention: logs.RetentionDays.TWO_WEEKS, removalPolicy: RemovalPolicy.DESTROY,
      });
      return new lambda.Function(this, name, {
        runtime: lambda.Runtime.PYTHON_3_13, architecture: lambda.Architecture.ARM_64, handler, code,
        memorySize, timeout: Duration.seconds(timeoutSec), environment, logGroup,
        ...(vpcSg ? { vpc, securityGroups: [vpcSg], vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_ISOLATED } } : {}),
      });
    };
    const provider = fn('Provider', 'hcd.handlers.provider_lambda.handler', 2048, 300,
      { DATA_BUCKET: bucket.bucketName, HCD_SETTINGS: settingsJson });
    bucket.grantReadWrite(provider, 'mock/*');
    const puller = fn('Puller', 'hcd.handlers.puller_lambda.handler', 2048, 900,
      { DB_WRITER: cluster.clusterEndpoint.hostname, DB_NAME: database, DATA_BUCKET: bucket.bucketName,
        HCD_SETTINGS: settingsJson }, pullerSg);
    bucket.grantRead(puller, 'mock/results/*');
    puller.addToRolePolicy(new iam.PolicyStatement({ actions: ['rds-db:connect'], resources: [dbUser('etl_puller')] }));
    const reader = fn('Reader', 'hcd.handlers.reader_lambda.handler', 512, 150,
      { DB_READER: cluster.clusterReadEndpoint.hostname, DB_NAME: database }, readerSg);
    reader.addToRolePolicy(new iam.PolicyStatement({ actions: ['rds-db:connect'], resources: [dbUser('rpt_reader')] }));

    // ---- Step Functions puller: submit, poll, fetch, load (one lock per table)
    const sm = new sfn.StateMachine(this, 'PullerStateMachine', {
      definitionBody: sfn.DefinitionBody.fromString(JSON.stringify(
        pullerDefinition(Math.max(1, spec.settings.mock.job_seconds), 2))),
      definitionSubstitutions: { ProviderFn: provider.functionArn, PullerFn: puller.functionArn, Partition: this.partition },
      stateMachineType: sfn.StateMachineType.STANDARD,
      timeout: Duration.minutes(60),
      logs: {
        destination: new logs.LogGroup(this, 'PullerSfnLogs', { retention: logs.RetentionDays.TWO_WEEKS, removalPolicy: RemovalPolicy.DESTROY }),
        level: sfn.LogLevel.ERROR, includeExecutionData: false,
      },
    });
    provider.grantInvoke(sm);
    puller.grantInvoke(sm);

    // ---- Glue tier move ----------------------------------------------------
    const script = new assets.Asset(this, 'GlueScript', { path: path.join(BUILD_DIR, 'glue', 'tier_move.py') });
    const pyFiles = new assets.Asset(this, 'GluePyFiles', { path: path.join(BUILD_DIR, 'glue', 'hcd.zip') });
    const glueRole = new iam.Role(this, 'GlueRole', { assumedBy: new iam.ServicePrincipal('glue.amazonaws.com') });
    script.grantRead(glueRole);
    pyFiles.grantRead(glueRole);
    bucket.grantReadWrite(glueRole, 'glue-temp/*');
    glueRole.addToPrincipalPolicy(lakeRead);
    glueRole.addToPrincipalPolicy(new iam.PolicyStatement({
      actions: ['s3tables:PutTableData', 's3tables:UpdateTableMetadataLocation'], resources: [`${tbArn}/table/*`] }));
    glueRole.addToPrincipalPolicy(new iam.PolicyStatement({ actions: ['rds-db:connect'], resources: [dbUser('tier_mover')] }));
    glueRole.addToPrincipalPolicy(new iam.PolicyStatement({
      actions: ['logs:CreateLogGroup', 'logs:CreateLogStream', 'logs:PutLogEvents'],
      resources: [`arn:${this.partition}:logs:${this.region}:${this.account}:log-group:/aws-glue/*`] }));
    glueRole.addToPrincipalPolicy(new iam.PolicyStatement({
      actions: ['cloudwatch:PutMetricData'], resources: ['*'],
      conditions: { StringEquals: { 'cloudwatch:namespace': 'Glue' } } }));
    glueRole.addToPrincipalPolicy(new iam.PolicyStatement({        // Glue puts its network interfaces in the VPC
      actions: ['ec2:CreateNetworkInterface', 'ec2:DeleteNetworkInterface', 'ec2:DescribeNetworkInterfaces',
        'ec2:DescribeVpcEndpoints', 'ec2:DescribeRouteTables', 'ec2:DescribeSubnets',
        'ec2:DescribeSecurityGroups', 'ec2:DescribeVpcAttribute', 'ec2:DescribeVpcs'],
      resources: ['*'] }));
    glueRole.addToPrincipalPolicy(new iam.PolicyStatement({
      actions: ['ec2:CreateTags', 'ec2:DeleteTags'],
      resources: [`arn:${this.partition}:ec2:${this.region}:${this.account}:network-interface/*`],
      conditions: { 'ForAllValues:StringEquals': { 'aws:TagKeys': ['aws-glue-service-resource'] } } }));
    const connName = `${p}-private-subnet`;
    glueRole.addToPrincipalPolicy(new iam.PolicyStatement({
      actions: ['glue:GetConnection', 'glue:GetConnections'],
      resources: [`arn:${this.partition}:glue:${this.region}:${this.account}:catalog`,
        `arn:${this.partition}:glue:${this.region}:${this.account}:connection/${connName}`] }));
    const sub0 = vpc.isolatedSubnets[0];                  // the same subnet as the endpoints
    const conn = new glue.CfnConnection(this, 'GlueConnection', {
      catalogId: this.account,
      connectionInput: {
        name: connName, connectionType: 'NETWORK', description: `${p}: Glue job in the private subnet`,
        physicalConnectionRequirements: {
          subnetId: sub0.subnetId, availabilityZone: sub0.availabilityZone, securityGroupIdList: [glueSg.securityGroupId],
        },
      },
    });
    const catalog: Record<string, string> = {
      'spark.sql.extensions': 'org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions',
      'spark.sql.catalog.lake': 'org.apache.iceberg.spark.SparkCatalog',
      'spark.sql.catalog.lake.type': 'rest',
      'spark.sql.catalog.lake.uri': `https://s3tables.${this.region}.amazonaws.com/iceberg`,
      'spark.sql.catalog.lake.warehouse': tbArn,
      'spark.sql.catalog.lake.rest.sigv4-enabled': 'true',
      'spark.sql.catalog.lake.rest.signing-name': 's3tables',
      'spark.sql.catalog.lake.rest.signing-region': this.region,
      'spark.sql.catalog.lake.io-impl': 'org.apache.iceberg.aws.s3.S3FileIO',
      'spark.sql.catalog.lake.rest-metrics-reporting-enabled': 'false',
      // The lake seed is written by PyIceberg, whose Parquet booleans use RLE encoding.
      // Iceberg's vectorized Spark reader cannot read those ("Cannot support vectorized reads
      // for column [deleted] ... with encoding RLE"), so the job reads row by row.
      'spark.sql.iceberg.vectorization.enabled': 'false',
    };
    const jobName = `${p}-tier-move`;
    const job = new glue.CfnJob(this, 'TierMove', {
      name: jobName, role: glueRole.roleArn, glueVersion: '5.0',
      description: 'Move Aurora day partitions older than the hot window to S3 Tables (synthetic data)',
      command: { name: 'glueetl', pythonVersion: '3', scriptLocation: script.s3ObjectUrl },
      workerType: 'G.1X', numberOfWorkers: 2, timeout: 60, maxRetries: 0,
      executionProperty: { maxConcurrentRuns: 1 },      // one run at a time
      connections: { connections: [connName] },
      defaultArguments: {
        '--datalake-formats': 'iceberg',
        '--conf': Object.entries(catalog).map(([k, v]) => `${k}=${v}`).join(' --conf '),
        '--extra-py-files': pyFiles.s3ObjectUrl,
        '--TempDir': `s3://${bucket.bucketName}/glue-temp/`,
        '--DB_HOST': cluster.clusterEndpoint.hostname, '--DB_NAME': database, '--DB_USER': 'tier_mover',
        '--NAMESPACE': namespace, '--HOT_DAYS': String(spec.settings.hot_days),
        '--TZ_OFFSET': spec.settings.tz, '--LOCK_MINUTES': '60',
        '--enable-continuous-cloudwatch-log': 'true',
      },
    });
    job.addResourceDependency(conn);

    // ---- schedules (DISABLED unless -c schedulesEnabled=true) ---------------
    const state = props.schedulesEnabled ? 'ENABLED' : 'DISABLED';
    const schedRole = new iam.Role(this, 'SchedulerRole', {
      assumedBy: new iam.ServicePrincipal('scheduler.amazonaws.com', {
        conditions: { StringEquals: { 'aws:SourceAccount': this.account } } }),
    });
    sm.grantStartExecution(schedRole);
    schedRole.addToPrincipalPolicy(new iam.PolicyStatement({
      actions: ['glue:StartJobRun'], resources: [`arn:${this.partition}:glue:${this.region}:${this.account}:job/${jobName}`] }));
    new scheduler.CfnSchedule(this, 'PullerSchedule', {
      scheduleExpression: 'rate(15 minutes)', state, flexibleTimeWindow: { mode: 'OFF' },
      description: 'Every 15 minutes: the provider makes changes, the puller loads them',
      target: { arn: sm.stateMachineArn, roleArn: schedRole.roleArn,
        input: JSON.stringify({ advance: true, tables, replay_from: null }) },
    });
    new scheduler.CfnSchedule(this, 'TierMoveSchedule', {
      scheduleExpression: 'cron(0 2 * * ? *)', scheduleExpressionTimezone: props.scheduleTimezone, state,
      flexibleTimeWindow: { mode: 'OFF' },
      description: 'Nightly 02:00: move day partitions older than the hot window to S3 Tables',
      target: { arn: `arn:${this.partition}:scheduler:::aws-sdk:glue:startJobRun`, roleArn: schedRole.roleArn,
        input: JSON.stringify({ JobName: jobName }) },
    });

    // ---- outputs: hcd.aws reads every name from here ------------------------
    const out: Record<string, string> = {
      ClusterArn: cluster.clusterArn, ClusterId: cluster.clusterIdentifier, SecretArn: cluster.secret!.secretArn,
      DatabaseName: database, TableBucketArn: tbArn, Namespace: namespace, StateMachineArn: sm.stateMachineArn,
      GlueJob: jobName, ProviderFunction: provider.functionName, ReaderFunction: reader.functionName,
      DataBucket: bucket.bucketName,
    };
    for (const [t, lt] of Object.entries(lakeTables)) out[`LakeTable${t.replace(/_/g, '')}`] = lt.attrTableArn;
    for (const [k, v] of Object.entries(out)) new CfnOutput(this, `Out${k}`, { value: v }).overrideLogicalId(k);
  }
}

export function loadSpec(): Spec {
  const file = path.join(BUILD_DIR, 'spec.json');
  if (!fs.existsSync(file) || !fs.existsSync(path.join(BUILD_DIR, 'lambda'))) {
    throw new Error('build/ is missing: run `python3 scripts/build.py` from the workshop folder first');
  }
  return JSON.parse(fs.readFileSync(file, 'utf-8')) as Spec;
}
