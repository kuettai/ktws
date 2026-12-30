#!/usr/bin/env node
import { App, Tags } from 'aws-cdk-lib';
import { DealsStack } from '../lib/deals-stack';

const app = new App();
const ctx = (key: string): string => String(app.node.tryGetContext(key) ?? '');

// The Region is a parameter: -c region=<region>, else your profile's / CDK_DEFAULT_REGION.
// No account id is written anywhere in this repo.
const env = {
  account: process.env.CDK_DEFAULT_ACCOUNT,
  region: ctx('region') || process.env.CDK_DEFAULT_REGION,
};

// Shared-account mode: each participant deploys RdgDealsStack-<participant>.
const participant = ctx('participant').toLowerCase();
if (participant && !/^[a-z][a-z0-9]{1,19}$/.test(participant)) {
  throw new Error(`participant must be 2-20 lowercase letters and digits, starting with a letter (got "${participant}")`);
}

const stack = new DealsStack(app, participant ? `RdgDealsStack-${participant}` : 'RdgDealsStack', {
  env,
  modelId: ctx('modelId'),
  prefix: participant ? `rdg-${participant}` : 'rdg',
});

for (const [k, v] of Object.entries({
  Project: ctx('project') || 'ktws-aws-003', DataClass: 'synthetic', ManagedBy: 'cdk', Owner: ctx('owner') || 'workshop',
})) {
  Tags.of(stack).add(k, v);
}
