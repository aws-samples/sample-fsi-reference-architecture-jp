# Methodology

How the script turns BIA results, weaknesses, current recovery times, and
measure costs into investment decisions. Every number in the report is
produced by the formulas below. The same case file always gives the same
report, and the report shows the SHA-256 of the case file it was made from.

## Contents

- [Two lenses](#two-lenses)
- [Concepts](#concepts)
- [Tiers L0 to L4](#tiers-l0-to-l4)
- [Formulas C-01 to C-11](#formulas-c-01-to-c-11)
- [Three views and the worst case](#three-views-and-the-worst-case)
- [Decision rules](#decision-rules)
- [How firm the decision is](#how-firm-the-decision-is)
- [Next steps to confirm the decision](#next-steps-to-confirm-the-decision)
- [Combination search](#combination-search)
- [Limitations](#limitations)
- [How this differs from other tools](#how-this-differs-from-other-tools)

## Two lenses

1. **Tolerance (must do).** Critical journeys must stay within their maximum
   acceptable downtime (MAD) and acceptable data loss in every severe but
   plausible scenario. The lowest-cost set of measures that achieves this is
   *mandatory*, together with measures required by regulation or internal
   policy. Return on investment does not decide these; timing and order do.
2. **Value (worth doing).** For the remaining measures, the script asks
   whether they pay for themselves: by break-even frequency when scenario
   frequencies are unknown (L3), and by net benefit in three views when they
   are known (L4).

Choosing only by return on investment can pick a set that still breaks the
tolerance. The sample case shows this: M-02 alone has the better return, but
the AZ failure would still exceed the MAD.

## Concepts

| Term | Meaning |
|---|---|
| Journey | A customer journey or business service from the BIA. `critical: true` marks an important business service whose tolerance is checked |
| MAD | Maximum acceptable downtime of a journey, in hours (from the BIA). Also called MTPD |
| Loss tolerance | The tolerance as a cumulative loss amount, when the BIA agreed it as money instead of time. The script turns it into a MAD (C-11) |
| Acceptable data loss | Maximum data loss a journey accepts, in minutes |
| Component | A part of the system. A journey stops when any component it needs stops |
| Scenario | A way the system fails (AZ failure, Region failure, data corruption, dependency failure, bad deployment, overload, other). `severe_but_plausible: true` marks the scenarios used for the tolerance check |
| Detection and decision time | Time from the start of a failure until recovery starts (`overhead_h`) |
| Weakness | Something that makes recovery slow or impossible, linked to a component and scenario |
| Measure | A change with effects (recovery time, data loss, or detection time after the change), a cost, and optional constraints (`excludes`, `requires`, `mandatory`) |

## Tiers L0 to L4

The script calculates as far as the inputs allow and lists what is missing
for the next tier. Missing inputs never stop the run.

| Tier | Outputs | Inputs needed |
|---|---|---|
| L0 | Weaknesses and current recovery times | Components, scenarios, current recovery times (or weaknesses) |
| L1 | Tolerance check, upper bounds of the target RTO and RPO | MAD (or a loss tolerance with an impact curve, C-11) or acceptable data loss of critical journeys, and the components of each journey |
| L2 | Loss from one outage | Cumulative loss curve (or loss per hour) of each journey |
| L3 | Annual cost, break-even frequency | Effects and cost of each measure |
| L4 | Expected annual loss, best combination, net benefit | Annual frequency of each scenario |

## Formulas C-01 to C-11

| ID | Output | Formula |
|---|---|---|
| C-01 | Downtime and data loss of a journey | Downtime = detection and decision time + the longest recovery time among the components the journey needs (the bottleneck); 0 if no component is affected. Data loss = the largest data loss among those components. A measure replaces a value only when its value is smaller, and only for components that have a current value in that scenario; validate warns when an effect has no current value to replace (`effect_no_current_recovery`, `effect_no_current_data`) |
| C-02 | Loss from one outage | Read the cumulative loss curve at the downtime, joining points with straight lines from (0, 0). With only a loss per hour: loss per hour × downtime. Add each one-time amount whose `after_h` has passed. Beyond the last point, extend with the slope of the last segment and warn |
| C-03 | Loss reduction per incident | Total loss of all journeys from one incident with the other selected measures − the same with this measure added |
| C-04 | Annual cost of a measure | One-time cost × CRF + annual infrastructure cost + annual operations cost. CRF = r ÷ (1 − (1 + r)^−N); CRF = 1 ÷ N when r = 0 (r: discount rate, N: horizon in years) |
| C-05 | Break-even frequency | Annual cost ÷ loss reduction per incident (times per year). The inverse is "once every N years" |
| C-06 | Upper bound of the target RTO (recovery part) | The smallest (MAD − detection and decision time) among the critical journeys that use the component, per severe scenario. This is the time left for the recovery itself. The RTO as AWS defines it (interruption to restoration, REL13-BP01) also includes the detection and decision time, and its upper bound is the MAD |
| C-07 | Upper bound of the target RPO | The smallest acceptable data loss among the critical journeys that use the component, per severe scenario. Only for components that have a data loss in some scenario |
| C-08 | Expected annual loss (EAL) | Σ (annual frequency × loss of all journeys from one incident) over scenarios that have a frequency |
| C-09 | Net benefit | EAL before − EAL after − total annual cost of the measures |
| C-10 | Frequency multiplier | Annual cost ÷ Σ (frequency × loss reduction per incident). Below 1: the measure still pays off if frequencies drop to this multiple. Above 1: frequencies must be that many times higher |
| C-11 | MAD derived from a loss tolerance | The earliest downtime at which the cumulative loss (read as in C-02, one-time amounts included) reaches `max_loss`. If a one-time amount makes it reach the tolerance, its `after_h`. low and high come from the high curve with the low tolerance and the low curve with the high tolerance. If `max_downtime_h` is also given, the stricter (smaller) MAD is used and a warning says which |

Why a curve and a bottleneck: impact rarely grows in a straight line with
downtime, and a workload cannot recover faster than the components it relies
on (AWS Well-Architected REL13-BP01, see
[dr-strategy-reference.md](dr-strategy-reference.md)). The public documents
behind each formula and decision rule are listed in
[sources.md](sources.md) and in the report's appendix.

Why C-11: a BIA often agrees the tolerance as an amount ("up to 35 million
yen of cumulative loss") rather than a time, and the FSA's operational
resilience paper allows tolerances in amounts or numbers of users (S-05).
The tolerance check needs a time, so the script reads the time at which the
curve reaches the amount. When the curve assumes the worst timing (an outage
that starts at the peak), this MAD is the shortest one, which is the safe
side. If the curve assumes an average timing, say so in the evidence note.

Effects are never added up measure by measure. C-03, C-05, C-09, and C-10
are recalculated for each combination, because two measures can fix the same
bottleneck or need each other.

## Three views and the worst case

Each number has low, base, and high values. A view picks one of them per
role. The conservative view makes investment look less attractive.

| Role | Conservative | Standard | Optimistic | Worst case (tolerance only) |
|---|---|---|---|---|
| Loss amounts | low | base | high | - |
| Current recovery time | low | base | high | high |
| Recovery time after a measure | high | base | low | high |
| Detection and decision time | base | base | base | high |
| Data loss | base | base | base | high |
| Cost | high | base | low | - |
| Frequency | low | base | high | - |

The tolerance check and the mandatory set use the standard view. The worst
case is checked for the selected measures, and any journey that would exceed
its tolerance with the high values is reported as a warning (`fragile_*`).

When this happens and no breach is left in the standard view, the script also
searches, with the same rule as the mandatory set (decision rule 1), for the
lowest-cost set that keeps every critical journey within its tolerance in
every severe scenario with the worst-case values. The first page shows it as
an alternative, with its standard annual cost next to that of the mandatory
set, in the spirit of the FSA's severe but plausible scenarios (S-05 p.27).
If no such set is found among the candidate measures, the first page says so.

## Decision rules

1. **Mandatory.** Measures with `mandatory: true` (and the measures they
   require) are always in. Then, among all feasible sets that contain them,
   the script picks the one that keeps every critical journey within its MAD
   and acceptable data loss in every severe but plausible scenario. It prefers
   the set with the fewest measures of unknown cost, then the lowest standard
   annual cost, then fewer measures, then ID order. If no set achieves this,
   it picks the set with the fewest breaches and lists the remaining breaches.
2. **Best combination (L4).** Among feasible sets that contain the mandatory
   set, the one with the largest standard net benefit (C-09) within the
   annual budget (ties: fewer measures, ID order). Measures that the best set
   without the budget would contain are reported as left out by the budget.
   The budget is compared with the standard annual cost. When the selected
   set is within the budget in the standard view but over it with the
   conservative (high) costs, the report warns (`budget_conservative`) and
   lists it among the decisions on the first page.
3. **Label per measure.**

| Label | Condition |
|---|---|
| Mandatory (必須) | Required by regulation or policy, or part of the lowest-cost set that meets the tolerance |
| Do (実施を推奨) | In the best combination and pays off even in the conservative view |
| Conditional (条件付きで推奨) | In the best combination, but pays off only in the standard view, or is needed by another selected measure |
| Decide by frequency (発生頻度で判断) | L3 only: no frequencies, so the break-even frequency is shown for people to judge |
| Skip (見送り) | Not in the best combination: does not pay, conflicts with a selected measure, reduces nothing, or is left out by the budget |
| Cannot decide yet (判断保留) | Missing cost, effects, or loss data |

The numbers in the measure table are the difference made by adding the
measure on top of the other measures of the best combination (or of the
mandatory set below L4).

4. **Order hints.** For each mandatory, do, or conditional measure, the
   report also shows the effect of doing only that measure (with the measures
   it requires) on the current setup: the tolerance breaches left, the loss
   reduction per incident, and the standard net benefit. These help decide
   the order of the work. The script does not choose an order, because the
   effects change in combination.

## How firm the decision is

The report counts the input values by the weakest evidence behind each
value: confirmed by documents or AWS, estimated, or assumption (kind C,
usually a hearing answer). The categories are the tolerance and the current
recovery times of critical journeys, the detection and decision times, the
loss, the frequencies, and the effects and costs of measures.

The report is a **provisional view** when either of these holds:

- the tolerance (MAD, loss tolerance, or acceptable data loss) of a critical
  journey rests on assumptions only;
- more than half of the current recovery times of the components of
  critical journeys in severe scenarios rest on assumptions only.

These two inputs decide the mandatory measures. An assumption cannot stand
in for a tolerance agreed in a BIA or for a recovery time proven by a test.
Detection and decision times are counted but do not make the report
provisional, because they are usually assumptions confirmed by the
operations team.

## Next steps to confirm the decision

The script lists the inputs that can change the conclusion and rest on weak
evidence, in this order:

| Step | When | Sources |
|---|---|---|
| Agree the tolerance in a BIA | A critical journey's MAD rests on an estimate or an assumption | S-05, S-07, S-14 |
| Measure a recovery time with a drill or test | A bottleneck component in a tolerance row has an estimated or assumed recovery time | S-03, S-06 |
| Confirm the downtime after the measures with a test | The worst-case values exceed the tolerance after the measures (`fragile_*`) | S-03, S-06 |
| Estimate frequencies in a risk assessment | A measure is conditional or decided by frequency, and a frequency is missing or not confirmed | S-11, S-12 |
| Run a Resilience Hub assessment | No weakness comes from an assessment tool (no `ref`) | S-06, S-10 |
| Confirm the cost | A selected measure's cost rests on an estimate or an assumption | S-04 |
| Test after implementing | Every selected measure with effects: its recovery time is a design value | S-03, S-06 |

## Combination search

Measures that exclude each other (`excludes`, in either direction) are
grouped first, and within a group only the sets that can be done together
are counted: a group of k alternatives gives k + 1 choices (one of them, or
none), not 2^k. Measures that exclude nothing are groups of one (2 choices).
When the product of the choices is at most 65,536 (2^16, the same amount of
work as 16 independent measures), every combination is checked. For
example, 24 measures that are 8 groups of 3 alternatives, such as the
resiliency recommendation options of Resilience Hub for 8 components, give
4^8 = 65,536 combinations. With more, the script adds one measure at a time
(greedy) and says so in the report, because the result may not be the best
combination. The limit keeps the run time predictable.

## Limitations

- Frequencies of severe failures are estimates. Use the three views and the
  break-even frequency to see how much the conclusion depends on them.
- Recovery times after a measure are design values until tested (AWS FIS or
  a GameDay).
- Losses that overlap between journeys (a sign-in outage also stopping
  payments) are not detected. The script asks when journeys share components.
- A journey stops when any of its components stops. Degraded operation and
  partial capacity are not modeled.
- Components are assumed to recover in parallel (C-01 takes the longest).
  When recovery is sequential, the recovery time of each component must
  include the wait for the ones before it (see the input guide).
- The detection and decision time is one value per scenario, shared by all
  components. A measure that lowers it lowers it for every journey in the
  scenario unless its effect lists `journeys`. When an effect without
  `journeys` affects more than one journey, the script asks whether it
  really helps all of them (`overhead_scope`), because a shorter detection
  time for unrelated journeys overstates the benefit.
- One MAD per journey. Tolerances that tighten in peak periods (month-end,
  salary days, campaigns; REL13-BP01) need a separate journey or scenario.
- Data loss is used for the tolerance check only and is not converted into
  money.
- Each incident is independent. Correlated scenarios and recovery after
  repeated incidents are not modeled.
- Taxes and depreciation are not modeled. The report is input for discussion.
  It is not a formal risk quantification, a regulatory compliance judgement,
  or a final investment decision.

## How this differs from other tools

| Tool | What it does | How this skill relates |
|---|---|---|
| AWS Resilience Hub (next generation) | Models systems, user journeys, and services; finds failure modes and dependencies; tests recovery against resilience policies | Its findings can be imported as weaknesses (`import-ngrh`). Test results are the strongest evidence of recovery times |
| AWS Resilience Hub (resiliency recommendations) | For each application component, offers options (for example lowest cost, least change, best AZ recovery) with the changes needed, an estimated cost, and the expected RTO and RPO per disruption type | Each option is a measure candidate: the expected RTO and RPO become its effects (kind A, 推定 until tested) and the estimated cost its `annual_infra` (kind A). Options for the same component are alternatives (`excludes`). The recommendations compare options against the resiliency policy for one component; this skill compares them against the business loss across the components each journey needs, adds one-time and operations costs, and selects within the budget |
| AWS Well-Architected review | Broad review against best practices | This skill quantifies the investment for the reliability findings |
| BIA | Sets MAD and impact over time for each business service | This skill uses the BIA results; it does not perform the BIA |
| AWS Pricing Calculator | Estimates AWS costs | Its estimates can be the evidence for measure costs |
