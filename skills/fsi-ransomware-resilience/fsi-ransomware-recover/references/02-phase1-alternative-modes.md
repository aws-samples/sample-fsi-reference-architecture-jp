# Phase 1 Alternative Modes: Script Hand-off and Interactive (Hearing)

> This file is part of the `fsi-ransomware-recover` skill. It is loaded from SKILL.md when the corresponding step is reached.

## Automated Phase 1 output destination

Before running automated Phase 1, you MUST list `fsi-ransomware-recover/report/` and create the next same-day sequence directory. Every artifact from that execution MUST be saved under one canonical directory:

```
fsi-ransomware-recover/report/assessment-{YYYYMMDD}-{NN}/
├── assessment.json
├── html/
│   └── assessment-report.html
└── md/
    └── assessment-report.md
```


`WORKSPACE_ROOT` is the directory where the chat/session was launched. Resolve the skill
source separately (for example, `$WORKSPACE_ROOT/.kiro/skills/fsi-ransomware-recover`) and
keep the artifact root at `$WORKSPACE_ROOT/fsi-ransomware-recover`. You MUST NOT `cd` into
the skill source before creating `report/`; otherwise runtime data contaminates the packaged
skill. Run the script by its resolved path and report absolute artifact paths.

Redirect each requested format to the corresponding file. If the user requests only one format, generate only that format but keep the canonical location. Before continuing to Phase 2, preserve the JSON as `assessment.json`. Unless the user explicitly specifies another destination, you MUST NOT write Phase 1 artifacts to `/tmp`, an ad hoc `reports/` directory, or the skill source directory. After generation, present the absolute saved paths to the user.

- `{YYYYMMDD}`: generation date in local time (8 digits)
- `{NN}`: next sequence for `assessment-` directories on that date, starting at `01` and zero-padded to 2 digits

---

#### Script Hand-off Mode

##### Workflow

1. Ask which profile/credential source and Region the user will use in the separate execution environment. Do not inspect profiles or call STS in the AI environment; the user validates the selected execution credential there
2. Present the following commands:

```bash
# Phase 1: Assess (configuration assessment)
uvx --with boto3 --python 3.12 python scripts/assess_backup_restore.py \
    --profile <PROFILE> --region <REGION> --phase assess --output json --lang ja

# Phase 3: Evaluate (test-result evaluation) — when a test plan is configured
uvx --with boto3 --python 3.12 python scripts/assess_backup_restore.py \
    --profile <PROFILE> --region <REGION> --phase evaluate --days 90 --output json --lang ja

# Phase 1 + 3 combined
uvx --with boto3 --python 3.12 python scripts/assess_backup_restore.py \
    --profile <PROFILE> --region <REGION> --phase full --output json --lang ja
```

3. The user pastes the resulting JSON
4. The AI interprets the JSON and presents:
   - Summary of findings (in RED → ORANGE → YELLOW priority order)
   - Explanation and recommended action for each finding
   - Guidance toward Phase 2 (plan generation) as needed

##### Obtaining the script

- Copy from this skill's `scripts/` directory
- Clone from the repository

##### Notes

- In environments where `uvx --with boto3` is unavailable, run directly with `python3 scripts/assess_backup_restore.py` after `pip install boto3`
- If the JSON output is long, have the user redirect it to a file (`> result.json`) and paste its contents
- The script performs **read-only operations only** (RT-C6). It makes no changes to the target environment

---

#### Interactive (Hearing) Mode

Evaluates restore testing readiness through a hearing when no API access is available.

##### Dialogue rules

- Follow the one-question-at-a-time principle (RT-C3)
- Confirm 1–2 items per step
- Record "don't know" answers as "unknown"
- Present the evaluation results as a list after all steps are complete

##### Hearing items

**Step 1: Environment overview**
- Number of accounts (single / multi), regions, main resource types

**Step 2: Backup plans**
- AWS Backup usage, number of plans, target resources, frequency, recent job failures

**Step 3: Restore testing plans**
- Whether a test plan is configured, frequency, target resources, validation window
- If not configured: track record of manual tests

**Step 4: Vault protection configuration**
- Vault Lock (Compliance / Governance / not set)
- LAG Vault, cross-region/cross-account copies

**Step 5: Audit configuration (optional)**
- Whether Backup Audit Manager is configured

##### Presenting the evaluation results

| # | Check item | Verdict | Source step |
|---|---|---|---|
| 0a | Protected resources exist | OK / NG / Unknown | Step 2 |
| 0b | Backup job failures | OK / NG / Unknown | Step 2 |
| 1 | Restore testing plan exists | OK / NG / Unknown | Step 3 |
| 2 | Resource type coverage | OK / NG / Unknown | Step 3 vs Step 2 |
| 3 | Validation window | OK / NG / Unknown | Step 3 |
| 4 | Backup data isolation (presence check) | Present / Absent / Unknown | Step 4 |
| 5 | Audit Manager | OK / NG / Unknown | Step 5 |

**Judgment rule (when Check 1 is NG):**
When no restore testing plan exists (Check 1 = NG), mark Check 2 (resource type coverage)
and Check 3 (validation window) as **"N/A (no plan)"** and do not issue independent NG
verdicts for them. These checks evaluate the contents of a testing plan; the impact of
having no plan is consolidated into the Check 1 verdict (identical to the judgment logic
of the script execution mode).

**Important**: The interactive assessment is based on the user's self-reporting. When an
objective assessment is needed, recommend the script hand-off mode.

##### Generating the assessment report (MUST)

After completing the hearing and presenting the results, automatically generate report files
in HTML and Markdown.

**Procedure:**

1. Read `report-templates/template-spec.md` and grasp the specification
2. Fully follow the style and structure of `report-templates/assessment-report-template.html`
3. Replace only the sample-data portions with the actual hearing and evaluation results
4. Output to the following directory:

```
fsi-ransomware-recover/report/assessment-{YYYYMMDD}-{NN}/
├── html/
│   └── assessment-report.html
└── md/
    └── assessment-report.md
```

- `{YYYYMMDD}`: generation date (8 digits, local time)
- `{NN}`: sequence number within the same day (starting at `01`, zero-padded to 2 digits)
- Before generating, list the contents of `report/` and determine the sequence number from same-day directories
- After generation completes, present the **absolute saved path** to the user

**Constraints:**
- Do not modify the template's CSS, layout, or color scheme. Only the data portions may change
- Do not include regulatory citation numbers in the report (RT-C2)
- Always include the disclaimer in the footer

---
