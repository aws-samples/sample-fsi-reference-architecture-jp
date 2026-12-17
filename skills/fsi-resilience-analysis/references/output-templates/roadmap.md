# Implementation roadmap — <workload name>

The mitigations placed on a timeline.

---

## Phase 0: preparation (0–2 weeks)

**Goal**: put the organisation in a position to execute

- [ ] Hold the review meeting on the mitigation plan, with every stakeholder
- [ ] Agree the priority order
- [ ] Obtain budget approval and assign people
- [ ] Form the implementation team
- [ ] Define the measures (KPIs)
  - Availability SLA attainment
  - Recovery time, measured
  - Incident count
  - The trend in total RPN

---

## Phase 1: immediate (within 2 weeks)

**Goal**: ship the low-cost mitigations for HIGH-priority failure modes

### Work items

| # | Mitigation | Failure mode | Owner | Due | Status |
|---|---|---|---|---|---|
| 1 | MIT-001 Enable RDS Multi-AZ | FM-005 | DBA team | <YYYY-MM-DD> | Not started |
| 2 | | | | | |

### Milestones
- ✅ Work started on at least half the HIGH-priority items
- ✅ First version of the incident runbook written
- ✅ Basic monitoring and alarms in place

---

## Phase 2: short term (1–3 months)

**Goal**: the remaining HIGH priority, plus the principal MEDIUM items

### Work items

| # | Mitigation | Failure mode | Owner | Due | Status |
|---|---|---|---|---|---|
| 1 | MIT-010 ECS auto scaling | FM-004 | Platform team | | |
| 2 | MIT-100 Everything in IaC | several | Platform team | | |

### Milestones
- ✅ Every HIGH-priority failure mode mitigated
- ✅ At least 90% of resources under IaC
- ✅ Deployment fully through CI/CD
- ✅ The monthly resilience review running

---

## Phase 3: medium term (3–6 months)

**Goal**: the rest of MEDIUM, and the machinery for continuous improvement

### Work items

| # | Mitigation | Failure mode | Owner | Due | Status |
|---|---|---|---|---|---|
| 1 | MIT-101 Adopt AWS FIS | many | SRE team | | |
| 2 | MIT-102 Resilience Hub | many | SRE team | | |

### Milestones
- ✅ Chaos engineering on a cadence (a monthly game day)
- ✅ Continuous assessment through Resilience Hub in operation
- ✅ The next RAF review held

---

## Phase 4: long term (6–12 months)

**Goal**: architectural change

### Candidates

- Cell-based architecture
- Multi-Region (active-active or pilot light)
- Shuffle sharding
- Incremental decomposition into services
- A consolidated observability platform

### Milestones
- ✅ The decision on the architectural rebuild taken
- ✅ Proof of concept complete
- ✅ The phased migration plan agreed

---

## Managing the risk of the work itself

### Risks during implementation

| Risk | Response |
|---|---|
| Downtime from enabling Multi-AZ | Do it in the maintenance window, notify in advance |
| A cost spike from a wrong auto-scaling setting | Verify the max setting carefully, set budget alerts |
| Production impact from a chaos test | Start in non-production, keep the blast radius small |
| A large architectural change slipping | Break it into small units, gate them with feature flags |

### Escalation path

- Phase 1 or 2 slipping → platform team lead
- Phase 3 slipping → engineering manager
- Phase 4 decisions → CTO / VP Engineering
- An incident with production impact → on-call → SRE lead → engineering manager

---

## Progress review

### Cadence
- **Weekly**: progress while Phase 1 is being implemented
- **Fortnightly**: Phase 2 progress and risks
- **Monthly**: the overall RPN trend, and newly discovered failure modes
- **Quarterly**: the phase-gate review at each phase boundary
- **Half-yearly**: the whole RAF review again

### Dashboard
- Counts over time of mitigated / in progress / not started
- The total RPN by category, over time
- Implementation cost, planned against actual
- The trend in related incident counts

---

## What success means

**At the end of Phase 1:**
- Total RPN down from <current> to <target> (a XX% reduction)
- No HIGH-priority failure modes remain
- The RTO target met by measurement

**At the end of Phase 3:**
- At least 80% of monthly game-day failure scenarios recover without intervention
- No failure mode above Low remains unmitigated or unaccepted

**Phase 4 measures:**
- Availability SLA of 99.99% or better, sustained
- No customer impact from a single-AZ failure — the workload degrades gracefully
  and continues
- Customer-impacting incidents down 50% year on year

---

## The cycle that follows

RAF is not a one-off. It continues on this cycle:

```
 ┌───────────────────┐
 │    RAF review     │ ← fortnightly / monthly
 └─────────┬─────────┘
           ↓
 ┌───────────────────┐
 │ Ship mitigations  │
 └─────────┬─────────┘
           ↓
 ┌───────────────────┐
 │  Verify with FIS  │ ← monthly game day
 └─────────┬─────────┘
           ↓
 ┌───────────────────┐
 │  Learn from real  │ ← continuously
 │     incidents     │
 └─────────┬─────────┘
           ↓
 ┌───────────────────┐
 │ Update the matrix │
 └─────────┬─────────┘
           ↓
    [back to the top]
```
