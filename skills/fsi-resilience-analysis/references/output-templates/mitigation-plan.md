# Mitigation plan — <workload name>

A concrete mitigation for each failure mode identified in
`failure-mode-matrix.md`.

---

## The block to fill in

Write every mitigation in this form.

```
### MIT-XXX: <title>

- Failure mode: FM-NNN
- Priority: HIGH / MED / LOW
- Category: Preventative / Corrective / Both
- Implementation cost: Low / Medium / High
- Expected RPN reduction: before XX → after YY

**Today**
<What the problem is>

**The mitigation**
<What to build>

**AWS services and features**
<What it uses>

**Implementation outline**
1. ...
2. ...
3. ...

**Trade-offs and risks**
- <Added cost, operational load, new complexity>

**How to verify it worked**
- <How the effect is confirmed>

**References**
- <Documentation URL>
```

---

## HIGH priority

### MIT-001: Enable RDS Multi-AZ

- Failure mode: FM-005
- Priority: HIGH
- Category: Preventative
- Implementation cost: Low
- Expected RPN reduction: before 10 (HIGH by the Severity-5 correction) → after 2

**Today**
The RDS MySQL instance is Single-AZ. An AZ failure means a long outage and a
manual restore.

**The mitigation**
Turn on a Multi-AZ deployment. A standby replica sits in a second AZ and failover
is automatic.

**AWS services and features**
- Amazon RDS Multi-AZ

**Implementation outline**
1. Check the RDS maintenance window
2. Set `multi_az = true` in Terraform
3. Run `terraform plan` to confirm the impact (several minutes of downtime)
4. Apply outside peak hours
5. Confirm the Multi-AZ metric in CloudWatch
6. Exercise a failover (manual reboot with failover)

**Trade-offs and risks**
- Roughly double the cost, for the standby
- Write latency rises slightly, from synchronous replication

**How to verify it worked**
- Multi-AZ status in the RDS console
- A failover test through AWS Fault Injection Service
- The measured failover time (typically 60–120 seconds)

**References**
- https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Concepts.MultiAZ.html

---

### MIT-002: <the next HIGH-priority item>

...

---

## MEDIUM priority

### MIT-010: Introduce ECS service auto scaling

- Failure mode: FM-004
- Priority: MED
- Category: Corrective
- Implementation cost: Low
- Expected RPN reduction: before 32 → after 8

**Today**
The ECS service runs a fixed task count. Peaks bring latency and throttling.

**The mitigation**
Add an Application Auto Scaling target-tracking policy on CPU or on
`ALBRequestCountPerTarget`.

**AWS services and features**
- Application Auto Scaling
- CloudWatch metrics

**Implementation outline**
1. Register the scalable target (`aws_appautoscaling_target`)
2. Create the target-tracking policy (`aws_appautoscaling_policy`)
   - TargetValue: 70% (CPU) or 1000 req/min (`ALBRequestCountPerTarget`)
3. Set min and max capacity from the business requirement
4. Watch the scaling history in CloudWatch
5. Verify the scaling behaviour under a load test

**Trade-offs and risks**
- Target tracking takes two to three minutes to scale out, so it absorbs a sharp
  spike poorly
- The max setting is what prevents runaway scale-out
- Watch connection drops on scale-in (tune the target group's
  `deregistration_delay`)

**How to verify it worked**
- A load test scales the service out without intervention
- p99 latency improves after scale-out
- Scale-in terminates tasks without dropping requests

**References**
- https://docs.aws.amazon.com/AmazonECS/latest/developerguide/service-auto-scaling.html

---

### MIT-011: <the next MED-priority item>

...

---

## LOW and MINIMAL priority

(Put these on the backlog and take them when capacity allows.)

### MIT-050: <a LOW-priority item>

- Failure mode: FM-002
- Priority: LOW
- Category: ...

---

## Cross-cutting mitigations (one change, several failure modes)

These resolve several failure modes at once.

### MIT-100: Move everything to infrastructure as code

- Failure modes: FM-xxx, FM-yyy, FM-zzz (most of the Misconfig entries)
- Category: Preventative

**Effect**
- Manual changes can no longer introduce a misconfiguration
- Every change is reviewable, traceable and reversible
- Differences between environments disappear

**Implementation**
- Manage every resource in Terraform or CloudFormation
- Deploy through CI/CD
- Check ahead of deployment with static analysis (checkov, tflint)

---

### MIT-101: Adopt chaos engineering (AWS FIS)

- Failure modes: demonstrates many of them empirically
- Category: Preventative (through discovery)

**Effect**
- Unknown failure modes surface
- Mitigations are shown to work
- The operations team gets practice

**Implementation**
1. Design an FIS experiment for each known failure mode (FM-001 onward)
2. Repeat it in a non-production environment
3. Move gradually to production, as game days

**References**
- https://docs.aws.amazon.com/fis/latest/userguide/

---

### MIT-102: Adopt AWS Resilience Hub

- Failure modes: continuous assessment and drift detection
- Category: Preventative (continuous)

**Effect**
- Continuous assessment against the RTO and RPO
- Automatic re-assessment when the configuration changes
- Recommendations for SOPs, alarms and tests

**References**
- https://docs.aws.amazon.com/resilience-hub/

---

## Where to start

| Priority | Low cost | Medium cost | High cost |
|---|---|---|---|
| **HIGH** | 🎯 **Build it now** | ⚡ Short term | 📋 Plan it |
| **MED** | ⚡ Short term | 📋 Plan it | 🤔 Consider |
| **LOW** | 📋 When capacity allows | 🤔 Consider | ❌ Normally not worth it |

Low cost against HIGH priority is where the return is greatest. Start there.
