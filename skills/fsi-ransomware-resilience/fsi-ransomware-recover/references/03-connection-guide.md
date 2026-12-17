# Skill Connection Guide

This document defines the connection points between related skills.

## fsi-ransomware-protect → fsi-ransomware-recover

### When to hand over

It is appropriate to guide the user to this skill when the following fsi-ransomware-protect workflows complete:

| Protect workflow | Handover condition | Example guidance |
|---|---|---|
| Workflow A (overall design) | After the backup plan design is complete | "To verify that the designed backups can actually be restored, we recommend configuring a restore testing plan. The fsi-ransomware-recover skill provides automated assessment and plan generation." |
| Workflow B (sufficiency evaluation) | After the evaluation and improvement roadmap are presented | "As post-improvement verification, we recommend running restore tests periodically and evaluating their results. The fsi-ransomware-recover skill can automate this." |

### Value this skill adds (capabilities Protect does not have)

| Capability | Protect | This skill |
|------|---------|---------|
| Backup design proposals | ✅ | — |
| Checking whether restore testing plans exist | — | ✅ (Phase 1) |
| Interactive generation of restore testing plans | — | ✅ (Phase 2) |
| Automated evaluation of test execution results | — | ✅ (Phase 3) |
| Measured RTO figures | — | ✅ (Phase 3) |
| IaC template generation | — | ✅ (generate_cfn.py) |

### Input/output linkage

```
[fsi-ransomware-protect]
  Workflow A/B complete → backup plan designed
        ↓
[fsi-ransomware-recover]
  Phase 1: Assess → evaluate the designed environment
  Phase 2: Plan → generate a restore testing plan parameter sheet
  Phase 3: Evaluate → continuously evaluate test results
```

---

## fsi-ransomware-recover → fsi-ransomware-protect

### Handover in the reverse direction

| Situation in this skill | Handover condition | Example guidance |
|---|---|---|
| NO_PROTECTED_RESOURCES (RED) in Phase 1 | Backups themselves are not configured | "Backups are not configured. Backup design must be completed first. The fsi-ransomware-protect skill can produce an overall design." |
| ISOLATION_NOT_CONFIGURED (YELLOW) in Phase 1 | No isolation mechanism detected | "No isolation protection for backup data (Vault Lock / LAG Vault / cross-account copy) was detected. A detailed isolation design assessment and improvement roadmap are available in the fsi-ransomware-protect skill." |
| Asked to judge the adequacy of an isolation design | This skill performs presence checks only (RT-C15) | "This skill covers confirming whether isolation protection exists. Evaluating account separation, Vault Lock mode selection, and the adequacy of a 3-2-1 copy strategy is the domain of the fsi-ransomware-protect skill." |

---

## fsi-ransomware-detect → fsi-ransomware-recover

### When to hand over

The Detect skill may reference this skill in the context of "recovery after ransomware detection":

- Post-detection recovery procedures assume that "restore testing from backups has already been performed in advance"
- The Phase 3 report of this skill serves as "evidence of recovery readiness"

---

## Scope boundary: restore-testing placement vs. isolation design

| Question | Owner |
|---|---|
| In which account should the restore testing plan be configured and run? — including choosing the verification scope (ideally end-to-end recovery-path verification in the recovery account; scoping down to recovery point health verification per REL09-BP04 is also valid) | **fsi-ransomware-recover** (restore-testing design, Phase 2) |
| Is the isolation architecture itself adequate? (account separation, Vault Lock modes, 3-2-1 copy strategy, RAM sharing / MPA design) | **fsi-ransomware-protect** |

---

## Multi-account usage

This skill assesses **one AWS account per run**. Run it in the account that holds the restore testing plans, jobs, and protected resources (usually the workload account). Information about a separate isolation account or LAG Vault is supplied through the Step 0 Q2 hearing; the skill never accesses other accounts automatically and requests no cross-account permissions.

### Where to place the testing plan

| Verification scope | Content | Placement | Positioning |
|---|---|---|---|
| B. End-to-end verification including the recovery path | The whole recovery procedure, including vault sharing, IAM roles, and networking, plus data integrity | **Recovery (restore-destination) account** | **The ideal.** It includes sharing settings, procedures, and organization, so restore testing alone does not complete it; plan it as a DR exercise (REL13-BP03) |
| A. Recovery point health verification | Restorability, data integrity, and duration (measured RTO) | An account where the testing plan is easy to operate (usually the workload account) | A subset of B; **limiting the objective is also valid** (REL09-BP04). Easy to automate and run frequently |

- A common arrangement is to automate A monthly (or similar) and complement it with B as a semiannual or annual DR exercise. A alone does not verify the recovery path
- **Generally, place neither testing plan in the data bunker.** The bunker is storage only; bringing a test execution environment (compute, write roles) into it breaks the isolation design
- For whether and how a testing plan can target a shared vault, check the latest AWS documentation

### Behavior by execution account

| Execution account | Behavior |
|---|---|
| Workload account (with testing plans) | The intended case; assessed correctly |
| Isolation account (storage only, no testing plans) | Detects zero testing plans and points out in the conversation that the plans may be in another account |
| Management account / account with no resources | Detects zero protected resources and guides the user to run in the workload account |

Automated scanning across multiple accounts and automatic cross-account access are not supported.
