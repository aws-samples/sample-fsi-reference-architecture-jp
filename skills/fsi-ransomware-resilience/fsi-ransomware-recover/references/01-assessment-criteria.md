# Assessment Criteria (Phase 1: Assess)

Detailed evaluation logic for the AWS Backup restore testing readiness assessment (Checks 0a–5).

## Basis of the Criteria

The checks below are grounded in AWS documentation and AWS best practices. This skill does
**not** map its findings to individual clauses of any regulation or guideline, and its output
does not constitute a regulatory compliance judgment. Organizations should confirm their own
regulatory and internal-policy requirements with their compliance department.

| Source | Used for |
|--------|----------|
| [REL09-BP01 Identify and back up all data that needs to be backed up](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_identified_backups_data.html) | Pre-check 0a, Check 2 |
| [REL09-BP03 Perform data backup automatically](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_automated_backups_data.html) | Pre-check 0b |
| [REL09-BP04 Perform periodic recovery of the data to verify backup integrity and processes](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html) | Checks 1, 2, 3 |
| [AWS Backup: Restore testing](https://docs.aws.amazon.com/aws-backup/latest/devguide/restore-testing.html) / [Restore testing validation](https://docs.aws.amazon.com/aws-backup/latest/devguide/restore-testing-validation.html) | Checks 1, 3 |
| [AWS Backup: Monitoring events using Amazon EventBridge](https://docs.aws.amazon.com/aws-backup/latest/devguide/eventbridge.html) | Pre-check 0b |
| [AWS Backup: Logically air-gapped vault](https://docs.aws.amazon.com/aws-backup/latest/devguide/logicallyairgappedvault.html) | Check 4 |
| [AWS Backup Audit Manager: Controls and remediation](https://docs.aws.amazon.com/aws-backup/latest/devguide/controls-and-remediation.html) | Check 5 |

## Severity Classification

| Severity | Color | Meaning |
|----------|-------|---------|
| RED | 🔴 | Critical gap — restore capability is unverified or critical resources are unprotected |
| ORANGE | 🟠 | Significant gap — partial coverage leaves some resource types untested |
| YELLOW | 🟡 | Advisory — configuration could be improved for stronger recoverability assurance |
| GREEN | 🟢 | Adequate — restore testing is properly configured and covers protected resources |

**ADEQUATE (GREEN)** is reported only when there are no findings **and every input was collected**. When some data could not be collected or is unknown (missing permission, SCP denial, throttling — reported via PARTIAL_ASSESSMENT), the checks that depend on it are skipped, so ADEQUATE is not reported: **INCONCLUSIVE (YELLOW)** is reported instead. "Adequate" is never concluded from incomplete data. INCONCLUSIVE is not added when a RED/ORANGE finding already concludes "not adequate".

## Gap Analysis Checks

### Pre-check 0a: NO_PROTECTED_RESOURCES (RED)

**Condition:** No resources are protected by any backup plan (`list_protected_resources` returns empty).

**Rationale:** If no resources are backed up, restore testing has no targets. This is a
prerequisite failure — the account has no backup coverage at all.

**AWS guidance:**
- REL09-BP01: identify all data sources by criticality and back them up (or be able to reproduce them) so that recovery is possible within the defined RPO/RTO

### Pre-check 0b: BACKUP_JOBS_FAILING (ORANGE)

**Condition:** One or more backup jobs have failed in the last 30 days.

**Rationale:** Failed backup jobs mean recovery points may be missing or stale. Restore
testing results are unreliable if the underlying backups are not being created successfully.

**AWS guidance:**
- REL09-BP03: backups should be taken automatically on an established cadence, with alerts when they fail
- AWS Backup emits backup job state changes to Amazon EventBridge, so failed jobs can be detected and notified

### Check 1: RESTORE_TESTING_MISSING (RED)

**Condition:** No restore testing plans exist in the account/region.

**Rationale:** Without restore testing, there is no evidence that backups can be successfully
restored. This is the most critical gap as it means recovery capability is entirely assumed.

**AWS guidance:**
- REL09-BP04: periodically recover data from backups to verify that recovery is possible within RTO and data loss stays within RPO. "Assuming that a backup exists" and "assuming that data can be recovered from it" are listed as anti-patterns
- AWS Backup restore testing runs restore jobs on a schedule and records restore completion time

### Check 2: INCOMPLETE_COVERAGE (ORANGE)

**Condition:** Restore testing plans exist but do not cover all protected resource types.

**Logic:**
1. Collect all unique resource types from protected resources, limited to the types that
   restore testing supports (see Resource Type Mapping)
2. Collect all resource types referenced in restore testing selections
3. If (protected types - tested types) is non-empty → finding

Protected types that restore testing does not support (for example Redshift, Storage
Gateway, VirtualMachine, Timestream, CloudFormation) are excluded and reported separately as
`RESTORE_TESTING_NOT_SUPPORTED` (YELLOW). Never recommend adding a restore testing selection
for them; recommend periodic manual or scripted restores outside restore testing instead.

**Rationale:** Partial testing creates a false sense of security. Untested resource types
may have restore issues that go undetected.

**AWS guidance:**
- REL09-BP01 / REL09-BP04: every data source identified for backup should be covered by periodic recovery testing, not just a subset

### Check 3: NO_VALIDATION_WINDOW (YELLOW)

**Condition:** One or more restore testing selections in a plan have no validation window configured. Emit one finding per plan; its title identifies the plan and the total number of affected selections.

**Rationale:** Without a validation window, AWS Backup only verifies that the restore job
completes successfully. It does not verify data integrity, application functionality, or
that the restored resource is actually usable.

**AWS guidance:**
- REL09-BP04: "Restoring a backup, but not querying or retrieving any data to check that the restoration is usable" is listed as an anti-pattern; verify that the restored resource contains the original data without corruption
- AWS Backup restore testing validation lets an EventBridge-triggered workflow (e.g. AWS Lambda) check the restored resource and report the result with `PutRestoreValidationResult`
- In a ransomware scenario, backup data may already be tampered with or infected, which is a further reason to check restored data rather than only the restore job status

### Check 4 (Lightweight): ISOLATION_NOT_CONFIGURED

**Scope note — this is intentionally a lightweight presence check.**

Detailed evaluation of the backup data isolation *design* (account isolation, Vault Lock
modes, and the 3-2-1 copy strategy, graded across an attack-resistance axis and a
disaster-recovery axis) is the domain of the **Protect-phase skill
`fsi-ransomware-protect`** (its Workflow B evaluates these as PR-EVAL1 / PR-EVAL3 /
PR-EVAL4, and produces an improvement roadmap).

This Recover-phase skill does **not** reproduce that design assessment. This check is an
awareness check so that users of this skill notice weaknesses in how backups are stored:
it performs only a lightweight presence check for *any* isolation mechanism, and if none
is found, it raises a single finding and refers the user to the Protect skill.

**Detection (presence only, no grading):**

| Signal | Detected via |
|--------|-------------|
| Vault Lock (Compliance or Governance) | `describe_backup_vault` lock state |
| LAG Vault | vault `is_lag_vault` flag |
| Cross-account copy | backup plan copy action `destination_account_id` |
| Cross-region copy | backup plan copy action `destination_region` |

**ISOLATION_NOT_CONFIGURED (YELLOW)**

Condition: Protected resources exist, but **none** of the following is detected — Vault
Lock (any mode), LAG Vault, or cross-account copy.

Rationale: With no isolation mechanism of any kind, an attacker who gains admin privileges
could delete backups. This finding raises awareness and refers the user to the Protect
skill for a detailed isolation design assessment. When any isolation mechanism *is*
present, this skill emits **no finding** and does not attempt to grade whether the posture
is adequate — that judgment is delegated to `fsi-ransomware-protect`.

AWS guidance (awareness only):
- Store backups so that an attacker holding administrator privileges in the workload account cannot delete or alter them. AWS Backup provides Vault Lock, logically air-gapped vaults, and cross-account copies for this; the choice of mechanism is a design decision assessed by `fsi-ransomware-protect`

### Check 5: NO_AUDIT_FRAMEWORK (YELLOW)

**Condition:** No Backup Audit Manager framework is configured. Framework data is
collected by default; if it cannot be collected (e.g. missing permission), the check is
skipped and reported via PARTIAL_ASSESSMENT — "not checked" is never reported as
"not configured".

**Rationale:** Backup Audit Manager provides automated compliance monitoring with
11 controls including restore time verification.

**AWS guidance:**
- AWS Backup Audit Manager evaluates backup and restore controls (for example, restore time targets) continuously and can generate audit-ready reports

## Resource Type Mapping

The following resource types are supported by AWS Backup restore testing. Other types that AWS
Backup can protect cannot be added to a restore testing selection:

| Resource Type | AWS Service | Key Considerations |
|--------------|-------------|-------------------|
| Aurora | Amazon Aurora | Encrypted clusters only for LAG Vault; without a default VPC, override `dbSubnetGroupName` |
| DocumentDB | Amazon DocumentDB | Encrypted clusters only for LAG Vault; without a default VPC, override `dbSubnetGroupName` |
| DynamoDB | Amazon DynamoDB | Table name prefixed with `awsbackup-restore-test-` |
| EBS | Amazon EBS | Restored to random AZ |
| EC2 | Amazon EC2 | Requires subnet if default VPC deleted |
| EFS | Amazon EFS | Default `generalPurpose` performance mode |
| FSx | Amazon FSx (all variants) | Required even with a default VPC. Windows: `subnetIds` + `windowsConfiguration.activeDirectoryId`; Lustre: `subnetIds`; ONTAP: `ontapConfiguration.storageVirtualMachineId`; OpenZFS: `subnetIds` |
| Neptune | Amazon Neptune | Encrypted clusters only for LAG Vault; without a default VPC, override `dbSubnetGroupName` |
| RDS | Amazon RDS | Without a default VPC, override `dbSubnetGroupName` (not a subnet ID) |
| S3 | Amazon S3 | Cleanup uses lifecycle rules (may take days) |

## Scoring (Future Enhancement)

A numerical score (0-100) may be added in future versions based on:
- Coverage ratio: (tested types / protected types) × 40
- Vault security: (locked vaults / total vaults) × 20
- Testing frequency: schedule adequacy × 20
- Validation depth: validation window configured × 20

## AWS Config Managed Rules Mapping

The following AWS Config managed rules evaluate similar aspects. This skill provides
additional value by performing an **account-wide holistic assessment**, whereas Config
rules operate on individual resources.

### Directly Corresponding Rules

| Check | AWS Config Rule | Scope |
|-------|----------------|-------|
| Check 2 (Coverage) | `{resource}-resources-protected-by-backup-plan` | Per resource type: Aurora, DynamoDB, EBS, EC2, EFS, FSx, RDS, S3, StorageGateway, VirtualMachine |
| Check 4 (Vault Lock signal) | `backup-recovery-point-manual-deletion-disabled` | Per recovery point |
| Check 4 (LAG Vault signal) | `{resource}-resources-in-logically-air-gapped-vault` | Per resource type: Aurora, EBS, EC2, EFS, S3, StorageGateway, VirtualMachine |

### Complementary Rules (Not Checked by This Skill, Candidates for Future Enhancement)

| AWS Config Rule | Description | Future Phase |
|----------------|-------------|--------------|
| `backup-plan-min-frequency-and-min-retention-check` | Validates backup frequency and retention period | Phase 1 enhancement |
| `backup-recovery-point-encrypted` | Validates recovery point encryption | Phase 1 enhancement |
| `backup-recovery-point-minimum-retention-check` | Validates minimum retention period | Phase 1 enhancement |
| `{resource}-last-backup-recovery-point-created` | Validates a recent recovery point exists | Phase 1 enhancement |
| `{resource}-meets-restore-time-target` | **Validates restore time meets RTO target** | **Phase 3 (Evaluate)** |

### Key Differentiators of This Skill vs. Config Rules

| Aspect | AWS Config Rules | This Skill |
|--------|-----------------|------------|
| Scope | Individual resource compliance | Account-wide holistic assessment |
| Restore testing plan existence | ❌ Not evaluated | ✅ Check 1 (RED) |
| Validation logic presence | ❌ Not evaluated | ✅ Check 3 (YELLOW) |
| Cross-region copy | ❌ Not evaluated | ✅ Detected in report (Check 4 signal) |
| Cross-account copy | ❌ Not evaluated | ✅ Detected in report (Check 4 signal) |
| Severity-rated findings | ❌ Binary pass/fail | ✅ RED/ORANGE/YELLOW/GREEN |
| Actionable recommendations | ❌ Generic remediation | ✅ Context-aware recommendations |

### Security Hub Backup Controls (Backup.1–5)

Security Hub currently provides only **encryption and tagging** controls for AWS Backup:

| Control | Description | Relevance |
|---------|-------------|-----------|
| Backup.1 | Recovery points encrypted at rest | Complementary to Check 4 |
| Backup.2–5 | Tagging (recovery points, vaults, report plans, backup plans) | Out of scope |

**No Security Hub control evaluates restore testing readiness.** This confirms the
gap that this skill addresses.
