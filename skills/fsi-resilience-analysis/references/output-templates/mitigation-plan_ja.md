# 緩和計画 — <ワークロード名>

`failure-mode-matrix.md` で特定した障害モードごとに、具体的な緩和策を記述。

---

## 記述フォーマット

各緩和策は以下のブロックで記述する。

```
### MIT-XXX: <タイトル>
- 対応する障害モード: FM-NNN
- 優先度: HIGH / MED / LOW
- カテゴリ: Preventative / Corrective / Both
- 実装コスト: Low / Medium / High
- 期待RPN低減: before XX → after YY

**現状**
<何が問題か>

**緩和策**
<具体的な実装>

**AWS サービス / 機能**
<使用するサービス>

**実装手順（概要）**
1. ...
2. ...
3. ...

**トレードオフ / リスク**
- <コスト増、運用負荷、新たな複雑性など>

**検証方法**
- <どうやって効果を確認するか>

**関連リンク**
- <ドキュメントURL>
```

---

## HIGH 優先度

### MIT-001: RDS Multi-AZ化

- 対応する障害モード: FM-005
- 優先度: HIGH
- カテゴリ: Preventative
- 実装コスト: Low
- 期待RPN低減: before 10 (Sev5補正でHIGH) → after 2

**現状**
RDS MySQLが Single-AZ 構成。AZ障害時は長時間停止、手動リストアが必要。

**緩和策**
Multi-AZ Deployment を有効化。スタンバイレプリカを別AZに配置し、自動フェイルオーバーを有効化。

**AWS サービス / 機能**
- Amazon RDS Multi-AZ

**実装手順（概要）**
1. RDS メンテナンスウィンドウを確認
2. Terraformで `multi_az = true` に変更
3. `terraform plan` で影響確認（ダウンタイム数分が発生）
4. 非ピーク時間帯に適用
5. CloudWatchで "Multi-AZ" メトリクスを確認
6. フェイルオーバーテストを実施（手動再起動）

**トレードオフ / リスク**
- コスト約2倍（スタンバイ分）
- 書き込みレイテンシが微増（同期レプリケーション）

**検証方法**
- RDS コンソールで Multi-AZ ステータス確認
- Fault Injection Service でフェイルオーバーテスト
- フェイルオーバー時間の実測（通常60〜120秒）

**関連リンク**
- https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Concepts.MultiAZ.html

---

### MIT-002: <次のHIGH優先度施策>

...

---

## MEDIUM 優先度

### MIT-010: ECS Service Auto Scaling導入

- 対応する障害モード: FM-004
- 優先度: MED
- カテゴリ: Corrective
- 実装コスト: Low
- 期待RPN低減: before 32 → after 8

**現状**
ECS Service が固定タスク数で運用。ピーク時に遅延とスロットリングが発生。

**緩和策**
Application Auto Scaling の Target Tracking Scaling Policy を追加。CPUまたはALBRequestCountPerTargetをターゲットに。

**AWS サービス / 機能**
- Application Auto Scaling
- CloudWatch Metrics

**実装手順（概要）**
1. Scalable Target を登録 (`aws_appautoscaling_target`)
2. Target Tracking Policy を作成 (`aws_appautoscaling_policy`)
   - TargetValue: 70% (CPU) または 1000 req/min (ALBRequestCountPerTarget)
3. Min/Max capacity を業務要件から設定
4. スケーリング履歴をCloudWatchで監視
5. 負荷試験でスケール挙動を検証

**トレードオフ / リスク**
- スケールアウトに2〜3分かかる（Target Tracking）、急峻スパイクには弱い
- 過剰スケールを防ぐためmax設定が重要
- スケールイン時のコネクション切断に注意（ターゲットの `deregistration_delay` 調整）

**検証方法**
- 負荷試験で自動的にスケールアウトすることを確認
- スケールアウト後のレイテンシP99改善を確認
- スケールインで安全にタスク終了することを確認

**関連リンク**
- https://docs.aws.amazon.com/AmazonECS/latest/developerguide/service-auto-scaling.html

---

### MIT-011: <次のMED優先度施策>

...

---

## LOW / MINIMAL 優先度

（バックログに登録。余力と状況次第で対応）

### MIT-050: <Low優先度施策>

- 対応する障害モード: FM-002
- 優先度: LOW
- カテゴリ: ...

---

## 横断的施策（複数の障害モードをまとめて緩和）

以下の施策は複数のFMを一度に解決する効果がある：

### MIT-100: Infrastructure as Code 化

- 対応する障害モード: FM-xxx, FM-yyy, FM-zzz（多数の Misconfig 系）
- カテゴリ: Preventative

**効果**
- 手動変更による誤設定を防止
- 変更履歴の追跡、レビュー、ロールバックが可能
- 環境間の差分を排除

**実装**
- Terraform または CloudFormation で全リソースを管理
- CI/CDで自動デプロイ
- 静的解析（checkov、tflint）で事前検証

---

### MIT-101: カオスエンジニアリング導入（AWS FIS）

- 対応する障害モード: 多くのFMを実証的に検証
- カテゴリ: Preventative（発見的）

**効果**
- 未知の障害モードの発見
- 緩和策の実効性検証
- 運用チームの訓練

**実装**
1. 既知の障害モード（FM-001〜）に対応するFIS Experimentを設計
2. 非本番環境で反復実施
3. 徐々に本番環境での実施へ（ゲームデイ）

**関連リンク**
- https://docs.aws.amazon.com/fis/latest/userguide/

---

### MIT-102: AWS Resilience Hub 導入

- 対応する障害モード: 継続的な評価とドリフト検知
- カテゴリ: Preventative（継続）

**効果**
- RTO/RPOに対する継続評価
- 構成変更時の自動再評価
- SOP、アラーム、テストの推奨事項取得

**関連リンク**
- https://docs.aws.amazon.com/resilience-hub/

---

## 実装優先順位マトリクス

| 優先度 | Low コスト | Medium コスト | High コスト |
|---|---|---|---|
| **HIGH** | 🎯 **即実装** | ⚡ 短期実装 | 📋 計画実装 |
| **MED** | ⚡ 短期実装 | 📋 計画実装 | 🤔 要検討 |
| **LOW** | 📋 余力で実装 | 🤔 要検討 | ❌ 原則不要 |

Low コスト × HIGH 優先度の施策から着手するのが費用対効果的に最適。