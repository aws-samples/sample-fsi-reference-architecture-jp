# Sources of the method

The report separates two kinds of basis:

- **Evidence (E-xx)** is where each number in the case file came from
  (see [evidence-policy.md](evidence-policy.md)).
- **Sources (S-xx)** are the public documents behind how the script
  calculates and decides. The report lists them in the appendix "Basis of
  the method", and the formula table shows which source supports each
  formula.

The list is kept in `scripts/resinv/sources.py` and must match this page.
[hearing-guide.md](hearing-guide.md) cites the same IDs for its choices.
Only public documents are listed, because the skill is published. Check each
page again before quoting it to a customer; documents change.

## Where this skill sits

| Step | Typical input or tool | What it gives this skill |
|---|---|---|
| Risk assessment (RA) | Customer risk management | Scenarios and their likelihood (`frequency_per_year`) |
| Business impact analysis (BIA) | BIA report | Critical journeys, tolerance, impact over time, cost of downtime |
| Architecture assessment | Resilience Hub (next generation), Well-Architected review | Weaknesses; test results as evidence of recovery times |
| Measure design | DR design proposals, AWS Pricing Calculator | Measures with effects and costs |
| **Investment decision (this skill)** | The case file | Mandatory measures, measures that pay off, the best combination within the budget |
| Validation | Resilience Hub resilience tests, AWS FIS, game days | Measured recovery times that replace design values |

S-04 describes the RA, BIA, and system impact analysis (SIA) flow, in which
the impact and the cost of each level of recovery are compared to choose
one. S-05 describes the same decision for financial institutions: keep
critical business services within their tolerance, and decide additional
investment where the resources fall short. This skill does that comparison
with the BIA results, the current recovery times, and the measure costs.

## List

| ID | Document | Retrieved | Used for | Formulas |
|---|---|---|---|---|
| S-01 | [AWS Well-Architected Framework, REL13-BP01 Define recovery objectives for downtime and data loss](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel13-bp01.html) | 2026-11-26 | RTO is the time from interruption to restoration, RPO the acceptable data loss. Impact does not grow in a straight line with downtime. A workload cannot recover faster than its dependencies | C-01, C-02, C-06, C-07 |
| S-02 | [AWS Well-Architected Framework, REL13-BP02 Use defined recovery strategies to meet the recovery objectives](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel13-bp02.html) | 2026-11-26 | Choosing measure candidates: the least costly strategy that meets both the RTO and the RPO; typical ranges of the four DR strategies ([dr-strategy-reference.md](dr-strategy-reference.md)) | - |
| S-03 | [AWS Well-Architected Framework, REL13-BP03 Test disaster recovery implementation to validate the implementation](https://docs.aws.amazon.com/wellarchitected/latest/framework/rel13-bp03.html) | 2026-11-26 | Recovery times after a measure are design values until a test confirms them | - |
| S-04 | [AWS Cloud Operations Blog, Learn how the Flexibility of AWS Opens New Doors for Business Continuity](https://aws.amazon.com/jp/blogs/mt/learn-how-the-flexibility-of-aws-opens-new-doors-for-business-continuity/) | 2026-11-26 | RA, BIA, and SIA; comparing the impact with the cost of each level of recovery; AWS Pricing Calculator and AWS Cost Explorer as cost sources; hearing choices for the impact standpoints and IT risk factors | C-03, C-05, C-09 |
| S-05 | [金融庁「オペレーショナル・レジリエンス確保に向けた基本的な考え方」（2023年4月）](https://www.fsa.go.jp/news/r4/ginkou/20230427/02.pdf) | 2026-11-30 | Tolerance first, then management decides additional investment where resources fall short (p.14, p.27); tolerance as time, numbers of transactions, transaction amounts, or numbers of users (p.16); an RTO shorter than the MTPD (p.14, note 22); extreme but plausible scenarios (p.27); hearing choices for critical operations (p.13), hazards (p.14), and payment recovery times of 4 hours to the same day (p.16). Page numbers are those printed on each page, not the PDF page numbers | C-06, C-11 |
| S-06 | [AWS Resilience Hub User Guide (next generation): How failure mode assessments work](https://docs.aws.amazon.com/resilience-hub/latest/userguide/next-gen-how-assessments-work.html), also [Key capabilities](https://docs.aws.amazon.com/resilience-hub/latest/userguide/next-gen-key-capabilities.html) and [How resilience testing works](https://docs.aws.amazon.com/resilience-hub/latest/userguide/next-gen-resilience-testing-concepts.html) | 2026-11-26 | Importing findings; achievability is directional guidance and not evidence; test runs give pass or fail against the recovery objectives | - |
| S-07 | [AWS Prescriptive Guidance, Resilience lifecycle framework, Stage 1: Set objectives](https://docs.aws.amazon.com/prescriptive-guidance/latest/resilience-lifecycle-framework/stage-1.html) | 2026-11-30 | Objectives per user story; a BIA quantifies the cost of downtime; not every application needs the same level, so investment involves trade-offs; assess with Resilience Hub once objectives are set | - |
| S-08 | [AWS Whitepaper, Amazon Web Services' Approach to Operational Resilience in the Financial Sector & Beyond](https://docs.aws.amazon.com/pdfs/whitepapers/latest/aws-operational-resilience/aws-operational-resilience.pdf) | 2026-11-26 | Resilience is a shared responsibility; the customer designs and tests the application; multi-AZ and multi-Region designs; game days | - |
| S-09 | [AWS Resilience Hub console help, Set RTO and RPO](https://docs.aws.amazon.com/help-panel/resilience-hub/latest/console/rto-rpo-creation-a-b.html) | 2026-11-26 | Supplementary hearing choices: reference RTO and RPO by criticality (1 hour and 15 minutes for important foundational services, 4 hours and 1 hour for essential applications, 2 days and 1 day for non-critical applications). For financial institutions, S-05 (4 hours to the same day) comes first. The same page also gives a pre-populated default of RPO 4 hours and RTO 1 hour, which reads as inverted; do not use it | - |
| S-10 | [AWS Prescriptive Guidance, Resilience analysis framework: Overview](https://docs.aws.amazon.com/prescriptive-guidance/latest/resilience-analysis-framework/overview.html), also [Applying the framework](https://docs.aws.amazon.com/prescriptive-guidance/latest/resilience-analysis-framework/applying-framework.html) | 2026-11-26 | Hearing choices: the five failure categories (SEEMS) and analyzing each component of the user story | - |
| S-11 | [AWS Whitepaper, Disaster Recovery of On-Premises Applications to AWS: Business impact analysis and risk assessment](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-of-on-premises-applications-to-aws/business-impact-analysis-and-risk-assessment.html) | 2026-11-30 | Risk per type of disaster as likelihood per year × consequences, and choosing a DR solution whose total cost is below that risk. The title is about on-premises applications, but the method applies to workloads on AWS as well | C-08, C-09 |
| S-12 | [AWS Whitepaper, Disaster Recovery of Workloads on AWS: Recovery in the Cloud, Business Continuity Plan (BCP)](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/business-continuity-plan-bcp.html) | 2026-11-30 | Recovery objectives set together with the probability of disruption and the cost of recovery; impact can depend on timing; no DR for a low-probability disaster can be an informed decision; multi-AZ may already meet much of the need (decide by frequency, skip) | C-09 |
| S-13 | [Basel Committee on Banking Supervision, Principles for operational resilience (March 2021)](https://www.bis.org/bcbs/publ/d516.htm) | 2026-11-30 | International source of the tolerance for disruption and of severe but plausible scenarios; S-05 builds on it | - |
| S-14 | [金融庁「金融分野における IT レジリエンスに関する分析レポート」の概要（2025年6月）](https://www.fsa.go.jp/news/r6/sonota/20250630-2/02.pdf) | 2026-11-30 | Practices seen in FSA monitoring (p.8): critical operations identified with a BIA; the BCP recovery time objective, maximum tolerable downtime, or transaction deadlines used as the tolerance; quantitative checks under extreme but plausible scenarios, adding the resources that fall short. Consistent with S-05 | - |

Formulas without a source document (C-04 capital recovery factor, C-10
frequency multiplier) are standard calculations; they are defined in
[methodology.md](methodology.md).

## Adding a source

1. Read the page and confirm what it says. Do not cite a page for something
   it does not state.
2. Add it to `SOURCES` in `scripts/resinv/sources.py`, its `src_<ID>_use`
   text to `scripts/resinv/messages.json` in both languages, and a row
   here.
3. Do not cite internal documents, internal repositories, or internal
   program names: the skill and its reports may be shared outside AWS.
