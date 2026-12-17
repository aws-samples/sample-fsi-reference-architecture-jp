# Gathering the inputs

Collect the inputs tier by tier. A partial case file is useful: run
`validate` after each step to see the tier reached and what is missing.
Record the source of every number as you go (see
[evidence-policy.md](evidence-policy.md)).

## Contents

- [Order of work](#order-of-work)
- [From the BIA report](#from-the-bia-report)
- [Components and current recovery times](#components-and-current-recovery-times)
- [Recovery time and RTO](#recovery-time-and-rto)
- [Weaknesses from Resilience Hub](#weaknesses-from-resilience-hub)
- [Weaknesses without Resilience Hub](#weaknesses-without-resilience-hub)
- [Measures and costs](#measures-and-costs)
- [Frequencies](#frequencies)
- [Questions to ask](#questions-to-ask)

## Order of work

| Step | Fill in | Typical source | Reaches |
|---|---|---|---|
| 1 | `components`, `scenarios[].recovery_h`, `weaknesses` | Architecture diagrams, runbooks, Resilience Hub | L0 |
| 2 | `journeys[]` with `critical`, `components`, `max_downtime_h` (or `max_loss`), `max_data_loss_min` | BIA report | L1 |
| 3 | `journeys[].impact` | BIA report (impact over time) | L2 |
| 4 | `measures[]` with `effects` and `cost` | Design proposals, quotes, AWS Pricing Calculator | L3 |
| 5 | `scenarios[].frequency_per_year` | Risk management, incident history | L4 |

## From the BIA report

A BIA report usually has the parts below, although the headings differ by
organization. Map each part as follows.

| BIA part | What it contains | Case file | Notes |
|---|---|---|---|
| Summary of journeys | Journey, scope (from where to where), tolerance, MAD estimate, how to protect it (do not stop / recover fast / continue by manual work) | `journeys[]` with `critical: true`, `name` | Use the business service names from the BIA. Record the scope in the evidence note |
| Tolerance (agreed limit) | The limit in the customer's words: a time, an amount, or a number of users | `max_downtime_h` (time) or `max_loss` (amount) | Keep the customer's form. A time goes into `max_downtime_h`. An amount goes into `max_loss`, and the script derives the MAD (C-11). If the BIA also gives a MAD estimate in hours, put it in `max_downtime_h` too: the stricter one is used and the report says which |
| Impact over time | Cumulative loss at time points (for example 1, 3, 6, 12, 24, 48, 72 hours), usually assuming the worst timing | `impact.points` | One point per row, cumulative. Write the assumed timing (for example "outage starts on a Friday at 19:00") in the evidence note. If the BIA gives only impact levels (1 to 5), ask for amounts or stop at L1 |
| Cost of downtime (COD) | Direct loss at the tolerance, often with a sensitivity range | `impact.points` low and high | Use the range as `low` and `high` rather than picking one value |
| Loss of continuing revenue | Customers who leave after the outage (churn × annual revenue) | `impact.one_time` with `after_h` | Only when the BIA gives the time after which it happens and an amount |
| Loss of licenses, certifications, or eligibility; regulatory breaches | Often the largest impact, hard to put in money | `impact.one_time` if an amount and time are agreed; otherwise a time limit in `max_downtime_h`, or a measure with `mandatory: true` and `mandatory_reason` | Do not invent an amount. A regulatory deadline (for example a reporting duty within N hours) is a time limit |
| External constraints | Contract SLAs, reporting duties, cut-off times | `max_downtime_h` (the stricter time), evidence note | A constraint shorter than the agreed tolerance overrides it |
| Monthly loss tolerance | Total downtime the business accepts per month | Not used yet; record it in the evidence note | It is input for an availability SLO, which is a different axis from the tolerance of one outage |
| Open items | Typically the acceptable data loss (RPO), journeys not analyzed, numbers to confirm | `max_data_loss_min` after asking; questions | A BIA often leaves the RPO open. Ask for it (see the questions below); do not derive it from the MAD |
| Systems used by each journey | System names per journey | `journeys[].components` | Confirm with the system owners, or take them from the services of the user journey in Resilience Hub |

Record the BIA report as evidence of kind B with the chapter or table in
`source`, for example `BIA report 2026-07, chapter 3, impact-over-time
table`. Numbers in the summary that the customer agreed in the session are
`確認済み`; numbers marked as estimates or to be confirmed in the report are
`推定`.

Ask whether the impact of two services overlaps (for example, when a sign-in
outage also stops payments). Count each loss only once.

### When there is no BIA

Run the hearing in [hearing-guide.md](hearing-guide.md), blocks H1 to H4,
for each critical journey: the tolerance, the impact over time, and the
acceptable data loss. Each question has choices taken from public documents,
plus a free answer. Record the answers as kind C with the role and date. The
report then shows that the tolerance is an assumption, not a BIA result.

## Components and current recovery times

For each severe but plausible scenario and each component, ask: "When this
happens, how does this component come back, how long does it take, and who
decides to start?" The decision time goes into `overhead_h`; the recovery
time into `recovery_h`.

- Write 0 for components that the scenario does not affect.
- Prefer measured times from tests (AWS FIS experiments, GameDays, real
  incidents) over estimates.
- A time read from a diagram or a design document is an estimate (推定).
- The script assumes that the components recover in parallel, and takes the
  longest one (C-01). When one component can only start after another (for
  example, the application waits for the database to be promoted, then DNS
  or ARC switches traffic), write for each component the time from the start
  of recovery until it is back, including the wait. Otherwise the downtime is
  underestimated.
- `overhead_h` is the time until someone or something starts the recovery.
  AWS recommends that a Region failover is started by a person, with the
  steps after that automated (REL13-BP02), so keep a decision time for
  region scenarios. Inside a Region, some recovery starts without a person:
  an Amazon RDS Multi-AZ deployment fails over automatically, and load
  balancer health checks stop sending requests to unhealthy targets. A
  partial AZ impairment may not fail health checks; ARC zonal shift (started
  by a person) or zonal autoshift (started by AWS) moves traffic away from the
  AZ in that case.

## Recovery time and RTO

AWS defines the RTO as the maximum acceptable time between the service
interruption and its restoration (REL13-BP01). It includes the detection and
decision time. In the case file:

- The downtime of a journey (C-01) = `overhead_h` + the longest
  `recovery_h`. This is what the RTO is compared with, and it must stay
  within the MAD.
- `recovery_h` is only the part after recovery starts. The report's "target
  RTO" per component (C-06) is the upper bound of this part: MAD −
  `overhead_h`.
- When you write an RTO into a resilience policy (for example, in Resilience
  Hub), use the interruption-to-restoration value, which is at most the MAD.
  Do not copy C-06 into it without adding the detection and decision time.

## Weaknesses from Resilience Hub

With the next generation of AWS Resilience Hub, save the findings of a
service as JSON and draft the weaknesses:

```bash
aws resiliencehubv2 list-failure-mode-findings --service-arn <service-arn> \
  --output json > findings.json
uv run --project "$SKILL_DIR/scripts" "$SKILL_DIR/scripts/resilience_plan.py" \
  import-ngrh findings.json --component <component-id> --output weaknesses.yaml
```

- Keep `--output json`: the user's AWS CLI may be set to `text`, `table`,
  or `yaml` output, which `import-ngrh` cannot read.
- The AWS CLI follows `nextToken` and saves every page in one file.
- To draft only open findings, add `--status OPEN` to the AWS CLI command
  (`aws resiliencehubv2 list-failure-mode-findings`), not to `import-ngrh`.
  The API filters the findings by status. Without it, RESOLVED and
  IRRELEVANT findings are drafted with a note.

The command reads `findingId`, `name`, `description`, `failureCategory`,
`severity`, `status`, and `policyComponent` from each finding (see
[ngrh-findings.schema.json](ngrh-findings.schema.json)) and maps
`policyComponent` to a scenario type:

| policyComponent | Scenario type |
|---|---|
| MULTI_AZ_DISASTER_RECOVERY | az |
| MULTI_REGION_DISASTER_RECOVERY | region |
| DATA_RECOVERY | data |
| Anything else (for example AVAILABILITY_SLO) | other, with a note to confirm |

- Use `--scenario-map POLICY=SCENARIO_ID` to point findings at a scenario in
  the case file instead of a scenario type.
- Findings whose `status` is not OPEN (RESOLVED or IRRELEVANT) get a note so
  that they can be removed.
- With several services, save one file per service and import them in one
  run, giving the component of each file as `COMPONENT=FILE`:
  `import-ngrh db=db-findings.json app=app-findings.json --output
  weaknesses.yaml`. Each file gets its own evidence (`E-RH-01`,
  `E-RH-02`, ... counted up from `--evidence-id`), and the weakness IDs are
  numbered across the files. `--component` sets the component of the files
  given without `COMPONENT=`.
- Check the draft, then copy its `evidence` and `weaknesses` entries into the
  case file. The command never edits the case file.
- The draft records the findings as kind A with `confidence: 推定`
  (`estimated` with `--lang en`), following the evidence policy: an
  imported finding has not been checked yet, and the report lists it under
  questions to confirm. Change it to `確認済み` after checking the findings
  with the system owners.
- Findings do not contain recovery times. Weaknesses explain why recovery is
  slow; the numbers still come from step 1.
- Only the AWS CLI command above talks to AWS. It runs with the user's own
  credentials, and the skill never stores them.

## Weaknesses without Resilience Hub

Walk through this checklist with the system owners. The aim is the current
recovery time per component and scenario, not an exhaustive review; use a
Well-Architected review or Resilience Hub for that.

| Look for | SEEMS category | Main scenario | Well-Architected reliability |
|---|---|---|---|
| A component in only one AZ | Single point of failure | AZ failure | REL10, REL11 |
| A component that cannot fail over to another Region | Single point of failure | Region failure | REL13 |
| No backup, or a backup never restored | (data) | Data corruption, ransomware | REL09, REL13 |
| Several journeys depending on one component | Shared fate | Dependency failure | REL10 |
| Stops under a sudden load | Excessive load | Overload | REL07, REL05 |
| A slow dependency stops everything | Excessive latency | Dependency failure | REL05 |
| A bad change cannot be rolled back | Misconfiguration and bugs | Bad deployment | REL08 |
| Late detection, manual failover | (detection and decision time) | All | REL06, REL11 |
| Recovery never tested | - | All | REL12 |

## Measures and costs

- For each measure, write the values after the change per scenario and
  component in `effects`: `recovery_h`, `data_loss_min`, or `overhead_h`
  (automated detection shortens the decision time).
- `overhead_h` applies to every journey in the scenario, and the script
  uses the smallest value among the selected measures. When the measure
  helps only some journeys (for example, monitoring for one service), list
  them in `journeys` on the effect, or the benefit is overstated. Lower it
  only in a measure that removes the last manual decision for that
  scenario. If a component
  still needs a person to start its recovery, keep the decision time, or
  put the lower `overhead_h` on a measure that `requires` the other fixes.
- Use the target RTO and RPO upper bounds in the report (C-06, C-07) and the
  strategies in [dr-strategy-reference.md](dr-strategy-reference.md) to
  propose candidates. Compare a cheaper and a more robust option when both are
  realistic; the script finds the best combination.
- If the customer uses the resiliency recommendations of Resilience Hub,
  take each option of a component as one measure: the expected RTO and RPO
  per disruption type become `effects` (kind A, `confidence: 推定` until a
  test), and the estimated cost (converted to a year) becomes `annual_infra`
  (kind A with `retrieved_at`). Options for the same component exclude each
  other. Ask for the one-time cost of the change and the operations cost
  separately; the estimate covers only the AWS cost.
- Resilience Hub gives the expected RTO and RPO per disruption type. Write an
  effect for every scenario in the case file that the type covers, or the
  measure will look as if it does nothing in that scenario:

  | Disruption type in Resilience Hub | Scenarios in the case file |
  |---|---|
  | Application (bad code or data) | `data` and `deploy` |
  | Infrastructure (a component fails) | Single-component failures (`other`, for example "the database fails") |
  | Availability Zone | `az` |
  | Region | `region` |

  If a type is missing for a scenario, ask for the design value instead of
  copying another type's value.
- Costs: `one_time` (build and migration), `annual_infra` (AWS and other
  infrastructure), `annual_ops` (people and tools). Sources are quotes,
  internal rates, or AWS Pricing Calculator estimates (kind A with the date).
- Use `excludes` for alternatives and `requires` for prerequisites. Mark
  measures required by regulation or policy with `mandatory: true` and the
  reason.

## Frequencies

- Ask risk management for the scenario analysis, and use incident history
  where it exists. Severe failures are rare, so give a range with `low`,
  `base`, and `high`.
- Record agreed values as kind C with the person and date.
- If no one can give a frequency, leave it out. The report then shows the
  break-even frequency for each measure, which people can judge instead.

## Questions to ask

| Purpose | Question |
|---|---|
| MAD | 「この業務が止まってから、何時間までなら許容できますか。BIA のどの資料に書かれていますか」 |
| Loss tolerance | 「許容限界を金額で決めた場合、その金額はいくらですか。影響進行表は、どのタイミングで止まった前提ですか」 |
| RPO | 「障害の直前の何分ぶんまでなら、データを失っても業務を続けられますか。失ったデータを別の所から作り直せますか」 |
| Impact | 「止まってから 1 時間・4 時間・1 日で、損失は累計でいくらになりますか」 |
| Overlap | 「業務 A が止まると、業務 B も止まりますか。損失を二重に数えていませんか」 |
| Recovery | 「AZ 障害のとき、この部品はどう戻りますか。何分かかりますか。誰が判断しますか」 |
| Evidence | 「その数字は、どの資料（またはテストの記録）に基づきますか」 |
| Assumption | 「この値を仮定として置いてよいですか。確認した方のお名前（役割）と日付を記録します」 |
| Frequency | 「このシナリオは、年に何回くらい起こり得ると見ていますか。幅で教えてください」 |
