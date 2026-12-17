# IaCリソースとSEEMSマッピング

Terraform / CloudFormation のリソースを、SEEMS分析の観点でどう見るかのガイド。

`scripts/analyze_iac.py` が抽出したリソースをこのマッピングに従って評価する。

---

## 共通原則

IaCコードからはリソースの「構成」は分かるが、以下は分からない：
- 実際のトラフィック量
- 業務的重要度
- エンドユーザーの期待
- 運用プロセス
- 監視・アラート体制

これらは対話で補完する。IaCは分析の**起点**であって、単独で完結しない。

---

## コンピューティング

### aws_instance / AWS::EC2::Instance
| 観点 | 確認ポイント |
|---|---|
| **SPOFs** | 単体かAuto Scaling Group配下か。AMI IDが固定値か最新参照か。EBSスナップショット取得があるか。 |
| **Excessive Load** | instance_type。Auto Scalingの上限下限。 |
| **Excessive Latency** | placement_group（レイテンシ重視)、配置AZ。 |
| **Misconfig** | user_data の肥大化（ブート失敗リスク）、tags、IMDSv2強制。 |
| **Shared Fate** | 同じSG/同じIAM Role/同じサブネットでまとまっている場合は分離不足。 |

### aws_autoscaling_group / AWS::AutoScaling::AutoScalingGroup
- **SPOFs**: `min_size`, `availability_zones` が複数AZか、`vpc_zone_identifier`のサブネット分散
- **Excessive Load**: `max_size`、スケーリングポリシー、`health_check_grace_period`
- **Misconfig**: Launch Template/Configuration のバージョン固定化、ヘルスチェックタイプ

### aws_lambda_function / AWS::Lambda::Function
| 観点 | 確認ポイント |
|---|---|
| **SPOFs** | マルチAZはLambdaがデフォルトで担保。だが **単一リージョン** なら依然SPOF。 |
| **Excessive Load** | `reserved_concurrent_executions`。アカウント全体の同時実行数上限。SQS/Kinesisトリガーのバッチサイズ。 |
| **Excessive Latency** | `timeout`、`memory_size`（CPU比例）、コールドスタート（Provisioned Concurrency未設定）、VPC Lambdaのコールドスタート増加。 |
| **Misconfig** | 環境変数の本番/開発混入、Secrets直書き。 |
| **Shared Fate** | 他の関数と同じIAM Role共有、共通Layer のバージョン不整合。 |

### aws_ecs_service / AWS::ECS::Service
- **SPOFs**: `desired_count ≥ 2`、`deployment_configuration.minimum_healthy_percent`
- **Excessive Load**: Service Auto Scaling の設定有無、ECS Task定義のCPU/メモリ
- **Misconfig**: タスク定義のバージョン参照（latestは危険）、デプロイストラテジ（rolling/blue-green/canary）
- **Shared Fate**: 同じクラスタ内の他サービスとの競合、capacity provider戦略

### aws_eks_cluster / AWS::EKS::Cluster
- **SPOFs**: Managed Node Group の複数AZ、Cluster AutoScaler、Control Plane冗長性（EKSが担保）
- **Excessive Load**: HPA/VPA設定、Cluster Autoscaler上限
- **Misconfig**: アドオンのバージョン、IAM Roles for Service Accounts (IRSA)
- **Shared Fate**: namespace単位でのResourceQuota/LimitRange、PodDisruptionBudget

---

## ネットワーク

### aws_vpc / AWS::EC2::VPC
- **SPOFs**: CIDRサイズ（拡張性）、セカンダリCIDRの有無
- **Shared Fate**: 複数ワークロードの同一VPC相乗り → 分離境界が曖昧

### aws_subnet / AWS::EC2::Subnet
- **SPOFs**: 複数AZに配置されているか、public/privateの区分
- **Excessive Load**: CIDR数（IPアドレス枯渇リスク）、NAT GW帯域

### aws_nat_gateway / AWS::EC2::NatGateway
- **SPOFs**: **AZごとに配置されているか**。単一NAT GWを他AZから使うと、そのAZ障害で全体影響
- **Excessive Load**: 帯域（最大100Gbps/45Gbps burst、ただしSource/Dest等で制限あり）、Connection Tracking上限

### 台数で判定する項目と count / for_each

NAT GatewayやAuroraのDBインスタンスのように、属性1個では冗長性を判定できず台数と
AZ分散で判定する項目がある。`analyze_iac.py` はこれを `TOPOLOGY_RULES` と
`CLUSTER_MEMBERSHIPS` で扱う。Terraformの `count` / `for_each` はブロック1個から
複数の実体を作るため、ブロック数を台数として数えてはならない。

解析スクリプトの解決範囲は次のとおりである。

| 書き方 | 解析結果 |
|---|---|
| `count = 2`、`count = length(["a", "b"])`、`for_each = toset(["a", "b"])` | リテラルなので台数として解決する |
| `count = length(var.subnet_cidrs)`、`for_each = toset(var.azs)` | 台数不明。断定せず確認事項（`check`）にする |
| `count = 0` | 実体を作らないので対象から外す |
| `availability_zone` や `subnet_id` が `count.index` / `each.key` を含む | 実体ごとに別AZを指すため、AZ分散は解決せず確認事項にする |

`variables.tf` の `default` は読まない。`terraform.tfvars` や `-var` で上書きされると
値が外れるためである。**台数不明と出た項目は、実際の台数とAZ配置をヒアリングで確認する。**

### aws_lb / aws_alb / aws_lb_target_group
- **SPOFs**: マルチAZ配置（`subnets`に複数AZ）
- **Excessive Load**: Target数、ヘルスチェック設定、Idle Timeout
- **Excessive Latency**: ヘルスチェック閾値（`interval`, `threshold`）、Connection Drain
- **Misconfig**: リスナールール、ACM証明書、SG
- **Shared Fate**: 複数ワークロードが同じALB相乗り

### aws_route53_record
- **SPOFs**: ヘルスチェック付き、フェイルオーバールーティングの有無
- **Shared Fate**: Control Planeは変更時のみ、Data Planeは常時。実行時はData Plane（DNS解決）のみ依存にする

---

## データストア

### aws_db_instance / AWS::RDS::DBInstance
| 観点 | 確認ポイント |
|---|---|
| **SPOFs** | `multi_az = true` か、リードレプリカの有無、自動バックアップ、PITR |
| **Excessive Load** | `instance_class`、コネクション数上限、IOPS、Performance Insights有効化 |
| **Excessive Latency** | スロークエリログ、Enhanced Monitoring |
| **Misconfig** | `deletion_protection`、`skip_final_snapshot`、パラメータグループ、`publicly_accessible` |
| **Shared Fate** | 共有DBの場合、テナント分離の設計（schema? DB? instance?） |

### aws_rds_cluster (Aurora) / AWS::RDS::DBCluster
- **SPOFs**: クラスタインスタンス数（最低2）、リードレプリカAZ分散、バックアップ保持、Aurora Global Database
- **Excessive Load**: Aurora Serverless v2の下限/上限、Read Scaling
- **Misconfig**: `deletion_protection`、`backup_retention_period`、`storage_encrypted`（いずれも**クラスタ側**の属性）

**Aurora は冗長性が 2 つの層に分かれる。混ぜて判定してはならない。**

| 層 | 実態 | 見るもの | 対応項目 |
|---|---|---|---|
| ストレージ（耐久性） | 3 つの AZ に 6 つのコピーを保持する。インスタンス台数と無関係に成立する | なし（構成に依らず成立） | R2 |
| DB インスタンス（切替時間） | 台数と AZ 分散で決まる。1 台構成は昇格先が無く、インスタンス再作成を待つ | クラスタに属する `DBInstance` の台数と `AvailabilityZone` の相異数 | R1 / R5 |

`AWS::RDS::DBInstance` に `MultiAZ` や `DeletionProtection` が書かれていないことを
Single-AZ や保護なしと読んではならない。Aurora のメンバーインスタンスでは
これらの属性は効かず、冗長性と削除保護はクラスタ側で成立する。
`analyze_iac.py` はメンバー個体でこれらの属性を評価せず、クラスタ単位で台数と
AZ 分散を見る。同じ理由で、`aws_rds_cluster_instance`（Terraform）も
メンバーとして扱う。

### aws_dynamodb_table
- **SPOFs**: グローバルテーブルの有無（マルチリージョン）、Point-in-time Recovery
- **Excessive Load**: Billing Mode（PROVISIONED/PAY_PER_REQUEST）、Auto Scaling、Hot Partition対策
- **Misconfig**: TTL設定、Stream設定、Encryption

### aws_s3_bucket
- **SPOFs**: Versioning、Cross-Region Replication、MFA Delete
- **Misconfig**: Public Access Block、暗号化、Bucket Policy、ライフサイクル
- **Shared Fate**: 複数ワークロードでのバケット共有 → プレフィックス衝突、権限混線

### aws_elasticache_cluster / aws_elasticache_replication_group
- **SPOFs**: Multi-AZ、Automatic Failover、Replica数
- **Excessive Load**: node type、メモリ使用率、eviction policy
- **Misconfig**: スナップショット、メンテナンスウィンドウ

`CacheCluster`（`aws_elasticache_cluster`）と `ReplicationGroup` は別物である。
`CacheCluster` は `NumCacheNodes` が 1 ならレプリカも自動フェイルオーバーも無く、
ノード障害でキャッシュを全損する。`ReplicationGroup` では
`AutomaticFailoverEnabled` と `MultiAZEnabled` を見る（CFN の既定はいずれも false）。
ノード数は `NumCacheClusters` に出るが、クラスタモードでは `NumNodeGroups` と
`ReplicasPerNodeGroup` で決まるため、未設定を 1 と断定してはならない。
`analyze_iac.py` はこの場合を確認事項（`check`）として返す。

### aws_sqs_queue
- **SPOFs**: SQSはAWSがマネージドで高可用、ただし単一リージョン
- **Excessive Load**: Visibility Timeout、長いメッセージ、DLQ設定、メッセージ保持期間
- **Shared Fate**: FIFO vs Standard、同じキューの複数ワークロード共有

### aws_kinesis_stream / aws_kinesis_firehose
- **Excessive Load**: Shard数、Throttling（1MB/s、1000 records/s per shard）
- **Excessive Latency**: GetRecords遅延、Enhanced Fan-out

---

## 認証・セキュリティ

### aws_iam_role / aws_iam_policy
- **Misconfig**: 最小権限原則、インラインポリシーの肥大化、Trust Policyの範囲
- **Shared Fate**: 複数サービスで同一ロール共有 → 一つの誤更新が全体に波及

### aws_kms_key
- **SPOFs**: マルチリージョンキー（Multi-Region Key）の検討
- **Misconfig**: キーポリシー、ローテーション有効化、削除保護

### aws_acm_certificate
- **Misconfig**: 自動更新の有無、検証方法（DNS/メール）、有効期限モニタリング

---

## サーバーレス / イベント

### aws_apigateway_rest_api / aws_apigatewayv2_api
- **SPOFs**: Regional vs Edge-optimized vs Private、Stage
- **Excessive Load**: Throttling Settings、Usage Plan、Method Throttling
- **Excessive Latency**: Integration Timeout（最大29秒）、Caching

### aws_sns_topic
- **SPOFs**: SNSはAWSマネージドで高可用
- **Excessive Load**: Publish Rate Limit、Subscriber数
- **Misconfig**: Access Policy、DLQ設定、Subscription Filter Policy

### aws_eventbridge_rule / aws_cloudwatch_event_rule
- **Excessive Load**: PutEvents APIのレート、ルールマッチ数
- **Misconfig**: Event Pattern、Target設定、DLQ

### aws_step_functions_state_machine
- **SPOFs**: ワークフロー自体はマネージド
- **Excessive Load**: Express vs Standard、同時実行数
- **Misconfig**: エラーハンドリング（Retry/Catch）、State Transition Budget

---

## 監視・ロギング

### aws_cloudwatch_metric_alarm
- **観測性の評価**: 重要メトリクスにアラームが設定されているか、閾値は適切か、通知先（SNS→PagerDuty等）があるか

### aws_cloudwatch_log_group
- **Misconfig**: Retention、暗号化、サブスクリプションフィルタ

---

## 検出すべき赤旗パターン（Red Flags）

IaCコード中に以下を検出したら、必ず指摘する：

| パターン | 問題 | SEEMS |
|---|---|---|
| `multi_az = false` (RDS) | SPOF | S |
| `desired_count = 1` (ECS) | SPOF | S |
| `min_size = 1` (ASG) | SPOF | S |
| NAT GW が1つ、または全て同一AZ | SPOF | S |
| Aurora クラスタの DB インスタンスが1台、または全て同一AZ | 昇格先なし | S |
| `NumCacheNodes = 1` (ElastiCache CacheCluster) | SPOF | S |
| `AutomaticFailoverEnabled = false` / `MultiAZEnabled = false` (ElastiCache) | SPOF | S |
| `skip_final_snapshot = true` | データ喪失リスク | M |
| `deletion_protection = false` (本番) | 誤削除リスク | M |
| `publicly_accessible = true` (RDS) | 公開DB | M |
| IAM Role にワイルドカード権限 | 過剰権限 | M |
| セキュリティグループで `0.0.0.0/0` の全ポート開放 | 誤設定 | M |
| Lambda の `reserved_concurrent_executions` 未設定 | 他関数への影響 | S/E |
| タイムアウト設定なし / 極端に長い | カスケード遅延 | E |
| Autoscalingポリシー未定義 | 過負荷耐性なし | E |
| バックアップ設定なし | 復旧不能 | M |
| バージョニング無効 (S3) | データ復旧不能 | M |
| 単一サブネット配置 | AZ障害に脆弱 | S |
| ACM証明書が手動管理 | 期限切れリスク | M |

### 所見の3区分

`analyze_iac.py` は所見を 3 つに分ける。**この区分をまたいで書き換えてはならない。**

| 区分 | 意味 | 報告書での扱い |
|---|---|---|
| `finding` | IaC の記述だけで問題と断定できる | 所見として挙げ、対策の対象にする |
| `check` | 断定できない、または意図的でありうる | ヒアリング項目にする。所見として断定しない |
| `info` | 問題ではないが所見として残す | 補足として書く |

属性が書かれていないことは、それ自体では問題ではない。AWS の既定値が問題の値である
場合にだけ `finding` になる。既定値を断定できない属性（ElastiCache の
`NumCacheClusters` など）は `check` として返る。インターネットに面した ALB の
`0.0.0.0/0` も意図的でありうるので `check` である。

### `notes`（所見ではない構成上の事実）

`--format json` の `notes` は、問題ではないがスコア項目の判定に要る事実を返す。
Aurora のストレージ層が 3 AZ に複製される、という事実がここに出る。
**`notes` に挙がった項目を、構成を根拠に no としたり、ヒアリング待ちにしたりしてはならない。**
各所見と各 note は `rubric_items` で該当するスコア項目を宣言しているので、
`assessment.json` を組むときはそれを辿る。

---

## 不足情報の扱い

IaCコードから読み取れない項目は**「要確認事項」としてレポートに明記**し、推測しない：

- 業務重要度、RTO/RPO目標
- 実際のトラフィック量、ピーク時間帯
- 監視アラートの通知先と対応プロセス
- デプロイ頻度とロールバック実績
- 依存先外部サービスのSLA
- カオステストの実施状況
- 過去の障害履歴
---

## 秘密を持つ属性の扱い

`analyze_iac.py --format json` は、`password` / `secret` / `token` / `credential` /
`api_key` / `access_key` を名前に含む属性の**値を `***redacted***` に置き換える**。
キーは残るので「この リソースは秘密を参照している」という所見は失われない。
`!Ref` などの参照は秘密ではないため伏せない。

平文の秘密が IaC に書かれていた事実そのものは所見である。**値を転記せず、
ファイル名と属性名で指し示す**（例: 「`main.tf` の `aws_db_instance.primary`
に `master_password` が平文で置かれている」）。Cor4 と Cor1 の根拠になる。
