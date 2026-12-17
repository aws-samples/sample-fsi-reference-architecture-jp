# Phase 3: Evaluate — パラメータ・評価カテゴリ・出力内容・閾値

> 本ファイルは `fsi-ransomware-recover` スキルの一部であり、該当ステップに到達した時点で SKILL_ja.md から参照される。

## 自動実行 Phase 3/full の出力先

自動実行の Phase 3（`--phase evaluate`）または Phase 1 + 3 統合レポート（`--phase full`）を開始する前に、必ず `fsi-ransomware-recover/report/` を一覧し、同日の次の連番ディレクトリを作成します。1回の実行で生成した成果物は、すべて次の正準ディレクトリに保存しなければなりません。

```
fsi-ransomware-recover/report/evaluation-{YYYYMMDD}-{NN}/
├── evaluation.json
├── html/
│   └── evaluation-report.html
└── md/
    └── evaluation-report.md
```


`WORKSPACE_ROOT`はチャット/セッションを起動したディレクトリです。スキルソース（例:
`$WORKSPACE_ROOT/.kiro/skills/fsi-ransomware-recover`）は別に解決し、成果物ルートは
`$WORKSPACE_ROOT/fsi-ransomware-recover`とします。`report/`作成前にスキルソースへ`cd`しては
なりません。実行時データが配布スキルへ混入するためです。解決済みスクリプトパスを直接実行し、
成果物は絶対パスで提示します。

`--phase full` も同じ出力先を使います。Phase 1 を含みますが、実行結果評価の成果物として扱います。要求された各形式を、対応するファイルへリダイレクトして保存します。ユーザーが1形式だけを指定した場合はその形式だけで構いませんが、正準パスを使用します。ユーザーが別の出力先を明示した場合を除き、Phase 3/full の成果物を `/tmp`、場当たり的な `reports/`、またはスキルのソースディレクトリに書き出してはなりません。生成後は絶対パスをユーザーに提示します。

- `{YYYYMMDD}`: 生成日（ローカルタイム8桁）
- `{NN}`: 同日の `evaluation-` ディレクトリの次の連番（`01` から開始、2桁ゼロパディング）

---

#### パラメータ（Phase 3 固有）

- `--phase evaluate`: Phase 3 単独実行
- `--phase full`: Phase 1 + Phase 3 を連続実行（テスト計画 ARN を自動引き継ぎ）
- `--days`: 評価期間（日数、デフォルト: 90）
- `--plan-json`: Phase 2 出力 JSON のパス（計画 vs 実績 GAP 分析に使用、任意）

#### 評価カテゴリ

| Severity | カテゴリ | 判定内容 |
|----------|---------|---------|
| 🔴 RED | RESTORE_NEVER_EXECUTED | 評価期間内にテストジョブが0件 |
| 🔴 RED | HIGH_FAILURE_RATE | リストアテスト失敗率（FAILED／終了したジョブ）が閾値超過（50%超） |
| 🟠 ORANGE | RESTORE_TEST_FAILURES | 失敗ジョブが1件以上（失敗率50%以下の場合。失敗理由付きで提示） |
| 🟠 ORANGE | RESTORE_TEST_ABORTED | 中断（ABORTED）されたジョブが1件以上。中断したテストは復旧できることを確認しておらず、成功には数えない |
| 🟠 ORANGE | VALIDATION_FAILING | 検証が明示的に失敗（FAILED）したジョブが1件以上（復元したデータが整合性の確認に合格していない） |
| 🟠 ORANGE | VALIDATION_TIMED_OUT | **計画ごとに**、検証対象のジョブ（検証ウィンドウ>0のセレクションのリソースタイプ）の未応答率が閾値（30%）以上。RESTORE_ONLY のセレクションのジョブ（TIMED_OUT が想定どおり）は分母・分子から除外し、指摘には計画名と件数を示す。計画の設定を取得できない場合は、報告実績（SUCCESSFUL/FAILED）がある計画だけを判定する — 検証ワークフローの故障・未整備やバリデーションウィンドウ不足を示すシグナル |
| 🟠 ORANGE | SCHEDULE_DEVIATION | 計画スケジュールからの乖離（Phase 2 出力または対話で得た**意図した頻度**がある場合のみ判定。スケジュール式が一意の間隔に還元できない場合は判定せず実測値のみ提示 — RT-C16） |
| 🟠 ORANGE | CLEANUP_FAILURE | テスト後リソースの削除失敗 |
| 🟠 ORANGE | RTO_EXCEEDED | P90リストア時間が期待値（AWS の推定所要時間）の閾値倍超過。業務上の目標 RTO との比較ではない |
| 🟡 YELLOW | NO_VALIDATION_CONFIGURED | バリデーション未設定。ValidationStatus が全件 null、**または全件 TIMED_OUT（報告実績ゼロ = 検証基盤が存在しない可能性が高い）**で発火。意図的な RESTORE_ONLY 構成はこちらに該当する。検証ウィンドウを設定した計画の検証が進行中（VALIDATING）のときは出さない。検証ウィンドウのない計画のジョブは、しばらく VALIDATING の後に TIMED_OUT になるため、これには数えない |
| 🟡 YELLOW | PARTIAL_RESOURCE_COVERAGE | 一部リソースタイプのみテスト実行。ジョブが1件以上 COMPLETED になった種類だけをテスト済みに数える（RUNNING/PENDING・FAILED・ABORTED のジョブしかない種類はテスト済みに数えない） |
| 🟡 YELLOW | AGING_RECOVERY_POINTS | 古いリカバリポイントの使用 |
| 🟢 GREEN | ADEQUATE_TESTING | RED/ORANGE がなく、終了したジョブがすべて COMPLETED で、データをすべて取得でき、実行中（RUNNING/PENDING）のジョブがすべて失敗しても成功率が 95% 以上で、検証ウィンドウを設定した計画の検証が検証中（VALIDATING）のまま残っていない場合。本文には確かめた内容だけを書く（実測の成功率と件数、検証の結果（報告がなければ「未設定」。検証ウィンドウのない計画の VALIDATING のジョブは検証なしに数える）、スケジュール（計画 JSON のすべての計画をその計画のジョブと比べた場合だけ「意図した頻度どおり」。比べられない計画があれば計画名を付けて「一部未評価」、比べた計画がなければ「未評価」）） |

このほか、一部のデータを取得できなかった場合（`PARTIAL_ASSESSMENT`、YELLOW）は ADEQUATE_TESTING を取り下げ、代わりに **INCONCLUSIVE（YELLOW、判定不能）** を出します。不完全なデータから「適切」とは結論しません。実行中（RUNNING/PENDING）のジョブがあり、それがすべて失敗すると成功率が 95% を下回る場合（COMPLETED／（終了したジョブ＋実行中）< 0.95）も、結果が分からないため ADEQUATE_TESTING の代わりに INCONCLUSIVE を出します。検証ウィンドウを設定した計画の検証が検証中（VALIDATING）のまま残っている場合も、検証の FAILED が 1 件でも出れば ORANGE になるため、INCONCLUSIVE を出します。リストアテスト計画を一覧できない場合は、VALIDATING のジョブをすべて数えます。INCONCLUSIVE の本文には理由（実行中の件数とその場合の成功率、検証中の件数、または取得できなかったデータ）を書きます。95% 以上の場合は、ADEQUATE_TESTING の本文に実行中で未判定の件数を書きます。RED/ORANGE の指摘で「適切でない」と結論が出ている場合は、INCONCLUSIVE は足しません。

#### 出力内容

- **サマリー**: 総ジョブ数、成功率（COMPLETED／終了したジョブ。終了したジョブ = COMPLETED + FAILED + ABORTED。PENDING/RUNNING は別に数え、分母に入れない）、バリデーション合格率（SUCCESSFUL／検証の結果が出た完了ジョブ。結果は SUCCESSFUL・FAILED・TIMED_OUT。検証中（VALIDATING）は `validation_in_progress` として別に数え、HTML のレポートでは合格率の横にこの件数を出す）、平均リストア時間
- **検出事項**: 上記カテゴリに基づく Findings（推奨アクション付き）
- **RTO 分析**: リソースタイプ別の P50/P90/Max リストア時間
- **計画 vs 実績**（`--plan-json` 指定時）: スケジュール遵守、カバレッジ、バリデーション実行の突合。各計画は、計画 ARN に計画名を含むジョブとだけ比べる（計画 JSON の計画が1件のときも同じ）

#### 閾値のカスタマイズ

評価閾値は `scripts/assess_backup_restore.py` 冒頭の定数として定義されています。
組織のリスク許容度やポリシーに合わせて値を変更できます。

```python
# === Configurable Thresholds (Phase 3: Evaluate) ===
THRESHOLD_HIGH_FAILURE_RATE = 0.5
THRESHOLD_GREEN_WORST_CASE_SUCCESS = 0.95
THRESHOLD_VALIDATION_FAILING = 0.3
THRESHOLD_SCHEDULE_DEVIATION_FACTOR = 2
THRESHOLD_RTO_EXCEEDED_FACTOR = 2
THRESHOLD_AGING_DAYS = 7
THRESHOLD_AGING_RATIO = 0.2
THRESHOLD_BACKUP_JOB_FAILURES = 5

# 表示専用（HTML サマリカードの色）。判定には影響しない
KPI_GOOD_RATE = 0.9
KPI_WARN_RATE = 0.7
```

タイトル・免責文・フッタの generator 行は、同じスクリプト冒頭の `DISCLAIMER` /
`GENERATOR_LINE` 定数で定義しており、`report-templates/template-spec.md` の「固定文字列」「免責文」と
同一です。変更する場合は、両方をそろえてください。

##### デフォルト値の選定方針

- **HIGH_FAILURE_RATE (50%)**: リストアテストの半数以上が失敗している状態は、復旧能力に重大な疑義があります（RED）。**50%以下でも失敗が1件以上あれば RESTORE_TEST_FAILURES（ORANGE）が発火**し、失敗が検出されないまま GREEN（ADEQUATE_TESTING）になることを防ぎます
- **VALIDATION_FAILING（1件でも）**: 検証が明示的に失敗したことは、復元したデータの整合性が壊れていることを示すため、1件でも ORANGE にします（復元ジョブの失敗と同じ扱い）。`THRESHOLD_VALIDATION_FAILING`（30%）は VALIDATION_TIMED_OUT の判定だけに使い、検証対象のジョブの3割以上がタイムアウトした計画で発火します。計画の設定を取得できない場合、VALIDATION_TIMED_OUT は検証結果の報告実績が1件以上ある計画だけを判定し、報告実績ゼロ（全件 TIMED_OUT）は NO_VALIDATION_CONFIGURED（YELLOW）として扱います。実環境では RESTORE_ONLY 構成が全件 TIMED_OUT になるためです
- **GREEN_WORST_CASE_SUCCESS (95%)**: 実行中（RUNNING/PENDING）のジョブがある間は、それがすべて失敗しても成功率が 95% 以上の場合だけ GREEN にします。下回る場合は、実行中のジョブの結果で結論が変わりうるため INCONCLUSIVE にします
- **SCHEDULE_DEVIATION_FACTOR (2倍)**: 計画の2サイクル分以上遅延している場合は、一時的な遅延ではなく構造的な問題を示唆します
- **RTO_EXCEEDED_FACTOR (2倍)**: AWS が推定するリストア所要時間（ExpectedCompletionTimeMinutes）の2倍を超える場合は、異常な遅延とみなします。この判定は業務上の目標 RTO との比較ではありません。実測の P50/P90/最大値は「RTO 分析」に出るので、業務 RTO との比較はそれを使ってユーザーが行います
- **AGING_DAYS (7日)**: 日次バックアップ環境で7日より古いリカバリポイントを使っている場合は、RPO が形骸化しているおそれがあります
- **AGING_RATIO (20%)**: 上記に該当するジョブが2割を超える場合に警告します
- **BACKUP_JOB_FAILURES (5件)**: 実環境では一過性のジョブ失敗が日常的に発生するため、少数（1〜4件）は YELLOW、5件以上の継続的な失敗を ORANGE とします（Phase 1 の事前チェック）

これらは運用上の推奨デフォルト値であり、**特定の規制要件から導出したものではありません**。
貴社の規制対応部門の方針に合わせて調整してください。

#### 継続運用

Phase 3 は、実行した時点までの履歴を1回だけ評価します。継続的に確認するために、次の運用を案内します（実装コードは提供しません）。

- リストアテスト計画の頻度に合わせて Phase 3 を定期的に実行し、成功率や P90 リストア時間を前回の結果（`report/evaluation-*/evaluation.json`）と比べる
- リストアジョブの失敗は、Amazon EventBridge の `Restore Job State Change` イベントで通知できる
- AWS Backup Audit Manager のコントロール「Restore time for resources meet target」で、リストア所要時間が目標時間以内かを継続的に評価できる。レポートプランを作ると、日次のレポートを証跡として残せる
