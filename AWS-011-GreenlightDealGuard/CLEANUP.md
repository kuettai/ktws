# Cleanup

Run in this order. Following the [Greenlight cleanup guide](https://docs.aws.amazon.com/greenlight/latest/userguide/clean-up.html).

1. **Take Greenlight's policies off the gateway.** In your coding agent, in the Greenlight project
   folder: `remove my policies from the gateway`, then `Remove`. It deletes every `pb_<project>_`
   policy and checks they are gone.

2. **Delete the stack and the results bucket.**

   ```bash
   uv run --with boto3 scripts/aws011.py teardown
   uv run --with boto3 scripts/aws011.py verify
   ```

   `teardown` deletes the log delivery, the gateway target and gateway, the allow-list policy and
   the policy engine, the Lambda, both IAM roles, both log groups, the `PolicyBuilder-<gateway-id>`
   dashboard, and the `greenlight-results-<account>-<region>` bucket with every object version
   (only if it carries the `Project=ktws-live-aws011` tag). It is safe to run twice.
   `verify` lists anything left by name or tag, and exits 1 if anything is.

3. **If you ran Greenlight's network check**, delete its Network Access Scopes (tag
   `PolicyBuilderTarget`). We did not run it.

4. **Local files.** Delete the Greenlight project folder's `.greenlight/` (it holds copies of the
   tool calls). To remove the toolkit too:

   ```bash
   rm -rf ~/aws-greenlight-for-agents ~/policy-builder-deps ~/.local/bin/dogwood
   rustup toolchain uninstall 1.97.1
   ```

What our run left: nothing. `verify` returned `{"left": [], "clean": true}`, and plain CLI
lists of gateways, policy engines, Lambda functions, IAM roles, log groups, dashboards, `greenlight-`
buckets, tagged resources and Network Access Scopes in us-east-1 were all empty.
