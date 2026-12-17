# Generating the Phase 3 Report in Interactive Mode

> This file is part of the `fsi-ransomware-recover` skill. It is loaded from SKILL.md when the corresponding step is reached.

When Phase 3 is evaluated interactively instead of via the script (e.g., the user verbally
shares a summary of test results), generate the evaluation report as follows.

**Hearing items to confirm first:**

`SCHEDULE_DEVIATION` (deviation from the planned schedule) can only be judged against the
**frequency the user intended**. If the Phase 2 output (parameter sheet JSON) is not
available, confirm:

- "At what frequency are restore tests planned? (e.g., 1st of each month, every Saturday, daily)"
- "How often do they actually run? (Recent execution dates, if known.)"

If the intended frequency cannot be obtained, **do not judge schedule deviation** — only
present the measured execution intervals as facts. Never assert "on schedule" or "behind
schedule" based on guesses (RT-C16).

- **Intent check when zero validation reports exist (all TIMED_OUT)**: Ask "Have you set
  up a Lambda function for post-restore data validation?" If validation is **deliberately
  absent** (a RESTORE_ONLY setup), treat it as NO_VALIDATION_CONFIGURED (🟡 an improvement
  opportunity) and suggest upgrading to DATA_INTEGRITY. If validation **is intended** but
  not reporting, treat it as a failure signal (🟠 VALIDATION_TIMED_OUT) and prompt the user
  to check the Lambda, the EventBridge rule, and the validation window

**Procedure:**

1. Read `report-templates/template-spec.md` and grasp the specification
2. Fully follow the style and structure of `report-templates/evaluation-report-template.html`
3. Replace only the sample-data portions with the actual test results and evaluation
4. Output to the following directory:

```
fsi-ransomware-recover/report/evaluation-{YYYYMMDD}-{NN}/
├── html/
│   └── evaluation-report.html
└── md/
    └── evaluation-report.md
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
