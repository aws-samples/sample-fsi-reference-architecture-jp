# Phase 1 代替モード: スクリプト提示モードと対話型（ヒアリング）モード

> 本ファイルは `fsi-ransomware-recover` スキルの一部であり、該当ステップに到達した時点で SKILL_ja.md から参照される。

## 自動実行 Phase 1 の出力先

自動実行の Phase 1 を開始する前に、必ず `fsi-ransomware-recover/report/` を一覧し、同日の次の連番ディレクトリを作成します。1回の自動評価で生成した成果物は、すべて次の正準ディレクトリに保存しなければなりません。

```
fsi-ransomware-recover/report/assessment-{YYYYMMDD}-{NN}/
├── assessment.json
├── html/
│   └── assessment-report.html
└── md/
    └── assessment-report.md
```


`WORKSPACE_ROOT`はチャット/セッションを起動したディレクトリです。スキルソース（例:
`$WORKSPACE_ROOT/.kiro/skills/fsi-ransomware-recover`）は別に解決し、成果物ルートは
`$WORKSPACE_ROOT/fsi-ransomware-recover`とします。`report/`作成前にスキルソースへ`cd`しては
なりません。実行時データが配布スキルへ混入するためです。解決済みスクリプトパスを直接実行し、
成果物は絶対パスで提示します。

要求された各形式を、対応するファイルへリダイレクトして保存します。ユーザーが1形式だけを指定した場合はその形式だけで構いませんが、正準パスを使用します。Phase 2 に進む場合は JSON を `assessment.json` として残します。ユーザーが別の出力先を明示した場合を除き、Phase 1 の成果物を `/tmp`、場当たり的な `reports/`、またはスキルのソースディレクトリに書き出してはなりません。生成後は絶対パスをユーザーに提示します。

- `{YYYYMMDD}`: 生成日（ローカルタイム8桁）
- `{NN}`: 同日の `assessment-` ディレクトリの次の連番（`01` から開始、2桁ゼロパディング）

---

#### スクリプト提示モード

##### ワークフロー

1. 別の実行環境でユーザーが使うProfile/認証情報とリージョンを確認します。AI環境ではProfile探索やSTSを実行せず、選択した実行環境の認証情報はユーザー側で検証してもらいます
2. 以下の実行コマンドを提示します：

```bash
# Phase 1: Assess（構成評価）
uvx --with boto3 --python 3.12 python scripts/assess_backup_restore.py \
    --profile <PROFILE> --region <REGION> --phase assess --output json --lang ja

# Phase 3: Evaluate（テスト結果評価）— テスト計画設定済みの場合
uvx --with boto3 --python 3.12 python scripts/assess_backup_restore.py \
    --profile <PROFILE> --region <REGION> --phase evaluate --days 90 --output json --lang ja

# Phase 1 + 3 統合
uvx --with boto3 --python 3.12 python scripts/assess_backup_restore.py \
    --profile <PROFILE> --region <REGION> --phase full --output json --lang ja
```

3. ユーザーが実行結果の JSON を貼付します
4. AI が JSON を解釈し、以下を提示します：
   - 検出事項のサマリー（RED → ORANGE → YELLOW の優先順）
   - 各 Finding の説明と推奨アクション
   - Phase 2（計画生成）への誘導（必要に応じて）

##### スクリプトの入手

- 本スキルの `scripts/` ディレクトリからコピー
- リポジトリからクローン

##### 注意事項

- `uvx --with boto3` が使用できない環境では `pip install boto3` 後に `python3 scripts/assess_backup_restore.py` で直接実行可能です
- JSON 出力が長い場合、ファイルにリダイレクト（`> result.json`）してから内容を貼付してもらいます
- スクリプトは**リードオンリー操作のみ**です（RT-C6）。対象環境に変更は加えません

---

#### 対話型（ヒアリング）モード

API アクセス権限がない場合に、ヒアリングベースでリストアテスト準備状況を評価します。

##### 対話ルール

- 一問一答の原則に従います（RT-C3）
- 各ステップで 1〜2 項目ずつ確認します
- 「わからない」は「不明」として記録します
- 全ステップ完了後に評価結果を一覧で提示します

##### ヒアリング項目

**Step 1: 環境概要**
- アカウント数（単一 / マルチ）、リージョン、主なリソースタイプ

**Step 2: バックアップ計画**
- AWS Backup 使用有無、プラン数、対象リソース、頻度、直近ジョブ失敗の有無

**Step 3: リストアテスト計画**
- テスト計画の設定有無、頻度、対象リソース、バリデーションウィンドウ
- 未設定の場合: 手動テストの実績

**Step 4: Vault 保護構成**
- Vault Lock（Compliance / Governance / 未設定）
- LAG Vault、クロスリージョン/クロスアカウントコピーの有無

**Step 5: 監査構成（任意）**
- Backup Audit Manager の設定有無

##### 評価結果の提示

| # | チェック項目 | 判定 | 根拠ステップ |
|---|---|---|---|
| 0a | 保護リソースの存在 | OK / NG / 不明 | Step 2 |
| 0b | バックアップジョブ失敗 | OK / NG / 不明 | Step 2 |
| 1 | リストアテスト計画の存在 | OK / NG / 不明 | Step 3 |
| 2 | リソースタイプカバレッジ | OK / NG / 不明 | Step 3 vs Step 2 |
| 3 | バリデーションウィンドウ | OK / NG / 不明 | Step 3 |
| 4 | バックアップデータの分離保護（存在確認） | あり / なし / 不明 | Step 4 |
| 5 | Audit Manager | OK / NG / 不明 | Step 5 |

**判定ルール（Check 1 が NG の場合）:**
リストアテスト計画が存在しない（Check 1 = NG）場合、Check 2（リソースタイプカバレッジ）と
Check 3（バリデーションウィンドウ）は**「対象外（計画なし）」**とし、独立した NG 判定を
行いません。これらはテスト計画の設定内容を評価する項目であり、計画が無いことの影響は
Check 1 の判定に集約します（スクリプト実行モードの判定ロジックと同一です）。

**重要**: 対話型評価はユーザーの自己申告に基づきます。客観的な評価が必要な場合はスクリプト提示モードを推奨してください。

##### 評価結果レポートの生成（MUST）

ヒアリング完了・評価結果提示の後、HTML および Markdown 形式のレポートファイルを自動生成します。

**手順:**

1. `report-templates/template-spec.md` を読み込み、仕様を把握する
2. `report-templates/assessment-report-template.html` のスタイル・構造を完全に踏襲する
3. サンプルデータ部分のみを、実際のヒアリング結果・評価結果で差し替える
4. 以下のディレクトリに出力する:

```
fsi-ransomware-recover/report/assessment-{YYYYMMDD}-{NN}/
├── html/
│   └── assessment-report.html
└── md/
    └── assessment-report.md
```

- `{YYYYMMDD}`: 生成日（ローカルタイム 8 桁）
- `{NN}`: 同日内の連番（`01` から開始、2 桁ゼロパディング）
- 生成前に `report/` 配下をリストアップし、同日の既存ディレクトリから連番を決定する
- 生成完了後、保存先の**絶対パス**をユーザーに提示する

**Constraints:**
- テンプレートの CSS・レイアウト・配色を変更してはならない。変更してよいのはデータ部分のみである
- レポート内に規制条文番号を含めてはならない（RT-C2）
- 免責文をフッターに必ず含めること

---
