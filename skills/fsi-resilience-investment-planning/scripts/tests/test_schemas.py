"""JSON の出力と取り込みの入力が、references の JSON Schema に合うかのテスト。

このスキーマで使っているキーワードだけを確かめる、小さな検証器を使う
（標準ライブラリだけで動かすため）。知らないキーワードがあれば、テストで気付く。
"""

import json
import re

import pytest
from casekit import SKILL_DIR, minimal, q, run, sample_data
from resinv.model import read_case
from resinv.report import RunInfo, render_json, render_validation
from test_ngrh import FINDINGS

REFS = SKILL_DIR / "references"
SCHEMAS = ("report.schema.json", "validation.schema.json",
           "ngrh-findings.schema.json")
SUPPORTED = {"$schema", "title", "description", "type", "required",
             "properties", "additionalProperties", "items", "$defs", "$ref",
             "enum", "const", "pattern", "minimum", "maximum", "anyOf",
             "minProperties", "minLength"}
_PYTHON_TYPES = {"object": dict, "array": list, "string": str,
                 "boolean": bool, "null": type(None)}


def _schema(name: str) -> dict:
    return json.loads((REFS / name).read_text(encoding="utf-8"))


def _is_type(value: object, name: str) -> bool:
    if name in ("integer", "number") and isinstance(value, bool):
        return False
    if name == "integer":
        return isinstance(value, int)
    if name == "number":
        return isinstance(value, (int, float))
    return isinstance(value, _PYTHON_TYPES[name])


def _check_object(value: dict, schema: dict, root: dict,
                  path: str) -> list[str]:
    errors = [f"{path}: missing {key}" for key in schema.get("required", [])
              if key not in value]
    if len(value) < schema.get("minProperties", 0):
        errors.append(f"{path}: too few properties")
    props = schema.get("properties", {})
    extra = schema.get("additionalProperties", True)
    for key, item in value.items():
        if key in props:
            errors += check(item, props[key], root, f"{path}.{key}")
        elif isinstance(extra, dict):
            errors += check(item, extra, root, f"{path}.{key}")
        elif extra is False:
            errors.append(f"{path}: unexpected {key}")
    return errors


def check(value: object, schema: dict, root: dict, path: str = "$"
          ) -> list[str]:
    """合わないところの一覧（空なら合っている）。"""
    if "$ref" in schema:
        name = schema["$ref"].removeprefix("#/$defs/")
        return check(value, root["$defs"][name], root, path)
    if "anyOf" in schema and all(check(value, sub, root, path)
                                 for sub in schema["anyOf"]):
        return [f"{path}: matches none of anyOf"]
    types = schema.get("type")
    if types:
        names = types if isinstance(types, list) else [types]
        if not any(_is_type(value, name) for name in names):
            return [f"{path}: {value!r} is not {names}"]
    errors = []
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: {value!r} != {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} not in {schema['enum']}")
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{path}: {value!r} does not match")
        if len(value) < schema.get("minLength", 0):
            errors.append(f"{path}: too short")
    if _is_type(value, "number"):
        if value < schema.get("minimum", value):
            errors.append(f"{path}: below minimum")
        if value > schema.get("maximum", value):
            errors.append(f"{path}: above maximum")
    if isinstance(value, dict):
        errors += _check_object(value, schema, root, path)
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            errors += check(item, schema["items"], root, f"{path}[{index}]")
    return errors


def _keywords(schema: object) -> set[str]:
    """スキーマで使っているキーワード（プロパティ名は除く）。"""
    found: set[str] = set()
    if isinstance(schema, dict):
        for key, value in schema.items():
            found.add(key)
            if key in ("properties", "$defs"):
                for child in value.values():
                    found |= _keywords(child)
            elif key not in ("enum", "const", "required"):
                found |= _keywords(value)
    elif isinstance(schema, list):
        for item in schema:
            found |= _keywords(item)
    return found


def _info() -> RunInfo:
    return RunInfo(generated_at="2026-11-24T10:00:00+09:00",
                   tool_version="1.0.0", case_path="case.yaml",
                   sha256="a" * 64)


@pytest.mark.parametrize("name", SCHEMAS)
def test_schemas_use_only_checked_keywords(name: str) -> None:
    assert _keywords(_schema(name)) - SUPPORTED == set()


def _variants() -> list[dict]:
    full = sample_data()
    no_frequency = minimal()
    del no_frequency["scenarios"][0]["frequency_per_year"]
    stuck = minimal()
    stuck["measures"][0]["effects"][0]["recovery_h"] = q(3)
    budget = minimal()
    budget["case"]["budget_per_year"] = q(1)
    return [full, minimal(), no_frequency, stuck, budget]


@pytest.mark.parametrize("data", _variants())
def test_report_json_matches_the_schema(data: dict) -> None:
    case, result = run(data)
    for lang in ("ja", "en"):
        payload = json.loads(render_json(case, result, _info(), lang))
        schema = _schema("report.schema.json")
        assert check(payload, schema, schema) == []


def test_validation_json_matches_the_schema() -> None:
    schema = _schema("validation.schema.json")
    case, result = run(sample_data())
    payload = json.loads(render_validation(case, result, _info(), "ja",
                                           "json"))
    assert payload["valid"] is True
    assert check(payload, schema, schema) == []

    data = minimal()
    data["journeys"][0]["max_downtime_h"] = {"value": 2}
    broken = read_case(data)
    payload = json.loads(render_validation(broken, None, _info(), "en",
                                           "json"))
    assert payload["valid"] is False
    assert payload["tier"] is None
    assert check(payload, schema, schema) == []


def test_findings_examples_match_the_input_schema() -> None:
    schema = _schema("ngrh-findings.schema.json")
    assert check(FINDINGS, schema, schema) == []
    assert check({"findings": FINDINGS, "nextToken": "x"}, schema,
                 schema) == []
    assert check([{"name": "no id"}], schema, schema) != []
