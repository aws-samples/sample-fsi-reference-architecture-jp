# Case file reference

The case file is YAML (or JSON) with `schema_version: 1`. Start from
`init`, which writes [the template](../assets/case.template.yaml). The
fictional [sample case](../assets/examples/sample-payments.case.yaml) shows
every section filled in.

## Contents

- [Numbers](#numbers)
- [Top level](#top-level)
- [case](#case)
- [evidence](#evidence)
- [components](#components)
- [journeys](#journeys)
- [scenarios](#scenarios)
- [weaknesses](#weaknesses)
- [measures](#measures)
- [YAML pitfalls](#yaml-pitfalls)

## Numbers

Every number is an object with evidence IDs:

```yaml
max_downtime_h: {value: 2, evidence: [E-01]}
frequency_per_year: {low: 0.05, base: 0.1, high: 0.3, evidence: [E-06]}
```

- `value` sets low, base, and high to the same number. Otherwise `base` is
  required, and `low` and `high` default to `base`.
- low <= base <= high, and no negative numbers.
- `evidence` lists one or more IDs from the `evidence` section.
- `note` is allowed for a comment.
- To leave a number out, delete the key or write `null`.

Units: hours for times (`_h`), minutes for data loss (`_min`), and
`case.unit` for money.

## Top level

| Key | Required | Meaning |
|---|---|---|
| `schema_version` | yes | Always 1 |
| `case` | no | Title and calculation settings |
| `evidence` | yes | Sources of the numbers |
| `components`, `journeys`, `scenarios`, `weaknesses`, `measures` | no | See below. Missing sections lower the tier |

Unknown keys are reported as warnings, because a typo would otherwise drop a
number silently.

## case

| Key | Default | Meaning |
|---|---|---|
| `title` | `-` | Name used in the report title |
| `unit` | empty | Currency unit, for example 万円 |
| `horizon_years` | 5 | Years over which one-time costs are spread (C-04) |
| `discount_rate` | 0 | Discount rate for C-04, for example 0.03 |
| `budget_per_year` | none | Annual budget (number with evidence). The best combination must fit within it |

## evidence

| Key | Required | Meaning |
|---|---|---|
| `id` | yes | Unique ID, for example E-01 |
| `kind` | yes | A, B, or C (see [evidence-policy.md](evidence-policy.md)) |
| `source` | yes | Document and page, URL, or command output file |
| `confidence` | no | 確認済み / 推定 / 要確認 (or confirmed / estimated / unconfirmed) |
| `confirmed_by`, `confirmed_at` | for C | Who confirmed the assumption, and when |
| `retrieved_at` | for A | Date the AWS output or page was retrieved (warning if missing) |
| `note` | no | What the source says |

## components

| Key | Required | Meaning |
|---|---|---|
| `id` | yes | Unique ID used in journeys, scenarios, weaknesses, and effects |
| `name` | no | Display name |
| `evidence` | no | Where the component was identified |

## journeys

| Key | Required | Meaning |
|---|---|---|
| `id`, `name` | id | Journey (business service) |
| `critical` | no (false) | true for an important business service. Its tolerance is checked |
| `components` | for L1 | Component IDs the journey needs. Any one stopping stops the journey |
| `max_downtime_h` | for L1 | MAD in hours (number) |
| `max_loss` | for L1, instead of `max_downtime_h` | Tolerance as a cumulative loss amount in `case.unit` (number), when the BIA agreed the tolerance as money. Needs `impact`. The MAD is the time at which the loss reaches it (C-11). With both keys, the stricter MAD is used |
| `max_data_loss_min` | no | Acceptable data loss in minutes (number) |
| `impact.points` | for L2 | Cumulative loss by time: list of `{t_h, value or base/low/high, evidence}`, with `t_h` increasing. The amount is cumulative, so each of `low`, `base`, and `high` must be at least the value of the previous point (an error otherwise). (0, 0) is added automatically |
| `impact.hourly` | for L2 | Loss per hour (number), when there is no curve |
| `impact.one_time` | no | List of `{after_h, amount, label}`: an amount added once the downtime passes `after_h` hours (penalties, for example) |

## scenarios

| Key | Required | Meaning |
|---|---|---|
| `id`, `name` | id | Scenario |
| `type` | no (other) | az, region, data, dependency, deploy, load, or other |
| `severe_but_plausible` | no (false) | true to include it in the tolerance check |
| `overhead_h` | no (0) | Detection and decision time (number) |
| `frequency_per_year` | for L4 | Annual frequency (number). Without it, the script shows break-even frequencies |
| `recovery_h` | for L0 | Map of component ID to current recovery time (number). Write 0 for an unaffected component. In az and region scenarios, missing components are asked about |
| `data_loss_min` | no | Map of component ID to current data loss in minutes (number) |

## weaknesses

| Key | Required | Meaning |
|---|---|---|
| `id` | yes | Unique ID |
| `component` | yes | Component ID |
| `scenario` or `scenario_type` | no | The scenario it applies to, or a scenario type. With neither, it applies to every scenario |
| `category`, `severity`, `summary` | no | For example SINGLE_POINT_OF_FAILURE, HIGH, and a short description |
| `ref` | no | External reference, such as a Resilience Hub findingId |
| `evidence` | yes | Evidence IDs |

## measures

| Key | Required | Meaning |
|---|---|---|
| `id`, `name` | id | Measure |
| `addresses` | no | Weakness IDs the measure fixes |
| `effects` | for L3 | List of `{scenario, component, recovery_h, data_loss_min, overhead_h, journeys}` with the values after the measure. `journeys` (journey IDs) limits the shorter `overhead_h` to those journeys; without it, `overhead_h` applies to every journey in the scenario. `component` is required for `recovery_h` and `data_loss_min`, and the scenario must have a current value for that component in `recovery_h` (or `data_loss_min`); otherwise the effect is not counted and validate warns |
| `cost.one_time` | no | One-time cost (number), spread over `horizon_years` |
| `cost.annual_infra`, `cost.annual_ops` | no | Annual costs (numbers). Missing parts count as 0 with a warning |
| `mandatory`, `mandatory_reason` | no | true if required by regulation or policy; the reason is then required |
| `excludes` | no | Measure IDs that cannot be combined with it |
| `requires` | no | Measure IDs it depends on |

## YAML pitfalls

- A value that contains `: ` (colon and space) cannot be read. Use the
  full-width colon (：) or put the value in double quotes.
- Indent with spaces, not tabs. Do not write the same key twice.
- Anchors, aliases, and tags (`&`, `*`, `!!`) are rejected on purpose.
- Values such as `yes`, `no`, `true`, and `false` are read as booleans only
  in `critical`, `severe_but_plausible`, and `mandatory`.
