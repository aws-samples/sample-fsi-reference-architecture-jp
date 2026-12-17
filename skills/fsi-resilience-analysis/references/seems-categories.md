# SEEMS: 5つの障害カテゴリ

AWS公式ドキュメント「Overview of the framework」に基づく。

参照: https://docs.aws.amazon.com/prescriptive-guidance/latest/resilience-analysis-framework/overview.html

---

## S — Single Points of Failure (SPOFs)

### 定義
単一コンポーネントの障害により、冗長性が不足してシステムが停止する障害。

### 侵す特性
**Redundancy（冗長性）**

### 代表的な発生パターン
- EC2インスタンス単体で動かしているサービス
- Single-AZ構成のRDS
- 単一のNATゲートウェイ
- オンプレ側の単一VPNトンネル/Direct Connect
- グローバル制御プレーンへの依存（例: IAM、Route 53 Control Plane）
- 単一リージョン構成の本番ワークロード
- 単一のサードパーティAPIへのハード依存

### 判定の観点
- そのコンポーネントが「1個しかない」状態ではないか
- 代替経路があるか
- サービス提供側の冗長性（AWSが提供する範囲）と、ユーザー側で設計すべき冗長性を区別する
  - 例: DynamoDB/S3はAZ跨ぎの冗長性をAWSが提供
  - 例: EC2/RDSはユーザーがマルチAZ/Auto Scalingを設計する必要がある

---

## E — Excessive Load（過負荷）

### 定義
需要過剰や過大なトラフィックによりリソースが消費しきり、本来の機能が発揮できない状態。クォータ/リミット到達によるスロットリングや拒否も含む。

### 侵す特性
**Sufficient Capacity（十分な容量）**

### 代表的な発生パターン
- トラフィック急増によるALBやAPI Gatewayのスロットリング
- DBコネクションプール枯渇
- Lambda同時実行数の上限到達
- DynamoDB RCU/WCUの上限到達
- SQSバックログの爆発的増加
- EC2のCPU/メモリ枯渇
- SNSのパブリッシュレート制限
- サービスクォータ（特にソフトリミット）超過
- 再試行ストームによるカスケード過負荷
- 冷えたキャッシュへの一斉アクセス

### 判定の観点
- この接続先が処理できる上限（TPS、コネクション数、クォータ）を超える可能性があるか
- クライアント側のリトライが過負荷を増幅しないか
- スケール上限に達したときの挙動はどうなるか（429返す？タイムアウト？無限キュー？）

---

## E — Excessive Latency（過大な遅延）

### 定義
システム処理またはネットワーク遅延が期待値、SLO、SLAを超過する状態。

### 侵す特性
**Timely Output（適時な出力）**

### 代表的な発生パターン
- DBクエリの遅延（N+1、インデックス不足、ロック競合）
- 外部API呼び出しの遅延
- ネットワーク経路問題（TCP再送、パケロス）
- クロスリージョン呼び出し
- コールドスタート（Lambda、EC2起動直後）
- ガベージコレクション停止
- 同期処理の連鎖（A→B→C→D）
- タイムアウト未設定による無限待ち
- スレッドプール/コネクションプール枯渇による待機

### 判定の観点
- P50/P99レイテンシの想定とSLOが整合しているか
- タイムアウト設定があるか、適切か
- fail fast か fail slow か（どちらが適切か）
- 遅延が他のコンポーネントに波及してカスケード障害を起こさないか
- 最もコスト（時間）のかかるリクエストパターンは何か

---

## M — Misconfiguration and Bugs（誤設定とバグ）

### 定義
ソフトウェアバグまたはシステム誤設定により誤った出力や動作を引き起こす状態。

### 侵す特性
**Correct Output（正しい出力）**

### 代表的な発生パターン
- 設定ファイルの誤り（本番に開発用の値）
- IAMポリシーの誤り（過大権限、過小権限）
- セキュリティグループの誤設定
- 証明書/シークレットの期限切れ
- デプロイ時の環境変数漏れ
- フィーチャーフラグの誤操作
- 依存ライブラリのバージョン不整合
- タイムゾーン/エンコーディングのバグ
- 並行処理のレースコンディション
- データ型の境界値バグ（例: 日付の2038年問題）
- マイグレーション失敗
- クォータ上限の設定ミス

### 判定の観点
- デプロイ前に捕捉できるか（静的解析、テスト、レビュー）
- デプロイ後に検知できるか（監視、合成テスト、カナリア）
- 検知後にロールバック/是正できるか
- 期限切れリソース（証明書、IAMキー、パスワード等）の管理プロセスがあるか
- 人為的な運用ミスの可能性と、その防止ガードレール

---

## S — Shared Fate（共有運命）

### 定義
SEEMSの他カテゴリの障害が、意図した障害分離境界を越えて他のコンポーネントや他の顧客にカスケードする状態。

### 侵す特性
**Fault Isolation（障害分離）**

### 代表的な発生パターン
- 共有DBのロック競合が全サービスに波及
- マルチテナントでのNoisy Neighbor問題
- 共有キャッシュの障害が全APIに波及
- 一つのLambda関数のデプロイミスが全リージョンに展開
- AZ障害が他AZにも影響（基盤レベルの共有）
- IAMロールの誤更新で全アカウントが権限喪失
- 共通ライブラリのバグが全サービスを巻き込む
- サーキットブレーカー不在でのカスケード障害
- デプロイパイプラインの単一障害

### 判定の観点
- 障害分離境界はどこか（AZ、リージョン、アカウント、IAMプリンシパル、コンテナクラスタ等）
- そのコンポーネントは他のユーザーストーリーや他のワークロードと共有されているか
- 結合が密すぎて、部分障害が全体障害に波及する構造になっていないか
- グレースフルデグラデーションの設計があるか
- 部分障害（Gray Failure）への耐性があるか

### Shared Fateはメタカテゴリである点に注意
他の4カテゴリの障害が発生した「後」の波及を扱う。
- SPOFが起きる → そのSPOFがFault Isolation境界を越えれば Shared Fate
- 過負荷が起きる → 過負荷が他のテナントに波及すれば Shared Fate

障害分離境界の詳細は以下を参照：
https://docs.aws.amazon.com/whitepapers/latest/aws-fault-isolation-boundaries/abstract-and-introduction.html

---

## 使い方のコツ

RAF公式ガイダンスが繰り返し強調している原則：

> SEEMS is best used as a structured way to think about failure modes and as a source of inspiration when you perform a resilience analysis. It is not a rigid taxonomy. Don't spend time worrying about which category a particular failure mode fits into—it's not important. What is important is that you thought of the failure and wrote it down.

**カテゴリ境界で悩まない**。一つの障害が複数カテゴリに跨ることは頻繁にある。分類より「書き出すこと」が本質。