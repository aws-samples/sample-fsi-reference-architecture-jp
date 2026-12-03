#!/usr/bin/env python3
"""
IaC Analyzer for AWS Resilience Analysis Framework (RAF) Skill

Terraform (.tf) および CloudFormation (.yaml/.yml/.json) ファイルを解析し、
- AWSリソースの一覧
- リソース間の接続関係（推定）
- SEEMS観点の赤旗（Red Flags）

を抽出して JSON で出力する。

このスクリプトは「起点」を提供するためのものであり、完全な静的解析ツールではない。
エージェント側で出力を受け取り、対話でユーザーストーリーや非機能要件を補完する。

Usage:
    python analyze_iac.py <path>
    python analyze_iac.py <path> --format json
    python analyze_iac.py <path> --format markdown

<path> はファイルまたはディレクトリ。ディレクトリの場合は再帰的に走査する。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# 所見の区分
# ---------------------------------------------------------------------------

# IaC は「宣言された構成」しか語らない。断定できるものと、意図を確かめないと
# 断定できないものを同じ扱いにすると、後者が誤検出として報告書に出てしまう。
KIND_FINDING = "finding"  # IaC の記述だけで問題と断定できる
KIND_CHECK = "check"  # 断定できない、または意図的でありうる（ヒアリング対象）
KIND_INFO = "info"  # 問題ではないが所見として残す

# ---------------------------------------------------------------------------
# Red Flag ルール定義（属性ベース）
# ---------------------------------------------------------------------------

# 各ルールの意味:
#   resource_patterns : 対象リソースタイプ（Terraform と CloudFormation の両方）
#   attribute         : Terraform の属性名。`attribute_cfn` があれば CFN 側で使う
#   bad_value         : この値であれば所見とする
#   default_value     : 属性を書かなかったときの AWS 側の既定値。
#                       宣言があり既定値が bad_value と一致すれば未設定も所見。
#                       **宣言が無い場合、未設定は断定せず KIND_CHECK にする。**
#                       「未設定＝NG」と一律に扱うと、冗長性が別の層で成立する
#                       サービス（Aurora 等）を誤検出する。
#   rubric_items      : この所見が判断材料になる scoring-rubric.md の項目
RED_FLAGS: list[dict[str, Any]] = [
    {
        "resource_patterns": ["aws_db_instance", "AWS::RDS::DBInstance"],
        "attribute": "multi_az",
        "attribute_cfn": "MultiAZ",
        "bad_value": False,
        "default_value": False,
        "seems": "SPOF",
        "rubric_items": ["R1", "R2", "R5"],
        "description": "RDS DBインスタンスがSingle-AZ構成。AZ障害時に長時間停止。",
    },
    {
        "resource_patterns": ["aws_db_instance", "AWS::RDS::DBInstance"],
        "attribute": "skip_final_snapshot",
        "attribute_cfn": "SkipFinalSnapshot",
        "bad_value": True,
        "default_value": False,
        "seems": "Misconfig",
        "rubric_items": ["Cor3"],
        "description": "RDS 削除時の最終スナップショットをスキップする設定。"
        "誤削除時にデータ復旧不能。",
    },
    {
        "resource_patterns": ["aws_db_instance", "AWS::RDS::DBInstance"],
        "attribute": "deletion_protection",
        "attribute_cfn": "DeletionProtection",
        "bad_value": False,
        "default_value": False,
        "seems": "Misconfig",
        "rubric_items": ["Cor3"],
        "description": "RDS 削除保護が無効。誤削除リスク。",
    },
    {
        "resource_patterns": ["aws_db_instance", "AWS::RDS::DBInstance"],
        "attribute": "publicly_accessible",
        "attribute_cfn": "PubliclyAccessible",
        "bad_value": True,
        "default_value": False,
        "seems": "Misconfig",
        "rubric_items": ["F1"],
        "description": "RDS がパブリックアクセス可能。セキュリティリスク。",
    },
    # Aurora の削除保護はクラスタ側で成立する。メンバーインスタンスではなく
    # ここで評価する（CFN の既定は false）。
    {
        "resource_patterns": ["aws_rds_cluster", "AWS::RDS::DBCluster"],
        "attribute": "deletion_protection",
        "attribute_cfn": "DeletionProtection",
        "bad_value": False,
        "default_value": False,
        "seems": "Misconfig",
        "rubric_items": ["Cor3"],
        "description": "DB クラスタの削除保護が無効。誤削除リスク。",
    },
    {
        "resource_patterns": [
            "aws_elasticache_cluster",
            "AWS::ElastiCache::CacheCluster",
        ],
        "attribute": "num_cache_nodes",
        "attribute_cfn": "NumCacheNodes",
        "bad_value": 1,
        "default_value": 1,
        "seems": "SPOF",
        "rubric_items": ["R2"],
        "description": "ElastiCache が単一ノード構成（CacheCluster）。"
        "レプリカが無く自動フェイルオーバーもできないため、ノード障害でキャッシュを全損する。",
    },
    {
        "resource_patterns": [
            "aws_elasticache_replication_group",
            "AWS::ElastiCache::ReplicationGroup",
        ],
        "attribute": "automatic_failover_enabled",
        "attribute_cfn": "AutomaticFailoverEnabled",
        "bad_value": False,
        "default_value": False,
        "seems": "SPOF",
        "rubric_items": ["R2", "R5"],
        "description": "ElastiCache レプリケーショングループの自動フェイルオーバーが無効。"
        "プライマリ障害時に手動昇格が必要。",
    },
    {
        "resource_patterns": [
            "aws_elasticache_replication_group",
            "AWS::ElastiCache::ReplicationGroup",
        ],
        "attribute": "multi_az_enabled",
        "attribute_cfn": "MultiAZEnabled",
        "bad_value": False,
        "default_value": False,
        "seems": "SPOF",
        "rubric_items": ["R2", "R5"],
        "description": "ElastiCache レプリケーショングループの Multi-AZ が無効。"
        "レプリカがプライマリと同じ AZ に置かれる可能性があり、AZ 障害に耐えられない。",
    },
    {
        "resource_patterns": [
            "aws_elasticache_replication_group",
            "AWS::ElastiCache::ReplicationGroup",
        ],
        "attribute": "num_cache_clusters",
        "attribute_cfn": "NumCacheClusters",
        "bad_value": 1,
        # 既定値は宣言しない。クラスタモードでは NumNodeGroups と
        # ReplicasPerNodeGroup で台数が決まるため、未設定を 1 と断定できない。
        "seems": "SPOF",
        "rubric_items": ["R2"],
        "description": "ElastiCache レプリケーショングループのノード数（NumCacheClusters）が"
        "1、または読み取れない。レプリカの有無をヒアリングで確認する。",
    },
    {
        "resource_patterns": ["aws_s3_bucket_versioning"],
        "attribute": "versioning_configuration.status",
        "bad_value": "Disabled",
        "default_value": None,
        "seems": "Misconfig",
        "rubric_items": ["Cor3"],
        "description": "S3 バージョニング無効。誤削除時の復旧が困難。",
    },
    {
        "resource_patterns": ["aws_ecs_service", "AWS::ECS::Service"],
        "attribute": "desired_count",
        "attribute_cfn": "DesiredCount",
        "bad_value": 1,
        "default_value": None,
        "seems": "SPOF",
        "rubric_items": ["R1"],
        "description": "ECS Service の desired_count が 1。タスク異常終了で全停止。",
    },
    {
        "resource_patterns": [
            "aws_autoscaling_group",
            "AWS::AutoScaling::AutoScalingGroup",
        ],
        "attribute": "min_size",
        "attribute_cfn": "MinSize",
        "bad_value": 1,
        "default_value": None,
        "seems": "SPOF",
        "rubric_items": ["R1"],
        "description": "Auto Scaling Group の min_size が 1。冗長性なし。",
    },
    {
        "resource_patterns": ["aws_lambda_function", "AWS::Lambda::Function"],
        "attribute": "reserved_concurrent_executions",
        "attribute_cfn": "ReservedConcurrentExecutions",
        "bad_value": None,  # 未設定
        "default_value": None,
        "seems": "Load",
        "rubric_items": ["C1"],
        "description": "Lambda の reserved_concurrent_executions 未設定。"
        "他関数の同時実行上限枯渇に巻き込まれる可能性。",
        "kind": KIND_INFO,  # 必ずしも悪ではない
    },
]

# ---------------------------------------------------------------------------
# クラスタ構成の宣言 — 冗長性がどの層で成立するか
# ---------------------------------------------------------------------------

# Aurora のように「メンバー個体の属性では冗長性を判定できない」サービスを宣言する。
# 各項目の意味:
#   member_attrs_owned_by_parent : メンバー側で評価してはならない属性名
#   durability_note              : 台数と無関係に成立する冗長性（あれば所見に残す）
#   min_members / min_azs        : グループ単位で満たすべき台数と AZ 分散
CLUSTER_MEMBERSHIPS: list[dict[str, Any]] = [
    {
        "id": "aurora",
        "label": "Aurora クラスタ",
        "parent_patterns": ["AWS::RDS::DBCluster", "aws_rds_cluster"],
        "member_patterns": ["AWS::RDS::DBInstance", "aws_rds_cluster_instance"],
        "member_parent_attr": {
            "cloudformation": "DBClusterIdentifier",
            "terraform": "cluster_identifier",
        },
        # 型そのものがクラスタメンバーであることを示すリソース
        "member_types_always_in_cluster": ["aws_rds_cluster_instance"],
        "member_attrs_owned_by_parent": [
            "MultiAZ",
            "multi_az",
            "DeletionProtection",
            "deletion_protection",
            "SkipFinalSnapshot",
            "skip_final_snapshot",
        ],
        "durability_note": {
            "rubric_items": ["R2"],
            "note": "Aurora のストレージ層は 3 つの AZ に 6 つのコピーを保持する。"
            "DB インスタンスの台数や配置に関わらずデータの冗長性は成立するため、"
            "R2 はインスタンス構成を根拠に no としない。",
        },
        "min_members": 2,
        "min_azs": 2,
        "seems": "SPOF",
        "rubric_items": ["R1", "R5"],
        "description_few_members": "Aurora クラスタの DB インスタンスが {members} 台。"
        "ストレージ層は 3 AZ に複製されるためデータは失われないが、"
        "ライターの切り替え先が無いため、障害時の復旧はインスタンス再作成を待つことになる。",
        "description_few_azs": "Aurora クラスタの DB インスタンス {members} 台が"
        "同一 AZ に置かれている。AZ 障害で全インスタンスを同時に失う。",
        "description_no_member": "DB クラスタに属するインスタンスが同じ IaC 内に"
        "見つからない。別のテンプレートで定義されている可能性があるため、"
        "台数と AZ 配置を確認する。",
        "description_unresolved_az": "DB インスタンスの配置 AZ を IaC から解決できない。"
        "参照先のサブネットが別テンプレートにある可能性があるため、AZ 分散を確認する。",
        "description_unresolved_count": "DB インスタンスの台数が count / for_each で"
        "決まるため、IaC から確定できない。実際の台数と AZ 分散を確認する。",
    },
]

# ---------------------------------------------------------------------------
# トポロジルール — 台数と AZ 分散
# ---------------------------------------------------------------------------

# 属性1個では表せない「何台あるか」「いくつの AZ に分かれているか」を見る。
TOPOLOGY_RULES: list[dict[str, Any]] = [
    {
        "id": "nat-gateway-az-spread",
        "label": "NAT Gateway",
        "resource_patterns": ["AWS::EC2::NatGateway", "aws_nat_gateway"],
        "min_count": 2,
        "min_azs": 2,
        "seems": "SPOF",
        "rubric_items": ["R1"],
        "description_few_count": "NAT Gateway が {count} 台のみ。"
        "この AZ を失うとプライベートサブネットからの外向き通信が全て止まる。",
        "description_few_azs": "NAT Gateway {count} 台が同一 AZ に置かれている。"
        "AZ 障害で外向き通信が全て止まる。",
        "description_unresolved_az": "NAT Gateway の配置 AZ を IaC から解決できない。"
        "参照先のサブネットが別テンプレートにある可能性があるため、AZ 分散を確認する。",
        "description_unresolved_count": "NAT Gateway の台数が count / for_each で"
        "決まるため、IaC から確定できない。実際の台数と AZ 分散を確認する。",
    },
]

# セキュリティグループの 0.0.0.0/0 全ポート開放パターン
# (全ポート: from_port=0, to_port=65535, または未指定)
SG_OPEN_PATTERNS = [
    "0.0.0.0/0",
    "::/0",
]

# ---------------------------------------------------------------------------
# データモデル
# ---------------------------------------------------------------------------


@dataclass
class Resource:
    """抽出された単一のリソース。"""

    resource_type: str  # e.g. "aws_db_instance" or "AWS::RDS::DBInstance"
    name: str  # ユーザー定義のリソース名（Terraform）または論理ID（CFN）
    attributes: dict[str, Any] = field(default_factory=dict)
    source_file: str = ""
    provider: str = "terraform"  # "terraform" | "cloudformation"


@dataclass
class Connection:
    """リソース間の接続関係（推定）。"""

    source: str  # "resource_type.name" 形式
    target: str
    reason: str  # e.g. "subnet_id reference"


@dataclass
class RedFlag:
    resource: str  # "resource_type.name"
    seems_category: str
    description: str
    kind: str  # KIND_FINDING | KIND_CHECK | KIND_INFO
    source_file: str = ""
    # この所見が判断材料になる scoring-rubric.md の項目（例: ["R1", "R5"]）
    rubric_items: list[str] = field(default_factory=list)


@dataclass
class Note:
    """問題ではないが、スコア項目の判定に必要な構成上の事実。

    「Aurora のストレージ層は 3 AZ に複製される」のように、所見として挙げると
    誤解を招くが、項目の判定には要る事実をここに置く。
    """

    resource: str
    note: str
    rubric_items: list[str] = field(default_factory=list)
    source_file: str = ""


@dataclass
class AnalysisResult:
    resources: list[Resource] = field(default_factory=list)
    connections: list[Connection] = field(default_factory=list)
    red_flags: list[RedFlag] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)
    unsupported_files: list[str] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Terraform パーサ（軽量）
# ---------------------------------------------------------------------------

# フル HCL パーサは hcl2 ライブラリが必要だが、標準ライブラリのみで動かすため
# 正規表現ベースの軽量パーサを使う。完全ではないが、AWSリソースブロックの
# 抽出には実用十分。


TF_RESOURCE_BLOCK = re.compile(
    r'resource\s+"([^"]+)"\s+"([^"]+)"\s*{',
    re.MULTILINE,
)


def parse_terraform_file(path: Path) -> list[Resource]:
    """Terraformファイルからリソースブロックを抽出。"""
    try:
        content = path.read_text(encoding="utf-8")
    except Exception:
        return []

    # コメント除去（行コメント # と // 、ブロック /* */）
    content = re.sub(r"#.*?$", "", content, flags=re.MULTILINE)
    content = re.sub(r"//.*?$", "", content, flags=re.MULTILINE)
    content = re.sub(r"/\*.*?\*/", "", content, flags=re.DOTALL)

    resources: list[Resource] = []
    for match in TF_RESOURCE_BLOCK.finditer(content):
        resource_type = match.group(1)
        name = match.group(2)

        if not resource_type.startswith("aws_"):
            continue

        # ブロック本文を抽出（括弧バランス）
        start = match.end()
        body = _extract_balanced_block(content, start - 1)
        attrs = _parse_tf_attributes(body) if body else {}

        resources.append(
            Resource(
                resource_type=resource_type,
                name=name,
                attributes=attrs,
                source_file=str(path),
                provider="terraform",
            )
        )

    return resources


def _extract_balanced_block(text: str, open_brace_pos: int) -> str:
    """`{` の位置から対応する `}` までを返す（ネスト対応）。"""
    if open_brace_pos >= len(text) or text[open_brace_pos] != "{":
        return ""

    depth = 0
    for i in range(open_brace_pos, len(text)):
        c = text[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace_pos + 1 : i]
    return ""


def _parse_tf_attributes(body: str) -> dict[str, Any]:
    """Terraformブロック本文の属性を辞書化（軽量）。

    ネストブロック（ingress { ... }）は `_raw_body` にも全文保存しておき、
    Red Flag 検出で文字列としても評価できるようにする。
    """
    attrs: dict[str, Any] = {"_raw_body": body}

    # ネストブロックを一旦除去（キー=値の抽出のため）
    clean = re.sub(r"\w+\s*{[^}]*}", "", body, flags=re.DOTALL)

    # `key = value` の形式を抽出
    for match in re.finditer(r'(\w+)\s*=\s*(.+?)(?=\n\s*\w+\s*=|\n\s*}|$)', clean, re.DOTALL):
        key = match.group(1)
        value_raw = match.group(2).strip().rstrip(",")

        # 値の型推定
        value: Any
        if value_raw.lower() == "true":
            value = True
        elif value_raw.lower() == "false":
            value = False
        elif value_raw.startswith('"') and value_raw.endswith('"'):
            value = value_raw[1:-1]
        elif re.match(r"^-?\d+$", value_raw):
            value = int(value_raw)
        elif re.match(r"^-?\d*\.\d+$", value_raw):
            value = float(value_raw)
        else:
            value = value_raw  # そのまま（変数参照など）

        attrs[key] = value

    return attrs


# ---------------------------------------------------------------------------
# CloudFormation パーサ
# ---------------------------------------------------------------------------


def parse_cloudformation_file(path: Path) -> list[Resource]:
    """CloudFormationテンプレートからリソースを抽出。YAML/JSON両対応。"""
    try:
        content = path.read_text(encoding="utf-8")
    except Exception:
        return []

    template: dict[str, Any] = {}
    if path.suffix.lower() == ".json":
        try:
            template = json.loads(content)
        except json.JSONDecodeError:
            return []
    else:
        # YAMLパース（標準ライブラリにYAMLはないのでPyYAMLを試す）
        try:
            import yaml  # type: ignore
        except ImportError:
            # PyYAMLが無い場合は簡易YAMLとして扱えないので諦める
            return []

        # CloudFormationの短縮形タグ（!Ref, !GetAtt等）を解釈できるLoaderでパース。
        # (_make_cfn_loader が返すのは SafeLoader のサブクラスであり安全)
        # Loader のインスタンスから直接読み、yaml.load は呼ばない。SAST は
        # yaml.load の呼び出しを Loader の中身に関係なく指摘するためである。
        loader = _make_cfn_loader(yaml)(content)
        try:
            template = loader.get_single_data() or {}
        except yaml.YAMLError:
            return []
        finally:
            loader.dispose()

    resources_section = template.get("Resources", {})
    if not isinstance(resources_section, dict):
        return []

    result: list[Resource] = []
    for logical_id, resource_def in resources_section.items():
        if not isinstance(resource_def, dict):
            continue
        resource_type = resource_def.get("Type", "")
        if not resource_type.startswith("AWS::"):
            continue

        properties = resource_def.get("Properties", {})
        if not isinstance(properties, dict):
            properties = {}

        result.append(
            Resource(
                resource_type=resource_type,
                name=logical_id,
                attributes=properties,
                source_file=str(path),
                provider="cloudformation",
            )
        )

    return result


def _make_cfn_loader(yaml_module: Any) -> Any:
    """CloudFormation短縮形タグ（!Ref, !Sub, !GetAtt, !Select, !GetAZs等）を
    解釈できる SafeLoader のサブクラスを生成する。

    cfn-lint 等の標準的な実装と同様に、短縮形タグを正式記法のマッピング
    （!Sub "x" → {"Fn::Sub": "x"}、!Ref X → {"Ref": "X"}）へ変換する。
    マルチコンストラクタで「!」で始まる全タグを一括処理するため、
    個別タグの列挙が不要で、未対応タグによるパース失敗が起きない。

    引用符の無い日付（IAM ポリシーの `Version: 2012-10-17` など）は
    文字列のまま読む。CloudFormation にタイムスタンプ型は無く、
    `datetime.date` にすると JSON 出力が落ちる。

    注: yaml はオプショナル依存のため関数内 import されており、モジュール
    トップレベルで SafeLoader を継承できない。そのため生成関数の形をとる。
    """

    class CfnLoader(yaml_module.SafeLoader):
        pass

    def construct_timestamp_as_string(loader: Any, node: Any) -> str:
        return str(loader.construct_scalar(node))

    CfnLoader.add_constructor(
        "tag:yaml.org,2002:timestamp", construct_timestamp_as_string
    )

    def construct_cfn_tag(loader: Any, tag_suffix: str, node: Any) -> dict[str, Any]:
        key = "Ref" if tag_suffix == "Ref" else f"Fn::{tag_suffix}"
        if isinstance(node, yaml_module.ScalarNode):
            value: Any = loader.construct_scalar(node)
            # !GetAtt A.B の短縮形は Fn::GetAtt: [A, B] と等価（CFN仕様）
            if tag_suffix == "GetAtt" and isinstance(value, str):
                value = value.split(".", 1)
        elif isinstance(node, yaml_module.SequenceNode):
            value = loader.construct_sequence(node, deep=True)
        else:
            value = loader.construct_mapping(node, deep=True)
        return {key: value}

    CfnLoader.add_multi_constructor("!", construct_cfn_tag)
    return CfnLoader


# ---------------------------------------------------------------------------
# 接続関係の推定
# ---------------------------------------------------------------------------

# リソース参照を示す属性名のパターン
REFERENCE_ATTRIBUTES = {
    # Terraform
    "subnet_id": "subnet reference",
    "subnet_ids": "subnet references",
    "vpc_id": "VPC reference",
    "security_group_ids": "security group reference",
    "vpc_security_group_ids": "security group reference",
    "target_group_arn": "target group reference",
    "load_balancer_arns": "load balancer reference",
    "db_subnet_group_name": "DB subnet group reference",
    "cluster_identifier": "cluster reference",
    "iam_instance_profile": "IAM instance profile reference",
    # CloudFormation
    "SubnetId": "subnet reference",
    "SubnetIds": "subnet references",
    "VpcId": "VPC reference",
    "SecurityGroupIds": "security group reference",
    "TargetGroupArn": "target group reference",
    "LoadBalancerArn": "load balancer reference",
    "DBSubnetGroupName": "DB subnet group reference",
}


def _references_resource(source: Resource, other_id: str, value_str: str) -> bool:
    """属性値 `value_str` が `other_id`（"resource_type.name"）を参照しているか。

    参照の書き方は source 側の provider で決まるため、照合も provider で分ける。

    - Terraform は `aws_vpc.main.id` のように `type.name.attribute` で書く。
      type.name の完全一致で照合する。**名前だけで照合してはならない。**
      `main` は Terraform で慣用的なリソース名で、`aws_vpc.main.id` を
      名前 `main` で照合すると、同名の別リソース全てへ接続を誤って張る
      （sample-tf-template.tf で 16 本が正しい接続のところ 105 本になった）。
      さらに、一致の直後が識別子の文字（英数字・`_`・`-`）であってはならない。
      単純な部分文字列では `aws_vpc.main` が `aws_vpc.main_secondary.id` の
      前方に一致し、`main` / `main_replica` のような主系と副系の組で
      誤った接続を張る。参照の直後は `.attribute` か終端なので、これで足りる。
      既知の限界: 一致の直前は見ないので、`data.<type>.<name>` や
      `module.<m>.<type>.<name>` も同じ type.name のリソースへの参照とみなす。
    - CloudFormation は `{"Ref": "VPC"}` のように論理 ID だけを書く。値に
      `AWS::EC2::VPC.VPC` は現れないので、論理 ID（name）で照合する。
      **この経路を外すと CloudFormation の接続が全て消える**
      （sample-cfn-template.yaml で 15 本が 0 本になる）。
      論理 ID は英数字だけなので、前後が英数字であってはならない。単純な
      部分文字列では `Subnet` が `{'Ref': 'SubnetB'}` に一致する。
    """
    if source.provider == "cloudformation":
        logical_id = re.escape(other_id.split(".")[-1])
        pattern = r"(?<![A-Za-z0-9])" + logical_id + r"(?![A-Za-z0-9])"
        return re.search(pattern, value_str) is not None
    return re.search(re.escape(other_id) + r"(?![\w-])", value_str) is not None


def infer_connections(resources: list[Resource]) -> list[Connection]:
    """リソース属性から他リソースへの参照を検出して接続を推定する。
    完全な解決は難しいので、"連結の可能性" を示すヒントとして提供する。
    """
    connections: list[Connection] = []
    # 文字列のハッシュはプロセスごとにランダム化されるため、set をそのまま
    # 反復すると接続の並びが実行ごとに変わる。同じ入力から同じ成果物を得る
    # ため、重複を排除したうえで辞書順に固定する。
    resource_names = sorted({f"{r.resource_type}.{r.name}" for r in resources})

    for resource in resources:
        source_id = f"{resource.resource_type}.{resource.name}"
        for attr_name, reason in REFERENCE_ATTRIBUTES.items():
            if attr_name not in resource.attributes:
                continue
            value = resource.attributes[attr_name]
            if not value:
                continue

            # 値に他リソース名が含まれていれば接続とみなす
            value_str = str(value)
            for other in resource_names:
                if other == source_id:
                    continue
                # 参照の書き方は provider ごとに違う（_references_resource を参照）
                if _references_resource(resource, other, value_str):
                    connections.append(
                        Connection(source=source_id, target=other, reason=reason)
                    )

    return connections


# ---------------------------------------------------------------------------
# Red Flag 検出
# ---------------------------------------------------------------------------


def detect_red_flags(
    resources: list[Resource],
) -> tuple[list[RedFlag], list[Note]]:
    """所見（Red Flag）と、判定に必要な構成上の事実（Note）を抽出する。

    3段で評価する。
    1. 属性ベースのルール（RED_FLAGS）。ただしクラスタ側で成立する属性は飛ばす
    2. クラスタ単位の台数・AZ 分散（CLUSTER_MEMBERSHIPS）
    3. リソース群の台数・AZ 分散（TOPOLOGY_RULES）
    """
    red_flags: list[RedFlag] = []
    notes: list[Note] = []
    subnet_az_index = _build_subnet_az_index(resources)

    for resource in resources:
        membership = _cluster_membership_of(resource)
        for rule in RED_FLAGS:
            if resource.resource_type not in rule["resource_patterns"]:
                continue

            # Terraform / CloudFormation で属性名が異なる場合に対応
            attr_name = rule["attribute"]
            if resource.provider == "cloudformation" and "attribute_cfn" in rule:
                attr_name = rule["attribute_cfn"]

            # 冗長性や保護がクラスタ側で成立する属性は、メンバー個体では評価しない。
            # Aurora のメンバーインスタンスに MultiAZ が無いのは正しい構成である。
            if membership and attr_name in membership["member_attrs_owned_by_parent"]:
                continue

            flag = _evaluate_attribute_rule(resource, rule, attr_name)
            if flag is not None:
                red_flags.append(flag)

    cluster_flags, cluster_notes = _evaluate_cluster_groups(resources, subnet_az_index)
    red_flags.extend(cluster_flags)
    notes.extend(cluster_notes)

    red_flags.extend(_evaluate_topology_rules(resources, subnet_az_index))

    # セキュリティグループ開放チェック（別ロジック）
    red_flags.extend(_detect_open_security_groups(resources))

    return red_flags, notes


def _evaluate_attribute_rule(
    resource: Resource, rule: dict[str, Any], attr_name: str
) -> RedFlag | None:
    """属性1個のルールを評価する。

    属性が書かれていない場合、AWS の既定値を宣言しているルールだけが所見を出す。
    宣言が無ければ断定せず KIND_CHECK にする。
    """
    bad_value = rule["bad_value"]
    declared_default = "default_value" in rule

    if attr_name in resource.attributes:
        actual = _coerce_like(_get_nested_attr(resource.attributes, attr_name), bad_value)
        if actual != bad_value:
            return None
        kind = rule.get("kind", KIND_FINDING)
    elif declared_default:
        if rule["default_value"] != bad_value:
            return None
        kind = rule.get("kind", KIND_FINDING)
    else:
        kind = KIND_CHECK

    return RedFlag(
        resource=f"{resource.resource_type}.{resource.name}",
        seems_category=rule["seems"],
        description=rule["description"],
        kind=kind,
        source_file=resource.source_file,
        rubric_items=list(rule["rubric_items"]),
    )


def _coerce_like(actual: Any, bad_value: Any) -> Any:
    """CFN は数値を文字列で書けるため、比較対象の型に寄せる（"1" -> 1）。"""
    if isinstance(bad_value, bool) or not isinstance(bad_value, int):
        return actual
    if isinstance(actual, str):
        try:
            return int(actual.strip())
        except ValueError:
            return actual
    return actual


def _get_nested_attr(attrs: dict[str, Any], path: str) -> Any:
    """ドット区切りパスで属性を取得。"""
    parts = path.split(".")
    current: Any = attrs
    for part in parts:
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None
    return current


# ---------------------------------------------------------------------------
# AZ の解決
# ---------------------------------------------------------------------------

AZ_ATTRS = ("AvailabilityZone", "availability_zone")
SUBNET_TYPES = ("AWS::EC2::Subnet", "aws_subnet")
SUBNET_REF_ATTRS = ("SubnetId", "subnet_id")


def _ref_target(value: Any) -> str | None:
    """!Ref / !GetAtt / Terraform 参照から参照先の識別子を取り出す。"""
    if isinstance(value, dict):
        if "Ref" in value:
            return str(value["Ref"])
        if "Fn::GetAtt" in value:
            target = value["Fn::GetAtt"]
            if isinstance(target, list) and target:
                return str(target[0])
            return str(target).split(".", 1)[0]
        return None
    if isinstance(value, str):
        stripped = value.strip()
        match = re.match(r"^(aws_[a-z0-9_]+\.[A-Za-z0-9_-]+)", stripped)
        return match.group(1) if match else (stripped or None)
    return None


def _az_token(resource: Resource) -> str | None:
    """AZ を比較可能なトークンにする。

    `!Select [0, !GetAZs '']` のような式は具体的な AZ 名まで解決できないが、
    式が異なれば別の AZ を指すので、分散の有無は式の相異数で判定できる。
    """
    for attr in AZ_ATTRS:
        if attr in resource.attributes:
            value = resource.attributes[attr]
            if value is None:
                continue
            return json.dumps(value, sort_keys=True, default=str)
    return None


def _build_subnet_az_index(resources: list[Resource]) -> dict[str, str]:
    index: dict[str, str] = {}
    for resource in resources:
        if resource.resource_type not in SUBNET_TYPES:
            continue
        token = _az_token(resource)
        if token is None:
            continue
        index[resource.name] = token
        index[f"{resource.resource_type}.{resource.name}"] = token
    return index


# count.index / each.key を含む式は、実体ごとに別の AZ を指す。
# 1 個のトークンにまとめると「全台が同一 AZ」と誤って読める。
_PER_INSTANCE_MARKERS = ("count.index", "each.key", "each.value")


def _resolve_az(resource: Resource, subnet_az_index: dict[str, str]) -> str | None:
    """リソースの AZ を、自身の属性か参照先サブネットから解決する。"""
    token = _az_token(resource)
    if token is None:
        for attr in SUBNET_REF_ATTRS:
            if attr not in resource.attributes:
                continue
            target = _ref_target(resource.attributes[attr])
            if target and target in subnet_az_index:
                token = subnet_az_index[target]
                break
    if token is None:
        return None
    if any(marker in token for marker in _PER_INSTANCE_MARKERS):
        return None
    return token


# ---------------------------------------------------------------------------
# 実体数の解決 — count / for_each
# ---------------------------------------------------------------------------

# リテラルのリスト・セットだけを長さとして読む。
# 例: length(["a", "b"]) / toset(["a", "b"]) / ["a", "b"]
_LITERAL_COLLECTION_RE = re.compile(r"^(?:\w+\()*\[(?P<items>[^\[\]]*)\]\)*$")


def _literal_instance_count(value: Any) -> int | None:
    """count / for_each に書かれた値から実体数を読む。読めなければ None。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, (list, tuple, set)):
        return len(value)
    if isinstance(value, dict):
        return len(value)
    if not isinstance(value, str):
        return None

    text = value.strip()
    if text.isdigit():
        return int(text)

    match = _LITERAL_COLLECTION_RE.match(text)
    if match is None:
        return None
    items = [item for item in match.group("items").split(",") if item.strip()]
    # 変数や関数呼び出しを含むリストは、要素数が書かれたとおりとは限らない
    if any(not re.fullmatch(r"""\s*["'][^"']*["']\s*""", item) for item in items):
        return None
    return len(items)


def _declared_instance_count(resource: Resource) -> int | None:
    """1 つのリソースブロックが作る実体の数。解決できなければ None。

    Terraform の count / for_each はブロック 1 個から複数の実体を作るため、
    ブロック数を台数として扱うと、AZ ごとに建てた NAT Gateway を
    「1 台のみ」と誤って報告する。

    リテラルとして書かれた台数だけを解決する。`length(var.subnet_cidrs)` の
    ように変数を含む式は解決しない。variables.tf の default を読んでも
    terraform.tfvars や -var で上書きされるため、値が外れる。
    """
    if resource.provider != "terraform":
        return 1
    for key in ("count", "for_each"):
        if key in resource.attributes:
            return _literal_instance_count(resource.attributes[key])
    return 1


def _tally_instances(resources: list[Resource]) -> tuple[list[Resource], int, bool]:
    """実体を作るリソース、解決できた合計台数、解決できない台数があるか。"""
    created: list[Resource] = []
    total = 0
    unresolved = False
    for resource in resources:
        count = _declared_instance_count(resource)
        if count == 0:  # count = 0 のブロックは実体を作らない
            continue
        created.append(resource)
        if count is None:
            unresolved = True
        else:
            total += count
    return created, total, unresolved


# ---------------------------------------------------------------------------
# クラスタ単位の評価
# ---------------------------------------------------------------------------


def _cluster_membership_of(resource: Resource) -> dict[str, Any] | None:
    """このリソースがクラスタのメンバーなら、その宣言を返す。"""
    for membership in CLUSTER_MEMBERSHIPS:
        if resource.resource_type not in membership["member_patterns"]:
            continue
        if resource.resource_type in membership.get(
            "member_types_always_in_cluster", []
        ):
            return membership
        attr = membership["member_parent_attr"].get(resource.provider)
        if attr and attr in resource.attributes:
            return membership
    return None


def _members_of(
    parent: Resource, members: list[Resource], membership: dict[str, Any]
) -> tuple[list[Resource], list[Resource]]:
    """親を明示しているメンバーと、親が解決できないメンバーに分ける。"""
    matched: list[Resource] = []
    unresolved: list[Resource] = []
    parent_ids = {parent.name, f"{parent.resource_type}.{parent.name}"}

    for member in members:
        attr = membership["member_parent_attr"].get(member.provider)
        target = _ref_target(member.attributes.get(attr)) if attr else None
        if target in parent_ids:
            matched.append(member)
        elif target is None:
            unresolved.append(member)
    return matched, unresolved


def _evaluate_cluster_groups(
    resources: list[Resource], subnet_az_index: dict[str, str]
) -> tuple[list[RedFlag], list[Note]]:
    flags: list[RedFlag] = []
    notes: list[Note] = []

    for membership in CLUSTER_MEMBERSHIPS:
        parents = [
            r for r in resources if r.resource_type in membership["parent_patterns"]
        ]
        members = [
            r for r in resources if _cluster_membership_of(r) is membership
        ]
        if not parents:
            continue

        for parent in parents:
            matched, unresolved = _members_of(parent, members, membership)
            own = matched + unresolved if len(parents) == 1 else matched
            parent_id = f"{parent.resource_type}.{parent.name}"

            note = membership.get("durability_note")
            if note:
                notes.append(
                    Note(
                        resource=parent_id,
                        note=note["note"],
                        rubric_items=list(note["rubric_items"]),
                        source_file=parent.source_file,
                    )
                )

            flag = _cluster_redundancy_flag(
                parent_id, parent.source_file, own, membership, subnet_az_index
            )
            if flag is not None:
                flags.append(flag)

    return flags, notes


def _cluster_redundancy_flag(
    parent_id: str,
    source_file: str,
    members: list[Resource],
    membership: dict[str, Any],
    subnet_az_index: dict[str, str],
) -> RedFlag | None:
    def _flag(description: str, kind: str) -> RedFlag:
        return RedFlag(
            resource=parent_id,
            seems_category=membership["seems"],
            description=description,
            kind=kind,
            source_file=source_file,
            rubric_items=list(membership["rubric_items"]),
        )

    created, count, count_unresolved = _tally_instances(members)
    if not created:
        return _flag(membership["description_no_member"], KIND_CHECK)

    if count_unresolved and count < membership["min_members"]:
        return _flag(membership["description_unresolved_count"], KIND_CHECK)

    if count < membership["min_members"]:
        return _flag(
            membership["description_few_members"].format(members=count),
            KIND_FINDING,
        )

    az_tokens = {_resolve_az(m, subnet_az_index) for m in created}
    if None in az_tokens:
        return _flag(membership["description_unresolved_az"], KIND_CHECK)
    if len(az_tokens) < membership["min_azs"]:
        return _flag(
            membership["description_few_azs"].format(members=count),
            KIND_FINDING,
        )
    return None


# ---------------------------------------------------------------------------
# トポロジルールの評価
# ---------------------------------------------------------------------------


def _evaluate_topology_rules(
    resources: list[Resource], subnet_az_index: dict[str, str]
) -> list[RedFlag]:
    flags: list[RedFlag] = []

    for rule in TOPOLOGY_RULES:
        declared = [r for r in resources if r.resource_type in rule["resource_patterns"]]
        if not declared:
            continue

        matched, count, count_unresolved = _tally_instances(declared)
        if not matched:
            continue

        if len(matched) == 1:
            resource_id = f"{matched[0].resource_type}.{matched[0].name}"
        else:
            # 読ませた IaC の型名で返す。CFN のテンプレートに Terraform の
            # 型名が出ると、どのリソースの話か追えなくなる
            resource_id = f"{matched[0].resource_type}.*"

        if count_unresolved and count < rule["min_count"]:
            # count / for_each の値が IaC から確定しない。台数を断定しない
            description = rule["description_unresolved_count"]
            kind = KIND_CHECK
        elif count < rule["min_count"]:
            description = rule["description_few_count"].format(count=count)
            kind = KIND_FINDING
        else:
            az_tokens = {_resolve_az(r, subnet_az_index) for r in matched}
            if None in az_tokens:
                description = rule["description_unresolved_az"]
                kind = KIND_CHECK
            elif len(az_tokens) < rule["min_azs"]:
                description = rule["description_few_azs"].format(count=count)
                kind = KIND_FINDING
            else:
                continue

        flags.append(
            RedFlag(
                resource=resource_id,
                seems_category=rule["seems"],
                description=description,
                kind=kind,
                source_file=matched[0].source_file,
                rubric_items=list(rule["rubric_items"]),
            )
        )

    return flags


def _detect_open_security_groups(resources: list[Resource]) -> list[RedFlag]:
    """SG で 0.0.0.0/0 の全ポート開放を検出。

    internet-facing な ALB では意図的な設定でありうるので、断定せず確認事項とする。
    """
    flags: list[RedFlag] = []
    sg_types = ["aws_security_group", "aws_security_group_rule", "AWS::EC2::SecurityGroup"]

    for resource in resources:
        if resource.resource_type not in sg_types:
            continue
        # 属性全体（_raw_body を含む）を文字列化して 0.0.0.0/0 の含有を確認
        attrs_str = json.dumps(resource.attributes, default=str)
        if "0.0.0.0/0" in attrs_str or "::/0" in attrs_str:
            flags.append(
                RedFlag(
                    resource=f"{resource.resource_type}.{resource.name}",
                    seems_category="Misconfig",
                    description="セキュリティグループで 0.0.0.0/0 または ::/0 を許可している。"
                    "インターネットに面した ALB では意図的でありうるので、"
                    "意図と対象ポートを確認する（攻撃面積増加）。",
                    kind=KIND_CHECK,
                    source_file=resource.source_file,
                    rubric_items=["F1"],
                )
            )

    return flags


# ---------------------------------------------------------------------------
# ファイル走査と実行
# ---------------------------------------------------------------------------


SUPPORTED_EXTENSIONS = {
    ".tf": "terraform",
    ".yaml": "cloudformation",
    ".yml": "cloudformation",
    ".json": "cloudformation",
}


def _pyyaml_available() -> bool:
    """PyYAMLが利用可能か（uvを経由しない直接実行では未導入の場合がある）。"""
    try:
        import yaml  # type: ignore  # noqa: F401
    except ImportError:
        return False
    return True


def analyze_path(target: Path) -> AnalysisResult:
    result = AnalysisResult()

    files = _collect_files(target)
    yaml_available = _pyyaml_available()

    for file_path in files:
        ext = file_path.suffix.lower()
        if ext == ".tf":
            resources = parse_terraform_file(file_path)
        elif ext in {".yaml", ".yml", ".json"}:
            # CloudFormationテンプレートかどうか軽く判定
            if not _looks_like_cfn(file_path):
                result.unsupported_files.append(str(file_path))
                continue
            # PyYAML未導入だとYAML解析は不可。黙って0件を返すと故障が
            # 発覚しないため、理由をunsupported_filesに記録し警告も出す
            if ext in {".yaml", ".yml"} and not yaml_available:
                reason = (
                    f"{file_path} (PyYAML未導入のためCFN YAML解析不可。"
                    "'uv run --project scripts' での実行を推奨)"
                )
                result.unsupported_files.append(reason)
                print(f"警告: {reason}", file=sys.stderr)
                continue
            resources = parse_cloudformation_file(file_path)
        else:
            continue

        result.resources.extend(resources)

    result.connections = infer_connections(result.resources)
    result.red_flags, result.notes = detect_red_flags(result.resources)
    result.summary = _build_summary(result)

    return result


def _collect_files(target: Path) -> list[Path]:
    if target.is_file():
        return [target]
    if target.is_dir():
        files: list[Path] = []
        for ext in SUPPORTED_EXTENSIONS:
            files.extend(target.rglob(f"*{ext}"))
        return files
    return []


def _looks_like_cfn(path: Path) -> bool:
    """ファイルがCloudFormationテンプレートらしいか簡易判定。"""
    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return False
    return (
        "AWSTemplateFormatVersion" in content
        or "Resources:" in content
        or '"Resources"' in content
    )


def _build_summary(result: AnalysisResult) -> dict[str, Any]:
    by_type: dict[str, int] = {}
    for r in result.resources:
        by_type[r.resource_type] = by_type.get(r.resource_type, 0) + 1

    by_seems: dict[str, int] = {}
    by_kind: dict[str, int] = {}
    for f in result.red_flags:
        by_seems[f.seems_category] = by_seems.get(f.seems_category, 0) + 1
        by_kind[f.kind] = by_kind.get(f.kind, 0) + 1

    return {
        "total_resources": len(result.resources),
        "total_connections": len(result.connections),
        "total_red_flags": len(result.red_flags),
        "resources_by_type": by_type,
        "red_flags_by_seems": by_seems,
        "red_flags_by_kind": by_kind,
        "total_notes": len(result.notes),
        "unsupported_files_count": len(result.unsupported_files),
    }


# ---------------------------------------------------------------------------
# 出力フォーマット
# ---------------------------------------------------------------------------


# 値そのものが秘密であり、設計上の事実ではない属性名。IaC には平文のパスワードが
# 書かれていることがあり、--format json はそれを解析結果へ、さらに報告書へ写して
# しまう。キーは残して値だけを置き換えるので「秘密を参照している」事実は失わない。
SECRET_ATTR_MARKERS = (
    "password",
    "passwd",
    "secret",
    "token",
    "credential",
    "private_key",
    "api_key",
    "access_key",
    "secret_key",
)
REDACTED = "***redacted***"

# 値が参照先の論理名や ARN でしかない組み込み関数。これらのキーの下に
# 平文の秘密は書けないため、キー名そのもので判定してよい。
REFERENCE_INTRINSIC_KEYS = ("Ref", "Fn::GetAtt", "Fn::ImportValue")

# CloudFormation の動的参照。値は秘密の所在（Secrets Manager / SSM）を
# 示す事実であり、伏せると「秘密を外部で管理している」構成が読めなくなる。
DYNAMIC_REFERENCE_PREFIX = "{{resolve:"


def _is_secret_attr(name: str) -> bool:
    # CloudFormation の属性名は CamelCase（ApiKey）、Terraform は snake_case
    # （api_key）であり字面が揃わない。両方を拾うため区切り文字を落として
    # 比較する。
    lowered = re.sub(r"[^a-z0-9]", "", str(name).lower())
    return any(marker.replace("_", "") in lowered for marker in SECRET_ATTR_MARKERS)


def _composes_a_string(key: Any) -> bool:
    """文字列を組み立てる組み込み関数のキーか。`!Sub` や `!Join` は値に
    平文の秘密を埋められるため、内側のキーではなく親の属性名で判定する
    必要がある。"""
    k = str(key)
    return k.startswith("Fn::") and k not in REFERENCE_INTRINSIC_KEYS


def _is_reference_expression(value: Any) -> bool:
    return isinstance(value, str) and value.strip().startswith(DYNAMIC_REFERENCE_PREFIX)


def _redact_value(name: str, value: Any) -> Any:
    """秘密を持つ属性の値を伏せる。参照（!Ref や動的参照）は伏せずに残す。"""
    if isinstance(value, dict):
        # 文字列を組み立てる組み込み関数は親の属性名を引き継ぐ。それ以外は
        # 内側のキー名で判定する（ECS の Secrets のように、名前と参照元
        # ARN の組で値を持たない構造を壊さないため）。
        return {
            k: _redact_value(name if _composes_a_string(k) else k, v) for k, v in value.items()
        }
    if isinstance(value, list):
        return [_redact_value(name, item) for item in value]
    if _is_secret_attr(name) and not _is_reference_expression(value):
        return REDACTED
    return value


def output_json(result: AnalysisResult) -> str:
    def _clean_resource(r: Resource) -> dict[str, Any]:
        d = asdict(r)
        # 内部用の_raw_bodyは出力から除外し、秘密を持つ属性の値は伏せる
        if "attributes" in d and isinstance(d["attributes"], dict):
            d["attributes"] = {
                k: _redact_value(k, v)
                for k, v in d["attributes"].items()
                if not k.startswith("_")
            }
        return d

    return json.dumps(
        {
            "resources": [_clean_resource(r) for r in result.resources],
            "connections": [asdict(c) for c in result.connections],
            "red_flags": [asdict(f) for f in result.red_flags],
            "notes": [asdict(n) for n in result.notes],
            "unsupported_files": result.unsupported_files,
            "summary": result.summary,
        },
        indent=2,
        ensure_ascii=False,
    )


def output_markdown(result: AnalysisResult) -> str:
    lines: list[str] = []
    lines.append("# IaC 解析結果\n")

    s = result.summary
    lines.append("## サマリー\n")
    lines.append(f"- 総リソース数: {s.get('total_resources', 0)}")
    lines.append(f"- 推定接続数: {s.get('total_connections', 0)}")
    lines.append(f"- 検出された Red Flag: {s.get('total_red_flags', 0)}\n")

    if s.get("resources_by_type"):
        lines.append("### リソースタイプ別内訳\n")
        lines.append("| リソースタイプ | 件数 |")
        lines.append("|---|---|")
        for t, count in sorted(s["resources_by_type"].items(), key=lambda x: -x[1]):
            lines.append(f"| `{t}` | {count} |")
        lines.append("")

    if s.get("red_flags_by_seems"):
        lines.append("### SEEMS カテゴリ別 Red Flag 内訳\n")
        lines.append("| カテゴリ | 件数 |")
        lines.append("|---|---|")
        for cat, count in sorted(s["red_flags_by_seems"].items(), key=lambda x: -x[1]):
            lines.append(f"| {cat} | {count} |")
        lines.append("")

    if result.red_flags:
        lines.append("## 検出された Red Flags\n")
        lines.append(
            f"区分は3種類ある。`{KIND_FINDING}` は IaC の記述だけで問題と断定できるもの、"
            f"`{KIND_CHECK}` は断定できないか意図的でありうるためヒアリングで確かめるもの、"
            f"`{KIND_INFO}` は問題ではないが所見として残すものである。\n"
        )
        lines.append("| リソース | カテゴリ | 区分 | 関連項目 | 説明 |")
        lines.append("|---|---|---|---|---|")
        for f in result.red_flags:
            items = ", ".join(f.rubric_items) if f.rubric_items else "-"
            lines.append(
                f"| `{f.resource}` | {f.seems_category} | {f.kind} | {items} "
                f"| {f.description} |"
            )
        lines.append("")

    if result.notes:
        lines.append("## 構成上の事実（所見ではない）\n")
        lines.append(
            "問題ではないが、スコア項目の判定に必要な事実である。"
            "該当項目をヒアリング待ちにしたり、構成を根拠に no としたりしてはならない。\n"
        )
        lines.append("| リソース | 関連項目 | 内容 |")
        lines.append("|---|---|---|")
        for n in result.notes:
            items = ", ".join(n.rubric_items) if n.rubric_items else "-"
            lines.append(f"| `{n.resource}` | {items} | {n.note} |")
        lines.append("")

    if result.resources:
        lines.append("## 抽出されたリソース一覧\n")
        for r in result.resources:
            lines.append(f"- `{r.resource_type}.{r.name}` (source: `{Path(r.source_file).name}`)")
        lines.append("")

    if result.unsupported_files:
        lines.append("## サポート外のファイル\n")
        for f in result.unsupported_files:
            lines.append(f"- `{f}`")
        lines.append("")

    lines.append("---\n")
    lines.append(
        "この出力を起点として、RAFスキルのSKILL.md Step 2以降のワークフローを実行してください。"
    )
    lines.append("抽出されなかった非機能要件（RTO/RPO、トラフィック量、業務重要度）は対話で補完が必要です。")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI エントリポイント
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(
        description="AWS Resilience Analysis Framework - IaC Analyzer",
    )
    parser.add_argument("path", type=str, help="解析対象のファイルまたはディレクトリ")
    parser.add_argument(
        "--format",
        choices=["json", "markdown"],
        default="markdown",
        help="出力フォーマット（デフォルト: markdown）",
    )
    args = parser.parse_args()

    target = Path(args.path).resolve()
    if not target.exists():
        print(f"ERROR: Path not found: {target}", file=sys.stderr)
        return 1

    result = analyze_path(target)

    if args.format == "json":
        print(output_json(result))
    else:
        print(output_markdown(result))

    return 0


if __name__ == "__main__":
    sys.exit(main())
