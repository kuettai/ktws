# Gotchas

## Moving assets

1. **The console bin icon deletes with no transfer.** Manage account > Identity > Manage users > bin icon deleted `test1` at once. The docs describe "Delete and transfer resources" ([deleting a user](https://docs.aws.amazon.com/quick/latest/userguide/managing-access-for-aws-quick-and-iam-users.html#delete-a-user-account)). Its dashboard and analysis were deleted and could not be restored; its dataset and data source were left with no principal. Move ownership first, then delete by API.
2. **Orphans can be granted back.** `update-data-set-permissions` and `update-data-source-permissions --grant-permissions` work on assets with no owner. Deleted dashboards and analyses can't be brought back this way.
3. **Personal "My Space" can't move.** `update-space-permissions` answers "Permission changes are not allowed on personal spaces". It is deleted with the user.
4. **Flow edit follows the creator.** With all 13 owner actions copied (including `UpdateFlow`, `PublishFlow`, `UpdateFlowPermissions`), the new owner could open and run the flow but not edit it. No other edit action exists in the API model. Ask AWS; plan to recreate flows.
5. **Search misses things.** `search-action-connectors` did not return an API-made connector that `list-action-connectors` did, and `search-spaces` does not return personal spaces. Inventory with `list-*` and `describe-*-permissions` too.
6. **Console topics are topics v2.** They use `list-topics-v2` and `*-topic-permissions-v2`, separate from v1 `list-topics`.
7. **Only whole action sets are accepted.** Quick rejects partial owner sets; error text lists the valid set for topics and analyses. Copy the old user's set rather than writing your own.
8. **Analyses have no viewer role.** The 7-action owner set is the only valid one, so a share is co-ownership.
9. **API-made spaces, connectors, agents and flows start with no principals** unless you pass permissions. A flow made without permissions had no owner at all and could not be given one in our run.
10. **An API-made HTTP connector may not list in the console.** Ours had `CreateActionConnector` in place of `ListActionConnectors` in its owner set and did not show in Customize > Connectors.
11. **`delete-user` leaves the old ARN** on most assets' permission lists.
12. **`search-data-sources` needs `DIRECT_QUICKSIGHT_OWNER`;** `QUICKSIGHT_OWNER` gives a ValidationException. `search-spaces` and `search-knowledge-bases` want lower-case filter keys.
13. **Agents live under Customize > Agents** (Owned by me / Shared with me), not in Discover > Browse all.

## Sign-in and MFA

14. **Per-user MFA defaults to Disabled.** Check Users > Per-user MFA shows **Enforced** before you test; our first sign-in ran without MFA for that reason.
15. **Entra reuses a fresh MFA** in the same browser session (for example right after registering Authenticator). Test in a new private window.
16. **One federated user per browser profile.** Private windows of one browser share cookies; Chrome mixed fed1 and fed3 and showed the Quick user name page, though AWS sign-in had worked.
17. **Security defaults must be off** for Conditional Access or per-user MFA.
18. **SP-initiated SSO is not a lock.** `?enable-sso=0` skips it ([Quick-initiated sign-in](https://docs.aws.amazon.com/quick/latest/userguide/setting-up-quick-initiated-sign-in.html)). Delete each password user once moved.
19. **us-east-1 uses the global SAML reply URL.** AWS's SP metadata lists no us-east-1 regional endpoint.
20. **An API-made Quick account has no `aws-quicksight-service-role-v0`.** Give S3 data sources a role with `S3Parameters.RoleArn`.
21. **Cloud-only Entra users have no `user.mail`.** Send `user.userprincipalname` as `PrincipalTag:Email`.
