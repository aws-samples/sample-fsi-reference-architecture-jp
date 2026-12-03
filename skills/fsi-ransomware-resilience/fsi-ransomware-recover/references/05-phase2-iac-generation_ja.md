# Phase 2 拡張: IaC テンプレート生成

> 本ファイルは `fsi-ransomware-recover` スキルの一部であり、該当ステップに到達した時点で SKILL_ja.md から参照される。

Phase 2 のパラメータシート（JSON）を入力として、CloudFormation テンプレートを自動生成できます。

```bash
python3 scripts/generate_cfn.py --input <PHASE2_OUTPUT.json> --format yaml
```

##### パラメータ

- `--input`: Phase 2 で出力された JSON ファイルのパス
- `--format`: 出力形式 — `yaml`（デフォルト）または `json`
- `plans[].include_vaults`（必須）: 対象Vaultの正確なARN、または明示的な`["*"]`
- `plans[].selections[].protected_resource_arns`（必須）: 対象リソースの正確なARN、または明示的な`["*"]`

どちらかの対象範囲フィールドが欠落・空の場合、generatorはfail-closedで停止します。暗黙に`*`を挿入しません。ワイルドカードは承認済みPhase 2 JSONに明記されている場合だけ受け付け、警告を出します。

`metadata_overrides` は null か、キーが英字で始まり英数字とドットだけからなり（例: `dbSubnetGroupName`、`windowsConfiguration.activeDirectoryId`）、値が文字列（リストは JSON 配列の文字列）のオブジェクトでなければなりません。そうでなければ generator は fail-closed で停止します。条件を満たす項目は、そのまま `RestoreMetadataOverrides` に出力します。安全な復元の既定値を弱める値（`publiclyAccessible=true`、`iamInstanceProfileName=UseBackedUpValue`、`restoreACLs=true`）が含まれる場合、generator はテンプレートを生成したうえで警告を出し、`Metadata.SecurityWarning` とテンプレート先頭の SECURITY WARNING 行を追加します。デプロイの前に、本番データの復元コピーへの到達性や権限が既定より広がることを、ユーザーに確認してください。

また、2 つの計画、またはすべての計画を通した 2 つのセレクションが同じ CloudFormation の論理 ID になる場合（アンダースコアや大文字小文字だけが違う名前、2 つの計画で同じセレクション名）と、生成したテンプレートに下の 2 種類以外のリソースタイプが含まれる場合も、generator は fail-closed で停止します。

##### 生成されるリソース

- `AWS::Backup::RestoreTestingPlan` — リストアテスト計画
- `AWS::Backup::RestoreTestingSelection` — リソースタイプ別セレクション（計画に DependsOn）
- IAM ロール — 常に `RestoreTestingRoleArn` Parameter として出力します。既定値は、Phase 1 で検出されたロール ARN か、ユーザーが確認したロール ARN です。ロールが不明な場合は既定値を付けず、デプロイ時の指定を必須にします。generator はロール ARN を推測しません。

##### 使い方

1. Phase 2 の対話を完了し、パラメータシート JSON を取得します。このセッションの Phase 2 の対話で作っていない計画 JSON（前のセッションで保存したもの、ファイルで受け取ったものなど）を使う場合は、先に計画・スケジュール・対象範囲（`include_vaults`、`protected_resource_arns`）・検証ウィンドウ・`metadata_overrides` をユーザーに示し、確認を得てから生成しなければなりません（MUST）
2. `generate_cfn.py` でテンプレートを生成します
3. 生成したテンプレートは参考・サンプルであり、動作と整合性は保証されません。デプロイ前にレビューし、初回は非本番環境で検証することをユーザーに伝えます（RT-C20）
4. `IncludeVaults`と各`ProtectedResourceArns`が承認済みPhase 2 JSONと完全一致することを確認します。生成後テンプレートへ対象範囲を手修正せず、JSONを修正して再生成します。あわせて、`Resources` の下のリソースの種類（Type）が `AWS::Backup::RestoreTestingPlan` と `AWS::Backup::RestoreTestingSelection` だけであることを確かめます（例: `grep -nE '^[[:space:]]*"?Type"?:' <テンプレート>` で一覧する。これ以外に出てよいのは `String` などのパラメータの型だけ）。それ以外のリソースタイプ（例: `AWS::IAM::Role`）があれば、そのテンプレートをデプロイ用に示してはなりません。ユーザーに伝えて破棄し、承認済みの JSON から生成し直します。この場合 generator 自身も停止しますが、生成後に編集されたテンプレートもこの確認で見つけます
5. **ユーザー自身が** `aws cloudformation deploy` でデプロイします。AI エージェントは、
   ユーザーから依頼された場合でも、デプロイコマンドを自分で実行してはなりません（RT-C17）。
   コマンドを提示し、ユーザーに実行してもらいます。推奨構成: エージェントには読み取り専用
   プロファイルを渡し、デプロイは書き込み権限を持つ別プロファイルで人間が実行する（この分離が
   IAM で効く条件は [07-iam-permissions_ja.md](07-iam-permissions_ja.md) の「プロファイル分離の推奨」参照）

##### サンプル

```bash
# サンプル入力でテスト
python3 scripts/generate_cfn.py --input scripts/sample-plan.json --format yaml

# バリデーション
aws cloudformation validate-template --template-body file://output.yaml
```

---
