# Phase 2: Plan — Step-by-Step Workflow (Steps 1–7)

> This file is part of the `fsi-ransomware-recover` skill. It is loaded from SKILL.md when the corresponding step is reached.

## Scope boundaries

Phase 2 does not cover:

- Implementing or generating a validation Lambda function or EventBridge validation workflow. This skill MUST NOT proactively offer or generate custom validation code; follow Troubleshooting case 8 in SKILL.md for the official reference and separate-development path
- Actually deploying the restore testing plan (performed by the user, subject to RT-C17)
- Detailed design of cross-account / LAG Vault scenarios (owned by fsi-ransomware-protect)
- Terraform templates

---

##### Step 1: Load Phase 1 results and present a summary

Load the available assessment input: automated Phase 1 JSON, script hand-off JSON, or an
interactive assessment summary. Present the available values below and label missing values
as Unknown; do not require a JSON file on the interactive path:

- Protected resource types and counts
- Whether restore testing plans already exist
- Summary of RED/ORANGE findings
- Vault configuration (Lock/LAG presence)

**Example:**
```
Assessment results for account 123456789012 (ap-northeast-1):
- Protected resources: RDS × 3, S3 × 5, DynamoDB × 2 (10 resources total)
- Restore testing plan: not configured ⚠️
- Vault Lock: not configured
- Cross-region copy: none

→ Let's create a restore testing plan.
```

##### Step 2: Prioritize target resources

Confirm resource criticality with the user and decide test-target priorities.

**Recommended proposal:**
- Phase A (immediate): data stores (RDS/Aurora/DynamoDB) — highest impact if unrecoverable
- Phase B (1 month later): storage (S3/EFS) — large data volumes take time to restore, but immediate impact is limited
- Phase C (2 months later): compute (EC2/EBS) — comparatively easy to rebuild

**Confirm with the user:**
- "Is this prioritization acceptable? Are any resources especially business-critical?"
- Adjust priorities based on the user's answer

##### Step 3: Decide test frequency

Decide the test frequency. Present defaults based on AWS best practices while confirming the user's requirements.

**Recommended proposal:**

| Frequency | Relative cost | Verification freshness | Use case |
|------|-----------|---------|-------------|
| Daily | High | ◎ | Mission critical, strict SLA |
| Weekly | Medium | ◎ | Important systems, high change frequency |
| **Monthly (recommended)** | **Low** | **○** | **Typical production. Lowest cost that keeps periodic verification** |
| Quarterly | Lowest | △ | Non-production, development |

Cost scales with the number of recovery points tested (frequency × selected resources): a
restore testing evaluation fee per recovery point, the restored data amount, and the runtime of
temporary restored resources. Do not quote specific amounts; direct the user to the current
[AWS Backup pricing page](https://aws.amazon.com/backup/pricing/).

**Basis:**
- AWS Well-Architected REL09-BP04 calls for periodically recovering data from backups to
  verify that recovery is possible within RTO and data loss stays within RPO. It does not
  prescribe a specific frequency; choose one based on the system's criticality and how often
  its data or configuration changes. Monthly is a common starting point
- If the organization's regulations or internal policies specify a test frequency, follow
  them (confirming those requirements is the responsibility of the organization's
  compliance department)

**Confirm with the user:**
- "We recommend monthly (1st of each month, outside business hours). Does that fit your requirements?"
- "What execution time and timezone should be used? (e.g., 02:00 Asia/Tokyo)" Do not present a UTC time as the default for a non-UTC user.

**Recording the timezone (required):**
Record the decided execution window in the parameter sheet **with its timezone**
(the `schedule_timezone` field, e.g., `Asia/Tokyo`). When a non-UTC time is specified,
never omit `schedule_timezone`. If omitted, the cron expression is evaluated in UTC and
the execution time in the generated IaC template will deviate from the intent.

**Required question sequence:**

Ask and wait for the user's answer to each item separately; do not combine them or infer a
value from examples or AWS defaults:

1. Frequency.
2. Execution date/time and `schedule_timezone`.
3. Recovery point algorithm: `LATEST` or `RANDOM`.
4. Selection window in days (`SelectionWindowDays` / `recovery_point_age_days`).
5. Start window (`start_window_hours`). Propose this skill's default of 1 hour, explain that AWS uses 24 hours when omitted, and ask: "Is a 1-hour start window acceptable?" Record the answer explicitly.
6. Vault scope (`include_vaults`). When Phase 1 data is available, present exact Vault ARN candidates. Without API/JSON data, ask for exact ARN(s), or offer explicit `*` only after the breadth/cost warning. Never infer Default or any ARN.

Do not proceed to Step 4 until all six values are explicit.

##### Step 4: Decide the validation policy

Decide the level of post-restore verification.

**Choices:**

| Level | Description | Verification depth | Implementation cost |
|--------|------|---------|-----------|
| **RESTORE_ONLY** | Verify only that the restore job succeeds | △ (cannot detect corrupted data) | None |
| **DATA_INTEGRITY (recommended)** | Verify data integrity after restore | ◎ | Requires EventBridge + Lambda implementation |

**Recommendation:**
- Recommend DATA_INTEGRITY. AWS Well-Architected REL09-BP04 lists "restoring a backup
  without querying or retrieving any data to check that the restoration is usable" as an
  anti-pattern; RESTORE_ONLY cannot detect the case where "the restore succeeded but the data was corrupted."
- However, since a Lambda implementation is required, a staged approach — start with
  RESTORE_ONLY and upgrade to DATA_INTEGRITY later — is also valid.

**Confirm with the user:**
- "Which validation level would you like?"
- If DATA_INTEGRITY, you MUST first ask: "Do you already have a validation workflow that inspects each restored resource and calls `PutRestoreValidationResult`?"
  - If yes, confirm the supported resource types and then ask for the validation window.
  - If no, do NOT offer or generate custom Lambda/EventBridge code in this workflow. Present these choices: start with RESTORE_ONLY; record DATA_INTEGRITY as a future plan; or create a separate software-development task for the validation workflow.
  - If the user still chooses DATA_INTEGRITY without an implemented workflow, obtain explicit acknowledgement and label it `planned_not_operational`; state that no validation result will be reported until the workflow exists, validation may time out, and the temporary restored resource remains until the validation window ends. Do not describe it as operational DATA_INTEGRITY.
- The AWS Backup official [Restore testing validation](https://docs.aws.amazon.com/aws-backup/latest/devguide/restore-testing-validation.html) sample may be provided only as a minimal reference. You MUST state that its resource-validation logic is `TODO` and its `SUCCESSFUL` result is a placeholder; it MUST NOT be deployed unchanged.
- Once workflow availability is resolved, ask: "How many hours do you need for the validation window? (recommended: RDS = 2h, S3/DynamoDB = 1h)"

**Validation design considerations (for DATA_INTEGRITY):**

Following AWS Well-Architected REL09-BP04, establish validation criteria for each data source. Check the following:
- Whether the data is complete, not corrupted, accessible, and whether any data loss falls within the RPO
- Validate using data type, format, checksum, size, or a combination of these (for example, compare the checksum of the restored resource with that of the data at backup time)
- Official examples: for EC2, a response from a health-check endpoint; for S3, retrieving objects; for DynamoDB, querying the table

Also confirm the following:
- Finish validation and return the result within the validation window. Set the window with the time validation takes in mind
- A validation status cannot be changed once set. Decide how to handle a validation process that fails partway, such as returning FAILED
- Limit the validation workflow's permissions to the reads needed for validation and `PutRestoreValidationResult`
- Make sure the restore destination network cannot reach production systems

##### Step 5: Confirm environment constraints

Load environment constraints from `environment_readiness` when available. For an interactive assessment summary without it, ask for the same constraints one at a time and record unknown values as Unknown.

**Auto-detected items (from the Phase 1 JSON):**
- Presence of the default VPC
- Presence of a restore IAM role (`AWSBackupServiceRolePolicyForRestores`)
- List of available subnets (collected only when the default VPC is absent; usable directly for EC2 `subnetId`, not for RDS-family resources)

When `default_vpc_exists` is true, `available_subnets` is intentionally not collected. An empty list means "not collected/not required," not "zero subnets available." Never report it as zero available subnets.

**Confirm with the user, then wait:**
- "I've confirmed the environment constraints. [Present findings.] Are there any additional constraints to consider?"

Do not proceed to Step 6 until the user answers this question and the frequency, execution
time/timezone, selection algorithm, selection window, StartWindow, exact resource ARNs, and
Vault ARNs are all explicit.

Ask the restore network as a separate question per resource type and record it in
`metadata_overrides`.
For RDS-family and EC2, ask only if the default VPC has been deleted. When `default_vpc_exists` is null (it could not be checked, reported via PARTIAL_ASSESSMENT), treat it as unknown: do not assume a default VPC exists, and ask the restore network as when the default VPC has been deleted.
For FSx, ask regardless of the default VPC: AWS Backup does not infer the FSx network or
directory, so a restore test without these keys always fails.
- RDS, Aurora, DocumentDB, Neptune: "Which existing DB subnet group should be used as the restore target?" Record `dbSubnetGroupName`. Do not ask for or record subnet IDs for these types. If security groups are specified, record `vpcSecurityGroupIds` as a JSON-array string (e.g. `["sg-0123456789abcdef0"]`).
- EC2: "Which subnet should be used as the restore target?" (present the Phase 1 candidates) Record `subnetId`.
- FSx: first confirm the file system type (Windows / Lustre / ONTAP / OpenZFS), then ask for the
  keys required for that type. Windows: `subnetIds` and `windowsConfiguration.activeDirectoryId`.
  Lustre: `subnetIds`. ONTAP: `ontapConfiguration.storageVirtualMachineId` (no subnet).
  OpenZFS: `subnetIds` (the restore fails with "missing subnetids" even when a default VPC
  exists). Record list values as JSON-array strings and nested values as JSON-object strings.
- Other types: confirm the overridable keys in the official [Restore testing inferred metadata](https://docs.aws.amazon.com/aws-backup/latest/devguide/restore-testing-inferred-metadata.html) before asking.
- Never skip a key that the official page marks as required for a successful restore.

Never invent override keys or values. If the network remains unknown, record it as Unknown and state
that the restore fails when the default VPC is absent and no override is set. For FSx, state that it
fails without the required keys even when the default VPC exists.


**Recovery point availability is verified by execution:**

Do not make a live recovery-point inventory or restore-metadata lookup a prerequisite for
plan approval. It is a point-in-time observation and cannot prove future backup supply; it
also prevents API-disconnected planning modes. Instead, compare the selected frequency and
window with the documented backup cadence/retention as a design check, then monitor the first
execution. If no job is created or it fails, use Phase 3 and read-only troubleshooting to
inspect recovery point availability, Vault scope, and selection-window eligibility. An optional
read-only preflight may be offered only when the user requests it.

##### Step 6: Present the plan draft and obtain approval

Integrate the answers from Steps 2–5 and present the full restore testing plan in Markdown.

**Contents to present:**
- Restore testing plan parameters (plan name, schedule, start window, recovery point selection — LATEST/RANDOM and the selection window in days)
- Selection list (resource type × priority × validation policy)
- Environment constraints and required actions
- IAM requirements
- Cost estimate
- Next steps

**State what this test actually does (required):**
The draft MUST include the following warning before seeking approval.

> This testing plan **actually restores the target resources into the account** on every scheduled cycle. With a wildcard (`*`) selection, ALL protected resources — including large production resources — are restored, consuming cost, service quotas, and capacity. Validating in a non-production account first is recommended.
>
> Restored copies boot and accept connections during the validation window. Confirm that the restore network (the default VPC or the subnet / DB subnet group in `metadata_overrides`) cannot reach production systems, so that a restored EC2 instance cannot run production jobs and production clients cannot connect to a restored database.

For every plan, the draft MUST list the exact Vault ARNs in `include_vaults`. For every selection, it MUST list the exact resource ARNs in `protected_resource_arns`. Omitting either field is prohibited. Use `["*"]` only when the user intentionally chooses all matching vaults/resources after seeing the breadth and cost warning; wildcard scope must never be inferred.

Do not infer that restore testing is negligible in cost from `BackupSizeBytes=0` or a small source resource alone. Restore Testing may include a per-recovery-point fixed fee and temporary restored-resource charges; direct the user to the current AWS Backup pricing page without asserting a specific amount.

**Naming rule (required):**
Plan names (plan_name) and selection names (selection_name) must consist of **alphanumeric
characters and underscores only** (e.g., `monthly_restore_test`, `sel_rds_critical`).
Hyphens are rejected by the AWS Backup API and cause CloudFormation deployment failures.
Every plan name, and every selection name across all plans, must still differ after underscores
are removed and letter case is ignored (for example, do not use both `sel_ebs_1` and `sel_ebs1`,
or the same selection name in two plans): `generate_cfn.py` stops when two names map to the same
CloudFormation logical ID.
Check the official AWS documentation for the latest constraints.

**Draft-to-parameter-sheet consistency (required):**
Values presented in the draft must be recorded as-is in the Step 7 parameter sheet. In
particular, record the recovery point selection window (days) stated in the draft into
`recovery_point_age_days`. Never leave the JSON value null when a number of days was
presented in the draft. If null, the IaC template omits `SelectionWindowDays` and the AWS
default applies, causing the deployed configuration to deviate from what the user approved.

**Confirm with the user:**
- "Does this plan look good? Point out anything you would like to change."
- Apply corrections and re-present as needed.

##### Step 7: Output the parameter sheet

After user approval, verify that `account_id`, Region, exact protected-resource ARN(s),
and the selected Vault ARN(s) are known. In API-disconnected modes the user may provide
these values manually. If any is unknown, remain at Step 6: present the Markdown draft in
chat with a missing-values list, do not generate JSON or CloudFormation, and never invent a
placeholder ARN/account. Once all machine-required values are available, output:

- **Markdown**: human-readable document (for customer explanation)
- **JSON**: machine-readable data (input for IaC template generation)

**Output destination:**

```
fsi-ransomware-recover/plan/plan-{YYYYMMDD}-{NN}/
├── restore-testing-plan.md
└── restore-testing-plan.json
```

`WORKSPACE_ROOT` is the directory where the current chat/session was launched. Save under
`$WORKSPACE_ROOT/fsi-ransomware-recover/plan/...`; do not derive the output root from
`assessment_source`, and do not write into another test/workspace or the skill source. Keep
the input JSON as a reference only. Present both resulting files as full absolute paths.

- `{YYYYMMDD}`: generation date (8 digits, local time)
- `{NN}`: sequence number within the same day (starting at `01`, zero-padded to 2 digits; same rule as `report/`)
- Before generating, list the contents of `plan/` and determine the sequence number from same-day directories
- After generation completes, present the **absolute saved path** to the user
- If the user explicitly specifies a different output destination, it takes precedence
