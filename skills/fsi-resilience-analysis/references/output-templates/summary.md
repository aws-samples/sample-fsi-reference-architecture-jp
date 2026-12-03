# Executive summary — <workload name>

**Review date**: <YYYY-MM-DD>
**Reviewed by**: <name / agent>
**Environment**: <production / staging / development>
**Next review**: <YYYY-MM-DD>

---

## The workload

<One to three paragraphs on what the workload does for the business, who uses it
and what value it delivers>

## User stories in scope

| # | User story | Business criticality |
|---|---|---|
| 1 | <e.g. A shopper adds an item to the cart> | Critical |
| 2 | <e.g. A shopper completes a payment> | Critical |
| 3 | <e.g. An administrator updates inventory> | High |

## Non-functional requirements

| Item | Target | Current |
|---|---|---|
| Availability SLA | 99.95% | <met / not met / not measured> |
| RTO | 30 min | <estimate> |
| RPO | 5 min | <estimate> |
| Peak TPS | <value> | <value> |

---

## What the review found

- **Failure modes identified**: <N>
- **High priority**: <count>
- **Medium priority**: <count>
- **Low priority**: <count>
- **Minimal**: <count>

### Distribution across the SEEMS categories

| Category | Total | High | Medium | Low |
|---|---|---|---|---|
| Single Points of Failure | <N> | <n> | <n> | <n> |
| Excessive Load | <N> | <n> | <n> | <n> |
| Excessive Latency | <N> | <n> | <n> | <n> |
| Misconfiguration and Bugs | <N> | <n> | <n> | <n> |
| Shared Fate | <N> | <n> | <n> | <n> |

---

## The five failure modes to address first

| # | Failure mode | Category | Component | RPN | Recommended mitigation |
|---|---|---|---|---|---|
| 1 | <e.g. Single-AZ RDS stops the database> | SPOF | RDS MySQL | 75 | Enable Multi-AZ |
| 2 | | | | | |
| 3 | | | | | |
| 4 | | | | | |
| 5 | | | | | |

---

## Resiliency score

![Resilience Radar](./resilience-radar.svg)

> **How to place the chart (delete this block before delivery)**
> The image goes here, ahead of the score table, and nowhere else. A reader takes
> in the shape of the hexagon before any number.
> The file is `resilience-radar.svg`, produced by `generate_radar_chart.py` from
> `scores.json`. Put it in the same directory as `summary.md` and keep the
> relative path above. Never paste a hand-drawn figure or an image from another
> tool.
> When the report is delivered as HTML, attach `resilience-radar.html` — it opens
> on its own with no CDN and no JavaScript.
> When `radar_renderable` in `scores.json` is `false`, **delete the image line**,
> state that no chart was drawn because some axes are unscored, and list
> `excluded_axes`. A polygon missing some of its six axes reads as a low score
> rather than as absent data.

| Axis | Score | YES/decided | Principal evidence |
|---|---|---|---|
| Redundancy | <R>/5 | <yes>/<denominator> | <evidence> |
| Sufficient capacity | <C>/5 | <yes>/<denominator> | <evidence> |
| Timely output | <T>/5 | <yes>/<denominator> | <evidence> |
| Correct output | <Cor>/5 | <yes>/<denominator> | <evidence> |
| Fault isolation | <F>/5 | <yes>/<denominator> | <evidence> |
| Recoverability | <Rec>/5 | <yes>/<denominator> | <evidence> |
| **Overall** | **<overall>/5** | Coverage <overall_coverage> | **<level>** |

Transcribe the numbers from `scores.json`, the output of `compute_score.py`. Do
not compute them by hand. For an unscored axis put `?` in the score column and
name the missing evidence in the evidence column. When `overall_score` is `null`,
put no number on the overall row and name the unscored axes and the coverage
instead.

### How to read the score and the coverage

**This section is written for the customer to read as it stands. Always give the
score and the coverage together; never one alone. State the numbers in the form
the example below uses.**

This review is made of 30 questions. It produces two numbers, and each one means
something only alongside the other.

- The **score** is the share of answered questions where a control was in place,
  expressed out of 5.
- The **coverage** is how many of the 30 questions were answered at all.

A coverage of 33% (10 of 30 questions) with a score of 4.0 means **the 10
answered questions look good and the other 20 have not been examined**. The same
4.0 at 95% coverage is a 4.0 on a near-complete picture. **Do not read the first
4.0 as the second one.**

Low coverage is not a penalty. Documents and an interview raise it. The evidence
column of the table above and the "Assumptions and constraints" section name what
is missing, question by question.

Unanswered questions leave the calculation entirely. **A question that left it
means "not yet checked", not "no control".** Raising the coverage at the next
review can move the score either way.

---

## What this score does not tell you

- **It is not the resilience of an important business service.** It is a
  technical assessment of one workload, not the supervisory measure of an
  important business service's resilience, which includes a recovery level
  objective.
- **It is not a compliance judgement.** It does not establish conformance with
  FISC safety standards or any other regulatory requirement.
- **It is not a security assessment.** Threat modelling, vulnerability testing
  and the soundness of the permission design are out of scope.
- **It is not a performance assessment.** The score is not a measurement of
  latency or throughput.
- **It is not a Well-Architected review.** It asks how each component breaks and
  what that breakage takes with it, rather than how the workload conforms to the
  six pillars.
- **It contains nothing that was not measured.** RTO and RPO are called measured
  only where an exercise or a real incident produced the number. Everything else
  is a target.

---

## Overall assessment

<Two to five paragraphs>

- Where the workload's resilience stands today ("good", "needs work", "serious
  concern")
- The area of greatest concern
- The next action for the organisation to take
- The milestones to reach before the next review

---

## Recommended roadmap (outline)

### Immediate (within 2 weeks)
- <The most urgent of the High-priority items>

### Short term (1–3 months)
- <The remaining High priority, plus the principal Medium-priority items>

### Medium term (3–6 months)
- <The rest of the Medium priority>

### Long term (6–12 months)
- <Large-scale work such as an architectural rebuild or cell-based architecture>

`mitigation-plan.md` and `roadmap.md` carry the detail.

---

## Assumptions and constraints

- <What the IaC could not settle>
- <What the interview left open — transcribe from `missing_evidence` in `scores.json`>
- <What was placed outside this review's scope (for example security, performance)>

---

## Attachments

- `failure-mode-matrix.md` — the failure-mode matrix, all entries
- `mitigation-plan.md` — the mitigation plan in detail
- `roadmap.md` — the implementation roadmap
- `<workload>.drawio` or `<workload>.md` — architecture diagram (from the
  companion skill)
