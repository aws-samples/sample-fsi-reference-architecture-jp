# Target scores — the second series on the radar chart

The radar chart draws two polygons: the score the workload has now, and the
target it should reach. This file is the detailed companion to Step 6 of
`SKILL.md` for the target series.

**The derivation is code, not prose.** `calculate_targets()` in
`scripts/generate_radar_chart.py` computes it from the `tier` and `nfr` fields
that `compute_score.py` copies into `scores.json`. The tables below describe
what that function does. **Where a table and the function disagree, the
function is right** — report the difference rather than hand-editing a target
into the chart.

Two rules that are easy to get wrong:

- **A target is set once, at the first assessment, and then held.** When a
  score reaches its target, that axis is met; do not raise the target so that a
  gap reappears. A moving target makes the trend unreadable.
- **Targets are deduced from what the workload needs, not from where it is.**
  There is no "current + 1". A tier 1 payment path targets 5 whether it scores
  1 or 4 today.

## Step A: Establish the criticality tier

Ask the customer which row applies. Where they cannot say, infer it from RTO,
RPO and the availability SLA.

| Tier | Meaning | RTO | RPO | SLA | Typical workloads |
|---|---|---|---|---|---|
| **1** Mission critical | An outage is an immediate business loss | < 5 min | < 1 min | ≥ 99.99% | Payments, core banking, authentication |
| **2** Business critical | An outage seriously disrupts operations | < 30 min | < 15 min | ≥ 99.9% | E-commerce, CRM, external APIs |
| **3** Business operational | An outage is inconvenient; work continues | < 4 h | < 1 h | ≥ 99.5% | Internal tools, batch, admin consoles |
| **4** Non-critical | An outage has minor impact | < 24 h | < 24 h | ≥ 99% | Development, PoC, test environments |

Write the tier into `assessment.json` as `"tier": 2`. When it is absent the
chart falls back to tier 2, which shows the customer a target they never agreed
to — so fill it in.

## Step B: Take the base target from the tier

| Tier | R | C | T | Cor | F | Rec |
|---|---|---|---|---|---|---|
| **1** | 5 | 5 | 5 | 5 | 5 | 5 |
| **2** | 4 | 4 | 4 | 4 | 4 | 4 |
| **3** | 3 | 3 | 3 | 3 | 3 | 3 |
| **4** | 2 | 2 | 2 | 2 | 2 | 2 |

## Step C: Raise individual axes from the NFRs

Each rule below raises the axes it names by one, to a maximum of 5.

| Condition in `nfr` | Axes | Why |
|---|---|---|
| `rto_minutes` ≤ half the tier standard | R, F, Rec | Recovering that fast needs automated failover, a contained blast radius, and detection and procedures that work |
| `rpo_minutes` ≤ half the tier standard | R, Cor | Avoiding data loss needs redundancy and deployment safety |
| `traffic_spike: true` | C | Absorbing a burst needs a scaling design |
| `external_deps` ≥ 3 | F, T | Several dependencies need isolation and fallbacks |
| `regulation` set to anything other than `none`, `なし` or empty | Cor, R, Rec | An audit expects configuration management, redundancy and exercise records |

The tier standards are the RTO and RPO columns of Step A in minutes — RTO
5/30/240/1440, RPO 1/15/60/1440.

**An axis rises by at most one, however many rules name it.** The rules set a
flag per axis rather than adding up. A tier 2 workload with a tight RTO, a tight
RPO and a regulation reaches R = 5, not R = 7 clamped.

`sla_percent` is recorded in `nfr` for the report. It takes no part in the
derivation, because the tier already carries it.

A latency SLO tighter than the tier warrants would justify raising T. This skill
does not define what "tighter than the tier warrants" means, and putting an
undefined threshold into an automatic calculation leaves the number with no
basis. Treat that judgement as an explicit target in Step D.

## Step D: Sanity-check, then override where needed

- Where a target is more than three points above the current score, split it
  into a short-term target (3 months) and a long-term one (12 months). Present
  both; a single unreachable number gets ignored.
- Where the customer states a target of their own, write it into
  `assessment.json` as `"targets": {"R": 5, "T": 5}`. **Only the axes you name
  are overridden**; the rest keep the Step B and Step C derivation. This is also
  where judgements that the formula does not carry — the latency SLO above —
  belong.

## Worked example

```
Workload: e-commerce cart (tier 2)
NFRs: RTO < 15 min (half the tier 2 standard of 30), sale-day spike of 10x

Base target (tier 2):  R:4  C:4  T:4  Cor:4  F:4  Rec:4
Adjustments:
  RTO ≤ 15 min  ->  R +1, F +1, Rec +1
  traffic spike ->  C +1

Final target:          R:5  C:5  T:4  Cor:4  F:5  Rec:5
```

Five is a demanding target on four axes. Present R:4 C:4 T:4 Cor:4 F:4 Rec:4 as
the 3-month target and the row above as the 12-month one.

## Asking the customer

Five questions settle the target. Ask them together, and give the customer the
answer format alongside the question — a wall of open questions comes back
empty. Ask in the language the customer is using; the Japanese form below is
ready to paste, and the report templates in `output-templates/` show the
register the rest of the deliverables use.

1. **Criticality tier** — 1 / 2 / 3 / 4 / don't know. (1 = payments and core
   banking, 2 = e-commerce and external APIs, 3 = internal tools, 4 = dev)
2. **Target RTO / RPO / SLA** — minutes, minutes, per cent, or "don't know"
3. **Traffic profile** — steady / spiky / seasonal, with the peak multiple if
   there is one
4. **External dependencies** — few (0–2) or many (3+), and which ones
5. **Regulatory requirement** — FISC / PCI-DSS / SOC 2 / other / none

```
ターゲットスコアを決定するため、以下の5点を教えてください。
わからない項目は「不明」で構いません（業務影響から推定します）。

1) 重要度ティア: [Tier 1 / Tier 2 / Tier 3 / Tier 4 / 不明]
   (Tier 1=決済・勘定系, Tier 2=ECサイト・社外API, Tier 3=社内ツール, Tier 4=開発環境)

2) 目標RTO/RPO/SLA:
   - RTO（許容停止時間）: [  分 / 不明]
   - RPO（許容データ損失）: [  分 / 不明]
   - SLA: [  % / 不明]

3) トラフィック特性: [定常的 / スパイクあり / 季節変動あり]
   (スパイクの場合、通常比の倍率があれば記載: 例「セール時10倍」)

4) 外部依存: [少ない(0〜2個) / 多い(3個以上)]
   (主な依存先があれば記載: 例「Stripe決済API, Auth0」)

5) 規制要件: [FISC / PCI-DSS / SOC2 / その他(     ) / なし]

回答はカンマ区切りでも構いません。例:
Tier 2, RTO 15分, RPO 15分, SLA 99.9%, スパイクあり(セール時10倍),
外部依存3個(Stripe,Auth0,SendGrid), FISC
```

Once the answers are in, write `tier` and `nfr` into `assessment.json` and let
the chart derive the targets. Then show the customer how the numbers were
reached, so that a 5 does not arrive unexplained:

```
Target scores
  Base (tier 2):   R:4  C:4  T:4  Cor:4  F:4  Rec:4
  Adjustments:
    RTO < 15 min (half the tier standard)  ->  R +1, F +1, Rec +1
    Traffic spike                          ->  C +1
  Final:           R:5  C:5  T:4  Cor:4  F:5  Rec:5
```
