/**
 * The puller as a Step Functions definition (Amazon States Language).
 *
 *   Advance? -> (provider advance) -> Map over tables, at most `concurrency` at a time:
 *     Begin (lock + watermark) -> Locked? -> Submit -> Wait -> Poll -> Finished? -> Fetch -> Load
 *     any error after Begin -> Abort (free the lock, log) -> Fail
 *
 * Step Functions does the waiting, so no Lambda sits idle while the provider's job runs,
 * and the puller Lambda inside the VPC never has to call the provider itself.
 * ${ProviderFn}, ${PullerFn} and ${Partition} are filled in by CDK (definitionSubstitutions).
 */
type State = Record<string, unknown>;

export function pullerDefinition(jobSeconds: number, concurrency: number): State {
  const invoke = (fn: string, payload: State, selector: State, resultPath: string, next?: string, withCatch = true): State => {
    const st: State = {
      Type: 'Task',
      Resource: 'arn:${Partition}:states:::lambda:invoke',
      Parameters: { FunctionName: `\${${fn}}`, Payload: payload },
      ResultSelector: selector,
      ResultPath: resultPath,
      Retry: [{
        ErrorEquals: ['Lambda.ServiceException', 'Lambda.AWSLambdaException', 'Lambda.SdkClientException',
          'Lambda.TooManyRequestsException'],
        IntervalSeconds: 2, MaxAttempts: 4, BackoffRate: 2,
      }],
    };
    if (withCatch) st.Catch = [{ ErrorEquals: ['States.ALL'], ResultPath: '$.error', Next: 'Abort' }];
    if (next) st.Next = next; else st.End = true;
    return st;
  };
  const base = { 'table.$': '$.table', 'run_id.$': '$.run_id' };
  const perTable = {
    StartAt: 'Begin',
    States: {
      Begin: invoke('PullerFn', { action: 'begin', 'replay_from.$': '$.replay_from', ...base },
        { 'acquired.$': '$.Payload.acquired', 'from_version.$': '$.Payload.from_version' }, '$.begin', 'Locked?', false),
      'Locked?': { Type: 'Choice', Default: 'Submit',
        Choices: [{ Variable: '$.begin.acquired', BooleanEquals: false, Next: 'SkippedLocked' }] },
      SkippedLocked: { Type: 'Succeed' },
      Submit: invoke('ProviderFn', { action: 'submit', 'table.$': '$.table', 'from_version.$': '$.begin.from_version' },
        { 'job_id.$': '$.Payload.job_id' }, '$.submit', 'WaitJob'),
      WaitJob: { Type: 'Wait', Seconds: jobSeconds, Next: 'Poll' },
      Poll: invoke('ProviderFn', { action: 'status', 'job_id.$': '$.submit.job_id' },
        { 'status.$': '$.Payload.status' }, '$.poll', 'Finished?'),
      'Finished?': { Type: 'Choice', Default: 'WaitJob',
        Choices: [{ Variable: '$.poll.status', StringEquals: 'FINISHED', Next: 'Fetch' }] },
      Fetch: invoke('ProviderFn', { action: 'fetch', 'job_id.$': '$.submit.job_id' },
        { 'job_id.$': '$.Payload.job_id', 'pages.$': '$.Payload.pages', 'rows.$': '$.Payload.rows' }, '$.job', 'Load'),
      Load: invoke('PullerFn', { action: 'load', 'job.$': '$.job', ...base }, { 'result.$': '$.Payload' }, '$.load'),
      Abort: {
        Type: 'Task', Resource: 'arn:${Partition}:states:::lambda:invoke',
        Parameters: { FunctionName: '${PullerFn}', Payload: { action: 'abort', 'error.$': '$.error', ...base } },
        ResultPath: null, Next: 'Failed',
      },
      Failed: { Type: 'Fail', Error: 'PullFailed', Cause: 'see etl.run_log' },
    },
  };
  return {
    Comment: 'hcd puller: provider -> Aurora, one run lock per table',
    StartAt: 'Advance?',
    States: {
      'Advance?': { Type: 'Choice', Default: 'Tables',
        Choices: [{ Variable: '$.advance', BooleanEquals: true, Next: 'AdvanceProvider' }] },
      AdvanceProvider: {
        Type: 'Task', Resource: 'arn:${Partition}:states:::lambda:invoke',
        Parameters: { FunctionName: '${ProviderFn}', Payload: { action: 'advance' } },
        ResultSelector: { 'cycle.$': '$.Payload.cycle' }, ResultPath: '$.advanced', Next: 'Tables',
      },
      Tables: {
        Type: 'Map', ItemsPath: '$.tables', MaxConcurrency: concurrency,
        ItemSelector: {
          'table.$': '$$.Map.Item.Value', 'replay_from.$': '$.replay_from',
          'run_id.$': "States.Format('{}-{}', $$.Execution.Name, $$.Map.Item.Value)",
        },
        ItemProcessor: { ProcessorConfig: { Mode: 'INLINE' }, ...perTable },
        ResultPath: '$.results', End: true,
      },
    },
  };
}
