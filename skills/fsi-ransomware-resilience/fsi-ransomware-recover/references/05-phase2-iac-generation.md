# Phase 2 Extension: IaC Template Generation

> This file is part of the `fsi-ransomware-recover` skill. It is loaded from SKILL.md when the corresponding step is reached.

A CloudFormation template can be generated automatically from the Phase 2 parameter sheet (JSON).

```bash
python3 scripts/generate_cfn.py --input <PHASE2_OUTPUT.json> --format yaml
```

##### Parameters

- `--input`: path to the JSON file output by Phase 2
- `--format`: output format — `yaml` (default) or `json`
- `plans[].include_vaults` (required): exact Vault ARNs, or explicit `["*"]`
- `plans[].selections[].protected_resource_arns` (required): exact resource ARNs, or explicit `["*"]`

The generator fails closed when either scope field is missing or empty. It never inserts `*` implicitly. A wildcard is accepted only when explicitly present in the approved Phase 2 JSON, and emits a warning.

`metadata_overrides` must be null or an object whose keys start with a letter and contain only letters, digits, and dots (for example `dbSubnetGroupName`, `windowsConfiguration.activeDirectoryId`) and whose values are strings (list values are JSON-array strings). Otherwise the generator fails closed. Valid entries are copied to `RestoreMetadataOverrides` as is. When it contains a value that weakens a secure restore default (`publiclyAccessible=true`, `iamInstanceProfileName=UseBackedUpValue`, or `restoreACLs=true`), the generator still produces the template but prints a warning, adds `Metadata.SecurityWarning`, and adds a SECURITY WARNING line to the template header. Confirm with the user that the restored copy of production data may be more reachable or more privileged before deploying.

The generator also fails closed when two plans, or two selections across all plans, map to the same CloudFormation logical ID (names that differ only by underscores or letter case, or the same selection name in two plans), and when the generated template would contain any resource type other than the two below.

##### Generated resources

- `AWS::Backup::RestoreTestingPlan` — the restore testing plan
- `AWS::Backup::RestoreTestingSelection` — per-resource-type selections (DependsOn the plan)
- IAM role — always the `RestoreTestingRoleArn` parameter. Its default is the role ARN detected in Phase 1 or confirmed by the user; if the role is unknown, the parameter has no default and must be supplied at deployment. The generator never guesses a role ARN.

##### Usage

1. Complete the Phase 2 dialogue and obtain the parameter sheet JSON. When the plan JSON was not produced in this session's Phase 2 dialogue (for example, one saved in an earlier session or received as a file), you MUST first show the user its plans, schedules, scope (`include_vaults`, `protected_resource_arns`), validation windows, and `metadata_overrides`, and generate only after the user confirms them
2. Generate the template with `generate_cfn.py`
3. The generated template is a reference/sample; its behavior and consistency are not guaranteed. Tell the user to review it before deployment and to validate it in a non-production environment first (RT-C20)
4. Verify that `IncludeVaults` and every `ProtectedResourceArns` exactly match the approved Phase 2 JSON. Do not patch scope into the generated template; correct the JSON and regenerate instead. Also confirm that every resource under `Resources` has the type `AWS::Backup::RestoreTestingPlan` or `AWS::Backup::RestoreTestingSelection` (for example, list the types with `grep -nE '^[[:space:]]*"?Type"?:' <template>`; apart from these, only parameter types such as `String` may appear). If any other resource type appears (for example `AWS::IAM::Role`), do not present the template for deployment: tell the user, discard it, and regenerate it from the approved JSON. The generator itself stops in that case; this check also covers a template edited after generation
5. **The user deploys** with `aws cloudformation deploy`. The AI agent must never execute
   the deploy command itself, even if the user requests it (RT-C17); it presents the
   command for the user to run. Recommended: run the agent with a read-only profile and
   perform the deployment with a separate, human-operated profile with write permissions
   (see "Profile separation" in [07-iam-permissions.md](07-iam-permissions.md) for when
   this separation is enforced by IAM)

##### Samples

```bash
# Test with the sample input
python3 scripts/generate_cfn.py --input scripts/sample-plan.json --format yaml

# Validate
aws cloudformation validate-template --template-body file://output.yaml
```

---
