# 評価基準（Phase 1: Assess）

AWS Backup リストアテスト準備状況評価（Check 0a〜5）の詳細な判定ロジック。

## 評価基準の根拠

以下のチェックは、AWS 公式ドキュメントと AWS のベストプラクティスに基づく。本スキルは評価結果を
特定の規制・ガイドラインの条文に対応付けておらず、出力は規制適合性の判定ではない。各組織の規制・
社内規程上の要件は、組織の規制対応部門に確認すること。

| 参照元 | 対象チェック |
|--------|-------------|
| [REL09-BP01 Identify and back up all data that needs to be backed up](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_identified_backups_data.html) | Pre-check 0a, Check 2 |
| [REL09-BP03 Perform data backup automatically](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_automated_backups_data.html) | Pre-check 0b |
| [REL09-BP04 Perform periodic recovery of the data to verify backup integrity and processes](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html) | Check 1, 2, 3 |
| [AWS Backup: Restore testing](https://docs.aws.amazon.com/aws-backup/latest/devguide/restore-testing.html) / [Restore testing validation](https://docs.aws.amazon.com/aws-backup/latest/devguide/restore-testing-validation.html) | Check 1, 3 |
| [AWS Backup: Monitoring events using Amazon EventBridge](https://docs.aws.amazon.com/aws-backup/latest/devguide/eventbridge.html) | Pre-check 0b |
| [AWS Backup: Logically air-gapped vault](https://docs.aws.amazon.com/aws-backup/latest/devguide/logicallyairgappedvault.html) | Check 4 |
| [AWS Backup Audit Manager: Controls and remediation](https://docs.aws.amazon.com/aws-backup/latest/devguide/controls-and-remediation.html) | Check 5 |

## 重大度の分類

| 重大度 | 色 | 意味 |
|--------|-----|------|
| RED | 🔴 | 重大なギャップ — 復旧能力が未検証、または重要リソースが未保護 |
| ORANGE | 🟠 | 顕著なギャップ — 部分的なカバレッジにより一部リソースタイプが未テスト |
| YELLOW | 🟡 | 助言 — 復旧可能性の確度を高めるため設定改善の余地あり |
| GREEN | 🟢 | 十分 — リストアテストが適切に設定され保護リソースをカバーしている |

**ADEQUATE（GREEN）** は、指摘がなく、**入力をすべて取得できた**場合に限って出す。一部のデータを取得できない、または不明な場合（権限不足、SCP による拒否、スロットリング。PARTIAL_ASSESSMENT で報告する）は、そのデータに依存するチェックを省略するため ADEQUATE を出さず、代わりに **INCONCLUSIVE（YELLOW、判定不能）** を出す。不完全なデータから「適切」とは結論しない。RED/ORANGE の指摘で「適切でない」と結論が出ている場合は、INCONCLUSIVE は足さない。

## ギャップ分析チェック

### Pre-check 0a: NO_PROTECTED_RESOURCES (RED)

**条件:** いずれのバックアッププランでも保護されているリソースが存在しない（`list_protected_resources` が空を返す）。

**根拠:** バックアップされているリソースがなければ、リストアテストの対象が存在しない。
これは前提条件の欠如であり、アカウントにバックアップカバレッジが全く存在しない状態を意味する。

**AWS のガイダンス:**
- REL09-BP01: データソースを重要度で識別・分類し、定義した RPO/RTO 内で復旧できるようバックアップする（または他のソースから再生成できるようにする）

### Pre-check 0b: BACKUP_JOBS_FAILING (ORANGE)

**条件:** 直近30日以内に1件以上のバックアップジョブが失敗している。

**根拠:** バックアップジョブの失敗は、リカバリポイントの欠落や陳腐化を意味する。
元となるバックアップが正常に作成されていなければ、リストアテストの結果は信頼できない。

**AWS のガイダンス:**
- REL09-BP03: バックアップは定めた周期で自動取得し、失敗時にはアラートを上げる
- AWS Backup はバックアップジョブの状態変化を Amazon EventBridge に送信するため、失敗を検知・通知できる

### Check 1: RESTORE_TESTING_MISSING (RED)

**条件:** アカウント/リージョンにリストアテスト計画が1つも存在しない。

**根拠:** リストアテストがなければ、バックアップが正常にリストアできることのエビデンスが存在しない。
復旧能力が完全に「仮定」の状態にあることを意味するため、最も重大なギャップである。

**AWS のガイダンス:**
- REL09-BP04: バックアップからの復旧を定期的に実施し、RTO 内に復旧できること、データ損失が RPO 内に収まることを検証する。「バックアップが存在すると仮定する」「そこからデータを復旧できると仮定する」はアンチパターンとして挙げられている
- AWS Backup のリストアテストは、スケジュールに従ってリストアジョブを実行し、リストア完了までの時間を記録する

### Check 2: INCOMPLETE_COVERAGE (ORANGE)

**条件:** リストアテスト計画は存在するが、保護されている全リソースタイプをカバーしていない。

**ロジック:**
1. 保護リソースから一意なリソースタイプを収集する。リストアテストが対応するタイプ
   （リソースタイプ対応表を参照）に限る
2. リストアテストセレクションで参照されているリソースタイプを収集する
3. （保護タイプ − テスト済みタイプ）が空でなければ → Finding

リストアテストが対応していない保護タイプ（Redshift、Storage Gateway、VirtualMachine、
Timestream、CloudFormation など）は除外し、`RESTORE_TESTING_NOT_SUPPORTED`（YELLOW）として
別に報告する。これらにリストアテストのセレクション追加を勧めてはいけない。リストアテストとは
別の、手動またはスクリプトによる定期的なリストアを勧める。

**根拠:** 部分的なテストは誤った安心感を生む。未テストのリソースタイプには、
検出されないままのリストア上の問題が潜んでいる可能性がある。

**AWS のガイダンス:**
- REL09-BP01 / REL09-BP04: バックアップ対象として識別したデータソースはすべて定期的な復旧テストの対象とし、一部だけで済ませない

### Check 3: NO_VALIDATION_WINDOW (YELLOW)

**条件:** 1つのリストアテスト計画に、バリデーションウィンドウが未設定のセレクションが1件以上存在する。Finding は計画ごとに1件とし、タイトルに計画名と該当セレクションの総数を示す。

**根拠:** バリデーションウィンドウがない場合、AWS Backup はリストアジョブの完了のみを確認する。
データの完全性、アプリケーションの機能、リストアされたリソースが実際に使用可能かは検証されない。

**AWS のガイダンス:**
- REL09-BP04: 「バックアップをリストアしたが、データを照会・取得して使えるかを確認していない」はアンチパターンとして挙げられている。リストアしたリソースが破損のない元データを保持していることを検証する
- AWS Backup のリストアテスト検証では、EventBridge を起点とするワークフロー（AWS Lambda 等）がリストア後のリソースを確認し、`PutRestoreValidationResult` で結果を返せる
- ランサムウェアのシナリオでは、バックアップデータ自体が既に改ざん・感染している可能性があるため、リストアジョブの成否だけでなくリストア後のデータを確認する意義が大きい

### Check 4（軽量チェック）: ISOLATION_NOT_CONFIGURED

**スコープ注記 — これは意図的に「存在確認」に留めた軽量チェックである。**

バックアップデータの分離保護の*設計*に関する詳細評価（アカウント分離、Vault Lock のモード、
3-2-1 コピー戦略を、攻撃耐性軸と災害復旧軸で段階評価するもの）は、**Protect フェーズのスキル
`fsi-ransomware-protect`** の領域である（同スキルの Workflow B が PR-EVAL1 / PR-EVAL3 /
PR-EVAL4 として評価し、改善ロードマップを生成する）。

本スキル（Recover フェーズ）はその設計評価を再現しない。本チェックは、本スキルの利用者が
バックアップの保管構成の弱さに気づけるようにするための注意喚起であり、*何らかの*分離
メカニズムが存在するかを軽量に確認するのみとする。何も検出されない場合に Finding を1件
発行し、Protect スキルへ誘導する。

**検出方法（存在確認のみ、段階評価なし）:**

| シグナル | 検出手段 |
|---------|---------|
| Vault Lock（Compliance または Governance） | `describe_backup_vault` のロック状態 |
| LAG Vault | Vault の `is_lag_vault` フラグ |
| クロスアカウントコピー | バックアッププランのコピーアクション `destination_account_id` |
| クロスリージョンコピー | バックアッププランのコピーアクション `destination_region` |

**ISOLATION_NOT_CONFIGURED (YELLOW)**

条件: 保護リソースが存在するにもかかわらず、Vault Lock（いずれのモードも）、LAG Vault、
クロスアカウントコピーの**いずれも**検出されない。

根拠: 分離メカニズムが一切ない場合、管理者権限を奪取した攻撃者がバックアップを削除できる。
この Finding は注意喚起であり、詳細な分離設計評価は Protect スキルへ誘導する。
いずれかの分離メカニズムが*存在する*場合、本スキルは Finding を発行せず、
その態勢が十分かどうかの判定も行わない — その判断は `fsi-ransomware-protect` に委譲する。

AWS のガイダンス（注意喚起のみ）:
- ワークロードアカウントの管理者権限を奪った攻撃者でも削除・改変できない状態でバックアップを保管する。AWS Backup はそのための手段として Vault Lock、論理エアギャップボールト、クロスアカウントコピーを提供している。どの手段を採るかは設計判断であり、`fsi-ransomware-protect` が評価する

### Check 5: NO_AUDIT_FRAMEWORK (YELLOW)

**条件:** Backup Audit Manager のフレームワークが未設定。フレームワーク情報は
デフォルトで収集する。収集できなかった場合（権限不足等）は本チェックをスキップし
PARTIAL_ASSESSMENT として報告する — 「未確認」を「未設定」として報告しない。

**根拠:** Backup Audit Manager は、リストア時間の検証を含む11のコントロールによる
自動化されたコンプライアンスモニタリングを提供する。

**AWS のガイダンス:**
- AWS Backup Audit Manager は、バックアップとリストアに関するコントロール（リストア時間目標など）を継続的に評価し、監査用レポートを生成できる

## リソースタイプ対応表

AWS Backup のリストアテストが対応するリソースタイプは次のとおり。AWS Backup で保護できる
ほかのタイプは、リストアテストのセレクションに追加できない:

| リソースタイプ | AWS サービス | 主な考慮事項 |
|--------------|-------------|-------------|
| Aurora | Amazon Aurora | LAG Vault は暗号化クラスターのみ。デフォルトVPCがない場合は `dbSubnetGroupName` を上書き指定 |
| DocumentDB | Amazon DocumentDB | LAG Vault は暗号化クラスターのみ。デフォルトVPCがない場合は `dbSubnetGroupName` を上書き指定 |
| DynamoDB | Amazon DynamoDB | テーブル名に `awsbackup-restore-test-` プレフィックスが付与される |
| EBS | Amazon EBS | ランダムな AZ にリストアされる |
| EC2 | Amazon EC2 | デフォルト VPC 削除済み環境ではサブネット指定が必要 |
| EFS | Amazon EFS | デフォルトは `generalPurpose` パフォーマンスモード |
| FSx | Amazon FSx（全バリアント） | デフォルトVPCがあっても必須。Windows: `subnetIds`＋`windowsConfiguration.activeDirectoryId`、Lustre: `subnetIds`、ONTAP: `ontapConfiguration.storageVirtualMachineId`、OpenZFS: `subnetIds` |
| Neptune | Amazon Neptune | LAG Vault は暗号化クラスターのみ。デフォルトVPCがない場合は `dbSubnetGroupName` を上書き指定 |
| RDS | Amazon RDS | デフォルトVPCがない場合は `dbSubnetGroupName` を上書き指定（サブネットIDではない） |
| S3 | Amazon S3 | クリーンアップはライフサイクルルールを使用（数日かかる場合あり） |

## スコアリング（将来拡張）

将来バージョンで以下に基づく数値スコア（0-100）の追加を検討する:
- カバレッジ比率: （テスト済みタイプ / 保護タイプ）× 40
- Vault セキュリティ: （ロック済み Vault / 全 Vault）× 20
- テスト頻度: スケジュールの妥当性 × 20
- バリデーションの深さ: バリデーションウィンドウ設定の有無 × 20

## AWS Config マネージドルールとの対応

以下の AWS Config マネージドルールは類似の観点を評価する。Config ルールが個別リソース単位で
動作するのに対し、本スキルは**アカウント全体の横断評価**を行う点に
付加価値がある。

### 直接対応するルール

| チェック | AWS Config ルール | スコープ |
|---------|------------------|---------|
| Check 2（カバレッジ） | `{resource}-resources-protected-by-backup-plan` | リソースタイプ別: Aurora, DynamoDB, EBS, EC2, EFS, FSx, RDS, S3, StorageGateway, VirtualMachine |
| Check 4（Vault Lock シグナル） | `backup-recovery-point-manual-deletion-disabled` | リカバリポイント単位 |
| Check 4（LAG Vault シグナル） | `{resource}-resources-in-logically-air-gapped-vault` | リソースタイプ別: Aurora, EBS, EC2, EFS, S3, StorageGateway, VirtualMachine |

### 補完的なルール（本スキル未チェック、将来拡張候補）

| AWS Config ルール | 説明 | 対象フェーズ |
|------------------|------|-------------|
| `backup-plan-min-frequency-and-min-retention-check` | バックアップ頻度と保持期間を検証 | Phase 1 拡張 |
| `backup-recovery-point-encrypted` | リカバリポイントの暗号化を検証 | Phase 1 拡張 |
| `backup-recovery-point-minimum-retention-check` | 最小保持期間を検証 | Phase 1 拡張 |
| `{resource}-last-backup-recovery-point-created` | 直近のリカバリポイント存在を検証 | Phase 1 拡張 |
| `{resource}-meets-restore-time-target` | **リストア時間が RTO 目標を満たすか検証** | **Phase 3 (Evaluate)** |

### Config ルールに対する本スキルの差別化ポイント

| 観点 | AWS Config ルール | 本スキル |
|------|------------------|---------|
| スコープ | 個別リソースのコンプライアンス | アカウント全体の横断評価 |
| リストアテスト計画の存在 | ❌ 評価しない | ✅ Check 1 (RED) |
| バリデーションロジックの有無 | ❌ 評価しない | ✅ Check 3 (YELLOW) |
| クロスリージョンコピー | ❌ 評価しない | ✅ レポートで検出（Check 4 シグナル） |
| クロスアカウントコピー | ❌ 評価しない | ✅ レポートで検出（Check 4 シグナル） |
| 重大度付き Finding | ❌ 合否の二値 | ✅ RED/ORANGE/YELLOW/GREEN |
| 実行可能な推奨アクション | ❌ 汎用的な修復手順 | ✅ 文脈に応じた推奨 |

### Security Hub の Backup コントロール（Backup.1〜5）

Security Hub が現在提供する AWS Backup 向けコントロールは**暗号化とタグ付け**のみである:

| コントロール | 説明 | 関連 |
|-------------|------|------|
| Backup.1 | リカバリポイントの保管時暗号化 | Check 4 を補完 |
| Backup.2〜5 | タグ付け（リカバリポイント、Vault、レポートプラン、バックアッププラン） | スコープ外 |

**リストアテスト準備状況を評価する Security Hub コントロールは存在しない。**
これは本スキルが対応するギャップの存在を裏付けている。
