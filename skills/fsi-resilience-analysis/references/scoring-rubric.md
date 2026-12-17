# Scoring rubric — per-item criteria and the evidence each one needs

This file is the detailed companion to Step 6 of `SKILL.md`. For each of the 30
items it states what makes the verdict `yes`, what makes it `no`, and where to
look for the evidence.

**No arithmetic here.** The formulas, the guards and the score bands live in
`scripts/compute_score.py` and nowhere else. Earlier versions of this skill kept
a second copy of the arithmetic in prose, and the two copies disagreed. If you
need to know how a score was reached, read that script or the `scores.json` it
produced.

**No 1–5 descriptive ladder here either.** A score is the YES rate over the
items that were decided; it is not chosen from a list of level descriptions.

## Where the axes come from

R, C, T, Cor and F are the five SEEMS categories of RAF. **Rec is not.** It
derives from the Operate and "Respond and learn" stages of the AWS Resilience
Lifecycle Framework and from the Japan FSA report on IT resilience, because a
recovery that has never been exercised is the gap financial-services reviews find
most often, and no SEEMS category asks about it.

The `Cor` axis was called `Integrity` in earlier versions. RAF's own term is
"correct output", and financial-services customers read "integrity" as the I of
CIA, so it was renamed. The keys in `scores.json` are the short codes `R` / `C` /
`T` / `Cor` / `F` / `Rec`; there is no backward compatibility with the earlier
five-axis data.

## Sources

Three documents stand behind the 30 items. **The YES/NO criteria, the mapping of
questions to axes and the arithmetic are this skill's, not theirs.**

- **AWS Resilience Analysis Framework** —
  https://docs.aws.amazon.com/prescriptive-guidance/latest/resilience-analysis-framework/
  Every item on R, C, T, Cor and F restates one question from "Applying the
  framework".
- **AWS Resilience Lifecycle Framework** —
  https://docs.aws.amazon.com/prescriptive-guidance/latest/resilience-lifecycle-framework/
  The Operate stage is behind Rec1 and Rec2; "Respond and learn" is behind Rec3.
- **Japan FSA, IT レジリエンスに関するレポート** (report on IT resilience,
  published 30 July 2026) — https://www.fsa.go.jp/news/r8/sonota/20260730/01.pdf
  A supervisory review of the IT incidents Japanese financial institutions
  actually had. Where an item is worded more specifically than the RAF question,
  this report is usually why.

| What the FSA report found | Where it lands |
|---|---|
| A misconfiguration was distributed to every node of a redundant pair, taking both down | F2, Cor2 |
| Switchover to the secondary data centre was slower than planned | Rec4 |
| Software faults caused 39.2% of incidents; management and human factors a further 29.3% | The weight the Cor axis carries, and Cor3 |
| Third-party risk: concentration, and the parties a provider itself depends on | R3, F3 |
| A flow limit existed, but the database hit its performance ceiling before the limit engaged | C1 |
| Reclaimable storage was not monitored, and the volume filled | C6, which names storage capacity explicitly |
| Month-end peaks, and session-server connection ceilings | C7, C6 |
| Non-routine work was mistaken for the annual DR drill and approved within the team alone | Cor3 |
| 耐性度 — resilience measured as RTO plus RLO (recovery level objective) | Rec5 covers measured RTO and RPO. **RLO is outside this skill**; see the disclaimer in `SKILL.md` |

The report's fifth part, on running cloud exercises — reporting to the
supervisor, obtaining information from the cloud provider, tracing rumour on
social media — is outside this skill.

## Verdicts

| Verdict | Use it when |
|---|---|
| `yes` | You checked and the control is in place |
| `no` | You checked and it is absent — asked for and not produced, or no track record |
| `unknown` | You have not checked yet. Requires a `missing` field naming what would decide it |
| `n/a` | Structurally not applicable to this workload |

`unknown` and `n/a` leave the denominator, so an item you never asked about
cannot cost points. `coverage` is what reports them.

Items marked † ask whether a document or a record exists. Once the interview has
been held, "not produced" is `no`. `compute_score.py` rejects an assessment that
still carries † items as `unknown` after `inputs` includes `interview`.

## The assessment file

The verdicts go into `assessment.json`, which `compute_score.py` reads. All 30
items must be present; the script rejects a file that omits one, and rejects an
`unknown` with no `missing`.

```json
{
  "workload": "<name>",
  "assessment_date": "2026-08-29",
  "inputs": ["iac", "documents", "interview"],
  "tier": 2,
  "nfr": {"rto_minutes": 15, "rpo_minutes": 15, "sla_percent": 99.95,
          "traffic_spike": true, "external_deps": 3, "regulation": "FISC"},
  "items": [
    {"id": "R1", "axis": "R", "verdict": "yes", "evidence": "CDK synth: ASG spans 3 AZs"},
    {"id": "R4", "axis": "R", "verdict": "unknown",
     "missing": "design doc describing the blast radius of each component failure"}
  ],
  "adjustments": {
    "Rec": {"value": -1, "rationale": "alarms exist but no runbook is linked; failover untested"}
  }
}
```

`inputs` lists the passes actually completed, and it is what decides whether a
score is produced at all. `adjustments` is the agent correction of −1/0/+1 per
axis; omit an axis to leave it at 0. `tier`, `nfr` and `targets` drive the
chart's target series and take no part in the scoring — `target-scores.md`
covers them.

## Evidence sources

| Source | What it settles | What it cannot settle |
|---|---|---|
| **IaC** (Terraform / CloudFormation / CDK) | Declared topology, AZ spread, timeouts, scaling policies, alarms, deployment configuration | Whether any of it was exercised, and anything that lives outside the templates |
| **Documents** | Design records, runbooks, SLOs, load-test results, exercise records, quota inventories | Whether the document matches what runs |
| **Interview** | Intent, degraded modes, sharing with other workloads, operational reality | Anything the interviewee has not measured |

Twelve items are decidable from IaC alone — R1, R2, C2, C3, C4, T2, Cor1, Cor2,
F2, F4, Rec1, Rec2. The other eighteen need documents or an interview, which is
why the first pass reports coverage rather than a score.

---

## R — Redundancy (5 items)

| # | YES | NO | Evidence | Where to look |
|---|---|---|---|---|
| R1 | Every compute and network element spans two or more AZs | A single instance, a single NAT Gateway, or a single-AZ subnet group remains | IaC | ASG `availability_zones` and subnet lists, NAT Gateway count, ALB/NLB target group AZ spread |
| R2 | Data stores are redundant across AZs | Single-AZ RDS, single-node Redis, or a single file server remains | IaC | `multi_az`, RDS/Aurora replica topology, ElastiCache replication group, DynamoDB and S3 defaults. **Read durability and failover separately — see the note below.** |
| R3 | An alternative path or a degraded mode is defined for the outage of each external dependency | At least one dependency has no defined behaviour on outage | Interview | SaaS, on-premises and other-core-system calls found in Step 4; ask what the workload does when each is down, which dependencies several of the customer's systems share (concentration), and what those dependencies in turn depend on (Nth party) |
| R4 † | What happens when each component fails is documented | No such document is produced | Documents | Design records, failure-mode matrices from previous reviews |
| R5 | The design tolerates the partial or total loss of one AZ, with a stated basis | The claim rests on the topology alone with no test or analysis behind it | IaC + documents | Health-check and failover configuration (Route 53, RDS failover, ELB), plus whatever backs the claim |

Backup and restore belong here only as far as redundancy goes. Whether a restore
has ever been executed is Rec4/Rec5.

**Some services provide durability in a layer that instance properties do not
describe.** Aurora keeps six copies of every write across three AZs, so its data
is redundant no matter how many DB instances the cluster runs; R2 is yes for an
Aurora cluster on that basis alone. What the instance count decides is how long a
failover takes, which is R1 and R5: a single-instance cluster has nowhere to
promote to and waits for a replacement instance, while two instances in two AZs
fail over in seconds. DynamoDB and S3 replicate across AZs by default in the same
way. Do not read the absence of a `MultiAZ` property on an Aurora member instance
as Single-AZ — the property does not apply there, and `analyze_iac.py` reports the
cluster-level topology instead. The same split applies to ElastiCache, where
`AutomaticFailoverEnabled` and `MultiAZEnabled` govern failover while
`SnapshotRetentionLimit` governs recovery.

## C — Sufficient capacity (7 items)

| # | YES | NO | Evidence | Where to look |
|---|---|---|---|---|
| C1 | The sources of overload and their propagation path are identified, and a flow limit sits below the downstream performance limit | No flow limit, or a limit set above what the downstream component can absorb | IaC + documents | API Gateway throttling, WAF rate rules, application-side rate limiting, connection-pool sizes |
| C2 | Resources are not spent on work that cannot succeed | Expired requests are still processed; no early rejection | IaC | Request deadlines, queue message TTL, load-shedding configuration |
| C3 | A circuit breaker is configured | Calls keep going to a failing dependency | IaC | App Mesh / Istio outlier detection, Resilience4j or equivalent in application configuration |
| C4 | The design cannot build an insurmountable backlog | An unbounded queue or retry loop exists | IaC | SQS `maximum_message_count` and DLQ configuration, Lambda concurrency limits, admission control |
| C5 | Bimodal behaviour is identified and avoided | Cache loss, cold start or failover shifts the component to a mode nobody has sized | IaC + interview | ElastiCache TTL and fallback path, DAX, provisioned concurrency, read-replica fallback |
| C6 † | The limits and service quotas that can be exceeded — storage capacity included — are enumerated and monitored | No inventory of quotas, or no alarm before the limit | Documents | Service Quotas usage versus applied limits, CloudWatch alarms on quota-adjacent metrics, disk and table-size alarms |
| C7 † | Scaling behaviour under load has been measured, and the peak multiple it absorbs can be stated as a number | Scaling is configured but never load-tested, so no multiple can be stated | Documents (load-test results) | Load-test reports with peak TPS; also check for `min = max = desired`, which is scaling in name only |

### Five items to ask in plain words

Five items name a concept rather than a situation, and customers answer "I don't
know" to the item as worded while answering the same question readily when it is
put as a scene. **Ask the plain form, record the answer against the item.** Do
not paste the item text into a customer conversation.

| # | Ask this | Ask this (日本語) | A `no` sounds like |
|---|---|---|---|
| C2 | When a user has given up and closed the page, does the server still finish that request? | 利用者が待ちきれずに画面を閉じたあと、サーバーはその処理を続けますか | "It runs to the end either way" |
| C4 | If processing stalls for an hour, does the queue keep growing — and can that backlog ever be worked off? | 処理が1時間止まったとき、キューはどこまで伸びますか。伸びた分を後から捌き切れますか | "It just piles up and we wait" |
| C5 | When the cache is empty — right after a restart, a failover or a deploy — how many times more traffic reaches the database, and has anyone sized it for that? | キャッシュが空の直後、データベースに来るリクエストは何倍になりますか。その状態で捌ける見積もりはありますか | "We have never measured it" |
| T3 | When a slow node is taken out of service, can the remaining nodes carry its share? | 応答が遅いノードを切り離したとき、その分の負荷を残りのノードで受けられますか | "The rest would probably fall over too" |
| F5 | At a 5% error rate — not a total outage — who notices, and how? | エラー率が5%のとき、誰がどうやって気づきますか | "The monitor only shows up or down" |

C5 asks about bimodal behaviour, so an empty cache is only one instance of it.
Ask the same question about a cold start, about a failover onto a standby smaller
than the primary, and about a read-replica fallback that sends reads to the
writer. Any of those puts the component in a mode nobody sized, and each is a
separate answer.

## T — Timely output (4 items)

| # | YES | NO | Evidence | Where to look |
|---|---|---|---|---|
| T1 | The behaviour of this component and its callees under increased latency or TCP reset is known, and latency is monitored | Latency is not monitored, or nobody can say what happens when a dependency slows down | Documents (monitoring configuration) | CloudWatch p99 metrics and alarms, X-Ray traces, dashboards |
| T2 | Timeouts are configured appropriately, with a retry strategy | A default or absent timeout, or retries without backoff | IaC | HTTP client and DB connection timeouts, Lambda `timeout`, AWS SDK retry configuration, exponential backoff with jitter |
| T3 | Failing fast versus failing slow is a deliberate choice, and cascades that send all traffic to an unhealthy resource are avoided | Health checks or retries can concentrate traffic on the weakest node | IaC + interview | Health-check thresholds, retry budgets, load-balancer outlier ejection |
| T4 † | The most expensive requests are identified, backed by p99 latency or an SLO | No SLO and no latency distribution — only averages | Documents (SLO, monitoring) | SLO definitions, latency percentiles per endpoint |

## Cor — Correct output (4 items)

| # | YES | NO | Evidence | Where to look |
|---|---|---|---|---|
| Cor1 | Misconfigurations and bugs are prevented from reaching production | Deployment goes straight to production with no test gate | IaC | Pipeline definitions and their test stages, Config rules, Parameter Store constraints, pre-deploy validation |
| Cor2 | A bad deployment can be rolled back automatically, or traffic shifted off the faulty container | Rollback is a manual, undocumented sequence | IaC | CodeDeploy deployment configuration (blue/green, canary versus all-at-once), automatic rollback alarms |
| Cor3 † | Guardrails against operator error exist | Configuration management depends on one person, or non-routine work has no written procedure | Interview | Approval steps, separation of duties, whether infrastructure outside IaC is changed by hand, whether the deployment procedure is written down |
| Cor4 | Items that can expire are inventoried and their renewal is automated | A certificate or credential exists whose expiry nobody tracks | IaC + documents | ACM renewal, Secrets Manager rotation, expiry alarms |

## F — Fault isolation (5 items)

| # | YES | NO | Evidence | Where to look |
|---|---|---|---|---|
| F1 † | Fault isolation boundaries are defined | No document states what the blast radius of a failure is | Documents | Architecture diagrams, cell or shard design, tenancy model |
| F2 | Deployment units are at least as small as the fault isolation boundaries | One configuration change reaches every redundant node at once | IaC | Deployment configuration, one-box or canary stage, per-cell pipelines |
| F3 | The component is not shared with other user stories or workloads | A shared database, a shared cache or a shared connection pool ties this story to others | Interview | Which other systems use the same database, cache, cluster or account — and the same external provider, which shares fate across workloads just as an internal component does |
| F4 | Other components tightly coupled to this one are identified | The coupling map is unknown | IaC | Synchronous call graph from Step 4, security group and IAM relationships |
| F5 | Behaviour under partial and gray failure is defined | Only total failure has been considered | Documents + interview | Design records on degraded modes; ask what a 5% error rate does |

Bulkheading — separate connection pools, separate thread pools, per-tenant
resource limits — is evidence for F2 and F3 rather than an item of its own.

## Rec — Recoverability (5 items)

| # | YES | NO | Evidence | Where to look |
|---|---|---|---|---|
| Rec1 | Detection metrics and alarms are defined for the principal failure modes | A high-RPN failure mode from Step 5 has no alarm | IaC | CloudWatch alarms mapped against the Step 5 list |
| Rec2 | Synthetic, outside-in monitoring can detect user impact | Only infrastructure metrics are watched, so a broken user journey is invisible | IaC | CloudWatch Synthetics canaries, external probes |
| Rec3 † | Recovery procedures are documented and kept executable | No runbook, or one whose steps no longer match the system | Documents | Runbooks, their last-updated date, whether they name current resources |
| Rec4 † | Failover and standby switchover have been tested, confirming they work | Failover is configured but has never been exercised | Documents (exercise records) | DR exercise reports, game-day records, AWS FIS experiment results |
| Rec5 † | Measured values exist for RTO and RPO, from an exercise or a real incident | Only target values exist | Documents (exercise records) | Exercise reports with measured recovery times, post-incident reviews |

Rec4 and Rec5 are the items that separate a designed recovery from a
demonstrated one. Configuration alone is Rec1/Rec2; evidence that it worked is
Rec4/Rec5.

---

## Reading a score

These bands interpret a number that has already been computed. They are not a
menu to pick from: `compute_score.py` derives every score from the YES rate, and
`LEVEL_BANDS` in that script is the only definition of the overall thresholds.

| Axis score | Level | What it usually means |
|---|---|---|
| **5** | Excellent | Controls fully in place; recovery and scaling are automatic, with a chaos-test track record |
| **4** | Good | The principal controls are in place; the remaining gaps are within tolerance |
| **3** | Moderate | Basic controls present, with known gaps and moderate residual risk |
| **2** | Poor | Controls partial or insufficient; important failure modes unaddressed |
| **1** | Critical | Little in place; serious risk of failure |

| Overall | Level |
|---|---|
| 4.5–5.0 | 🟢 Excellent |
| 3.5–4.4 | 🔵 Good |
| 2.5–3.4 | 🟡 Moderate |
| 1.5–2.4 | 🟠 Poor |
| 1.0–1.4 | 🔴 Critical |

`overall_score` is the mean of the scored axes. An axis with fewer than four
decided items is reported as `?` and left out of that mean; with two or more
axes at `?` there is no overall score at all. Read `overall_level` from
`scores.json` rather than looking it up here — the script has already done it.

T and Cor carry four items each, so a single `n/a` on either axis leaves three
applicable items and the axis can no longer be scored, however thoroughly the
rest was checked. Use `n/a` only where the item is structurally inapplicable,
never as a softer `no`.

---

## Agent correction (±1 per axis)

`compute_score.py` computes the base score. The correction is the agent's, at
most ±1 per axis, and a non-zero value is rejected without a rationale.

**Add (+1)**

- A chaos-engineering track record (AWS FIS or equivalent)
- Game days or DR exercises run on a regular cadence
- Continuous assessment in AWS Resilience Hub
- No incident in this category over the past year

**Deduct (−1)**

- A failure mode on this axis with RPN ≥ 60 from Step 5 remains open
- The control exists in name only — for example an Auto Scaling group with
  `min = max = desired`, or a runbook that no longer matches the system
- A serious incident in this category whose corrective actions are unfinished

**Do not deduct for missing information.** Unchecked items are already outside
the denominator and `coverage` already reports them; deducting as well penalises
the same gap twice. This is a change from earlier versions of this rubric, which
listed "effectiveness unverifiable due to missing information" as a deduction.

---

## Trend tracking

When a workload is assessed more than once, record the difference:

```json
{
  "history": [
    {
      "date": "2026-03-15",
      "overall": 2.2,
      "coverage": 0.83,
      "scores": {"R": 2, "C": 3, "T": 1, "Cor": 2, "F": 2, "Rec": 1}
    },
    {
      "date": "2026-05-28",
      "overall": 2.8,
      "coverage": 0.97,
      "scores": {"R": 3, "C": 4, "T": 2, "Cor": 3, "F": 2, "Rec": 2}
    }
  ],
  "improvements": [
    {"date": "2026-05-28", "axis": "R", "delta": "+1", "action": "RDS switched to Multi-AZ"},
    {"date": "2026-05-28", "axis": "C", "delta": "+1", "action": "Auto Scaling introduced"}
  ]
}
```

Record `coverage` alongside every score. A rise from 2.2 to 2.8 means one thing
when coverage held steady and quite another when coverage moved with it — the
second case may be better information rather than a better workload.
