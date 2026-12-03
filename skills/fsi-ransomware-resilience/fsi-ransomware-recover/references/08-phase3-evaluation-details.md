# Phase 3: Evaluate — Parameters, Evaluation Categories, Outputs, and Thresholds

> This file is part of the `fsi-ransomware-recover` skill. It is loaded from SKILL.md when the corresponding step is reached.

## Automated Phase 3/full output destination

Before running automated Phase 3 (`--phase evaluate`) or the combined Phase 1 + 3 report (`--phase full`), you MUST list `fsi-ransomware-recover/report/` and create the next same-day sequence directory. All artifacts from that execution MUST be saved under one canonical directory:

```
fsi-ransomware-recover/report/evaluation-{YYYYMMDD}-{NN}/
├── evaluation.json
├── html/
│   └── evaluation-report.html
└── md/
    └── evaluation-report.md
```


`WORKSPACE_ROOT` is the directory where the chat/session was launched. Resolve the skill
source separately (for example, `$WORKSPACE_ROOT/.kiro/skills/fsi-ransomware-recover`) and
keep the artifact root at `$WORKSPACE_ROOT/fsi-ransomware-recover`. You MUST NOT `cd` into
the skill source before creating `report/`; otherwise runtime data contaminates the packaged
skill. Run the script by its resolved path and report absolute artifact paths.

Use the same destination for `--phase full`; it contains both phases but remains the execution-result evaluation artifact. Redirect each requested format to the corresponding file. If the user requests only one format, generate only that format but keep the canonical location. Unless the user explicitly specifies another destination, you MUST NOT write Phase 3/full artifacts to `/tmp`, an ad hoc `reports/` directory, or the skill source directory. After generation, present the absolute saved paths to the user.

- `{YYYYMMDD}`: generation date in local time (8 digits)
- `{NN}`: next sequence for `evaluation-` directories on that date, starting at `01` and zero-padded to 2 digits

---

#### Parameters (Phase 3 specific)

- `--phase evaluate`: run Phase 3 standalone
- `--phase full`: run Phase 1 + Phase 3 consecutively (test plan ARNs are carried over automatically)
- `--days`: evaluation period in days (default: 90)
- `--plan-json`: path to the Phase 2 output JSON (used for plan-vs-actual GAP analysis, optional)

#### Evaluation Categories

| Severity | Category | Judgment |
|----------|---------|---------|
| 🔴 RED | RESTORE_NEVER_EXECUTED | Zero test jobs within the evaluation period |
| 🔴 RED | HIGH_FAILURE_RATE | Restore test failure rate (FAILED / finished jobs) exceeds the threshold (above 50%) |
| 🟠 ORANGE | RESTORE_TEST_FAILURES | One or more failed jobs (at or below the 50% rate; presented with failure reasons) |
| 🟠 ORANGE | RESTORE_TEST_ABORTED | One or more aborted (ABORTED) jobs. An aborted test did not confirm recoverability and is never counted as success |
| 🟠 ORANGE | VALIDATION_FAILING | One or more jobs whose validation explicitly FAILED (the restored data did not pass the integrity check) |
| 🟠 ORANGE | VALIDATION_TIMED_OUT | Judged **per plan**: the non-response rate of jobs expected to be validated (resource types of selections with a validation window > 0) is at or above the threshold (30%). Jobs of RESTORE_ONLY selections (TIMED_OUT is expected) are excluded from both numerator and denominator, and each finding names the plan and counts. When plan settings cannot be collected, only plans with at least one SUCCESSFUL/FAILED report are judged — a signal of a broken or missing validation workflow or an insufficient validation window |
| 🟠 ORANGE | SCHEDULE_DEVIATION | Deviation from the planned schedule (judged only when an **intended frequency** from the Phase 2 output or dialogue is available. If the schedule expression cannot be reduced to a unique interval, do not judge — present measured values only — RT-C16) |
| 🟠 ORANGE | CLEANUP_FAILURE | Deletion of post-test resources failed |
| 🟠 ORANGE | RTO_EXCEEDED | P90 restore time exceeds the expected value (AWS estimate) by the threshold factor. This is not a comparison with the business RTO target |
| 🟡 YELLOW | NO_VALIDATION_CONFIGURED | No validation configured. Fires when ValidationStatus is null for all jobs, **or TIMED_OUT for all jobs (zero reports = validation infrastructure most likely absent)**. A deliberate RESTORE_ONLY setup falls here. Not reported while validations of plans with a validation window are still in progress (VALIDATING); VALIDATING jobs of a plan without a validation window, which become TIMED_OUT later, do not stop it |
| 🟡 YELLOW | PARTIAL_RESOURCE_COVERAGE | Only some resource types were tested. A type counts as tested only when at least one of its jobs COMPLETED (a type with only RUNNING/PENDING, FAILED, or ABORTED jobs is not tested) |
| 🟡 YELLOW | AGING_RECOVERY_POINTS | Old recovery points used |
| 🟢 GREEN | ADEQUATE_TESTING | No RED/ORANGE, every finished job COMPLETED, all data was collected, and the success rate stays at or above 95% even if every job still RUNNING/PENDING fails, and no validation of a plan with a validation window is still VALIDATING. The detail states only what was checked: the measured success rate and counts, the validation result ("not configured" when no validation was reported; VALIDATING jobs of a plan without a validation window are counted as not validated), and the schedule ("matches the intended frequency" only when every plan in the plan JSON was compared with its own jobs; otherwise "partly not evaluated" with the plan names, or "not evaluated") |

In addition, when some data could not be collected (`PARTIAL_ASSESSMENT`, YELLOW), ADEQUATE_TESTING is withdrawn and **INCONCLUSIVE (YELLOW)** is reported instead: "adequate" is never concluded from incomplete data. INCONCLUSIVE is also reported (instead of ADEQUATE_TESTING) when jobs are still RUNNING/PENDING and the success rate would fall below 95% if they all failed (COMPLETED / (finished + running) < 0.95), because their outcome is unknown. INCONCLUSIVE is also reported (instead of ADEQUATE_TESTING) while validations of plans with a validation window are still VALIDATING, because a single FAILED validation gives ORANGE. When the restore testing plans cannot be listed, every VALIDATING job counts. Its detail states the reason (the number of running jobs and that worst-case rate, the number of jobs still being validated, or the data that could not be collected). Otherwise the ADEQUATE_TESTING detail states how many jobs are still running and not judged. INCONCLUSIVE is not added when a RED/ORANGE finding already concludes "not adequate".

#### Output Contents

- **Summary**: total jobs, success rate (COMPLETED / finished jobs, where finished = COMPLETED + FAILED + ABORTED; PENDING/RUNNING are counted separately and excluded from the denominator), validation pass rate (SUCCESSFUL / completed jobs with a validation result: SUCCESSFUL, FAILED, or TIMED_OUT; jobs still VALIDATING are counted separately as `validation_in_progress` and the HTML report shows this count beside the pass rate), average restore time
- **Findings**: findings per the categories above (with recommended actions)
- **RTO analysis**: P50/P90/Max restore times per resource type
- **Plan vs. actual** (when `--plan-json` is given): schedule adherence, coverage, and validation execution cross-checks. Each plan is compared only with the jobs whose plan ARN contains its plan name, also when the JSON has a single plan

#### Customizing Thresholds

Evaluation thresholds are defined as constants at the top of `scripts/assess_backup_restore.py`
and can be adjusted to your organization's risk tolerance and policy.

```python
# === Configurable Thresholds (Phase 3: Evaluate) ===
THRESHOLD_HIGH_FAILURE_RATE = 0.5
THRESHOLD_GREEN_WORST_CASE_SUCCESS = 0.95
THRESHOLD_VALIDATION_FAILING = 0.3
THRESHOLD_SCHEDULE_DEVIATION_FACTOR = 2
THRESHOLD_RTO_EXCEEDED_FACTOR = 2
THRESHOLD_AGING_DAYS = 7
THRESHOLD_AGING_RATIO = 0.2
THRESHOLD_BACKUP_JOB_FAILURES = 5

# Display-only (HTML summary card colors). Does not affect findings.
KPI_GOOD_RATE = 0.9
KPI_WARN_RATE = 0.7
```

The report title, disclaimer, and footer generator line are defined by the `DISCLAIMER` /
`GENERATOR_LINE` constants at the top of the same script and are identical to the "Fixed strings"
and "Disclaimer" in `report-templates/template-spec.md`. If you change them, change both.

##### Rationale for the defaults

- **HIGH_FAILURE_RATE (50%)**: If more than half of the restore tests fail, recoverability is in serious doubt (RED). **Even at 50% or below, a single failure raises RESTORE_TEST_FAILURES (ORANGE)**, so failures never pass silently as GREEN (ADEQUATE_TESTING)
- **VALIDATION_FAILING (any failure)**: A validation that explicitly fails means the restored data was found to be inconsistent, so a single failure raises ORANGE (the same treatment as a failed restore job). `THRESHOLD_VALIDATION_FAILING` (30%) is used only for VALIDATION_TIMED_OUT: a plan fires when 30% or more of its jobs expected to be validated time out. When plan settings cannot be collected, VALIDATION_TIMED_OUT is judged only for plans with at least one reported validation result; all-TIMED_OUT with zero reports is treated as NO_VALIDATION_CONFIGURED (YELLOW), because a RESTORE_ONLY configuration produces all-TIMED_OUT in real environments
- **GREEN_WORST_CASE_SUCCESS (95%)**: While jobs are still RUNNING/PENDING, GREEN is issued only when the success rate stays at or above 95% even if all of them fail. Below that, the outcome of the running jobs could change the conclusion, so the result is INCONCLUSIVE
- **SCHEDULE_DEVIATION_FACTOR (2x)**: A delay of two or more plan cycles suggests a structural problem rather than a transient delay
- **RTO_EXCEEDED_FACTOR (2x)**: A restore taking more than twice the AWS-estimated duration (ExpectedCompletionTimeMinutes) is treated as abnormal. This judgment is not a comparison with the business RTO target. Measured P50/P90/max values appear in "RTO Analysis", and the user compares them with the business RTO
- **AGING_DAYS (7 days)**: Using recovery points older than 7 days in a daily-backup environment suggests the RPO has become nominal
- **AGING_RATIO (20%)**: Warns when more than 20% of jobs fall under the above
- **BACKUP_JOB_FAILURES (5)**: Transient job failures are common in real environments, so a few (1-4) are YELLOW and 5 or more continuing failures are ORANGE (Phase 1 pre-check)

These are recommended operational defaults and are **not derived from any specific regulatory
requirement**. Adjust them to your organization's compliance policy.

#### Ongoing Operation

Phase 3 evaluates the history up to the time of the run, once. To keep checking continuously, guide the user to the following practices (this skill does not provide implementation code).

- Run Phase 3 periodically, matching the frequency of the restore testing plan, and compare the success rate and P90 restore time with the previous results (`report/evaluation-*/evaluation.json`)
- Restore job failures can be notified through the Amazon EventBridge `Restore Job State Change` event
- The AWS Backup Audit Manager control "Restore time for resources meet target" can continuously evaluate whether the restore time is within a target time. With a report plan, daily reports can be kept as evidence
