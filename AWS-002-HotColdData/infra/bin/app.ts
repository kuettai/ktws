#!/usr/bin/env node
import { App } from 'aws-cdk-lib';
import { HcdStack, loadSpec } from '../lib/hcd-stack';

const app = new App();
const ctx = (key: string): string => String(app.node.tryGetContext(key) ?? '');
// Account and region come from your AWS profile (CDK sets these two variables).
// Nothing account- or region-specific is written in the code.
const env = { account: process.env.CDK_DEFAULT_ACCOUNT, region: process.env.CDK_DEFAULT_REGION };
if (!env.region) {
  throw new Error('No region: set AWS_REGION, or a region in your AWS profile, before cdk synth / deploy');
}
const engineVersion = ctx('engineVersion');
if (!/^(17|18)\.\d+$/.test(engineVersion)) {
  throw new Error(`engineVersion must be 17.x or 18.x with lake query support, e.g. 18.6 (got "${engineVersion}")`);
}

new HcdStack(app, 'HcdStack', {
  env,
  spec: loadSpec(),
  engineVersion,
  scheduleTimezone: ctx('scheduleTimezone'),
  schedulesEnabled: ctx('schedulesEnabled') === 'true',
  s3tablesEndpoint: ctx('s3tablesEndpoint') !== 'false',
  projectTag: ctx('projectTag'),
});
