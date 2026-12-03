# 必要な IAM 権限

> 本ファイルは `fsi-ransomware-recover` スキルの一部であり、該当ステップに到達した時点で SKILL_ja.md から参照される。

スクリプト（Phase 1 / Phase 3 共通）が使用するリードオンリー権限です。
`ec2:*` / `iam:*` は Phase 2 で使う環境制約情報（デフォルト VPC・サブネット・リストア用 IAM ロール）の
収集に使用します。権限が不足している場合、該当チェックはスキップされ PARTIAL_ASSESSMENT として
レポートに明示されます。

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "backup:ListBackupPlans",
        "backup:GetBackupPlan",
        "backup:ListBackupVaults",
        "backup:DescribeBackupVault",
        "backup:ListProtectedResources",
        "backup:ListRestoreTestingPlans",
        "backup:GetRestoreTestingPlan",
        "backup:ListRestoreTestingSelections",
        "backup:GetRestoreTestingSelection",
        "backup:ListRestoreJobs",
        "backup:ListBackupJobs",
        "backup:ListFrameworks",
        "backup:DescribeFramework",
        "ec2:DescribeVpcs",
        "ec2:DescribeSubnets",
        "iam:ListEntitiesForPolicy",
        "iam:GetRole"
      ],
      "Resource": "*"
    }
  ]
}
```

## プロファイル分離の推奨

本スキルを AI エージェントで使う場合、**エージェントに渡すプロファイルは、上記の読み取り専用権限だけで構成することを強く推奨します**。評価スクリプト（Phase 1/3）は読み取り API しか呼びませんが、テンプレートのデプロイ（`aws cloudformation deploy`）や是正作業には書き込み権限が必要です。これらは、**書き込み権限を持つ別のプロファイルで人間が実行してください**。

プロファイル分離で意図しない環境変更を **IAM のレベルで拒否できるのは、書き込み用の認証情報がエージェントから届かない場合に限ります**。たとえば、書き込みのコマンドを人間が別のシェルや別のマシンで実行する場合や、エージェントの環境に書き込み用プロファイルの有効なセッション（IAM Identity Center/SSO のセッションなど）がない場合です。書き込み用プロファイルが、エージェントの読める同じ `~/.aws/config`（または credentials ファイル）にあり、有効なセッションがある場合、IAM はエージェントを止めません。誤解やプロンプトインジェクションによって、エージェントが `aws cloudformation deploy --profile <書き込み用>` を実行したり、Vault Lock や Vault アクセスポリシーを緩めたりする可能性があります。

- 書き込み用プロファイルがエージェントの環境から届く場合は、エージェントのランタイムでコマンドの**自動承認を有効にしないでください**。実行前にすべてのコマンドを確認してください。評価に選んだプロファイル自体が書き込める場合（評価と変更の両方に使う管理者の SSO プロファイルなど）も、書き込み用の認証情報が届く場合に当たります
- スキル内の承認ルール（RT-C17）はプロンプトレベルの防御です。エージェントは書き込み操作を自分で実行せず、人が実行するコマンドを示すだけにします。プロファイル分離がこれを機械的に補強するのは上記の条件を満たす場合だけで、それだけで保証になるものではありません
