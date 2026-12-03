# 障害モードマトリクス — <ワークロード名>

全ての特定した障害モードを記録。SEEMS カテゴリ × コンポーネントで構造化。

---

## 凡例

- **FM-ID**: Failure Mode識別子（FM-001から連番）
- **Severity / Occurrence / Detection**: 1〜5で評価（`prioritization-rubric.md` 参照）
- **RPN**: Severity × Occurrence × Detection
- **優先度**: HIGH (≥60) / MED (30-59) / LOW (15-29) / MIN (<15)
- **状態**: New / Mitigated / In Progress / Deferred / Accepted

---

## 障害モード一覧

### コンポーネント: <例: ALB (Application Load Balancer)>

| FM-ID | カテゴリ | 障害モード | 影響 | Sev | Occ | Det | RPN | 優先度 | 状態 | 推奨緩和策 (抜粋) |
|---|---|---|---|---|---|---|---|---|---|---|
| FM-001 | SPOF | <例: ALB ターゲットが単一AZ> | AZ障害時全停止 | 4 | 2 | 1 | 8 | LOW | New | 複数AZサブネット追加 |
| FM-002 | Load | <例: ALB idle timeout 短すぎ> | 長時間処理が切断 | 2 | 3 | 3 | 18 | LOW | New | idle_timeout調整 |

### コンポーネント: <例: ECS Fargate Service>

| FM-ID | カテゴリ | 障害モード | 影響 | Sev | Occ | Det | RPN | 優先度 | 状態 | 推奨緩和策 (抜粋) |
|---|---|---|---|---|---|---|---|---|---|---|
| FM-003 | SPOF | <例: desired_count=1> | タスク異常終了で全停止 | 4 | 3 | 2 | 24 | LOW | New | desired_count ≥ 2 |
| FM-004 | Load | <例: Service Auto Scaling未設定> | ピーク時遅延・エラー | 4 | 4 | 2 | 32 | MED | New | Target Tracking Scaling |

### コンポーネント: <例: RDS MySQL>

| FM-ID | カテゴリ | 障害モード | 影響 | Sev | Occ | Det | RPN | 優先度 | 状態 | 推奨緩和策 (抜粋) |
|---|---|---|---|---|---|---|---|---|---|---|
| FM-005 | SPOF | <例: Single-AZ構成> | AZ障害で長時間停止 | 5 | 2 | 1 | 10 | HIGH* | New | Multi-AZ化 |

*Severityが5のため補正ルールでHIGHに自動昇格

### コンポーネント: <他のコンポーネントを追加>

...

---

## SEEMS分析の抜け漏れチェックリスト

以下の観点で、記録漏れがないか確認：

- [ ] 全ての**クリティカルパス**上のコンポーネントをレビューしたか
- [ ] 全てのコンポーネントに**5カテゴリ全て**を適用したか
- [ ] **外部依存**（SaaS、サードパーティAPI、IdP）の障害を検討したか
- [ ] **人為的運用ミス**のシナリオを含めたか
- [ ] **組合せ障害**（同時発生/連鎖）を考慮したか
- [ ] **非機能的リソース**（証明書、鍵、クォータ）を忘れていないか
- [ ] **データ整合性**に関わる障害（部分書き込み、順序性喪失）を検討したか
- [ ] **観測性の欠如**自体を障害モードとして記録したか（検知できない障害）

---

## 組合せ障害モード

複数の障害が連鎖・同時発生するシナリオを別途記録：

| CM-ID | 構成障害 | 連鎖シナリオ | Sev | Occ | Det | RPN |
|---|---|---|---|---|---|---|
| CM-001 | FM-001 + FM-004 | ピーク時にAZ障害が発生し、残AZが過負荷に | 5 | 1 | 2 | 10 |
| CM-002 | | | | | | |

---

## 要確認事項（IaC/ヒアリングから確定できなかった項目）

| # | 項目 | 誰に確認 | 期限 |
|---|---|---|---|
| 1 | <例: RTO/RPOの正式な合意値> | <SRE Lead> | <YYYY-MM-DD> |
| 2 | <例: 依存先SaaSのSLA> | <Product Manager> | |
| 3 | <例: Auto Scaling履歴> | <Platform Team> | |

---

## このマトリクスの運用

- **次回レビュー時**: 各障害モードの「状態」列を更新。緩和済みは"Mitigated"、対応中は"In Progress"、延期は"Deferred"、受容は"Accepted"
- **新規追加**: 運用中に新たな障害モードを発見したら随時追加（FM-IDは連番）
- **RPN再評価**: 緩和策実装後はRPNを再算出し、before/afterを記録