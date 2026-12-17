#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Generate CloudFormation template from Phase 2 restore testing plan JSON.

Reads a Phase 2 plan output JSON (conforming to phase2-plan-output-schema.json)
and generates a CloudFormation YAML template that creates:
  - AWS::Backup::RestoreTestingPlan
  - AWS::Backup::RestoreTestingSelection (one per selection)

Usage:
  python3 generate_cfn.py --input plan.json [--output template.yaml]
  python3 generate_cfn.py --input plan.json --format json  # CloudFormation JSON output

If --output is omitted, prints to stdout.
"""

import argparse
import json
import re
import sys
from pathlib import Path


SUPPORTED_RESOURCE_TYPES = {
    "Aurora",
    "DocumentDB",
    "DynamoDB",
    "EBS",
    "EC2",
    "EFS",
    "FSx",
    "Neptune",
    "RDS",
    "S3",
}


def _require_explicit_scope(obj: dict, field: str, path: str) -> list[str]:
    """Return a required non-empty list of scope strings or fail closed."""
    value = obj.get(field)
    valid = (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(item, str) and item.strip() for item in value)
    )
    if not valid:
        print(
            f"Error: Missing or invalid required field '{path}'. "
            "Specify one or more explicit ARNs. To intentionally target all, "
            'set the field to ["*"].',
            file=sys.stderr,
        )
        sys.exit(1)
    if "*" in value:
        print(
            f"WARNING: '{path}' explicitly contains '*'. All matching resources "
            "or vaults are in scope; confirm this breadth is intentional and approved.",
            file=sys.stderr,
        )
    return value

def _validation_error(message: str) -> None:
    """Print one actionable validation error and stop without a traceback."""
    print(f"Error: {message}", file=sys.stderr)
    sys.exit(1)


# RestoreMetadataOverrides keys: a letter, then letters, digits, or dots (dotted keys such
# as windowsConfiguration.activeDirectoryId are used for FSx). Anything else (spaces,
# colons, quotes, newlines) is rejected so that a key can never change the template's
# structure. Values must be strings (list values are JSON-array strings, as documented
# in phase2-plan-output-schema.json).
_OVERRIDE_KEY_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9.]*")

# The only resource types this generator emits. Anything else in the output means the
# input changed the template's structure, so generation stops.
ALLOWED_RESOURCE_TYPES = {
    "AWS::Backup::RestoreTestingPlan",
    "AWS::Backup::RestoreTestingSelection",
}


def _validate_metadata_overrides(metadata, path: str) -> None:
    """Fail closed unless metadata_overrides is null or an object of safe key -> string."""
    if metadata is None:
        return
    if not isinstance(metadata, dict):
        _validation_error(
            f"'{path}.metadata_overrides' must be an object of key -> string, or null."
        )
    for key, value in metadata.items():
        if not isinstance(key, str) or not _OVERRIDE_KEY_PATTERN.fullmatch(key):
            _validation_error(
                f"Invalid key {key!r} in '{path}.metadata_overrides'. Keys must start with "
                "a letter and contain only letters, digits, and dots (for example "
                "dbSubnetGroupName or windowsConfiguration.activeDirectoryId)."
            )
        if not isinstance(value, str):
            _validation_error(
                f"Value of '{path}.metadata_overrides.{key}' must be a string; got "
                f"{type(value).__name__}. Write list values as JSON-array strings "
                '(for example "[\\"sg-0123\\"]").'
            )


def _check_logical_id_collisions(plan: dict) -> None:
    """Fail closed when two plans or selections map to the same logical ID.

    Logical IDs drop underscores and capitalize words, so names such as sel_a_1 / sel_a1
    or Plan_A / plan_a, and the same selection name in two plans, would otherwise make
    one resource silently overwrite another.
    """
    seen = {}
    for plan_index, p in enumerate(plan["plans"]):
        entries = [
            (_to_logical_id(p.get("plan_name", "")) + "Plan", f"plans[{plan_index}].plan_name")
        ]
        for selection_index, s in enumerate(p.get("selections", [])):
            entries.append(
                (
                    _to_logical_id(s.get("selection_name", "")) + "Selection",
                    f"plans[{plan_index}].selections[{selection_index}].selection_name",
                )
            )
        for logical_id, path in entries:
            if logical_id in seen:
                _validation_error(
                    f"'{seen[logical_id]}' and '{path}' map to the same CloudFormation "
                    f"logical ID '{logical_id}', so one would overwrite the other. Give "
                    "every plan and every selection (across all plans) a name that differs "
                    "by more than underscores or letter case."
                )
            seen[logical_id] = path


def _check_resource_types(template: dict) -> None:
    """Fail closed if the generated template holds any resource type other than Backup's two."""
    other = sorted(
        {
            str(r.get("Type"))
            for r in template.get("Resources", {}).values()
            if r.get("Type") not in ALLOWED_RESOURCE_TYPES
        }
    )
    if other:
        _validation_error(
            f"The generated template contains unexpected resource types {other}. "
            "Only AWS::Backup::RestoreTestingPlan and AWS::Backup::RestoreTestingSelection "
            "are allowed; the template was not written."
        )

def load_plan(path: str) -> dict:
    """Load and validate Phase 2 plan JSON."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            plan = json.load(f)
    except FileNotFoundError:
        print(f"Error: Input file not found: {path}", file=sys.stderr)
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(
            f"Error: Invalid JSON in input file '{path}' "
            f"(line {e.lineno}, column {e.colno}): {e.msg}\n"
            f"Please provide a valid Phase 2 plan JSON conforming to "
            f"phase2-plan-output-schema.json.",
            file=sys.stderr,
        )
        sys.exit(1)

    # Basic validation
    required = ["region", "account_id", "plans"]
    for field in required:
        if field not in plan:
            print(f"Error: Missing required field '{field}' in plan JSON.", file=sys.stderr)
            sys.exit(1)

    if not plan["plans"]:
        print("Error: No plans defined in plan JSON.", file=sys.stderr)
        sys.exit(1)

    # Name validation: AWS Backup restore testing plan / selection names
    # allow only alphanumeric characters and underscores (hyphens are rejected
    # by the API and cause CloudFormation deployment failures).
    name_pattern = re.compile(r"^[A-Za-z0-9_]+$")
    for plan_index, p in enumerate(plan["plans"]):
        _require_explicit_scope(
            p, "include_vaults", f"plans[{plan_index}].include_vaults"
        )
        for selection_index, selection in enumerate(p.get("selections", [])):
            selection_path = f"plans[{plan_index}].selections[{selection_index}]"
            resource_type = selection.get("resource_type")
            if resource_type not in SUPPORTED_RESOURCE_TYPES:
                _validation_error(
                    f"'{selection_path}.resource_type' must be one of "
                    f"{sorted(SUPPORTED_RESOURCE_TYPES)}; got {resource_type!r}."
                )
            _require_explicit_scope(
                selection,
                "protected_resource_arns",
                f"{selection_path}.protected_resource_arns",
            )
            _validate_metadata_overrides(selection.get("metadata_overrides"), selection_path)
        start_window = p.get("start_window_hours")
        if type(start_window) is not int or not 1 <= start_window <= 168:
            _validation_error(
                f"'plans[{plan_index}].start_window_hours' must be an "
                "explicitly confirmed integer from 1 to 168."
            )
        timezone = p.get("schedule_timezone")
        if not isinstance(timezone, str) or not timezone.strip():
            _validation_error(
                f"'plans[{plan_index}].schedule_timezone' must be explicit."
            )
        if p.get("recovery_point_selection") not in {"LATEST", "RANDOM"}:
            _validation_error(
                f"'plans[{plan_index}].recovery_point_selection' must be "
                "LATEST or RANDOM."
            )
        window = p.get("recovery_point_age_days")
        if type(window) is not int or not 1 <= window <= 365:
            _validation_error(
                f"'plans[{plan_index}].recovery_point_age_days' must be "
                "an explicitly confirmed integer from 1 to 365."
            )

        for label, value in [("plan_name", p.get("plan_name", ""))] + [
            ("selection_name", s.get("selection_name", "")) for s in p.get("selections", [])
        ]:
            if not name_pattern.match(value or ""):
                print(
                    f"Error: Invalid {label} '{value}'. AWS Backup restore testing "
                    f"names must consist of only alphanumeric characters and "
                    f"underscores (no hyphens). "
                    f"Suggestion: '{(value or '').replace('-', '_')}'",
                    file=sys.stderr,
                )
                sys.exit(1)

    _check_logical_id_collisions(plan)
    return plan


# RestoreMetadataOverrides values that make a restored copy of production data
# more reachable or more privileged than AWS Backup's secure inferred defaults.
# Keys are case-insensitive in AWS Backup, so both keys and values are compared
# in lower case.
_WEAKENING_OVERRIDES = {
    "publiclyaccessible": "true",
    "iaminstanceprofilename": "usebackedupvalue",
    "restoreacls": "true",
}


def _weakening_overrides(metadata) -> list:
    """Return "key=value" strings for overrides that weaken restore defaults."""
    if not isinstance(metadata, dict):
        return []
    found = []
    for key, value in metadata.items():
        weak = _WEAKENING_OVERRIDES.get(str(key).lower())
        if weak is not None and str(value).strip().lower() == weak:
            found.append(f"{key}={value}")
    return found


def _is_sub_daily(schedule: str) -> bool:
    """Return True when the schedule clearly fires more than once per day.

    Conservative heuristic: rate() below 24 hours, or a cron expression whose
    minute/hour field is not a single fixed number (e.g. "*", "*/6", "0-5", "1,13").
    Restore testing restores real resources on every cycle, so sub-daily schedules
    multiply cost dramatically (a documented incident reached ~$1,800/month from an
    unattended hourly plan).
    """
    txt = (schedule or "").strip().lower()
    m = re.match(r"^rate\((\d+)\s+(minute|hour|day)s?\)$", txt)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        return unit == "minute" or (unit == "hour" and n < 24)
    m = re.match(r"^cron\(([^)]*)\)$", txt)
    if m:
        fields = m.group(1).split()
        if len(fields) >= 2:
            return not (fields[0].isdigit() and fields[1].isdigit())
    return False


def generate_cfn_template(plan_data: dict) -> dict:
    """Generate CloudFormation template dict from plan data."""
    resources = {}
    outputs = {}
    weakened_selections = []

    for plan_idx, plan in enumerate(plan_data["plans"]):
        plan_name = plan["plan_name"]
        plan_logical_id = _to_logical_id(plan_name) + "Plan"

        # Recovery point selection mapping
        rp_selection = plan["recovery_point_selection"]
        algorithm = "LATEST_WITHIN_WINDOW" if rp_selection == "LATEST" else "RANDOM_WITHIN_WINDOW"
        selection_window = plan["recovery_point_age_days"]

        # RestoreTestingPlan resource
        recovery_point_selection = {
            "Algorithm": algorithm,
            "IncludeVaults": plan["include_vaults"],
            "RecoveryPointTypes": ["SNAPSHOT"],
        }
        recovery_point_selection["SelectionWindowDays"] = selection_window

        resources[_new_logical_id(resources, plan_logical_id)] = {
            "Type": "AWS::Backup::RestoreTestingPlan",
            "Properties": {
                "RestoreTestingPlanName": plan_name,
                "ScheduleExpression": plan["schedule"],
                "StartWindowHours": plan["start_window_hours"],
                "RecoveryPointSelection": recovery_point_selection,
            },
        }

        if _is_sub_daily(plan.get("schedule", "")):
            print(
                f"WARNING: plan '{plan_name}' has a sub-daily schedule "
                f"({plan.get('schedule')}). Restore testing restores real resources "
                "on EVERY cycle; sub-daily execution multiplies AWS charges "
                "(an unattended hourly plan has cost ~$1,800/month). "
                "Confirm this frequency is intentional.",
                file=sys.stderr,
            )

        resources[plan_logical_id]["Properties"]["ScheduleExpressionTimezone"] = plan[
            "schedule_timezone"
        ]

        # Outputs
        outputs[f"{plan_logical_id}Arn"] = {
            "Description": f"ARN of restore testing plan: {plan_name}",
            "Value": {"Fn::GetAtt": [plan_logical_id, "RestoreTestingPlanArn"]},
        }

        # RestoreTestingSelection resources
        for sel_idx, selection in enumerate(plan.get("selections", [])):
            sel_name = selection["selection_name"]
            sel_logical_id = _to_logical_id(sel_name) + "Selection"

            sel_properties = {
                "RestoreTestingPlanName": {"Ref": plan_logical_id},
                "RestoreTestingSelectionName": sel_name,
                "ProtectedResourceType": selection["resource_type"],
                "IamRoleArn": _get_iam_role_arn(plan_data),
                "ProtectedResourceArns": selection["protected_resource_arns"],
            }

            # Validation window
            val_window = selection.get("validation_window_hours")
            if val_window and val_window > 0:
                sel_properties["ValidationWindowHours"] = val_window

            # Metadata overrides (e.g., subnet for non-default VPC)
            metadata = selection.get("metadata_overrides")
            if metadata:
                sel_properties["RestoreMetadataOverrides"] = metadata
                weakening = _weakening_overrides(metadata)
                if weakening:
                    weakened_selections.append(sel_name)
                    print(
                        f"WARNING: selection '{sel_name}' overrides a secure restore "
                        f"default ({', '.join(weakening)}). The restored copy of "
                        "production data becomes more reachable or more privileged "
                        "during the validation window. Confirm this is intentional "
                        "and approved.",
                        file=sys.stderr,
                    )

            resources[_new_logical_id(resources, sel_logical_id)] = {
                "Type": "AWS::Backup::RestoreTestingSelection",
                "DependsOn": plan_logical_id,
                "Properties": sel_properties,
            }

    # Assemble template
    template = {
        "AWSTemplateFormatVersion": "2010-09-09",
        "Description": _generate_description(plan_data),
        "Metadata": {
            "Generator": "fsi-ransomware-recover/generate_cfn.py",
            "Warning": (
                "This template is a sample generated by fsi-ransomware-recover; its "
                "behavior and consistency are not guaranteed. "
                "Restore testing restores real resources into this account on every "
                "scheduled cycle, consuming cost, quotas, and capacity. Review the "
                "selection scope and validate in a non-production account first. "
                "You are responsible for reviewing this template and for all AWS charges."
            ),
            "SourcePlan": plan_data.get("assessment_source", "Phase 2 output"),
            **(
                {
                    "CostWarning": (
                        "One or more plans use a sub-daily schedule. Restore tests "
                        "run and restore real resources on every cycle; verify the "
                        "frequency and expected AWS charges before deploying."
                    )
                }
                if any(_is_sub_daily(p.get("schedule", "")) for p in plan_data.get("plans", []))
                else {}
            ),
            **(
                {
                    "SecurityWarning": (
                        "Selections "
                        + ", ".join(weakened_selections)
                        + " override a secure restore default (publiclyAccessible, "
                        "iamInstanceProfileName=UseBackedUpValue, or restoreACLs). "
                        "Restored copies of production data become more reachable or "
                        "more privileged during the validation window; confirm this "
                        "is intentional before deploying."
                    )
                }
                if weakened_selections
                else {}
            ),
            "GeneratedFor": {
                "AccountId": plan_data.get("account_id", ""),
                "Region": plan_data.get("region", ""),
            },
        },
        "Resources": resources,
        "Outputs": outputs,
    }

    # Always expose the restore role as a parameter. Use the role detected by
    # Phase 1 or confirmed by the user as the default; never guess one.
    iam_req = plan_data.get("iam_requirements", {})
    role_param = {
        "Type": "String",
        "Description": "ARN of the IAM role for restore testing execution",
    }
    if iam_req.get("role_arn") or iam_req.get("role_name"):
        # Prefer the full ARN (preserves role paths like "service-role/")
        # detected by Phase 1 (environment_readiness.restore_iam_role_arn).
        role_param["Default"] = iam_req.get("role_arn") or (
            f"arn:aws:iam::{plan_data['account_id']}:role/{iam_req['role_name']}"
        )
    else:
        role_param["Description"] = (
            "ARN of an existing IAM role with "
            "AWSBackupServiceRolePolicyForRestores. "
            "Required at deployment because the restore role was not confirmed."
        )
        print(
            "WARNING: restore IAM role is unknown. "
            "Parameter 'RestoreTestingRoleArn' has no default "
            "and must be supplied at deployment.",
            file=sys.stderr,
        )
    template["Parameters"] = {"RestoreTestingRoleArn": role_param}

    _check_resource_types(template)
    return template


def _new_logical_id(resources: dict, logical_id: str) -> str:
    """Return logical_id, failing closed if a resource already uses it (never overwrite)."""
    if logical_id in resources:
        _validation_error(
            f"Two plans or selections map to the same CloudFormation logical ID "
            f"'{logical_id}'; the template was not generated. Rename them so that they "
            "differ by more than underscores or letter case."
        )
    return logical_id


def _generate_description(plan_data: dict) -> str:
    """Generate template description."""
    plan_count = len(plan_data["plans"])
    sel_count = sum(len(p.get("selections", [])) for p in plan_data["plans"])
    return (
        f"AWS Backup Restore Testing Plan - "
        f"{plan_count} plan(s), {sel_count} selection(s). "
        f"Generated from Phase 2 output for account {plan_data.get('account_id', 'N/A')}."
    )


def _to_logical_id(name: str) -> str:
    """Convert a name to a valid CloudFormation logical ID."""
    # Remove non-alphanumeric chars and capitalize words
    parts = []
    for char in name:
        if char.isalnum():
            parts.append(char)
        elif parts and parts[-1] != "_":
            parts.append("_")
    # Split on underscore/dash and capitalize
    result = "".join(word.capitalize() for word in "".join(parts).split("_") if word)
    # Ensure starts with letter
    if result and not result[0].isalpha():
        result = "R" + result
    return result or "RestoreTestPlan"


def _get_iam_role_arn(plan_data: dict) -> dict:
    """Return the restore role reference; the role itself is always a parameter."""
    return {"Ref": "RestoreTestingRoleArn"}


def to_yaml(template: dict) -> str:
    """Convert template dict to YAML string (without PyYAML dependency)."""
    # Simple YAML serializer for CloudFormation (avoids PyYAML dependency)
    lines = [
        "# =====================================================================",
        "# IMPORTANT - READ BEFORE DEPLOYING",
        "# - This template is a SAMPLE generated by fsi-ransomware-recover.",
        "#   Its behavior and consistency are not guaranteed.",
        "# - Restore testing RESTORES REAL RESOURCES into this account on every",
        "#   scheduled cycle. With wildcard selections (*), ALL protected",
        "#   resources -- including large production databases -- are restored,",
        "#   consuming cost, service quotas, and capacity.",
        "# - Review the selection scope and validate in a NON-PRODUCTION account",
        "#   before deploying to production.",
        "# - Deploying may conflict with an existing plan of the same name.",
        "# - You are responsible for reviewing this template and for all AWS",
        "#   charges incurred by restore tests.",
        "# =====================================================================",
    ]
    schedules = [
        r.get("Properties", {}).get("ScheduleExpression", "")
        for r in template.get("Resources", {}).values()
        if r.get("Type") == "AWS::Backup::RestoreTestingPlan"
    ]
    if any(_is_sub_daily(x) for x in schedules):
        lines[-1:-1] = [
            "# - COST WARNING: a SUB-DAILY schedule is configured. Restore tests run",
            "#   and restore real resources on every cycle; an unattended hourly",
            "#   plan has cost ~$1,800/month. Confirm the frequency is intentional.",
        ]
    if template.get("Metadata", {}).get("SecurityWarning"):
        lines[-1:-1] = [
            "# - SECURITY WARNING: one or more selections override a secure restore",
            "#   default (see Metadata.SecurityWarning). Restored copies of",
            "#   production data become more reachable or more privileged.",
        ]
    _yaml_dump(template, lines, indent=0)
    return "\n".join(lines) + "\n"


def _yaml_str(value) -> str:
    """Serialize a string as a safely escaped, double-quoted YAML scalar.

    Always quoting avoids the whole class of plain-scalar pitfalls
    (":", "#", "-", "yes/no/on/off", leading zeros, etc.), and escaping
    covers embedded quotes, backslashes, and control characters.
    """
    s = str(value)
    s = s.replace("\\", "\\\\").replace('"', '\\"')
    s = s.replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
    return f'"{s}"'


_YAML_PLAIN_KEY = re.compile(r"[A-Za-z][A-Za-z0-9.:_]*")


def _yaml_key(key) -> str:
    """Emit a mapping key plain when it is safe (logical IDs, Fn::GetAtt, dotted keys);
    otherwise quote and escape it like a value, so a key can never start a new line."""
    k = str(key)
    if _YAML_PLAIN_KEY.fullmatch(k) and not k.endswith(":"):
        return k
    return _yaml_str(k)


def _yaml_dump(obj, lines, indent=0):
    """Recursively dump object to YAML lines."""
    prefix = "  " * indent

    if isinstance(obj, dict):
        for key, value in obj.items():
            key = _yaml_key(key)
            if isinstance(value, (dict, list)):
                lines.append(f"{prefix}{key}:")
                _yaml_dump(value, lines, indent + 1)
            elif isinstance(value, bool):
                lines.append(f"{prefix}{key}: {'true' if value else 'false'}")
            elif isinstance(value, (int, float)):
                lines.append(f"{prefix}{key}: {value}")
            elif value is None:
                lines.append(f"{prefix}{key}: null")
            else:
                lines.append(f"{prefix}{key}: {_yaml_str(value)}")
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, (dict, list)):
                lines.append(f"{prefix}-")
                _yaml_dump(item, lines, indent + 1)
            elif isinstance(item, bool):
                lines.append(f"{prefix}- {'true' if item else 'false'}")
            elif isinstance(item, (int, float)):
                lines.append(f"{prefix}- {item}")
            elif item is None:
                lines.append(f"{prefix}- null")
            else:
                lines.append(f"{prefix}- {_yaml_str(item)}")


def main():
    parser = argparse.ArgumentParser(
        description="Generate CloudFormation template from Phase 2 restore testing plan JSON"
    )
    parser.add_argument("--input", required=True, help="Path to Phase 2 plan JSON file")
    parser.add_argument("--output", default=None, help="Output file path (default: stdout)")
    parser.add_argument(
        "--format", choices=["yaml", "json"], default="yaml", help="Output format (default: yaml)"
    )
    args = parser.parse_args()

    # Load plan
    plan_data = load_plan(args.input)

    # Generate template
    template = generate_cfn_template(plan_data)

    # Format output
    if args.format == "json":
        output = json.dumps(template, indent=2, ensure_ascii=False, default=str)
    else:
        output = to_yaml(template)

    # Write output
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output)
        print(f"Template written to: {args.output}", file=sys.stderr)
    else:
        print(output)


if __name__ == "__main__":
    main()
