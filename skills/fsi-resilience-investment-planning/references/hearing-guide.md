# Hearing guide (when there is no BIA or Resilience Hub)

Use this guide when the customer has no BIA report, does not use Resilience
Hub, or has only part of the inputs. Every question offers choices, plus
"その他（自由記入）" and "わからない", so that people who are unsure can still
answer, and people who know more can write the details.

## What a hearing can and cannot do

A hearing collects values. It does not reproduce the work that makes those
values reliable:

| | What it does | A hearing alone gives |
|---|---|---|
| BIA | Business, technology, and management agree the tolerance and its reasons on the same material, and examine non-financial impact in depth | One or two people's answers: an assumption, not an agreement |
| Resilience Hub | Discovers the actual resources and dependencies (including unknown ones), assesses failure modes against Well-Architected and the resilience analysis framework, and proves recovery with tests | Only the weaknesses the people asked already know, and recovery times that are still estimates |

So use the hearing for three things only:

1. **Find documents that already exist.** Many financial institutions have
   recovery time objectives in their BCP even without a BIA (S-05 p.16),
   and incident records, runbooks, and drill records. These become evidence
   of kind B, not assumptions.
2. **Make a provisional view.** The report marks itself as a provisional
   view when the tolerance of a critical journey, or most of the current
   recovery times, rest on assumptions. Present it as a view towards a
   decision, never as an investment decision.
3. **Narrow down the next steps.** The report's "next steps to confirm the
   decision" lists the inputs that can change the conclusion and the step
   that confirms each one (a BIA for the tolerance, a test for a recovery
   time, a risk assessment for a frequency, a Resilience Hub assessment for
   unknown weaknesses). This is faster than running every step for every
   journey.

When the customer has no BIA, recommend a BIA for the critical journeys
first (S-05, S-07), and offer the hearing as the way to prepare for it.

The choices are taken from public documents (S-xx, see
[sources.md](sources.md)). Where no document defines the choices, the table
says so and the values are this skill's convention, which the customer must
confirm.

## Contents

- [What a hearing can and cannot do](#what-a-hearing-can-and-cannot-do)
- [How to ask](#how-to-ask)
- [How to record the answers](#how-to-record-the-answers)
- [H0 What exists](#h0-what-exists)
- [H1 Journeys and criticality](#h1-journeys-and-criticality)
- [H2 Tolerance](#h2-tolerance)
- [H3 Impact over time](#h3-impact-over-time)
- [H4 Data loss](#h4-data-loss)
- [H5 Components](#h5-components)
- [H6 Scenarios](#h6-scenarios)
- [H7 Current recovery](#h7-current-recovery)
- [H8 Frequency](#h8-frequency)
- [H9 Measures and costs](#h9-measures-and-costs)
- [H10 Decision settings](#h10-decision-settings)

## How to ask

1. Start with H0. Skip the blocks whose inputs already exist in documents;
   read those documents instead (see [input-guide.md](input-guide.md)).
2. Ask one block at a time, in order. After each block, update the case file
   and run `validate`. The tier reached tells you which block to ask next.
3. Show each question as a numbered list of the choices in the table, then
   always add the last two lines:
   - `その他（自由記入）`: the customer writes the value or the situation.
   - `わからない`: nothing is recorded, and the question goes to the open
     items.
4. Where several choices can apply, say 「複数選べます」.
5. Ask the customer's role (for example 事業部門の責任者, 運用チーム) once per
   block. It goes into `confirmed_by`.
6. Do not suggest an answer, and do not fill in "わからない" with a typical
   value. The ranges in the choices are for the customer to choose from.
7. Keep customer data local (see [evidence-policy.md](evidence-policy.md)).

Example of a question shown to the customer:

```text
H2-1 この業務の許容限界は、どの形で決めるのが近いですか。（複数選べます）
  1. 時間（何時間までなら止まってよいか）
  2. 金額（累積の損失がいくらまでなら耐えられるか）
  3. 件数や人数（影響を受ける取引件数・取引額・利用者数・苦情件数）
  4. 外部の期限（監督当局への報告、契約上の SLA、締めの時刻）
  5. その他（自由記入）
  6. わからない
```

## How to record the answers

| Answer | Evidence | Confidence |
|---|---|---|
| Read from a customer document during the hearing | Kind B, `source` = document and page | 確認済み if stated, 推定 if read or inferred |
| A choice or a free answer given in the hearing | Kind C, `confirmed_by` = role, `confirmed_at` = date, `note` = the question ID and the answer in the customer's words | (assumption) |
| A measured value (test, incident record) mentioned in the hearing | Kind B with the record as `source`, or C if the record cannot be shown | 確認済み for B |
| わからない | None. Leave the number out | - |

- When a choice is a range, write its `low` and `high`, and the `base` given
  in the table. Copy the values from the table; do not calculate new ones.
- When the customer gives a single number, use `value`.
- Write the question ID (for example H2-2) in the evidence note, so that the
  report can be traced back to the hearing.
- Tell the customer that hearing answers are assumptions until a document,
  a test, or a decision of the responsible person confirms them.

## H0 What exists

| ID | Question | Choices | Next |
|---|---|---|---|
| H0-1 | 「次の資料のうち、お手元にあるものはどれですか。」（複数選べます） | 1. BIA（事業影響度分析）の報告書 2. BCP（業務継続計画）・コンティンジェンシープラン 3. AWS Resilience Hub の評価結果 4. 構成図、または IaC（CloudFormation・Terraform など） 5. 障害の記録・ポストモーテム 6. DR 訓練・障害注入テスト（AWS FIS、ゲームデイ）の記録 7. 対策の見積り（見積書、AWS Pricing Calculator） 8. リスク評価（シナリオと発生可能性） | Read 1 and 2 for H1 to H4, 3 and 4 for H5, 5 and 6 for H7 and H8, 7 for H9, 8 for H6 and H8. Ask the rest |

## H1 Journeys and criticality

Sources: S-05 p.13 (definition of critical operations and the factors to
consider), S-01 (criticality tiers), S-07 (objectives per user journey).

| ID | Question | Choices | Case file |
|---|---|---|---|
| H1-1 | 「今回の対象にする業務（お客様が使うサービス）はどれですか。」（複数選べます） | 1. 送金・振込の受付 2. 現金の払出（ATM・窓口） 3. 口座・残高の照会 4. 大口・銀行間の決済 5. 融資の申込・実行 6. 証券の発注・約定 7. カード決済の承認 8. 保険金・給付金の請求 9. ログイン・本人認証 | One `journeys[]` per choice. Choices 1, 2, and 4 are examples of critical operations in S-05 p.13 |
| H1-2 | 「その業務は、どこからどこまでですか。」 | 1. お客様の操作の開始から完了まで（例: ログインから送金完了） 2. 受付だけ（処理は後で行う） 3. 処理だけ（受付は別の仕組み） | Evidence note (scope) |
| H1-3 | 「止まったときの影響の大きさを決める要素はどれですか。」（複数選べます） | 1. 金融システム（他の金融機関・決済の仕組み）への影響 2. 利用者数・利用頻度が多い 3. 市場シェアが高い 4. 自社の収益への影響 5. 市場での信認への影響 6. 他の金融機関や別の手段で代わりがきかない | `critical: true` when the customer says the journey is a critical operation. These factors are listed in S-05 p.13 |
| H1-4 | 「この業務の重要度は、社内の区分ではどれに当たりますか。」 | 1. 最重要（critical） 2. 高（high） 3. 中（medium） 4. 低（low） 5. 社内の区分を使う（自由記入） | `critical: true` for 1, or as the customer decides. The four tiers are the example in S-01 |

## H2 Tolerance

Sources: S-05 p.16 (tolerance may be set as time, or as the range of
disruption, the number of transactions, transaction amounts, or numbers of
users, for example complaints; payment and cash operations often target 4
hours to the same day; the supervisory guideline expects especially
important settlement functions to resume within the day), S-09 (reference
RTO values of 1 hour, 4 hours, and 2 days by criticality), S-01 (objectives
can tighten in peak periods).

| ID | Question | Choices | Case file |
|---|---|---|---|
| H2-1 | 「この業務の許容限界は、どの形で決めるのが近いですか。」（複数選べます） | 1. 時間 2. 金額（累積の損失） 3. 件数や人数（取引件数・取引額・利用者数・苦情件数） 4. 外部の期限（監督当局への報告、契約上の SLA、締めの時刻） | Go to H2-2, H2-3, H2-4, or H2-5 |
| H2-2 | 「何時間まで止まっても耐えられますか。」 | 1. 1 時間以内 2. 4 時間以内 3. 当日中（その日の業務の終了まで） 4. 24 時間 5. 2 日（48 時間） 6. 3 日（72 時間） 7. 1 週間 | `max_downtime_h`: 1, 4, 24, 48, 72, or 168. For 3, ask 「業務が終わる時刻は何時ですか。止まり始める時刻が最も遅い場合、何時間残りますか」 and record the hours the customer gives |
| H2-3 | 「累積の損失が、いくらまでなら耐えられますか。その金額は何に基づきますか。」 | Amount: free entry. Basis: 1. 年間の利益や予算に対する割合 2. 過去の障害での実損 3. 経営の判断（リスクアペタイト） | `max_loss` (needs H3). Record the basis in the note |
| H2-4 | 「その件数・人数に達するのは、止まってから何時間後ですか。」 | 1. 1 時間以内 2. 4 時間以内 3. 当日中 4. 24 時間 5. 3 日 | `max_downtime_h` with the hours of the choice. Record the count and the metric in the note. Do not convert counts to hours yourself |
| H2-5 | 「どの期限が、許容限界より短くなりますか。」（複数選べます） | 1. 監督当局への報告の期限 2. 契約上の SLA・違約条項 3. 他の金融機関・決済の仕組みとの締めの時刻 4. 社内規程の復旧目標 | `max_downtime_h` = the shortest deadline in hours the customer gives |
| H2-6 | 「許容限界は、どのタイミングで止まった前提ですか。」 | 1. 最も影響が大きい時間帯（月末、給与日、ピーク時など） 2. ふだんの時間帯 3. わからない（最も影響が大きい時間帯として扱います） | Evidence note. Choice 1 is the safe side. If peak and normal differ a lot, make the peak a separate journey or scenario (S-01) |

## H3 Impact over time

Sources: S-04 (a BIA documents the impact over time, from the financial,
reputation, operational, customer, and legal or regulatory standpoints),
S-01 (impact rarely grows in a straight line with downtime).

| ID | Question | Choices | Case file |
|---|---|---|---|
| H3-1 | 「止まったときに、どの影響がありますか。」（複数選べます） | 1. 財務（売上・手数料の逸失、返金、補償） 2. 評判（信頼の低下、報道、SNS） 3. 業務（手作業での対応、残業、委託先への支払い） 4. お客様（取引ができない、生活への支障） 5. 法令・規制・契約（報告義務、違約金、行政対応） | Financial items go into H3-3 and H3-4. For the others, ask whether an amount and a time can be agreed (H3-4); if not, record them in the note and consider H2-5 or a mandatory measure (H10-4) |
| H3-2 | 「損失の金額は、何から見積もりますか。」 | 1. 時間あたりの手数料収入・取扱高 2. 時間あたりの売上 3. 過去の障害での実損 4. 補償・違約金の規定 5. 社内の試算 | Evidence source. Choice 3 or 4 is the strongest basis |
| H3-3 | 「止まってから、次の時点で、損失は累計でいくらになりますか。」 | Time points: 1 時間, 3 時間, 6 時間, 12 時間, 24 時間, 48 時間, 72 時間. Amount: free entry, or a range (「1,000〜2,000万円」) | `impact.points` with `t_h` and `value` (or `low`, `base`, `high` for a range; ask for the most likely value as `base`). If only a loss per hour is known, `impact.hourly` |
| H3-4 | 「止まった時間が一定を超えると、一度に発生する費用はありますか。」（複数選べます） | 1. 契約上の違約金・SLA の返金 2. お客様への補償 3. 監督当局への報告と、その対応の費用 4. お客様の解約（解約数 × 年間の取引額） 5. 認証・許認可・入札資格への影響 | `impact.one_time` with `after_h` and `amount`, only when both are given. For 5 without an amount, use H2-5 or H10-4 |

## H4 Data loss

Sources: S-01 (RPO is the time between the last recoverable data point and
the failure; derived data follows the RPO of its source), S-02 (backup and
restore gives hours, pilot light minutes, warm standby seconds), S-09
(reference RPO values of 15 minutes, 1 hour, and 1 day by criticality).

| ID | Question | Choices | Case file |
|---|---|---|---|
| H4-1 | 「障害の直前のどれくらいの間のデータまでなら、失っても業務を続けられますか。」 | 1. 失えない（0） 2. 数秒 3. 1 分 4. 15 分 5. 1 時間 6. 4 時間 7. 24 時間 | `max_data_loss_min`: 0, 1, 15, 60, 240, or 1440 for choices 1 and 3 to 7. For 2, ask the number of seconds and write it in minutes (for example 10 秒 = 0.17) |
| H4-2 | 「失ったデータを、ほかから作り直せますか。」 | 1. 作り直せる（他のシステム・取引先・帳票に記録がある） 2. 一部だけ作り直せる 3. 作り直せない | Evidence note. With 1 or 2, ask how long the rebuild takes; that time can be part of `recovery_h` |

## H5 Components

Sources: S-10 (analyze each component that supports the user journey),
S-08 (the customer designs the application for AZ and Region failures),
S-06 (Resilience Hub models user journeys and the services under them).

| ID | Question | Choices | Case file |
|---|---|---|---|
| H5-1 | 「この業務を動かすのに、どの部品が要りますか。」（複数選べます） | 1. 入口（DNS、CDN、WAF） 2. ロードバランサー 3. アプリケーション（EC2、ECS、EKS、Lambda） 4. データベース（RDS、Aurora、DynamoDB） 5. キャッシュ（ElastiCache） 6. キュー・メッセージング（SQS、SNS、Kinesis） 7. ファイル・オブジェクト（S3、EFS） 8. 認証（Cognito、社内の IdP） 9. 外部のサービス（決済代行、勘定系、他社の API） 10. オンプレミスとの接続（Direct Connect、VPN） | One `components[]` per choice that the journey needs; list them in `journeys[].components`. A diagram or IaC read by you is kind B 推定 |
| H5-2 | 「その部品は、どこに置いていますか。」（部品ごと） | 1. 1 つの AZ だけ 2. 複数の AZ 3. 複数のリージョン 4. オンプレミス・外部 | Weaknesses: 1 is a single point of failure for the AZ scenario, and 1 or 2 for the Region scenario (input guide, "Weaknesses without Resilience Hub") |

## H6 Scenarios

Sources: S-06 (Resilience Hub's recommended tests: AZ impairment, Region
impairment, dependency failure), S-10 (failure categories: single points of
failure, excessive load, excessive latency, misconfiguration and bugs, shared
fate), S-04 (risk factors for IT: loss of connectivity, hardware failure,
lost or corrupted data, application failure, cyber threats), S-05 p.14
(hazards in a BCP, including natural disasters, system failures, and cyber
attacks) and p.27 (extreme but plausible scenarios).

| ID | Question | Choices | Case file |
|---|---|---|---|
| H6-1 | 「次のうち、起こったら困る止まり方はどれですか。」（複数選べます） | 1. 1 つの AZ（データセンター群）が使えない 2. リージョン全体が使えない（広域災害を含む） 3. データの破損・誤削除・ランサムウェア 4. 依存先（外部サービス、勘定系、認証）が止まる・遅くなる 5. 誤った変更・デプロイ・設定 6. アクセスの急増・過負荷 | `scenarios[].type`: az, region, data, dependency, deploy, load. One scenario per choice |
| H6-2 | 「そのうち、極端だが起こり得ると考え、耐えられるようにしておくべきものはどれですか。」（複数選べます） | The choices selected in H6-1 | `severe_but_plausible: true` |

## H7 Current recovery

Sources: S-01 (the RTO includes the time until recovery starts), S-02
(prefer a failover that a person starts with automated steps), S-03 (a
recovery time is a design value until a test confirms it).

Ask H7-1 to H7-3 per scenario selected in H6-2, and H7-4 to H7-6 per
component of H5-1.

| ID | Question | Choices | Case file |
|---|---|---|---|
| H7-1 | 「その止まり方に、どうやって気付きますか。」 | 1. 監視で自動に検知する 2. お客様・営業店からの連絡で気付く 3. 決まっていない | Evidence note for `overhead_h` |
| H7-2 | 「復旧を始めると決めるのは誰ですか。」 | 1. 仕組みが自動で始める 2. 当番の担当者が判断する 3. 責任者の承認が要る 4. 決まっていない | Evidence note for `overhead_h` |
| H7-3 | 「止まり始めてから、復旧を始めるまでに、どれくらいかかりますか。」 | Time band (table below) | `overhead_h` |
| H7-4 | 「その止まり方のとき、この部品はどう戻りますか。」 | 1. 影響を受けない 2. 自動で切り替わる（Multi-AZ など） 3. 手順書に沿って人が切り替える 4. 作り直す・バックアップから戻す 5. 戻す方法が決まっていない | 1: `recovery_h` 0. 5: ask H7-5 anyway, and record a weakness |
| H7-5 | 「復旧を始めてから、この部品が使えるようになるまで、どれくらいかかりますか。前の部品の復旧を待つ時間も含めてください。」 | Time band (table below) | `recovery_h` |
| H7-6 | 「その時間は、何に基づきますか。」 | 1. 訓練・テストで測った 2. 実際の障害で測った 3. 手順書・設計書の見込み 4. 担当者の感覚 | 1 and 2: kind B 確認済み if the record can be shown. 3: B 推定. 4: C |

Time bands for H7-3 and H7-5. No public document defines these bands; they
are this skill's convention. `base` is the upper end of the band, so that the
tolerance check does not look better than reality; the conservative view
still uses `low`.

| Choice | low | base | high |
|---|---|---|---|
| 1. 数分（10 分以内） | 0 | 0.17 | 0.17 |
| 2. 30 分以内 | 0.17 | 0.5 | 0.5 |
| 3. 1 時間以内 | 0.5 | 1 | 1 |
| 4. 4 時間以内 | 1 | 4 | 4 |
| 5. 1 日以内 | 4 | 24 | 24 |
| 6. 数日（3 日以内） | 24 | 72 | 72 |

If the customer gives a number, use it as `value` instead.

## H8 Frequency

Sources: S-11 (risk per type of disaster as likelihood per year × consequences), S-12 (recovery objectives set together with the probability of disruption).

| ID | Question | Choices | Case file |
|---|---|---|---|
| H8-1 | 「その止まり方は、どれくらいの頻度で起こり得ると見ていますか。」（シナリオごと） | Frequency band (table below) | `frequency_per_year` |
| H8-2 | 「その頻度は、何に基づきますか。」 | 1. 自社の障害の記録（過去 N 年で M 回） 2. リスク管理部門のシナリオ分析 3. 業界・公表されている障害の情報 4. 担当者の感覚 | 1: kind B with the record; write N and M in the note and ask the customer which band they fall in. 2: B. 3 and 4: C |

Frequency bands. No public document defines these bands; they are this
skill's convention, and the customer must confirm the band. If no one can
answer, leave the frequency out: the report then shows the break-even
frequency of each measure instead (L3).

| Choice | low | base | high |
|---|---|---|---|
| 1. 毎年起こり得る | 0.5 | 1 | 2 |
| 2. 2〜5 年に 1 回 | 0.2 | 0.3 | 0.5 |
| 3. 5〜10 年に 1 回 | 0.1 | 0.15 | 0.2 |
| 4. 10〜30 年に 1 回 | 0.033 | 0.05 | 0.1 |
| 5. 30 年に 1 回より少ない | 0.01 | 0.02 | 0.033 |

## H9 Measures and costs

Sources: S-02 (the four DR strategies and their typical RTO and RPO; choose
the least costly one that meets both), S-04 (AWS Pricing Calculator and AWS
Cost Explorer as cost sources), S-03 (test the result).

If the customer has no measure candidates, use the report's target RTO and
RPO upper bounds (C-06, C-07) and
[dr-strategy-reference.md](dr-strategy-reference.md) to propose candidates,
labeled as the AI's judgment. Then ask:

| ID | Question | Choices | Case file |
|---|---|---|---|
| H9-1 | 「検討している対策はどれですか。」（複数選べます） | 1. 部品を複数の AZ に置く 2. バックアップを別のリージョンに置き、戻す手順を作る（バックアップと復元） 3. 別のリージョンにデータを複製し、アプリは止めておく（パイロットライト） 4. 別のリージョンに小さく動かしておく（ウォームスタンバイ） 5. 複数のリージョンで同時に動かす（マルチサイト アクティブ/アクティブ） 6. 監視と自動の検知を足す 7. 手順書を整え、訓練する | One `measures[]` per choice. Alternatives for the same component use `excludes` |
| H9-2 | 「その対策のあと、この部品は何時間で戻る見込みですか。データはどれくらい失いますか。」 | Time band (H7) and data-loss choices (H4-1) | `effects` with `recovery_h` and `data_loss_min`. Kind B 推定 (design) or A 推定 (strategy range from S-02) until tested |
| H9-3 | 「費用は、何から見積もりますか。」 | 1. 見積書 2. AWS Pricing Calculator 3. 今の AWS の利用料（AWS Cost Explorer）からの見込み 4. 社内の人件費単価 | 1 and 4: kind B. 2 and 3: kind A with `retrieved_at` |
| H9-4 | 「費用はいくらですか。」 | Free entry for each part: 導入費（一度だけ）、AWS などの年額、運用の人件費の年額 | `cost.one_time`, `cost.annual_infra`, `cost.annual_ops`. Without a cost, the measure is 判断できない |

## H10 Decision settings

| ID | Question | Choices | Case file |
|---|---|---|---|
| H10-1 | 「導入費を何年で回収する前提で比べますか。」 | 1. 3 年 2. 5 年 3. 7 年 | `horizon_years`. Use the company's rule for investment evaluation; ask the finance or planning department. No public document is cited for this choice |
| H10-2 | 「将来の費用と効果を、割り引いて比べますか。」 | 1. 割り引かない（0） 2. 社内の基準の率を使う（自由記入） | `discount_rate` |
| H10-3 | 「年間の予算の上限はありますか。」 | 1. ない 2. ある（金額を自由記入） | `budget_per_year` |
| H10-4 | 「費用対効果にかかわらず、必ず行う対策はありますか。」（複数選べます） | 1. 監督指針・法令で求められている 2. FISC 安全対策基準など業界の基準で求められている 3. 社内規程で決まっている 4. 契約で約束している | `mandatory: true` and `mandatory_reason` (the rule and the clause). This skill does not judge compliance; it records the customer's decision |
