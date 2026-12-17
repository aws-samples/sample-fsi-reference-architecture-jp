#!/usr/bin/env python3
"""BIA の結果・弱点・対策のコストから、レジリエンス投資の判断材料を作る。

使い方（ケースファイルのあるフォルダで。SKILL_DIR はこのスキルのフォルダ）:
    uv run --project "$SKILL_DIR/scripts" \\
        "$SKILL_DIR/scripts/resilience_plan.py" <command> ...

    init [case.yaml]                      ひな形を書く
    validate case.yaml                    ケースファイルを確かめる
    report case.yaml --output report.md   レポートを書く
    report case.yaml --format html --output report.html
                                          レポートを HTML で書く
    import-ngrh findings.json --component db
                                          弱点の下書きを作る
    import-ngrh db=db.json app=app.json   部品ごとのファイルをまとめて取り込む

終了コード:
    0  成功（validate・report: ケースファイルにエラーなし）
    1  ケースファイルにエラーがある
    2  実行できなかった（ファイルがない・読めない、出力先が使えない など）

ログは標準エラー出力に出す。レベルは環境変数 LOG_LEVEL で変える
（DEBUG・INFO・WARN・ERROR。既定は WARN）。
"""

import argparse
import logging
import shutil
import sys
from datetime import date, datetime
from pathlib import Path

from resinv import __version__
from resinv.analysis import Analysis, analyze
from resinv.caseio import MAX_BYTES, load
from resinv.htmlreport import render_html, render_validation_html
from resinv.logconfig import LOGGER_NAME, configure_logging
from resinv.model import Case, read_case
from resinv.ngrh import Batch, Options, numbered, parse, read, to_yaml
from resinv.report import (RunInfo, render_csv, render_json,
                           render_markdown, render_validation)
from resinv.texts import LANGS, t

LOGGER = logging.getLogger(LOGGER_NAME)
SKILL_DIR = Path(__file__).resolve().parent.parent
TEMPLATES = {
    "ja": SKILL_DIR / "assets" / "case.template.yaml",
    "en": SKILL_DIR / "assets" / "case.template.en.yaml",
}
EXAMPLE = SKILL_DIR / "assets" / "examples" / "sample-payments.case.yaml"
OK, CASE_ERRORS, FAILED = 0, 1, 2


class CommandError(Exception):
    """実行できなかった（終了コード 2）。メッセージは利用者向け。"""


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="resilience_plan.py",
        description=("Turn BIA results, weaknesses, and measure costs into "
                     "evidence-backed resilience investment decisions."))
    parser.add_argument("--version", action="version",
                        version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser,
               formats: tuple[str, ...] = ("markdown", "json")) -> None:
        p.add_argument("--lang", choices=LANGS, default="ja",
                       help="language of the output (default: ja)")
        p.add_argument("--output", type=Path,
                       help="write to this file (UTF-8) instead of stdout")
        if formats:
            p.add_argument("--format", choices=formats,
                           default="markdown",
                           help="output format (default: markdown)")

    init = sub.add_parser("init", help="write a new case file template")
    init.add_argument("path", nargs="?", type=Path, default=Path("case.yaml"))
    init.add_argument("--example", action="store_true",
                      help="write the fictional sample case instead")
    init.add_argument("--force", action="store_true",
                      help="overwrite an existing file")
    init.add_argument("--lang", choices=LANGS, default="ja",
                      help="language of the template comments")

    check = sub.add_parser("validate", help="check a case file")
    check.add_argument("case", type=Path)
    common(check)

    report = sub.add_parser("report", help="calculate and write the report")
    report.add_argument("case", type=Path)
    common(report, ("markdown", "json", "html"))
    report.add_argument("--csv", type=Path,
                        help="also write the measure table as CSV")

    ngrh = sub.add_parser(
        "import-ngrh",
        help="draft weaknesses from Resilience Hub failure-mode findings")
    ngrh.add_argument("findings", nargs="+", metavar="[COMPONENT=]FILE",
                      help="findings JSON of one service; prefix it with "
                      "COMPONENT= to set its component in the case file")
    ngrh.add_argument("--component",
                      help="component ID for the files given without "
                      "COMPONENT=")
    ngrh.add_argument("--scenario-map", action="append", default=[],
                      metavar="POLICY=SCENARIO_ID",
                      help="map a policyComponent to a scenario ID")
    ngrh.add_argument("--evidence-id", default="E-RH-01")
    ngrh.add_argument("--id-prefix", default="W-RH-")
    ngrh.add_argument("--retrieved-at",
                      help="date the findings were retrieved (YYYY-MM-DD)")
    common(ngrh, ())
    return parser


def _display(path: Path) -> str:
    """表示用のパス。今いるフォルダからの相対パスにする。"""
    resolved = path.resolve()
    try:
        return resolved.relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return resolved.as_posix()


def _target(path: Path, lang: str, source: Path | None = None) -> Path:
    """出力先を確かめる。今いるフォルダの外と、入力ファイルそのものは断る。"""
    resolved = path.resolve()
    if not resolved.is_relative_to(Path.cwd().resolve()):
        raise CommandError(t("cli_outside", lang, path=path))
    if source is not None and resolved == source.resolve():
        raise CommandError(t("cli_same_as_input", lang, path=path))
    return resolved


def _emit(text: str, output: Path | None, lang: str,
          source: Path | None = None, encoding: str = "utf-8") -> None:
    if output is None:
        if hasattr(sys.stdout, "reconfigure"):
            # Windows でも、日本語を含む結果を UTF-8 で出す
            sys.stdout.reconfigure(encoding="utf-8")
        sys.stdout.write(text)
        return
    target = _target(output, lang, source)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding=encoding, newline="\n") as handle:
        handle.write(text)
    LOGGER.info(t("cli_written", lang, path=_display(target)))


def _read_case(path: Path, lang: str) -> tuple[Case, str]:
    if not path.is_file():
        raise CommandError(t("cli_not_found", lang, path=path))
    size = path.stat().st_size
    if size > MAX_BYTES:
        raise CommandError(t("cli_too_large", lang, path=path, size=size,
                             limit=MAX_BYTES))
    loaded = load(path)
    if loaded.error:
        message = t("cli_load_error", lang, path=path, detail=loaded.error)
        if loaded.hint:
            message += " " + t(loaded.hint, lang)
        raise CommandError(message)
    return read_case(loaded.data), loaded.sha256


def _analyze(case: Case, lang: str) -> Analysis:
    try:
        return analyze(case)
    except Exception as exc:  # 想定外の入力でも、理由を示して止める
        LOGGER.debug("Analysis failed", exc_info=True)
        raise CommandError(t("cli_internal", lang,
                             detail=type(exc).__name__)) from exc


def _info(path: Path, sha256: str) -> RunInfo:
    return RunInfo(
        generated_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        tool_version=__version__, case_path=_display(path), sha256=sha256)


def cmd_init(args: argparse.Namespace) -> int:
    source = EXAMPLE if args.example else TEMPLATES[args.lang]
    target = _target(args.path, args.lang)
    if target.exists() and not args.force:
        raise CommandError(t("cli_exists", args.lang, path=args.path))
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    print(t("cli_written", args.lang, path=_display(target)))
    return OK


def cmd_validate(args: argparse.Namespace) -> int:
    case, sha256 = _read_case(args.case, args.lang)
    result = None if case.errors else _analyze(case, args.lang)
    text = render_validation(case, result, _info(args.case, sha256),
                             args.lang, args.format)
    _emit(text, args.output, args.lang, args.case)
    return CASE_ERRORS if case.errors else OK


def cmd_report(args: argparse.Namespace) -> int:
    case, sha256 = _read_case(args.case, args.lang)
    info = _info(args.case, sha256)
    if case.errors:
        LOGGER.error(t("cli_report_blocked", args.lang))
        if args.format == "html":
            text = render_validation_html(
                render_validation(case, None, info, args.lang, "markdown"),
                args.lang)
        else:
            text = render_validation(case, None, info, args.lang,
                                     args.format)
        _emit(text, args.output, args.lang, args.case)
        return CASE_ERRORS
    result = _analyze(case, args.lang)
    render = {"json": render_json, "html": render_html}.get(
        args.format, render_markdown)
    _emit(render(case, result, info, args.lang), args.output, args.lang,
          args.case)
    if args.csv:
        # Excel で日本語が化けないように、BOM 付きの UTF-8 にする
        _emit(render_csv(case, result, args.lang), args.csv, args.lang,
              args.case, encoding="utf-8-sig")
    return OK


def _scenario_map(values: list[str], lang: str) -> dict[str, str]:
    mapping = {}
    for value in values:
        policy, sep, scenario = value.partition("=")
        if not sep or not policy.strip() or not scenario.strip():
            raise CommandError(t("ngrh_bad_map", lang, value=value))
        mapping[policy.strip()] = scenario.strip()
    return mapping


def _finding_files(values: list[str], default: str | None,
                   lang: str) -> list[tuple[str, Path]]:
    """[COMPONENT=]FILE の並びを、(部品, ファイル) の並びにする。

    そのままの名前のファイルがあれば、= を含んでいてもファイル名とみなす。
    """
    found = []
    for value in values:
        component, path = default, Path(value)
        if not path.is_file() and "=" in value:
            name, _, rest = value.partition("=")
            if name.strip() and rest.strip():
                component, path = name.strip(), Path(rest.strip())
        if not path.is_file():
            raise CommandError(t("cli_not_found", lang, path=path))
        if not component:
            raise CommandError(t("ngrh_no_component", lang, path=value))
        found.append((component, path))
    return found


def _read_findings(path: Path, lang: str) -> list:
    try:
        parsed = parse(read(path))
    except ValueError as exc:
        raise CommandError(t("cli_load_error", lang, path=path,
                             detail=str(exc))) from exc
    if not parsed.findings:
        raise CommandError(t("ngrh_no_findings", lang, path=path))
    if parsed.skipped:
        LOGGER.warning(t("ngrh_skipped", lang, count=parsed.skipped))
    return parsed.findings


def cmd_import_ngrh(args: argparse.Namespace) -> int:
    lang = args.lang
    files = _finding_files(args.findings, args.component, lang)
    options = Options(
        scenario_map=_scenario_map(args.scenario_map, lang),
        id_prefix=args.id_prefix, lang=lang)
    batches = []
    for index, (component, path) in enumerate(files):
        retrieved = args.retrieved_at or date.fromtimestamp(
            path.stat().st_mtime).isoformat()
        batches.append(Batch(
            findings=_read_findings(path, lang), component=component,
            evidence_id=numbered(args.evidence_id, index),
            source=t("ngrh_source", lang, file=path.name),
            retrieved_at=retrieved))
    text, notes = to_yaml(batches, options)
    for note in notes:
        LOGGER.warning(note)
    if args.output:
        for _, path in files:
            _target(args.output, lang, path)
    _emit(text, args.output, lang, files[0][1])
    if args.output:
        count = sum(len(batch.findings) for batch in batches)
        print(t("ngrh_done", lang, count=count,
                path=_display(args.output)))
    return OK


COMMANDS = {"init": cmd_init, "validate": cmd_validate, "report": cmd_report,
            "import-ngrh": cmd_import_ngrh}


def main(argv: list[str] | None = None) -> int:
    """コマンドの入口。"""
    configure_logging()
    args = _parser().parse_args(argv)
    try:
        code = COMMANDS[args.command](args)
    except CommandError as exc:
        LOGGER.error(str(exc))
        code = FAILED
    except OSError as exc:
        LOGGER.error("%s: %s", type(exc).__name__, exc)
        code = FAILED
    LOGGER.info("Exit code %d", code)
    return code


if __name__ == "__main__":
    sys.exit(main())
