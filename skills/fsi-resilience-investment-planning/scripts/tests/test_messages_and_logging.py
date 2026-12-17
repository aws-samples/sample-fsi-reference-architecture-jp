"""文言のファイル（messages.json）と、LOG_LEVEL によるログの設定のテスト。"""

import io
import logging
import re
import string
from pathlib import Path

from resinv.logconfig import configure_logging, resolve_level
from resinv.texts import LANGS, messages

SCRIPTS = Path(__file__).resolve().parents[1]
SOURCES = [*sorted((SCRIPTS / "resinv").glob("*.py")),
           SCRIPTS / "resilience_plan.py"]
# 文字列をそのまま書いて使うキー
_LITERAL = (
    r"""\bt\(\s*['"]([a-z0-9_]+)['"]""",
    r"""\b(?:error|warn|ask|note)\(\s*['"]([a-z0-9_]+)['"]""",
    r"""make_issue\(\s*['"][a-z]+['"],\s*['"]([a-z0-9_]+)['"]""",
    r"""['"]((?:reason|hint|limit|v)_[a-z_]+)['"]""",
)
PLAIN = ('col_cost',
         'cost_part_missing',
         'double_count',
         'eal_partial',
         'effect_no_current_data',
         'effect_no_current_recovery',
         'extrapolated',
         'hourly_only',
         'mad_both',
         'max_loss_extrapolated',
         'max_loss_needs_impact',
         'missing_components',
         'missing_cost',
         'missing_effects',
         'missing_frequency',
         'missing_impact',
         'missing_journey_parts',
         'missing_journeys',
         'missing_mad',
         'missing_measures',
         'missing_name',
         'missing_overhead',
         'missing_recovery',
         'missing_recovery_any',
         'overhead_scope',
         'partial_recovery',
         'unconfirmed_excluded')
# 組み立てて使うキー（f 文字列）
_BUILT = (
    [f"tier_{n}" for n in range(5)] + [f"tier_{n}_needs" for n in range(5)]
    + [f"decision_{d}" for d in ("mandatory", "do", "conditional",
                                 "frequency", "skip", "unknown")]
    + [f"kind_{k}" for k in ("downtime", "data", "rto", "rpo",
                             "A", "B", "C")]
    + [f"conf_{c}" for c in ("confirmed", "estimated", "unconfirmed",
                             "assumed")]
    + [f"mode_{m}" for m in ("conservative", "standard", "optimistic")]
    + [f"f_C-{n:02d}_{part}" for n in range(1, 12)
       for part in ("name", "text")]
    + ["fragile_downtime", "fragile_data"]
    + [f"src_S-{n:02d}_use" for n in range(1, 15)]
    + [f"check_grade_{g}" for g in ("estimated", "assumption")]
    + [f"how_{c}" for c in ("tolerance", "recovery", "data", "detection",
                            "impact", "frequency", "effects", "cost")]
    + [f"step_{s}" for s in ("bia", "recovery", "fragile", "frequency",
                             "rh", "cost", "after_test")]
    + [f"term_{k}" for k in ("tolerance", "scenario", "situation",
                             "downtime",
                             "mandatory", "views", "eal", "net",
                             "annual_cost", "breakeven", "evidence")]
    + [f"sum_now_item_{k}" for k in ("downtime", "data")]
    + [f"html_kpi_basis_{k}" for k in ("firm", "provisional")]
    + [f"html_kpi_basis_desc_{k}" for k in ("firm", "provisional")]
    + [f"field_{k}" for k in ("cost", "effects", "recovery_h",
                              "data_loss_min", "overhead_h", "max_downtime_h",
                              "max_loss", "max_data_loss_min", "impact",
                              "frequency_per_year", "budget_per_year")]
    + [f"benefit_{v}_{k}" for v in ("fix", "cut", "still")
       for k in ("downtime", "data")]
    + [f"residual_item_{k}" for k in ("downtime", "data")]
    + [f"sum_fragile_{k}" for k in ("downtime", "data")]
    + [f"fragile_item_{k}" for k in ("downtime", "data")]
    + [f"pp_{k}" for k in ("recovery_h", "data_loss_min", "effect_recovery_h",
                           "effect_data_loss_min", "effect_overhead_h",
                           "one_time", "annual_infra", "annual_ops", "cost",
                           "tolerance_downtime", "tolerance_data",
                           "tolerance_loss", "overhead", "frequency",
                           "impact", "budget")]
    + ["verdict_edge", "verdict_fragile", "col_cost_plain", "col_cost"]
    + [f"field_{k}" for k in ("one_time", "annual_infra", "annual_ops")]
    + ["sum_recommended", "sum_recommended_one", "sum_mandatory_negative",
       "sum_mandatory_partial", "sum_mandatory_tolerance",
       "decide_mandatory", "decide_mandatory_partial"]
    + [f"refs_{k}" for k in ("evidence", "formulas", "sources")]
    # 指摘の、① ② 向けの言い方（issue() が <key>_plain を探す）
    + [f"{k}_plain" for k in PLAIN]
    + [f"why_{w}" for w in ("assumption", "estimated", "fragile",
                            "frequency", "no_assessment", "cost_unconfirmed",
                            "design_value")]
)


def _used_keys() -> set[str]:
    found = set(_BUILT)
    for path in SOURCES:
        text = path.read_text(encoding="utf-8")
        for pattern in _LITERAL:
            found |= set(re.findall(pattern, text))
    return found


def _fields(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template)
            if name}


def test_every_key_has_both_languages_with_the_same_fields() -> None:
    for key, texts in messages().items():
        assert set(texts) == set(LANGS), key
        assert all(texts[lang].strip() for lang in LANGS), key
        assert _fields(texts["ja"]) == _fields(texts["en"]), key


def test_every_used_key_exists_and_no_key_is_unused() -> None:
    used, defined = _used_keys(), set(messages())
    assert used - defined == set()
    assert defined - used == set()


def test_default_level_is_warn() -> None:
    assert resolve_level(None) == (logging.WARNING, True)
    assert resolve_level("") == (logging.WARNING, True)
    assert resolve_level("debug") == (logging.DEBUG, True)
    assert resolve_level("warning") == (logging.WARNING, True)


def test_invalid_level_falls_back_to_warn() -> None:
    stream = io.StringIO()
    logger = configure_logging({"LOG_LEVEL": "LOUD"}, stream)
    assert logger.level == logging.WARNING
    assert "LOG_LEVEL='LOUD' is not valid" in stream.getvalue()


def test_info_is_hidden_at_default_level() -> None:
    stream = io.StringIO()
    logger = configure_logging({}, stream)
    logger.info("quiet")
    logger.warning("loud")
    assert "quiet" not in stream.getvalue()
    assert "loud" in stream.getvalue()
