# カテゴリ別ヒアリング質問テンプレート

AWS公式ドキュメント「Applying the framework」の質問セットをベースに、実務で使いやすいよう拡張。

参照: https://docs.aws.amazon.com/prescriptive-guidance/latest/resilience-analysis-framework/applying-framework.html

---

## 使い方

1. 分析対象のコンポーネントを1つ選ぶ
2. 5カテゴリそれぞれの質問を順に投げる
3. 回答をメモし、思いついた障害モードを書き出す
4. 次のコンポーネントに移る

**すべての質問を全コンポーネントに適用する必要はない**。該当する質問だけ使う。

質問への回答中に別の障害モードを思いついたら、それも記録する（分類より発見を優先）。

スコア 30 項目のうち C2、C4、C5、T3、F5 は概念の名前であり、そのまま読み上げても
答えが返らない。場面に置き換えた言い方は `scoring-rubric.md` の
「Five items to ask in plain words」にある。**そちらを声に出し、回答は項目に対して
記録する。**

---

## Single Points of Failure (SPOFs)

### 公式ガイダンスの質問
- Is the component architected for redundancy?（冗長化されているか）
- What happens if the component fails?（壊れたらどうなるか）
- Can your application tolerate the partial or total loss of a single Availability Zone?（AZ障害に耐えられるか）

### 実務拡張質問
- このコンポーネントは何個のインスタンス/レプリカで動いているか
- 冗長化されている場合、フェイルオーバーはどの程度自動化されているか
- フェイルオーバー所要時間（RTO）は測定されているか
- AZ跨ぎの構成か、シングルAZか
- 複数リージョンで運用されているか、されるべきか
- AWS グローバル制御プレーンに依存していないか（IAM制御プレーン、Route 53制御プレーン等）
- 外部依存（サードパーティAPI、SaaS）がSPOFになっていないか
- データバックアップの存在と復元手順は確認されているか
- DNS、証明書、鍵管理等の「目立たないSPOF」はないか

---

## Excessive Load

### 公式ガイダンスの質問
- What can overwhelm this component?（何がこのコンポーネントを溢れさせるか）
- How can this component overwhelm other components?（このコンポーネントが他に過負荷を与えないか）
- How can you prevent wasting resources on work that will never succeed?（成功しない処理にリソースを浪費しない方法は）
- Do you have a circuit breaker configured?（サーキットブレーカーはあるか）
- Can something create an insurmountable backlog?（解消不能なバックログを生む要因は）
- Where can this component experience bimodal behavior?（バイモーダル挙動を起こす箇所は）
- What limits or service quotas can be exceeded?（超過しうるクォータは）
- How does the component scale under load?（負荷時のスケール挙動は）

### 実務拡張質問
- ピーク時のリクエスト/秒、平均レスポンスタイムは測定されているか
- スパイクの想定はあるか（セール、キャンペーン、TVCM連動等）
- リトライ戦略はあるか（指数バックオフ、ジッター、上限回数）
- レート制限やロードシェディングは実装されているか
- コネクションプールの上限設定は適切か
- Auto Scalingの起動遅延を吸収する設計があるか（予熱、予測スケーリング）
- キャッシュヒット率が急落した場合の挙動は（サンダーヒード問題）
- 特に重いリクエストパターンは識別されているか、優先度制御はあるか
- サービスクォータの現在値と想定ピークのギャップは把握されているか
- バックプレッシャー機構はあるか（キュー、セマフォ、circuit breaker）

---

## Excessive Latency

### 公式ガイダンスの質問
- What happens if this component experiences increased latency, or a component it interacts with has increased latency?（自身または相手側のレイテンシ増加時の挙動は）
- Do you have appropriately configured timeouts with a retry strategy?（適切なタイムアウトとリトライは）
- Do you fail fast or slow?（早く落ちるか、遅く落ちるか）
- Are there cascading effects such as unintentionally sending all traffic to an impaired resource because it fails fast?（fail fastによる予期せぬカスケードは）
- What are the most expensive requests made to this component?（最もコストの高いリクエストは）

### 実務拡張質問
- P50/P90/P99/P99.9レイテンシは測定されているか
- レイテンシSLOは定義されているか、SLAは顧客と合意されているか
- タイムアウト値は全階層で定義されているか（クライアント、LB、アプリ、DB）
- タイムアウト値は上位階層＞下位階層になっているか（タイムアウトバジェット）
- Adaptive Timeoutは検討されているか
- 同期処理の連鎖はどこまで深いか（A→B→C→D→...）
- 非同期化できる処理はないか
- ヘッジング（同じリクエストを複数先に投げて速い方を採用）は有効か
- キャッシュは適切に使われているか、キャッシュミス時のレイテンシは許容範囲か
- 重いリクエスト（N+1、集計、ページング最後）は分離・隔離されているか

---

## Misconfiguration and Bugs

### 公式ガイダンスの質問
- How do you prevent misconfigurations and bugs from being deployed to production?（本番混入の防止策は）
- Can you automatically roll back a bad deployment or shift traffic away from the fault container where the update or change was deployed?（自動ロールバック/トラフィック切替はできるか）
- What guardrails do you have in place to prevent operator errors?（運用者ミスのガードレールは）
- What items can expire (such as credentials or certificates)?（期限切れするものは）

### 実務拡張質問
- IaC化されているか（Terraform、CloudFormation、CDK）
- 静的解析/ポリシーチェック（tflint, checkov, cfn-nag等）は実装されているか
- CIで自動テスト（単体、結合、回帰、負荷、カオス）が走っているか
- デプロイ戦略は（カナリア、ブルーグリーン、ワンボックス、フラクショナル）
- デプロイ後の自動監視とロールバック基準があるか
- フィーチャーフラグで段階的リリースしているか
- 本番への直接変更を禁止するガードレールは（SCP、IAM、Change Management）
- シークレット管理は（Secrets Manager、Parameter Store、期限自動更新）
- 証明書の自動更新（ACM、cert-manager）は設定されているか
- 運用者の権限は最小化されているか（Break Glassプロセスの存在）
- 変更前のカオス/DR訓練は定期実施されているか
- Runbook/SOPは整備・更新されているか

---

## Shared Fate

### 公式ガイダンスの質問
- What are your fault isolation boundaries?（障害分離境界は）
- Are changes made to deployment units at least as small as your intended fault isolation boundaries?（変更単位は分離境界以下か）
- Is this component shared between user stories or other workloads?（他のユーザーストーリーと共有しているか）
- What other components are tightly coupled to this component?（密結合しているコンポーネントは）
- What happens if this component or its dependencies experience a partial or gray failure?（部分/グレー障害時の挙動は）

### 実務拡張質問
- 障害分離境界はどのレベルで設計されているか（AZ、リージョン、アカウント、サブネット、IAMプリンシパル、コンテナクラスタ、セル）
- マルチテナント構成の場合、テナント間の分離は十分か（コンピュート、ストレージ、ネットワーク、IAM）
- Shuffle Shardingは適用可能か
- Cell-based Architectureは検討されているか
- 共通ライブラリ/共通設定のバージョン管理は
- 全リージョン一括デプロイではなく、段階的デプロイになっているか
- 依存が「クリティカル（必須）」と「ノンクリティカル（降格可能）」で区別されているか
- グレースフルデグラデーション（機能縮退）の設計があるか
- サーキットブレーカーで下流障害を遮断できるか
- Gray Failure（部分的障害、断続的障害）を検知できるか（単なるup/downではなく）

---

## 追加の横断的質問（全カテゴリ共通）

これらは特定カテゴリに属さないが、RAFレビューで必ず確認する：

- このコンポーネントが障害時、顧客に見える影響は何か
- 復旧時間目標（RTO）と復旧時点目標（RPO）は明確か
- 障害を誰が、どのように、どれだけの時間で検知するか
- インシデント対応のエスカレーションフローは整備されているか
- 過去1年でこのコンポーネントに起きた障害を記録・分析しているか（ポストモーテム）
- カオスエンジニアリング（AWS FIS等）で検証されているか
- AWS Resilience Hubでの評価は実施されているか