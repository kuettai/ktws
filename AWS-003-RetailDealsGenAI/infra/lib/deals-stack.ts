import * as fs from 'fs';
import * as path from 'path';
import { execFileSync } from 'child_process';
import { AssetHashType, CfnOutput, Duration, RemovalPolicy, Stack, StackProps } from 'aws-cdk-lib';
import * as apigw from 'aws-cdk-lib/aws-apigatewayv2';
import { HttpUserPoolAuthorizer } from 'aws-cdk-lib/aws-apigatewayv2-authorizers';
import { HttpLambdaIntegration } from 'aws-cdk-lib/aws-apigatewayv2-integrations';
import * as cognito from 'aws-cdk-lib/aws-cognito';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as logs from 'aws-cdk-lib/aws-logs';
import { Construct } from 'constructs';

const WORKSHOP = path.join(__dirname, '../..');
const APP_SRC = path.join(WORKSHOP, 'solutions/deals-app/src/retail_deals');
const DATA = path.join(WORKSHOP, 'data');

export interface DealsStackProps extends StackProps {
  /** Bedrock model or inference profile id for the manager AI and home picks. */
  modelId: string;
  /** Name prefix for every resource. */
  prefix: string;
}

/** Copy the app code and the synthetic data into the Lambda asset folder, without Docker. */
function bundleLocally(outDir: string): boolean {
  if (!fs.existsSync(path.join(DATA, 'out/manifest.json'))) {
    execFileSync('python3', [path.join(DATA, 'generate_data.py')], { stdio: 'inherit' });
  }
  fs.cpSync(APP_SRC, path.join(outDir, 'retail_deals'), {
    recursive: true, filter: (p) => !p.includes('__pycache__'),
  });
  fs.mkdirSync(path.join(outDir, 'data/out'), { recursive: true });
  for (const f of ['guardrails.json', 'seed_rules.json']) fs.copyFileSync(path.join(DATA, f), path.join(outDir, 'data', f));
  for (const f of fs.readdirSync(path.join(DATA, 'out'))) {
    if (f.endsWith('.csv') || f === 'manifest.json') fs.copyFileSync(path.join(DATA, 'out', f), path.join(outDir, 'data/out', f));
  }
  return true;
}

/**
 * Sunbird Mart deals API (tested end to end with infra/scripts/try_api.py e2e).
 *
 * Cognito (no self sign-up) -> API Gateway HTTP API (token checked, throttled)
 *   -> one Lambda (retail_deals.aws_lambda) -> DynamoDB (rules, daily uses) + Amazon Bedrock.
 * Nothing is public without a token. No VPC, no NAT gateway: idle cost is close to zero.
 */
export class DealsStack extends Stack {
  constructor(scope: Construct, id: string, props: DealsStackProps) {
    super(scope, id, props);
    const p = props.prefix;

    // --- sign-in: test users are added by the instructor (admin create), never by self sign-up
    const users = new cognito.UserPool(this, 'Users', {
      userPoolName: `${p}-users`,
      selfSignUpEnabled: false,
      signInAliases: { username: true },
      passwordPolicy: { minLength: 12, requireSymbols: true },
      customAttributes: {
        store_id: new cognito.StringAttribute({ mutable: true }),      // managers: their store
        customer_id: new cognito.StringAttribute({ mutable: true }),   // members: their synthetic customer
      },
      removalPolicy: RemovalPolicy.DESTROY,   // sandbox only
    });
    for (const g of ['members', 'managers']) new cognito.CfnUserPoolGroup(this, `Group-${g}`, { userPoolId: users.userPoolId, groupName: g });
    const client = users.addClient('AppClient', {
      userPoolClientName: `${p}-app`,
      generateSecret: false,
      // userSrp: the app. adminUserPassword: infra/scripts/try_api.py signs test users in with
      // the instructor's AWS credentials (it needs IAM, so the public cannot use this flow).
      authFlows: { userSrp: true, adminUserPassword: true },
      preventUserExistenceErrors: true,
      accessTokenValidity: Duration.hours(1),
      idTokenValidity: Duration.hours(1),
    });

    // --- data: rules and daily use counts (the cap is a conditional update on `uses`)
    const rules = new dynamodb.TableV2(this, 'Rules', {
      tableName: `${p}-rules`,
      partitionKey: { name: 'rule_id', type: dynamodb.AttributeType.STRING },
      pointInTimeRecoverySpecification: { pointInTimeRecoveryEnabled: true },
      removalPolicy: RemovalPolicy.DESTROY,
    });
    const uses = new dynamodb.TableV2(this, 'Uses', {
      tableName: `${p}-uses`,
      partitionKey: { name: 'day', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'rule_id', type: dynamodb.AttributeType.STRING },
      removalPolicy: RemovalPolicy.DESTROY,
    });

    // --- the app
    const fn = new lambda.Function(this, 'Api', {
      functionName: `${p}-api`,
      runtime: lambda.Runtime.PYTHON_3_13,
      architecture: lambda.Architecture.ARM_64,
      handler: 'retail_deals.aws_lambda.handler',
      code: lambda.Code.fromAsset(APP_SRC, {
        assetHashType: AssetHashType.OUTPUT,   // the data is part of the asset too
        bundling: {
          image: lambda.Runtime.PYTHON_3_13.bundlingImage,
          local: { tryBundle: bundleLocally },
          command: ['bash', '-c', 'echo "local bundling needs python3 and node on this machine" && exit 1'],
        },
      }),
      memorySize: 512,
      timeout: Duration.seconds(30),
      reservedConcurrentExecutions: 5,   // a cost and abuse limit for a workshop
      environment: {
        DEALS_DATA_DIR: '/var/task/data/out',
        DEALS_CONFIG_DIR: '/var/task/data',
        RULES_TABLE: rules.tableName,
        USES_TABLE: uses.tableName,
        DEALS_MODEL_ID: props.modelId,
      },
      logGroup: new logs.LogGroup(this, 'ApiLogs', { logGroupName: `/aws/lambda/${p}-api`, retention: logs.RetentionDays.TWO_WEEKS, removalPolicy: RemovalPolicy.DESTROY }),
    });
    rules.grantReadWriteData(fn);
    uses.grantReadWriteData(fn);
    // Converse calls need bedrock:InvokeModel. Foundation models have no account in their ARN;
    // inference profiles (ids like "us.amazon...") are in this account and Region.
    fn.addToRolePolicy(new iam.PolicyStatement({
      actions: ['bedrock:InvokeModel'],
      resources: [
        `arn:${this.partition}:bedrock:*::foundation-model/*`,
        this.formatArn({ service: 'bedrock', resource: 'inference-profile', resourceName: '*' }),
      ],
    }));

    // --- front door: every route needs a Cognito token
    const api = new apigw.HttpApi(this, 'HttpApi', {
      apiName: `${p}-api`,
      createDefaultStage: false,
      defaultAuthorizer: new HttpUserPoolAuthorizer('Cognito', users, { userPoolClients: [client] }),
    });
    new apigw.HttpStage(this, 'DefaultStage', {
      httpApi: api, stageName: '$default', autoDeploy: true,
      throttle: { rateLimit: 10, burstLimit: 20 },
    });
    const integration = new HttpLambdaIntegration('ApiIntegration', fn);
    for (const route of ['/home', '/checkout', '/checkout/confirm', '/nearby',
      '/manager/chat', '/rules', '/rules/approve', '/rules/reject']) {
      api.addRoutes({ path: route, methods: [apigw.HttpMethod.POST], integration });
    }
    // Each route adds a Lambda permission. CloudFormation deletes them all at once, and Lambda
    // refuses parallel policy changes (409 "concurrent update"), so `cdk destroy` failed.
    // Chain them: they are created and deleted one at a time.
    const perms = api.node.findAll().filter((c): c is lambda.CfnPermission => c instanceof lambda.CfnPermission);
    perms.slice(1).forEach((perm, i) => perm.node.addDependency(perms[i]));

    new CfnOutput(this, 'ApiUrl', { value: api.apiEndpoint });
    new CfnOutput(this, 'UserPoolId', { value: users.userPoolId });
    new CfnOutput(this, 'AppClientId', { value: client.userPoolClientId });
  }
}
