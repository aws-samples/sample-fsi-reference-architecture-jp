# Disaster recovery strategies (reference)

Summary of the AWS Well-Architected Framework guidance on recovery
objectives and strategies, used to propose measures. Retrieved on
2026-11-26 from:

- REL13-BP01 Define recovery objectives for downtime and data loss:
  <https://docs.aws.amazon.com/wellarchitected/latest/framework/rel13-bp01.html>
- REL13-BP02 Use defined recovery strategies to meet the recovery objectives:
  <https://docs.aws.amazon.com/wellarchitected/latest/framework/rel13-bp02.html>

Check the pages again before quoting them to a customer; they change.

## Recovery objectives (REL13-BP01)

- RTO is the maximum acceptable time between service interruption and
  restoration. RPO is the maximum acceptable data loss, measured as the time
  between the last recoverable data point and the failure.
- Define an RTO and an RPO for every workload, based on business impact.
  Treat them independently: meeting one does not meet the other.
- Impact rarely grows in a straight line with downtime. It can cross a
  threshold where losses escalate sharply. This is why the case file uses a
  cumulative loss curve and one-time amounts.
- Objectives more stringent than the business needs force costlier and more
  complex recovery. Anchor each number to a demonstrated impact.
- A workload cannot recover faster than the downstream dependencies it relies
  on. This is the bottleneck in formula C-01. Upstream workloads that depend
  on this one can force a more stringent target.
- Objectives can tighten during peak periods. The case file has one MAD per
  journey, so model a peak period as a separate journey or scenario.

How this maps to the case file: the RTO includes the detection and decision
time. The downtime of a journey (C-01, `overhead_h` + recovery) is what is
compared with the RTO and the MAD. The target RTO per component in the report
(C-06) is the recovery part only, MAD − `overhead_h`.

## Four strategies (REL13-BP02)

In increasing order of cost and decreasing order of RTO and RPO:

| Strategy | RPO | RTO | What stands by |
|---|---|---|---|
| Backup and restore | Hours | Up to a day | Backups in the recovery site; rebuild on demand |
| Pilot light | Minutes | Tens of minutes | Core data replicated and live; compute dormant |
| Warm standby | Seconds | Minutes | A scaled-down, fully functional copy that scales up |
| Multi-site active-active | Toward zero | Toward zero | Live traffic in more than one Region; highest operational cost |

The recovery site can be another set of Availability Zones in the same
Region, or another Region. Multiple Availability Zones protect against
localized events such as fires, floods, and power loss. Another Region
protects against the rare event that makes a whole Region unavailable.
Data-residency rules can rule out some Regions; for data that must stay in
Japan, the Tokyo and Osaka Regions are the candidates.

Points from the same page that affect measures:

- Choose the least costly strategy that meets both the RTO and the RPO.
- Replication alone does not make a workload recoverable: it copies
  corruption and deletion too. Every strategy needs point-in-time backups or
  versioning as well. For a data corruption or ransomware scenario, the
  recovery point is the last clean backup, not the replica.
- Prefer a failover that a person starts and whose steps are automated, so
  that a false alarm does not cause a costly switch. For warm standby and
  active-active, ARC Region Switch orchestrates the failover as one
  operation. Keep this decision time in `overhead_h`.
- Recovery must not depend on control plane operations that may be
  unavailable during the event; use data plane operations (REL11-BP04).
- For pilot light and warm standby, the compute still has to be started or
  scaled. Capacity reservations (Amazon EC2) or provisioned concurrency
  (AWS Lambda) reduce the risk that capacity is short at that moment.
- For EC2-based workloads, AWS Elastic Disaster Recovery can give recovery
  times close to warm standby at a cost close to pilot light.
- Plan failback (returning to the primary site) as part of the strategy.
- The recovery time of a strategy is a design value until a test confirms
  it (REL13-BP03, for example with AWS FIS or a GameDay).

## Using this with the report

1. Read the target RTO and RPO upper bounds per component (C-06, C-07) in the
   report.
2. Pick the least costly strategies whose ranges fit, and write each as a
   measure with its effects and cost.
3. Run `report`. The script finds the lowest-cost set that meets the
   tolerance and the combination with the largest net benefit.

The ranges above are orders of magnitude for a strategy, not the recovery
time of a specific system. Do not use them as the current recovery time.
When a range becomes the design value of a measure, record it as kind A with
`retrieved_at` and `confidence: 推定` until a test confirms it.
