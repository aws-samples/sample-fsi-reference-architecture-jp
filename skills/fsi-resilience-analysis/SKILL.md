---
name: fsi-resilience-analysis
description: "Analyse the failure modes of an AWS workload with the AWS Resilience Analysis Framework (RAF), score it on six axes over five levels, and draw the result as a radar chart. Use this skill for resilience analysis, failure-mode analysis, SEEMS analysis, availability review, resiliency scoring, or when asked to find failure risks in Terraform or CloudFormation. Trigger keywords: レジリエンス分析, 障害モード分析, SEEMS分析, 可用性レビュー, レジリエンススコア, IaCから障害リスクを洗い出したい, resilience analysis, failure mode analysis, availability review, resiliency score."
license: MIT No Attribution
metadata:
  author: aws-jp-fsi-sa
  version: "1.0"
  optional-tools: "A documentation-retrieval tool that can search and read the official AWS documentation. Used to confirm current AWS behaviour; the skill runs without one. Candidates: references/documentation-tools.md"
---

# AWS Resilience Analysis Framework (RAF) Skill

Analyse the failure modes of an AWS workload against the five SEEMS categories
of the AWS Resilience Analysis Framework, prioritise the mitigations, and report
them.

**Resiliency scoring**: 30 per-item verdicts become a quantified score on six
axes over five levels, drawn as a radar chart.

**Source**: https://docs.aws.amazon.com/prescriptive-guidance/latest/resilience-analysis-framework/

## Prerequisites

- [uv](https://docs.astral.sh/uv/) — runs the Python scripts under `scripts/`.
  Dependencies such as PyYAML resolve into an isolated environment through
  `uv run --project`, so nothing needs installing by hand.
- **Optional — a documentation-retrieval tool** that can search and read the
  official AWS documentation; see `references/documentation-tools.md`.

## When to use this skill

- The user asks for a resilience analysis, a failure-mode analysis, a SEEMS
  analysis, an availability review, a resiliency score or a radar chart
- The user hands over Terraform or CloudFormation and asks what the failure risks
  of the infrastructure are
- The user asks, mid-design, how a given architecture breaks
- A pre-release resilience checklist is needed

**This is not a Well-Architected review.** A WAF review assesses conformance
against six pillars. RAF is failure-driven: it asks how each component breaks
and what that breaks in turn.

**What the score is not.** It assesses one workload technically. It is neither
the resilience of a critical business service as a financial supervisor would
measure it — recovery level objective included — nor a judgement of regulatory
compliance. Say so when presenting it to a regulated customer.

## Core concepts

### The five desired resilience properties

1. **Redundancy** — no single points of failure
2. **Sufficient capacity** — memory, CPU, threads, quotas, other resources
3. **Timely output** — latency within the SLO or SLA
4. **Correct output** — behaviour free of bugs and misconfiguration
5. **Fault isolation** — a failure does not propagate

### SEEMS — the five failure categories

| Code | Category | Property it violates |
|---|---|---|
| **S** | Single points of failure (SPOFs) | Redundancy |
| **E** | Excessive load | Sufficient capacity |
| **E** | Excessive latency | Timely output |
| **M** | Misconfiguration and bugs | Correct output |
| **S** | Shared fate | Fault isolation |

The exact definitions are in `references/seems-categories.md`.

### Score axes

| Axis | SEEMS category | What it assesses | Items |
|---|---|---|---|
| **R** — Redundancy | S — SPOFs | How far single points of failure are removed | 5 |
| **C** — Sufficient capacity | E — Excessive load | Overload tolerance and scaling | 7 |
| **T** — Timely output | E — Excessive latency | Latency control and timeout design | 4 |
| **Cor** — Correct output | M — Misconfiguration | Configuration management, deployment safety | 4 |
| **F** — Fault isolation | S — Shared fate | Blast-radius containment, independence | 5 |
| **Rec** — Recoverability | (outside SEEMS) | Detection, recovery procedures, tested failover | 5 |

Item counts differ per axis because the RAF question counts differ, so the score
is computed from the **YES rate**, not the YES count. The axis keys in
`scores.json` are the short codes `R` / `C` / `T` / `Cor` / `F` / `Rec`. `Rec` has
no SEEMS category behind it; `references/scoring-rubric.md` records where it comes
from and why `Cor` is no longer called `Integrity`.

## Modes

Decide which mode the request calls for.

### Mode A: `chat` — architecture discussed in prose

The user describes the architecture and the design intent in text. Ask questions
to draw out the user stories and components, then run the SEEMS analysis.

### Mode B: `iac` — analysis driven by infrastructure code

Terraform (`.tf`), CloudFormation (`.yaml` / `.json`) or CDK output is provided.
Extract the components and their connections with `scripts/analyze_iac.py`:

```bash
# $SKILL_DIR is this skill's directory
uv run --project "$SKILL_DIR/scripts" "$SKILL_DIR/scripts/analyze_iac.py" <file or directory> --format json
```

> **Run it through `uv run --project`.** Invoking `python3` directly returns an
> empty result for CloudFormation YAML wherever PyYAML is absent.

> **Check the result before using it.** The script has failed if it exited with
> an error, if `total_resources` is 0 for input that contained IaC, or if
> `unsupported_files` is not empty. **Do not fall back to manual analysis
> silently**: report it and agree how to proceed. Manual analysis has neither the
> determinism nor the coverage the script guarantees, so an unannounced fallback
> hides the fault and leaves the reader unaware that quality dropped.

Fill the gaps — user stories, non-functional requirements — by asking. Both modes
converge on the same flow: failure-mode matrix, prioritisation, scoring,
mitigation plan, report.

## Workflow

### Step 1: Scope the review

Ask for the following. In IaC mode the non-functional requirements still have to
be asked for.

- **Business purpose** of the workload
- **User stories**, two to five, as "as a ⟨user⟩ I ⟨action⟩ so that ⟨outcome⟩".
  Where there are many, take the critical ones first
- **Non-functional requirements**: RTO, RPO, availability SLA, expected user
  count, peak requests per second
- **Priority**: which user story matters most to the business

RAF analyses one user story at a time. Do not analyse a whole system at once.

### Step 2: Understand the workload

For each user story, sort the components into four kinds: **code and config**
(application code, configuration, feature flags), **infrastructure** (EC2, ECS,
Lambda, VPC, ELB), **data stores** (RDS, DynamoDB, S3, ElastiCache) and
**external dependencies** (external APIs, SaaS, third-party IdPs).

Describe the interactions too: synchronous or asynchronous, payload size,
timeouts, fault-isolation boundaries.

In IaC mode, start from the output of `scripts/analyze_iac.py` and map the
extracted resources onto these four kinds, following
`references/iac-resource-mapping.md`.

### Step 3: Confirm the baseline

For each component, establish as much as the inputs allow: average and peak TPS,
maximum payload size, client-side timeout values, current service quotas and soft
limits, and whether the workload is multi-AZ or multi-region.

Where something is not known, write "unknown" — do not guess. The unknowns go into
the report as items to confirm.

### Step 4: SEEMS analysis (components × five categories)

Work through the matrix of **each component against each of the five
categories**, using the question templates in
`references/failure-mode-questions.md`.

Four principles, from the RAF guidance itself:

- **Do not spend time on classification** — writing the failure down is what
  matters, not which of two categories it belongs to
- **Look for several causes** — a customer surge and an operator mistake produce
  the same failure and need different mitigations
- **Do not assume anything is already handled** — record everything
- **Do not aim for completeness in one pass** — refine it weekly or fortnightly

Consider each failure twice: what it does to the component itself, and how it
propagates downstream.

### Step 5: Prioritisation

Using `references/prioritization-rubric.md`, give each failure mode a
**severity** (1–5), an **occurrence** (1–5) and a **detection** score (1–5,
higher meaning harder to detect). The **RPN** is their product.

Write the failure modes and their three scores to `failure-modes.json`, then
export the ranked list. **The script owns the RPN arithmetic and the bands**:

```bash
uv run --project "$SKILL_DIR/scripts" "$SKILL_DIR/scripts/export_failure_modes.py" \
  --input ./reports/raf-<yyyymmdd>/failure-modes.json \
  --output ./reports/raf-<yyyymmdd>/high-rpn-failure-modes.json
```

Work from the top of the export. The file format, the thresholds and the
`escalate` rule — which raises a low-RPN mode that carries a regulatory or
safety consequence, with a mandatory reason — are in
`references/prioritization-rubric.md`. Where the High band comes back empty,
re-run with `--min-rpn 30` and say in the report that you widened it.

### Step 6: Resiliency scoring

Score the workload on six axes, from the SEEMS analysis (Step 4) and the
prioritisation (Step 5).

> **Where this comes from.** The 30 items are sourced from the RAF section
> "Applying the framework". **The YES/NO criteria, the assignment of questions to
> axes, and the scoring arithmetic are defined by this skill, not by AWS.** RAF
> states that SEEMS "is not a rigid taxonomy" and provides no scoring mechanism.

#### Step 6a: Decide one verdict per item

This is the judgement step, and it is yours. Record a verdict and the evidence
behind it for each of the 30 items. **Compute nothing here** — that is Step 6b's
job.

The items, what makes each one `yes` or `no`, and the evidence each needs are in
`references/scoring-rubric.md`. Read it before deciding, and keep the item ids
(`R1`–`R5`, `C1`–`C7`, `T1`–`T4`, `Cor1`–`Cor4`, `F1`–`F5`, `Rec1`–`Rec5`) as
written: `compute_score.py` rejects an unknown id and an assessment that omits
any item.

| Verdict | Meaning | Counted in the denominator? |
|---|---|---|
| `yes` | Checked, and the control is in place | Yes |
| `no` | **Checked, and it is absent.** Asked for and not produced, or no track record | Yes |
| `unknown` | **Not checked yet.** Not asked, or the inputs contain nothing on it | **No** |
| `n/a` | Structurally not applicable to this workload | No |

Three rules follow from this vocabulary:

1. **An item you did not ask about cannot cost points.** That is what `unknown`
   means, and why it leaves the denominator
2. **Every `unknown` needs a `missing` field** naming the document or interview
   answer that would decide it. Without it the first pass is unusable as a
   document request, and hard items can be parked in `unknown` to inflate the rate
3. **Nine items ask whether a document or a record exists** — marked † in the
   rubric. Once the interview has been held, "not produced" is `no`, not
   `unknown`. An undocumented recovery procedure is a finding, not a gap in your data

#### Step 6b: Run the scoring script

**Never compute the score by hand.** `scripts/compute_score.py` holds the
arithmetic; a second copy in prose is what made earlier versions of this skill
return different scores for the same workload.

Write the verdicts to `assessment.json`: `workload`, `assessment_date`, `inputs`
(the passes actually completed), `items` — 30 entries of `id`, `axis`, `verdict`
and either `evidence` or `missing` — and `adjustments`, the −1/0/+1 correction
per axis from Step 6c. `references/scoring-rubric.md` shows the file in full.

`tier` (1–4) and `nfr` come from Step 1 and drive the chart's target series, not
the score: the script validates them and copies them into `scores.json`
untouched, so the chart generator reads one file and nobody hand-edits a
generated one. Both are optional — the chart falls back to tier 2 — but a chart
without them shows a target the customer never agreed to. Set `targets` to
override the derivation where the customer names their own.

```bash
# $SKILL_DIR is this skill's directory
uv run --project "$SKILL_DIR/scripts" "$SKILL_DIR/scripts/compute_score.py" \
  --input ./reports/raf-<yyyymmdd>/assessment.json \
  --output ./reports/raf-<yyyymmdd>/scores.json
```

Rather than return a plausible score, the script exits non-zero and explains why:
an item is absent, an id or axis is unknown, a verdict is outside the vocabulary,
an `unknown` has no `missing`, an adjustment is outside −1/0/+1 or lacks a
rationale, or a † item is still `unknown` after the interview. **Report the
message and fix the assessment — never the script, and never score by hand.**

`scores.json` carries the counts, `rate`, `coverage`, `base`, `adjustment` and
`adjusted` per axis, plus `overall_score`, `overall_level`, `overall_coverage`,
`excluded_axes`, `missing_evidence`, `radar_renderable` and the passthrough
fields. Read the numbers from it; do not restate them from your own count.

#### Step 6c: Agent correction (±1)

Adjust each axis by at most ±1 from the base score, with a stated reason: the
**depth and maturity** of the control (nominal versus effective), a deduction
where a high-RPN failure mode from Step 5 remains open on that axis, an addition
where there is a chaos-engineering or game-day track record.

Do not deduct for missing information — unchecked items already sit outside the
denominator, so it punishes the same gap twice. A rationale-free ±1 is rejected.

#### Two passes, and why the first one has no score

Only **12 of the 30 items (40%)** are decidable from IaC alone: R1, R2, C2, C3,
C4, T2, Cor1, Cor2, F2, F4, Rec1, Rec2. No axis reaches the four decided items it
needs to be scored, so an IaC-only assessment leaves all six axes unscored. The
script therefore refuses to score when `inputs` contains neither `documents` nor
`interview`, and returns `scoring_suppressed: true` with `coverage` and the
`missing_evidence` list instead.

| Pass | Inputs | Output |
|---|---|---|
| 1 | IaC | `coverage` per axis, and the list of documents and interview answers needed. **Hand this to the customer as the request list.** |
| 2 | IaC + documents + interview | Scores, `coverage`, and the radar chart |

Say plainly after pass 1: this is a coverage report, not a score. **Never present
a score built on IaC alone** — it reports the material given, not the resilience.

#### Reading the score alongside coverage

Always present the score and `coverage` together, as two numbers: the **score**
says how much is in place across what was checked, **`coverage`** how far to trust
it — decided items over applicable ones. `unknown` leaves the denominator, so
parking uncertain items there raises the rate. Never report one without the other.
Say it to the customer as a count of questions — "10 of the 30 questions are
answered so far" — using the wording the `summary.md` template already carries.

`overall_score` is the mean of the scored axes; the script computes it and the
band, which `references/scoring-rubric.md` explains. An axis with fewer than four
decided items is `?` and leaves that mean. **With two or more at `?` there is no
overall score**, and the chart is drawn only when all six axes are scored — a
polygon over missing axes reads as a low score rather than as absent data.

#### Target scores

Set a **target score** per axis as well; it is the second series on the chart.
Write `tier` and `nfr` into `assessment.json` and `generate_radar_chart.py` derives
the targets — never by hand, and never as "current + N". The tiers, the adjustment
rules, a worked example and the five questions to put to the customer are in
`references/target-scores.md`. Two rules bear repeating: **a target is set once, at
the first assessment, and then held** (a score reaching its target means the axis
is met, not that the target rises), and **set targets that can be reached** — a 5
on every axis is not a plan.

### Step 7: Design mitigations

For each failure mode consider both kinds of mitigation: **preventative** — stop
it happening (redundancy, rate limiting, IaC, CI/CD) — and **corrective** —
recover or adapt afterwards (circuit breakers, auto-scaling, graceful
degradation). The established patterns per category are in
`references/mitigation-patterns.md`.

Give each mitigation an implementation cost (Low / Medium / High), the expected
risk reduction as a re-scored RPN, its trade-offs in cost, complexity and
operational load, and **its expected effect on the score** — which axes improve
once it is in place.

### Step 8: Design observability

For each High and Medium failure mode, define the observability it needs:
CloudWatch metrics and alarms, log and trace requirements, synthetic monitoring
(CloudWatch Synthetics), and where AWS Resilience Hub or AWS FIS would help.

### Step 9: Produce the report

Use the templates in `references/output-templates/`: the executive summary
(`summary.md`), the failure-mode matrix (`failure-mode-matrix.md`, components ×
SEEMS), the prioritised mitigation plan (`mitigation-plan.md`), the roadmap
(`roadmap.md`) and the resiliency score with its chart files. Each has a Japanese
counterpart named `*_ja.md`; pick the language as `--lang` below and keep these
file names. The default output directory is `./reports/raf-<yyyymmdd>/`, unless
the user chooses another.

`summary.md` carries the score table. **Transcribe the values from
`scores.json`** rather than counting again. Where an axis is unscored, put `?` in
the score column and the missing evidence in the rationale column; where
`overall_score` is `null`, name the unscored axes and the coverage instead of a
number. It also carries the plain-language reading of score against coverage and
the section on what the score does not tell you. **Keep both** — they stop a high
score on thin coverage being read as a clean bill of health.

#### Radar chart

Draw the score as a radar chart, in HTML and SVG. The input is the `scores.json`
that `compute_score.py` produced in Step 6b — **never hand-write a JSON of
transcribed scores**, because two copies of a number always diverge. Check
`radar_renderable` first: where it is `false`, generate no chart and report the
unscored axes (`excluded_axes`) and the missing evidence (`missing_evidence`)
instead. Where it is `true`, run the generator; it writes both files at once:

```bash
# $SKILL_DIR is this skill's directory
uv run --project "$SKILL_DIR/scripts" "$SKILL_DIR/scripts/generate_radar_chart.py" \
  --input ./reports/raf-<yyyymmdd>/scores.json \
  --output-dir ./reports/raf-<yyyymmdd>/ --lang en
```

**Pass `--lang` on every run and match it to the report.** Use `ja` when the
request came in Japanese and `en` otherwise, unless the user names a language.
Omitting it draws a Japanese chart beside an English `summary.md`.

> **Do not hand-write SVG coordinates, and do not load the script through
> `exec()`.** Where the script exits with an error, report it and agree how to
> proceed rather than drawing the chart by hand.

`resilience-radar.html` inlines the SVG — no CDN, no JavaScript — so it displays
offline, inside a corporate firewall, and in print. Current scores are a filled
hexagon and targets a dashed outline, with the overall score, level and coverage
above the chart and the per-axis YES/NO counts and rationales below.
`resilience-radar.svg` is the same chart as a static image for the report.

### Step 10: Propose continuous improvement

RAF does not finish in one pass. Propose a cadence for the next review (weekly,
fortnightly, monthly), the failure modes to go deeper on next session,
continuous monitoring in AWS Resilience Hub, chaos engineering with AWS FIS, and
**trend tracking** — record the difference from the previous score together with
its coverage, so that improvement is visible.

## Handing off to other skills

This skill is the entry assessment. Where a finding needs depth, name the skill
that owns it rather than attempting the work here.

| Finding | Hand it to |
|---|---|
| R2 or R3 is weak; backup design, immutability and encryption need depth | `fsi-ransomware-protect` |
| Logical air gap, cross-account restore, isolating the network after a compromise | `fsi-cyber-resilience` |
| The threat is ransomware or a cyber-attack and the customer does not know where to start | `fsi-ransomware-overview` |
| Rec3 or Rec4 is `no` for organisational reasons — no exercise cadence, no tabletop | `fsi-ransomware-organization` |

Backup generations, vault locking and tamper resistance are confirmed here as
present or absent, and designed elsewhere. Where Rec4 is `no` because failover has
never been exercised, the Step 5 export is the material for that exercise, which
this skill does not write.

## Worked examples

### Chat mode

```
User: "Review the resilience of our shopping cart. ALB -> ECS Fargate ->
       RDS MySQL (single-AZ) -> ElastiCache Redis."

Agent: draws out the user stories ("a shopper adds an item to the cart"), puts the
SEEMS questions to each component, lists the failure modes (single-AZ RDS is a
SPOF, no fallback for a Redis outage), prioritises by RPN, records the 30 verdicts
and runs compute_score.py — R:3 C:4 T:2 Cor:3 F:2 Rec:2, overall 2.7 Moderate,
coverage 0.93 — generates the chart, proposes mitigations (RDS Multi-AZ, graceful
degradation) and writes the report.
```

### IaC mode

```
User: "Read main.tf and give me a RAF review."

Agent: runs analyze_iac.py to extract the resources and their connections, asks
for the business purpose and the user stories, applies the SEEMS analysis,
computes the RPNs, fills in the 12 items decidable from IaC and runs
compute_score.py. Pass 1 returns no score, so it presents the coverage and the 18
missing items as the documents to request. Once those and the interview answers
arrive it fills in the rest and reruns the script; the chart and report follow.
```

## Principles

### DO

- ✅ Analyse one user story at a time, most business-critical first
- ✅ Write "unknown" where something is unknown; do not guess
- ✅ Write every failure down rather than debating its category
- ✅ Consider preventative and corrective mitigations, and state the trade-offs
- ✅ Use only the four verdicts `yes` / `no` / `unknown` / `n/a` — never "partially"
- ✅ Leave the arithmetic to `compute_score.py`: base score and the ±1 correction
- ✅ Present the score with its coverage, so the reader knows how much was seen
- ✅ Set targets that can be reached — a 5 on every axis is not a plan

### DON'T

- ❌ Do not let the discussion stall on SEEMS category boundaries
- ❌ Do not assume something is "probably already handled"
- ❌ Do not aim for a complete analysis in one pass; it is iterative
- ❌ Do not settle for "human error" as a root cause; the cause is the missing guardrail
- ❌ Do not over-refine the RPN; it indicates relative order
- ❌ Do not treat missing information as a deduction — `unknown` leaves the
  denominator, and a deduction is for `no`, meaning checked and absent
- ❌ Do not score an axis whose denominator is below four; leave it as `?`
- ❌ Do not copy a formula into prose or a report; `compute_score.py` is the one definition

## Reference files

- `references/seems-categories.md` — the five categories, defined precisely
- `references/failure-mode-questions.md` — interview questions per category
- `references/mitigation-patterns.md` — mitigation catalogue per category
- `references/iac-resource-mapping.md` — IaC resources mapped to SEEMS
- `references/prioritization-rubric.md` — the RPN rubric
- `references/scoring-rubric.md` — the 30 items, their criteria and evidence, the
  plain wording for the five abstract items, and how to read a score
- `references/target-scores.md` — how the target series is derived
- `references/documentation-tools.md` — candidate documentation-retrieval tools
- `references/output-templates/` — report templates, each with a `*_ja.md` pair

## Scripts

- `scripts/analyze_iac.py` — extracts components and connections from Terraform
  and CloudFormation. Run it with `uv run --project "$SKILL_DIR/scripts"`
- `scripts/compute_score.py` — turns `assessment.json` (the 30 verdicts) into
  `scores.json`. **This script is the only definition of the scoring
  arithmetic. Do not compute it by hand or reimplement it**
- `scripts/export_failure_modes.py` — ranks the Step 4 failure modes by RPN and
  exports the High band as JSON. **The RPN arithmetic and the bands live here**
- `scripts/generate_radar_chart.py` — generates the radar chart (HTML + SVG) in
  the `--lang` language. **Always run it for charts; never draw one yourself**

## When you need current information

For RAF's finer points and for failure modes specific to an AWS service, start
from this skill's summaries, then search the official documentation and read
only the page the step needs. Any tool serves if it reads only the official AWS
documentation (`references/documentation-tools.md` lists the candidates). AWS
services change continuously, so look up the steps of a mitigation — how to
configure Multi-AZ for a given service — each time rather than recalling them.

**When no such tool is available**, say so in the report and fall back to
`references/mitigation-patterns.md`. Do not present a remembered configuration
step as if it were documented.
