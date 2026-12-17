# Required IAM Permissions

> This file is part of the `fsi-ransomware-recover` skill. It is loaded from SKILL.md when the corresponding step is reached.

Read-only permissions used by the script (shared across Phase 1 / Phase 3).
The `ec2:*` / `iam:*` permissions are used to collect environment-constraint information for
Phase 2 (default VPC, subnets, restore IAM role). If permissions are missing, the affected
checks are skipped and reported explicitly as PARTIAL_ASSESSMENT.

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

## Profile separation

When an AI agent runs this skill, **we strongly recommend giving the agent a profile that has only the read-only permissions above**. The assessment scripts (Phase 1/3) call read-only APIs only, but deploying the generated template (`aws cloudformation deploy`) and remediation require write permissions. **A human should run those with a separate profile that has write permissions.**

Profile separation denies unintended changes **at the IAM level only when the write credentials are not reachable from the agent**: for example, the human runs the write commands in a separate shell or on a separate machine, or the agent's environment holds no valid session (such as an IAM Identity Center/SSO session) for the write profile. If the write-capable profile is defined in the same `~/.aws/config` (or credentials file) that the agent can read and has a valid session, IAM does not stop the agent: a misunderstanding or a prompt injection can lead the agent to run `aws cloudformation deploy --profile <write profile>` or to relax a Vault Lock or vault access policy.

- When a write-capable profile is reachable from the agent's environment, **do not enable auto-approval** of commands in the agent runtime; review every command before it runs. This applies to any write-capable credentials reachable from the agent, including the profile selected for the assessment: if it can itself write (for example, an administrator SSO profile used for both assessment and changes), write credentials are reachable
- The skill's approval rule (RT-C17) is a prompt-level defense: the agent never runs write operations itself and only presents the commands for a human to run. Profile separation strengthens it mechanically only under the condition above; it is not a guarantee on its own
