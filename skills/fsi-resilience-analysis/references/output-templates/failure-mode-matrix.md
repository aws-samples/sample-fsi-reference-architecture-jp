# Failure-mode matrix — <workload name>

Every failure mode identified, structured as SEEMS category × component.

---

## Legend

- **FM-ID**: failure-mode identifier, numbered from FM-001
- **Severity / Occurrence / Detection**: rated 1–5 (see `prioritization-rubric.md`)
- **RPN**: Severity × Occurrence × Detection
- **Priority**: HIGH (≥60) / MED (30–59) / LOW (15–29) / MIN (<15)
- **Status**: New / Mitigated / In Progress / Deferred / Accepted

---

## Failure modes

### Component: <e.g. ALB (Application Load Balancer)>

| FM-ID | Category | Failure mode | Impact | Sev | Occ | Det | RPN | Priority | Status | Mitigation (short) |
|---|---|---|---|---|---|---|---|---|---|---|
| FM-001 | SPOF | <e.g. ALB targets sit in one AZ> | Total outage on AZ failure | 4 | 2 | 1 | 8 | LOW | New | Add subnets in further AZs |
| FM-002 | Load | <e.g. ALB idle timeout too short> | Long-running requests are cut | 2 | 3 | 3 | 18 | LOW | New | Adjust `idle_timeout` |

### Component: <e.g. ECS Fargate service>

| FM-ID | Category | Failure mode | Impact | Sev | Occ | Det | RPN | Priority | Status | Mitigation (short) |
|---|---|---|---|---|---|---|---|---|---|---|
| FM-003 | SPOF | <e.g. `desired_count = 1`> | Total outage when the task dies | 4 | 3 | 2 | 24 | LOW | New | `desired_count ≥ 2` |
| FM-004 | Load | <e.g. no service auto scaling> | Latency and errors at peak | 4 | 4 | 2 | 32 | MED | New | Target-tracking scaling |

### Component: <e.g. RDS MySQL>

| FM-ID | Category | Failure mode | Impact | Sev | Occ | Det | RPN | Priority | Status | Mitigation (short) |
|---|---|---|---|---|---|---|---|---|---|---|
| FM-005 | SPOF | <e.g. Single-AZ deployment> | Long outage on AZ failure | 5 | 2 | 1 | 10 | HIGH* | New | Enable Multi-AZ |

*Escalated to HIGH by the Severity-5 correction rule.

### Component: <add the remaining components>

...

---

## Completeness checklist

Check that nothing went unrecorded:

- [ ] Every component on the **critical path** was reviewed
- [ ] **All five categories** were applied to every component
- [ ] **External dependencies** (SaaS, third-party APIs, IdP) were considered
- [ ] **Operator-error** scenarios were included
- [ ] **Combined failures** (simultaneous or cascading) were considered
- [ ] **Non-functional resources** (certificates, keys, quotas) were not forgotten
- [ ] Failures affecting **data integrity** (partial writes, lost ordering) were considered
- [ ] **Absent observability** was itself recorded as a failure mode — a failure nobody can detect

---

## Combined failure modes

Record scenarios where several failures cascade or coincide:

| CM-ID | Constituent failures | Cascade scenario | Sev | Occ | Det | RPN |
|---|---|---|---|---|---|---|
| CM-001 | FM-001 + FM-004 | An AZ fails at peak and the remaining AZ is overloaded | 5 | 1 | 2 | 10 |
| CM-002 | | | | | | |

---

## Open questions (what the IaC and the interview left unsettled)

| # | Item | Who to ask | By when |
|---|---|---|---|
| 1 | <e.g. the agreed RTO/RPO figures> | <SRE lead> | <YYYY-MM-DD> |
| 2 | <e.g. the SLA of the SaaS dependency> | <product manager> | |
| 3 | <e.g. auto-scaling history> | <platform team> | |

---

## Keeping this matrix

- **At the next review**: update the Status column of every failure mode —
  "Mitigated", "In Progress", "Deferred" or "Accepted"
- **New entries**: add a failure mode whenever operations reveals one, continuing
  the FM-ID sequence
- **Re-rate the RPN**: recompute it after a mitigation ships and record before and
  after
