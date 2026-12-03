# 緩和策パターンカタログ

AWS公式「Common mitigation strategies」と Amazon Builders' Library の蓄積知見をベースに、RAFで頻出する緩和策パターンを整理。

参照: https://docs.aws.amazon.com/prescriptive-guidance/latest/resilience-analysis-framework/mitigation-strategies.html

---

## 緩和策の2分類

| 分類 | 目的 | 例 |
|---|---|---|
| **Preventative（予防的）** | 障害が発生しないようにする | 冗長化、IaC、自動テスト、レート制限 |
| **Corrective（是正的）** | 発生後に自己回復・適応する | サーキットブレーカー、Auto Scaling、グレースフルデグラデーション |

両方を組み合わせるのが基本。片方だけでは不十分。

---

## カテゴリ別の定石

### SPOFs → Redundancy / Fault Tolerance

#### Preventative
- **マルチAZ冗長化**: ELB + Auto Scaling Group、RDS Multi-AZ、DynamoDB（デフォルト）、S3（デフォルト）
- **マルチリージョン**: Route 53ヘルスチェック、Global Accelerator、DynamoDB Global Tables、S3 Cross-Region Replication、Aurora Global Database
- **データプレーン優先の依存**: 制御プレーン（Control Plane）は可用性が低め。実行時にはデータプレーン（Data Plane）操作のみ使う設計
- **静的安定性（Static Stability）**: 依存先が落ちても動作継続できる設計（例: DNSで振り分けるIPを予めキャッシュ、認証トークンを事前発行）

#### Corrective
- **グレースフルデグラデーション**: SPOFが落ちても主要機能だけは動く縮退運転
- **ホットスタンバイ / ウォームスタンバイ / パイロットライト**: 用途に応じたDR戦略

#### AWSサービス別ガイド
- EC2 → Auto Scaling Group + ELB
- RDS → Multi-AZ、可能ならAurora（レプリカ昇格が高速）
- ElastiCache → Replication Group + Multi-AZ
- NAT Gateway → AZごとに配置（AZ単一NAT GWは他AZからの依存でSPOF化）
- Direct Connect → Active/Active構成 + VPNフェイルバック

---

### Excessive Load → Sufficient Capacity

#### Preventative
- **レート制限（Rate Limiting）**: API Gateway Usage Plans、ALB ルールベーススロットリング、アプリ層の実装
- **ロードシェディング**: 過負荷時に優先度の低いリクエストを捨てる
- **作業優先度付け（Work Prioritization）**: キューを分離（高優先/低優先）
- **Constant Work パターン**: 入力に関わらず一定の処理量で動作する設計（e.g. ヘルスチェックの完全な定周期化）
- **スケールプランニング**: ピーク予測 + バッファ、サービスクォータの事前引き上げ申請

#### Corrective
- **指数バックオフ + ジッター**: リトライストーム防止
- **サーキットブレーカー**: 下流障害検知時に即座に高速失敗
- **Auto Scaling**: EC2 Auto Scaling、ECS Service Auto Scaling、DynamoDB Auto Scaling、Lambda 同時実行予約
- **Queue Depth 管理**: SQSで古いメッセージをDLQへ、ビジビリティタイムアウトの適切設定
- **Smaller Service in Control**: 小さい側がフロー制御する（例: クライアントが自律的にリクエスト減）

#### アンチパターン
- ❌ 無制限の再試行
- ❌ 再試行時の同時刻同期（ジッターなし）
- ❌ 無限長のキュー
- ❌ スケールアップだけでアウト設計（スケール限界到達で急死）

#### 参考
- [Using load shedding to avoid overload](https://aws.amazon.com/builders-library/using-load-shedding-to-avoid-overload)
- [Avoiding insurmountable queue backlogs](https://aws.amazon.com/builders-library/avoiding-insurmountable-queue-backlogs)
- [Timeouts, retries, and backoff with jitter](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/)

---

### Excessive Latency → Timely Output

#### Preventative
- **タイムアウトバジェット**: 上位階層ほど大きく、下位階層ほど小さく
- **Adaptive Timeout**: 現在の遅延条件に応じて動的調整
- **キャッシング**: ElastiCache、CloudFront、DAX、DynamoDB Accelerator、アプリ層キャッシュ
- **非同期化**: SQS、SNS、EventBridge、Step Functions でクリティカルパスから重い処理を切り離す
- **データローカリティ**: リージョン内完結、エッジキャッシュ、Regional API Gateway vs Edge-optimized の選択

#### Corrective
- **指数バックオフ + ジッターのリトライ**
- **ヘッジング（Hedging）**: 同じリクエストを複数先に投げて速い方を採用（冗長コストあり）
- **Multipath TCP**: オンプレ→AWS接続でのレイテンシ吸収
- **Work Preservation**: 諦めずに処理を保存・再開（SQS、Step Functions、チェックポイント）

#### タイムアウト設計の原則
- タイムアウト値 = P99レイテンシ + 十分な余裕（ただしSLOを超えない範囲）
- 上位階層のタイムアウト > 下位階層のタイムアウト × 再試行回数
- タイムアウト未設定は最悪のアンチパターン

---

### Misconfiguration and Bugs → Correct Output

#### Preventative（テスト）
- **静的解析**: tflint, checkov, cfn-nag, eslint, mypy
- **単体テスト**: カバレッジ80%以上を目標
- **結合テスト**: 契約テスト（Pact等）、コンポーネント境界
- **回帰テスト**: 過去のバグを再発させない
- **負荷テスト**: 本番相当の負荷で検証（[Load Testing guide](https://docs.aws.amazon.com/prescriptive-guidance/latest/load-testing/welcome.html)）
- **カオステスト**: AWS FIS、Chaos Mesh、Litmus Chaos

#### Preventative（デプロイ）
- **IaC**: Terraform、CloudFormation、CDK
- **CI/CD自動化**: CodePipeline、GitHub Actions、GitLab CI
- **ワンボックス / カナリア / ブルーグリーン**: 段階的にトラフィックをシフト
- **フラクショナルデプロイ**: 分離境界に沿って部分的にデプロイ
- **自動ロールバック**: CloudWatchアラーム連動、Deployment Circuit Breaker

#### Preventative（運用）
- **SCP / IAM最小権限**: 本番への直接変更を禁止
- **Break Glassプロセス**: 緊急時の権限昇格を明示化
- **シークレット管理**: Secrets Manager自動ローテーション、Parameter Store SecureString
- **証明書管理**: ACM自動更新、期限切れモニタリング
- **Change Management**: 変更の事前レビュー、承認フロー

#### Corrective
- **自動ロールバック**: デプロイ失敗検知時
- **フィーチャーフラグ**: コード変更せず即時機能切り替え
- **修正デプロイ後の観測強化**: 本番で何が壊れたかを即検知
- **Redriveワークフロー**: 失敗ジョブの再実行、Step Functionsの部分再実行

---

### Shared Fate → Fault Isolation

#### Preventative
- **障害分離境界の明示的設計**:
  - 物理: AZ、リージョン
  - 論理: AWSアカウント、VPC、サブネット、IAMプリンシパル、コンテナクラスタ
- **セルベースアーキテクチャ（Cell-based Architecture）**: 独立したセルに分割して並列実行、問題があったセルのみ隔離（[Reducing the Scope of Impact with Cell-Based Architecture](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/reducing-scope-of-impact-with-cell-based-architecture.html)）
- **Shuffle Sharding**: ユーザーを複数のシャードに分散、一部シャード障害でも全ユーザーの一部のみ影響（[Workload isolation using shuffle sharding](https://aws.amazon.com/builders-library/workload-isolation-using-shuffle-sharding)）
- **疎結合化（Loose Coupling）**: SQS、SNS、EventBridgeで非同期化
- **Bulkhead パターン**: リソースプールを分離（スレッドプール、コネクションプール、キュー）

#### Corrective
- **グレースフルデグラデーション**: 重要機能だけを守り、補助機能は一時停止
- **サーキットブレーカー**: 下流障害を遮断し自分が倒れるのを防ぐ
- **フォールバック**: 代替ルート、キャッシュからの応答、デフォルト値
- **Gray Failure検知**: 単純なhealth checkだけでなく、部分的な異常を検知（レイテンシ上昇、エラー率上昇）

#### AWSサービス例
- **Route 53 Application Recovery Controller**: セル/ゾーン単位でのトラフィック制御
- **Zonal Shift (ARC Zonal Shift)**: AZ障害時のトラフィック退避
- **Multi-Account Strategy**: 本番/開発を別アカウント、ワークロード別アカウント

---

## 横断的な緩和策

### 復旧（Recovery）用ツール
- **Redrive Workflow**: 失敗したワークフローの再実行基盤
- **Checkpointing**: 処理途中の状態保存（DynamoDB、S3、Step Functions）
- **Andon Cord**: 新規処理を止めて被害拡大を防ぐ仕組み

### 観測性（Observability）
- **CloudWatch Metrics & Alarms**: ビジネスメトリクス、SLI
- **CloudWatch Logs Insights**: ログ分析
- **X-Ray**: 分散トレーシング
- **CloudWatch Synthetics**: 合成モニタリング
- **CloudWatch RUM**: エンドユーザー体験
- **Service Lens / Contributor Insights**: 依存関係と異常検知

### 人為的ミスの緩和
- 承認ワークフロー（特に破壊的操作）
- Dry-run / プレビュー機能
- 段階的変更（ワンボックス→カナリア→全体）
- Undo可能な設計（論理削除、バージョニング、MFA Delete）
- Runbook / 自動化スクリプト（Systems Manager Automation）

---

## 緩和策を設計する際のトレードオフ

公式ガイダンスで強調されているとおり、**緩和策にはトレードオフがある**：

| 緩和策 | 追加コスト | 追加複雑性 | 運用負荷 |
|---|---|---|---|
| マルチAZ化 | Low〜Medium | Low | Low |
| マルチリージョン | High | High | High |
| セルベースアーキテクチャ | Medium〜High | High | Medium |
| Auto Scaling | Low | Low | Low |
| サーキットブレーカー | Low | Medium | Low |
| カオスエンジニアリング導入 | Medium | Medium | Medium |

**障害の発生可能性×影響度**に見合う緩和コストを選ぶ。低頻度・低影響の障害に高コストな対策を打つのは過剰投資。

---

## AWS Resilience Hub / FIS 活用の推奨

RAFの分析結果を「継続運用」に繋げるために：

- **AWS Resilience Hub**: RTO/RPOポリシーに対するドリフト検知、継続評価
- **AWS Fault Injection Service (FIS)**: 実環境でのカオスエンジニアリング
- **AWS Trusted Advisor**: Reliabilityチェック
- **AWS Well-Architected Tool**: 定期的なセルフアセスメント

特にRAFレビュー終了後のアクションとして、主要な障害モードをFISで再現テストする計画を立てることを推奨する。