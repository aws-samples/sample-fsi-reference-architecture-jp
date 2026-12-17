import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analyze_iac import (  # noqa: E402
    RED_FLAGS,
    REDACTED,
    TOPOLOGY_RULES,
    AnalysisResult,
    Resource,
    detect_red_flags,
    infer_connections,
    output_json,
    parse_cloudformation_file,
    parse_terraform_file,
)

# skills/fsi-resilience-analysis/ 直下のサンプル
SAMPLE_CFN = Path(__file__).resolve().parents[2] / "sample-cfn-template.yaml"
SAMPLE_TF = Path(__file__).resolve().parents[2] / "sample-tf-template.tf"


def test_parse_cfn_with_shortform_tags_finds_resources():
    """!Ref / !Sub / !GetAtt などの短縮形タグを含む実テンプレートを
    パースでき、AWS:: リソースを検出できること。"""
    resources = parse_cloudformation_file(SAMPLE_CFN)
    # サンプルには 20+ の AWS:: リソースが定義されている
    assert len(resources) >= 20
    types = {r.resource_type for r in resources}
    assert "AWS::RDS::DBInstance" in types
    assert "AWS::EC2::VPC" in types


def test_parse_cfn_shortform_tag_string_value():
    """!Sub を含む属性値があってもパースが落ちないこと（回帰）。"""
    resources = parse_cloudformation_file(SAMPLE_CFN)
    # VPC が拾えていれば短縮形タグの scalar 値でも壊れていない
    vpc = [r for r in resources if r.resource_type == "AWS::EC2::VPC"]
    assert len(vpc) == 1


def test_the_parser_does_not_call_yaml_load():
    """パースは Loader のインスタンスから直接読み、`yaml.load` を呼ばない。
    Bandit B506 は `yaml.load` の呼び出しを Loader の中身に関係なく High と
    判定し、コメントによる抑止も効かないためである。安全性は CfnLoader が
    SafeLoader のサブクラスであることで担保する。"""
    source = (Path(__file__).resolve().parents[1] / "analyze_iac.py").read_text(encoding="utf-8")
    assert "yaml.load(" not in source

    # 短縮形タグを含むテンプレートが従来どおり読めること
    resources = parse_cloudformation_file(SAMPLE_CFN)
    assert len(resources) >= 20


def test_an_unquoted_date_stays_a_string(tmp_path):
    """引用符の無い日付（IAM ポリシーの `Version: 2012-10-17` など）を
    `datetime.date` ではなく文字列として読むこと。CloudFormation に
    タイムスタンプ型は無く、date のままでは JSON 出力が落ちる（回帰）。"""
    template = tmp_path / "date.yaml"
    template.write_text(
        "Resources:\n"
        "  Role:\n"
        "    Type: AWS::IAM::Role\n"
        "    Properties:\n"
        "      AssumeRolePolicyDocument:\n"
        "        Version: 2012-10-17\n"
        "        Statement: []\n",
        encoding="utf-8",
    )
    resources = parse_cloudformation_file(template)
    assert len(resources) == 1
    policy = resources[0].attributes["AssumeRolePolicyDocument"]
    assert policy["Version"] == "2012-10-17"

    # JSON 出力まで到達できること（json.dumps の default に頼らない）
    out = json.loads(output_json(AnalysisResult(resources=resources)))
    assert out["resources"][0]["attributes"]["AssumeRolePolicyDocument"]["Version"] == (
        "2012-10-17"
    )


def test_parse_terraform_sample_finds_aws_resources():
    """実テンプレート sample-tf-template.tf をパースでき、`aws_` リソースを
    provider="terraform" として検出できること。Terraform のパースは他の
    テストが手組みの Resource で迂回していたため、ここで初めて直接固める。"""
    resources = parse_terraform_file(SAMPLE_TF)
    # サンプルには 30 の aws_ リソースが定義されている
    assert len(resources) >= 20
    assert all(r.resource_type.startswith("aws_") for r in resources)
    assert {r.provider for r in resources} == {"terraform"}


def test_terraform_reference_matches_full_type_and_name_only():
    """Terraform の参照は `type.name.attribute` と書くので、照合は type.name の
    完全一致に限ること。`main` は Terraform で慣用的なリソース名であり、
    名前だけの部分一致では `vpc_id = aws_vpc.main.id` が同名の別リソース
    （aws_db_instance.main など）すべてへの接続として誤検出される（回帰）。"""
    resources = [
        Resource(resource_type="aws_vpc", name="main", source_file="main.tf"),
        Resource(resource_type="aws_db_instance", name="main", source_file="main.tf"),
        Resource(
            resource_type="aws_subnet",
            name="public_a",
            attributes={"vpc_id": "aws_vpc.main.id"},
            source_file="main.tf",
        ),
    ]
    assert [c.target for c in infer_connections(resources)] == ["aws_vpc.main"]


def test_terraform_reference_does_not_prefix_match_a_longer_name():
    """`aws_vpc.main` を `aws_vpc.main_secondary.id` の前方一致で拾わないこと。
    一致の直後が識別子の文字なら別のリソースである。主系と待機系・レプリカの
    組（main / main_secondary など）は、このスキルが分析対象とする構成
    そのものであり、ここで誤ると依存グラフが分析対象の中心で崩れる（回帰）。"""
    resources = [
        Resource(resource_type="aws_vpc", name="main", source_file="main.tf"),
        Resource(resource_type="aws_vpc", name="main_secondary", source_file="main.tf"),
        Resource(
            resource_type="aws_subnet",
            name="a",
            attributes={"vpc_id": "aws_vpc.main_secondary.id"},
            source_file="main.tf",
        ),
    ]
    assert [c.target for c in infer_connections(resources)] == ["aws_vpc.main_secondary"]


def test_cloudformation_reference_still_resolves_by_logical_id():
    """CloudFormation の参照は論理 ID だけを書く（{"Ref": "VPC"}）ので、値に
    `AWS::EC2::VPC.VPC` のような type.name は現れない。論理 ID の照合を
    外すと CloudFormation の接続が全て消えるため、この経路を残すこと。
    手組みの値と実サンプル（15 本）の両方で確かめる。"""
    resources = [
        Resource(
            resource_type="AWS::EC2::VPC",
            name="VPC",
            source_file="t.yaml",
            provider="cloudformation",
        ),
        Resource(
            resource_type="AWS::EC2::Subnet",
            name="Subnet",
            attributes={"VpcId": {"Ref": "VPC"}},
            source_file="t.yaml",
            provider="cloudformation",
        ),
    ]
    assert [c.target for c in infer_connections(resources)] == ["AWS::EC2::VPC.VPC"]

    sample = parse_cloudformation_file(SAMPLE_CFN)
    assert len(infer_connections(sample)) == 15


def test_cloudformation_reference_does_not_prefix_match_a_longer_logical_id():
    """論理 ID `Subnet` を `{'Ref': 'SubnetB'}` の前方一致で拾わないこと。
    論理 ID は英数字だけなので、一致の前後が英数字なら別のリソースである。
    `Subnet` / `SubnetB` のような命名は CloudFormation で一般的で、
    部分文字列の照合では短い方へ誤った接続を張る（回帰）。"""
    cfn = {"source_file": "t.yaml", "provider": "cloudformation"}
    resources = [
        Resource(resource_type="AWS::EC2::Subnet", name="Subnet", **cfn),
        Resource(resource_type="AWS::EC2::Subnet", name="SubnetB", **cfn),
        Resource(
            resource_type="AWS::RDS::DBInstance",
            name="DB",
            attributes={"SubnetId": {"Ref": "SubnetB"}},
            **cfn,
        ),
    ]
    assert [c.target for c in infer_connections(resources)] == ["AWS::EC2::Subnet.SubnetB"]


def test_connection_targets_are_ordered_deterministically():
    """同じ入力から同じ成果物を得るため、1 つの source に複数の target が
    ぶら下がるときの並びを辞書順に固定する。参照名の集合をそのまま反復すると、
    文字列のハッシュがプロセスごとにランダム化されるため実行ごとに並びが
    変わる（回帰）。"""
    subnet = "AWS::EC2::Subnet"
    resources = [
        Resource(
            resource_type="AWS::RDS::DBSubnetGroup",
            name="DBSubnetGroup",
            attributes={
                "SubnetIds": [{"Ref": "DBSubnetC"}, {"Ref": "DBSubnetA"}, {"Ref": "DBSubnetB"}]
            },
            source_file="template.yaml",
            provider="cloudformation",
        ),
        Resource(
            resource_type=subnet,
            name="DBSubnetC",
            source_file="t.yaml",
            provider="cloudformation",
        ),
        Resource(
            resource_type=subnet,
            name="DBSubnetA",
            source_file="t.yaml",
            provider="cloudformation",
        ),
        Resource(
            resource_type=subnet,
            name="DBSubnetB",
            source_file="t.yaml",
            provider="cloudformation",
        ),
    ]
    assert [c.target for c in infer_connections(resources)] == [
        f"{subnet}.DBSubnetA",
        f"{subnet}.DBSubnetB",
        f"{subnet}.DBSubnetC",
    ]
    assert infer_connections(resources) == infer_connections(resources)


def test_a_broken_yaml_file_is_reported_as_unsupported(tmp_path):
    """パース不能な YAML はリソース 0 件として返し、例外を伝播させない。"""
    broken = tmp_path / "broken.yaml"
    broken.write_text("Resources:\n  - [unclosed\n", encoding="utf-8")
    assert parse_cloudformation_file(broken) == []


def _json_for(attributes):
    resource = Resource(
        resource_type="aws_db_instance",
        name="primary",
        attributes=attributes,
        source_file="main.tf",
    )
    return output_json(AnalysisResult(resources=[resource]))


def test_a_plaintext_password_is_not_copied_into_the_json_output():
    """顧客の IaC に平文の秘密が書かれていても、解析結果に写さない。"""
    out = _json_for({"identifier": "orders", "master_password": "hunter2"})
    assert "hunter2" not in out
    assert REDACTED in out
    # キーは残る — 「秘密を参照している」事実は所見として必要である
    assert "master_password" in out
    assert "orders" in out


def test_a_secret_nested_in_environment_variables_is_redacted():
    out = _json_for(
        {"environment": {"variables": {"DB_PASSWORD": "hunter2", "REGION": "ap-northeast-1"}}}
    )
    assert "hunter2" not in out
    assert "ap-northeast-1" in out


def test_a_reference_under_a_secret_key_is_kept():
    """!Ref は秘密ではなく、伏せると参照先が追えなくなる。"""
    out = _json_for({"MasterUserPassword": {"Ref": "DBPasswordParameter"}})
    assert "DBPasswordParameter" in out
    assert REDACTED not in out


def test_a_secret_in_a_list_is_redacted():
    out = _json_for({"api_keys": ["k-1234", "k-5678"]})
    assert "k-1234" not in out and "k-5678" not in out
    assert REDACTED in out


def test_a_camelcase_secret_attribute_is_redacted():
    """CloudFormation の属性名は CamelCase であり、`api_key` のように
    区切り文字を含むマーカーとは字面が一致しない。照合は区切り文字を
    無視して行う。"""
    out = _json_for({"ApiKey": "hunter2", "PrivateKey": "hunter3"})
    assert "hunter2" not in out
    assert "hunter3" not in out
    # キーは残る — 「秘密を参照している」事実は所見として必要である
    assert "ApiKey" in out and "PrivateKey" in out


def test_a_literal_inside_an_intrinsic_function_is_redacted():
    """`!Sub` の値は `{"Fn::Sub": ...}` という dict になる。内側のキーで
    判定し直すと親の属性名が秘密を指すことを見落とす（回帰）。"""
    out = _json_for({"MasterUserPassword": {"Fn::Sub": "hunter2-${AWS::AccountId}"}})
    assert "hunter2" not in out
    assert REDACTED in out
    # 組み込み関数を使っている事実は残す
    assert "Fn::Sub" in out


def test_a_dynamic_reference_under_a_secret_key_is_kept():
    """動的参照は秘密そのものではなく、秘密を Secrets Manager で管理して
    いるという構成上の事実である。伏せると所見が読めなくなる。"""
    resolve = "{{resolve:secretsmanager:DBSecret:SecretString:password}}"
    out = _json_for({"MasterUserPassword": {"Fn::Sub": resolve}})
    assert "DBSecret" in out
    assert REDACTED not in out


def test_a_composed_secret_keeps_its_references_and_redacts_its_literals():
    """`!Join` のように文字列を組み立てる関数では、リテラルだけを伏せ、
    参照は残す。"""
    out = _json_for({"MasterUserPassword": {"Fn::Join": ["", ["hunter2", {"Ref": "Suffix"}]]}})
    assert "hunter2" not in out
    assert "Suffix" in out
    assert REDACTED in out


def test_a_secret_under_a_non_matching_attribute_name_is_not_redacted():
    """属性名による伏せ処理の限界を固定する。`AWS::SSM::Parameter` の
    `Value` はどのマーカーにも一致せず伏せられない。STRIDE の I-2 が
    残存リスクとして宣言している範囲である。"""
    out = _json_for({"Type": "String", "Value": "hunter2"})
    assert "hunter2" in out


def test_an_ecs_secret_reference_keeps_its_source():
    """ECS の `Secrets` は名前と参照元 ARN の組であり、値そのものを
    持たない。親の属性名がマーカーに一致するが、伏せると参照元が
    追えなくなる（回帰）。"""
    out = _json_for(
        {"Secrets": [{"Name": "DB_PASSWORD", "ValueFrom": "arn:aws:secretsmanager:a:1:secret:s"}]}
    )
    assert "arn:aws:secretsmanager:a:1:secret:s" in out
    assert REDACTED not in out


def test_an_ordinary_attribute_is_left_alone():
    out = _json_for({"multi_az": True, "kms_key_id": "arn:aws:kms:ap-northeast-1:1:key/abc"})
    assert "arn:aws:kms:ap-northeast-1:1:key/abc" in out
    assert REDACTED not in out


# ---------------------------------------------------------------------------
# Red Flag 検出 — グルーピングと台数・AZ 分散
# ---------------------------------------------------------------------------

SAMPLE_CFN_RESILIENT = (
    Path(__file__).resolve().parents[2] / "sample-cfn-template-resilient.yaml"
)


def _cfn(resource_type: str, name: str, **attrs):
    return Resource(
        resource_type=resource_type,
        name=name,
        attributes=attrs,
        source_file="t.yaml",
        provider="cloudformation",
    )


def _aurora(members):
    """AuroraCluster と、渡された (名前, AZ) のメンバーインスタンス群。"""
    resources = [
        _cfn("AWS::RDS::DBCluster", "AuroraCluster", Engine="aurora-mysql",
             DeletionProtection=True),
    ]
    for name, az in members:
        resources.append(
            _cfn("AWS::RDS::DBInstance", name,
                 DBClusterIdentifier={"Ref": "AuroraCluster"},
                 Engine="aurora-mysql", AvailabilityZone=az)
        )
    return resources


def _flags_for(resources):
    flags, _notes = detect_red_flags(resources)
    return flags


def _notes_for(resources):
    _flags, notes = detect_red_flags(resources)
    return notes


def test_aurora_member_instances_are_not_flagged_for_missing_multiaz():
    """報告されたバグの回帰: Aurora メンバーインスタンスに MultiAZ /
    DeletionProtection が無いのは正しい。冗長性と保護はクラスタ側で成立する。"""
    resources = _aurora([("AuroraInstanceA", "az-a"), ("AuroraInstanceC", "az-c")])
    member_flags = [f for f in _flags_for(resources) if "AuroraInstance" in f.resource]
    assert member_flags == []


def test_a_two_az_aurora_cluster_raises_no_redundancy_finding():
    resources = _aurora([("AuroraInstanceA", "az-a"), ("AuroraInstanceC", "az-c")])
    assert [f for f in _flags_for(resources) if f.kind == "finding"] == []


def test_a_single_instance_aurora_cluster_is_a_finding_against_r1_not_r2():
    """1台構成は切替先が無いので R1/R5 の所見。ただし R2（データストアの
    冗長性）はストレージ層で成立するので、そちらを落としてはならない。"""
    resources = _aurora([("AuroraInstanceA", "az-a")])
    findings = [f for f in _flags_for(resources) if f.kind == "finding"]
    assert len(findings) == 1
    assert findings[0].resource == "AWS::RDS::DBCluster.AuroraCluster"
    assert findings[0].seems_category == "SPOF"
    assert "R1" in findings[0].rubric_items
    assert "R2" not in findings[0].rubric_items


def test_an_aurora_cluster_always_notes_that_storage_is_multi_az():
    """R2 をヒアリング待ちにせず、構成に依らず yes と読める根拠を残す。"""
    resources = _aurora([("AuroraInstanceA", "az-a")])
    notes = [n for n in _notes_for(resources) if "R2" in n.rubric_items]
    assert len(notes) == 1
    assert "AWS::RDS::DBCluster.AuroraCluster" == notes[0].resource


def test_two_aurora_instances_in_the_same_az_is_a_finding():
    resources = _aurora([("AuroraInstanceA", "az-a"), ("AuroraInstanceB", "az-a")])
    findings = [f for f in _flags_for(resources) if f.kind == "finding"]
    assert len(findings) == 1
    assert "R1" in findings[0].rubric_items


def test_an_aurora_cluster_with_no_member_instance_is_a_check_not_a_finding():
    """別テンプレートで定義されている可能性があるので断定しない。"""
    resources = _aurora([])
    kinds = {f.kind for f in _flags_for(resources)}
    assert kinds == {"check"}


def test_an_aurora_cluster_without_deletion_protection_is_flagged_on_the_cluster():
    resources = [
        _cfn("AWS::RDS::DBCluster", "AuroraCluster", Engine="aurora-mysql"),
        _cfn("AWS::RDS::DBInstance", "A", DBClusterIdentifier={"Ref": "AuroraCluster"},
             AvailabilityZone="az-a"),
        _cfn("AWS::RDS::DBInstance", "C", DBClusterIdentifier={"Ref": "AuroraCluster"},
             AvailabilityZone="az-c"),
    ]
    flags = [f for f in _flags_for(resources) if f.seems_category == "Misconfig"]
    assert len(flags) == 1
    assert flags[0].resource == "AWS::RDS::DBCluster.AuroraCluster"


def test_a_terraform_aurora_cluster_instance_is_recognised_as_a_member():
    resources = [
        Resource(resource_type="aws_rds_cluster_instance", name="a",
                 attributes={"cluster_identifier": "aws_rds_cluster.main.id"},
                 source_file="main.tf", provider="terraform"),
    ]
    assert [f for f in _flags_for(resources) if "SPOF" == f.seems_category] == []


# ---------------------------------------------------------------------------
# 既定値の宣言 — 「属性が無い」を一律 NG にしない
# ---------------------------------------------------------------------------


def test_a_standalone_rds_without_multiaz_is_still_a_finding():
    """非 Aurora の RDS は MultiAZ 未設定の既定が false なので従来どおり検出する。"""
    resources = [_cfn("AWS::RDS::DBInstance", "RDSInstance", Engine="mysql")]
    spof = [f for f in _flags_for(resources)
            if f.seems_category == "SPOF" and f.kind == "finding"]
    assert len(spof) == 1


def test_an_omitted_skip_final_snapshot_is_not_a_finding():
    """既定が false であり、未設定は問題ではない。"""
    resources = [_cfn("AWS::RDS::DBInstance", "RDSInstance", MultiAZ=True,
                      DeletionProtection=True)]
    assert _flags_for(resources) == []


def test_an_attribute_with_no_declared_default_becomes_a_check():
    """AWS 既定値を宣言していない属性の未設定は断定せず、ヒアリングへ回す。"""
    resources = [_cfn("AWS::ElastiCache::ReplicationGroup", "Redis",
                      AutomaticFailoverEnabled=True, MultiAZEnabled=True)]
    checks = [f for f in _flags_for(resources) if f.kind == "check"]
    assert len(checks) == 1
    assert "NumCacheClusters" in checks[0].description


# ---------------------------------------------------------------------------
# ElastiCache
# ---------------------------------------------------------------------------


def test_a_single_node_cache_cluster_is_a_finding():
    resources = [_cfn("AWS::ElastiCache::CacheCluster", "RedisCluster", NumCacheNodes=1)]
    findings = [f for f in _flags_for(resources) if f.kind == "finding"]
    assert len(findings) == 1
    assert findings[0].seems_category == "SPOF"
    assert "R2" in findings[0].rubric_items


def test_a_replication_group_without_automatic_failover_is_a_finding():
    resources = [_cfn("AWS::ElastiCache::ReplicationGroup", "Redis",
                      NumCacheClusters=2, MultiAZEnabled=True,
                      AutomaticFailoverEnabled=False)]
    findings = [f for f in _flags_for(resources) if f.kind == "finding"]
    assert len(findings) == 1


def test_a_replication_group_with_one_node_is_a_finding():
    resources = [_cfn("AWS::ElastiCache::ReplicationGroup", "Redis",
                      NumCacheClusters=1, MultiAZEnabled=True,
                      AutomaticFailoverEnabled=True)]
    findings = [f for f in _flags_for(resources) if f.kind == "finding"]
    assert len(findings) == 1


def test_a_fully_configured_replication_group_raises_nothing():
    resources = [_cfn("AWS::ElastiCache::ReplicationGroup", "Redis",
                      NumCacheClusters=2, MultiAZEnabled=True,
                      AutomaticFailoverEnabled=True)]
    assert _flags_for(resources) == []


# ---------------------------------------------------------------------------
# NAT Gateway — 台数と AZ 分散
# ---------------------------------------------------------------------------


def _subnets():
    return [
        _cfn("AWS::EC2::Subnet", "PublicSubnetA", AvailabilityZone="az-a"),
        _cfn("AWS::EC2::Subnet", "PublicSubnetC", AvailabilityZone="az-c"),
    ]


def test_a_single_nat_gateway_is_a_finding():
    resources = _subnets() + [
        _cfn("AWS::EC2::NatGateway", "NATGateway", SubnetId={"Ref": "PublicSubnetA"}),
    ]
    findings = [f for f in _flags_for(resources) if f.kind == "finding"]
    assert len(findings) == 1
    assert findings[0].resource == "AWS::EC2::NatGateway.NATGateway"
    assert "R1" in findings[0].rubric_items


def test_nat_gateways_in_two_azs_raise_nothing():
    resources = _subnets() + [
        _cfn("AWS::EC2::NatGateway", "NatGatewayA", SubnetId={"Ref": "PublicSubnetA"}),
        _cfn("AWS::EC2::NatGateway", "NatGatewayC", SubnetId={"Ref": "PublicSubnetC"}),
    ]
    assert _flags_for(resources) == []


def test_two_nat_gateways_in_one_az_is_a_finding():
    resources = _subnets() + [
        _cfn("AWS::EC2::NatGateway", "NatGatewayA", SubnetId={"Ref": "PublicSubnetA"}),
        _cfn("AWS::EC2::NatGateway", "NatGatewayB", SubnetId={"Ref": "PublicSubnetA"}),
    ]
    findings = [f for f in _flags_for(resources) if f.kind == "finding"]
    assert len(findings) == 1


def test_a_nat_gateway_whose_az_cannot_be_resolved_is_a_check():
    resources = [
        _cfn("AWS::EC2::NatGateway", "NatGatewayA", SubnetId={"Ref": "Imported"}),
        _cfn("AWS::EC2::NatGateway", "NatGatewayC", SubnetId={"Ref": "Imported2"}),
    ]
    assert [f.kind for f in _flags_for(resources)] == ["check"]


# ---------------------------------------------------------------------------
# count / for_each — 1ブロックが何個の実体になるか
# ---------------------------------------------------------------------------


def _tf(resource_type: str, name: str, **attrs):
    return Resource(
        resource_type=resource_type,
        name=name,
        attributes=attrs,
        source_file="main.tf",
        provider="terraform",
    )


def test_a_nat_gateway_block_with_a_literal_count_is_not_a_single_gateway():
    """count = 2 は 2 台である。ブロック数で数えて「1 台のみ」としない。"""
    resources = [
        _tf("aws_nat_gateway", "per_az", count=2,
            subnet_id="aws_subnet.public[count.index].id"),
    ]
    assert [f for f in _flags_for(resources) if f.kind == "finding"] == []


def test_a_nat_gateway_count_from_a_variable_is_a_check_not_a_finding():
    """変数を含む式は台数を確定できない。断定せずヒアリングに回す。"""
    resources = [
        _tf("aws_nat_gateway", "per_az", count="length(var.public_subnet_cidrs)",
            subnet_id="aws_subnet.public[count.index].id"),
    ]
    flags = _flags_for(resources)
    assert [f.kind for f in flags] == ["check"]
    assert "count" in flags[0].description


def test_a_nat_gateway_for_each_over_a_variable_is_a_check_not_a_finding():
    resources = [
        _tf("aws_nat_gateway", "per_az", for_each="toset(var.azs)",
            subnet_id="aws_subnet.public[each.key].id"),
    ]
    assert [f.kind for f in _flags_for(resources)] == ["check"]


def test_a_nat_gateway_with_count_zero_is_not_created_at_all():
    """count = 0 のブロックは実体を作らない。所見の対象にしない。"""
    resources = [
        _tf("aws_nat_gateway", "disabled", count=0,
            subnet_id="aws_subnet.public[0].id"),
    ]
    assert _flags_for(resources) == []


def test_a_nat_gateway_count_from_a_literal_list_is_resolved():
    """length(["a", "b"]) はリテラルなので 2 台と読める。"""
    resources = [
        _tf("aws_nat_gateway", "per_az", count='length(["ap-northeast-1a", "ap-northeast-1c"])',
            subnet_id="aws_subnet.public[count.index].id"),
    ]
    assert [f for f in _flags_for(resources) if f.kind == "finding"] == []


def test_a_nat_gateway_for_each_over_a_literal_set_is_resolved():
    resources = [
        _tf("aws_nat_gateway", "per_az", for_each='toset(["ap-northeast-1a", "ap-northeast-1c"])',
            subnet_id="aws_subnet.public[each.key].id"),
    ]
    assert [f for f in _flags_for(resources) if f.kind == "finding"] == []


def test_a_terraform_finding_names_the_terraform_resource_type():
    """Terraform を読ませたのに CloudFormation の型名を返さない。"""
    resources = [
        _tf("aws_nat_gateway", "a", subnet_id="aws_subnet.public_a.id"),
        _tf("aws_nat_gateway", "b", subnet_id="aws_subnet.public_a.id"),
    ]
    flags = _flags_for(resources)
    assert len(flags) == 1
    assert flags[0].resource.startswith("aws_nat_gateway")


def test_nat_gateway_counts_are_summed_across_blocks():
    """1 台のブロックと count = 1 のブロックで合計 2 台になる。"""
    resources = _subnets() + [
        _cfn("AWS::EC2::NatGateway", "NatGatewayA", SubnetId={"Ref": "PublicSubnetA"}),
        _tf("aws_nat_gateway", "extra", count=1,
            subnet_id="aws_subnet.public[count.index].id"),
    ]
    assert [f for f in _flags_for(resources) if f.kind == "finding"] == []


def test_aurora_instances_with_a_literal_count_are_not_a_single_instance():
    """count = 2 の aws_rds_cluster_instance は 2 台である。"""
    resources = [
        _tf("aws_rds_cluster", "main", cluster_identifier="app",
            engine="aurora-postgresql", deletion_protection=True),
        _tf("aws_rds_cluster_instance", "members", count=2,
            cluster_identifier="aws_rds_cluster.main.id",
            availability_zone="data.aws_availability_zones.available.names[count.index]"),
    ]
    assert [f for f in _flags_for(resources) if f.kind == "finding"] == []


def test_aurora_instance_count_from_a_variable_is_a_check_not_a_finding():
    resources = [
        _tf("aws_rds_cluster", "main", cluster_identifier="app",
            engine="aurora-postgresql", deletion_protection=True),
        _tf("aws_rds_cluster_instance", "members", count="var.instance_count",
            cluster_identifier="aws_rds_cluster.main.id"),
    ]
    assert [f for f in _flags_for(resources) if f.kind == "finding"] == []


# ---------------------------------------------------------------------------
# 意図の確認が必要なもの
# ---------------------------------------------------------------------------


def test_an_open_security_group_is_a_check_not_a_finding():
    """internet-facing な ALB では 0.0.0.0/0 は意図的でありうる。"""
    resources = [
        _cfn("AWS::EC2::SecurityGroup", "ALBSecurityGroup",
             SecurityGroupIngress=[{"CidrIp": "0.0.0.0/0", "FromPort": 443}]),
    ]
    flags = _flags_for(resources)
    assert len(flags) == 1
    assert flags[0].kind == "check"


def test_every_rule_declares_the_rubric_items_it_informs():
    """所見からスコア項目への経路を追えるようにする。"""
    for rule in RED_FLAGS:
        assert rule.get("rubric_items"), rule["description"]
    for rule in TOPOLOGY_RULES:
        assert rule.get("rubric_items"), rule["id"]


# ---------------------------------------------------------------------------
# ゴールデンファイル — サンプルテンプレート2種の期待集合
# ---------------------------------------------------------------------------


def _golden(path):
    resources = parse_cloudformation_file(path)
    flags, _notes = detect_red_flags(resources)
    return sorted((f.kind, f.seems_category, f.resource) for f in flags)


def test_the_weak_sample_template_yields_exactly_the_expected_flags():
    assert _golden(SAMPLE_CFN) == [
        ("finding", "Misconfig", "AWS::RDS::DBInstance.RDSInstance"),
        ("finding", "SPOF", "AWS::EC2::NatGateway.NATGateway"),
        ("finding", "SPOF", "AWS::ElastiCache::CacheCluster.RedisCluster"),
        ("finding", "SPOF", "AWS::RDS::DBInstance.RDSInstance"),
    ]


def test_the_weak_sample_template_carries_no_plaintext_secret_path():
    """弱い側のサンプルはレジリエンスの弱点を意図的に含むが、秘密の平文経路は
    含まない。公開時のセキュリティレビューでスキャン対象になるためである。
    パスワードは Secrets Manager で生成し、参照で受け渡す。"""
    text = SAMPLE_CFN.read_text(encoding="utf-8")
    assert "DBMasterPassword" not in text

    resources = parse_cloudformation_file(SAMPLE_CFN)
    assert "AWS::SecretsManager::Secret" in {r.resource_type for r in resources}

    rds = next(r for r in resources if r.resource_type == "AWS::RDS::DBInstance")
    assert "resolve:secretsmanager" in str(rds.attributes["MasterUserPassword"])

    task = next(r for r in resources if r.resource_type == "AWS::ECS::TaskDefinition")
    container = task.attributes["ContainerDefinitions"][0]
    assert "DB_PASSWORD" not in {e["Name"] for e in container.get("Environment", [])}
    assert "DB_PASSWORD" in {s["Name"] for s in container["Secrets"]}


def test_the_resilient_sample_template_yields_no_finding():
    """高耐性版に finding が出たら、それは誤検出である。"""
    assert _golden(SAMPLE_CFN_RESILIENT) == []


# ---------------------------------------------------------------------------
# サンプルテンプレートのセキュリティ設定 — 公開前スキャンの受け入れ条件
# ---------------------------------------------------------------------------
# 両サンプルはレジリエンスの弱点を教材として含むが、セキュリティ設定の欠落は
# 含めない。公開前のコンテンツセキュリティレビューが High severity の指摘を
# 通過条件にするためである。ALB の許可元 CIDR もパラメータで受け取り、
# テンプレート側に全開放のリテラルを置かない。


def _by_name(path):
    return {r.name: r.attributes for r in parse_cloudformation_file(path)}


@pytest.mark.parametrize("path", [SAMPLE_CFN, SAMPLE_CFN_RESILIENT])
def test_no_sample_security_group_opens_traffic_to_the_whole_internet(path):
    """セキュリティグループに `0.0.0.0/0` と `::/0` のリテラルを置かない。

    レジリエンスの弱点は教材として残すが、公開範囲はセキュリティの論点であり
    分析結果には寄与しない。許可元はパラメータで受け取る。
    """
    sgs = [
        r
        for r in parse_cloudformation_file(path)
        if r.resource_type == "AWS::EC2::SecurityGroup"
    ]
    assert sgs
    for sg in sgs:
        rendered = json.dumps(sg.attributes, default=str)
        assert "0.0.0.0/0" not in rendered, sg.name
        assert "::/0" not in rendered, sg.name


def test_the_sample_asset_bucket_blocks_public_access_and_encrypts_and_logs():
    """S3 バケットは公開ブロック 4 項目・暗号化・アクセスログを備える。"""
    bucket = _by_name(SAMPLE_CFN)["AssetsBucket"]
    block = bucket["PublicAccessBlockConfiguration"]
    assert block == {
        "BlockPublicAcls": True,
        "BlockPublicPolicy": True,
        "IgnorePublicAcls": True,
        "RestrictPublicBuckets": True,
    }
    assert bucket["BucketEncryption"]["ServerSideEncryptionConfiguration"]
    assert bucket["LoggingConfiguration"]["DestinationBucketName"]


def test_both_sample_templates_pin_a_modern_tls_policy_on_the_listener():
    """HTTPS リスナーは TLS 1.2 以上のセキュリティポリシーを明示する。"""
    for path in (SAMPLE_CFN, SAMPLE_CFN_RESILIENT):
        listener = _by_name(path)["ALBListener"]
        assert "TLS13-1-2" in listener["SslPolicy"], path.name


def test_both_sample_templates_encrypt_secrets_with_a_customer_managed_key():
    """Secrets Manager のシークレットは CMK で暗号化する。"""
    for path in (SAMPLE_CFN, SAMPLE_CFN_RESILIENT):
        resources = _by_name(path)
        assert "EncryptionKey" in resources, path.name
        assert resources["EncryptionKey"]["EnableKeyRotation"] is True, path.name
        assert resources["DBSecret"]["KmsKeyId"] == {"Ref": "EncryptionKey"}, path.name


def test_both_sample_databases_allow_iam_authentication():
    """DB は IAM データベース認証を有効にする。"""
    assert _by_name(SAMPLE_CFN)["RDSInstance"]["EnableIAMDatabaseAuthentication"] is True
    resilient = _by_name(SAMPLE_CFN_RESILIENT)["AuroraCluster"]
    assert resilient["EnableIAMDatabaseAuthentication"] is True


def test_the_resilient_redis_requires_an_auth_token_over_an_encrypted_channel():
    resources = _by_name(SAMPLE_CFN_RESILIENT)
    redis = resources["RedisReplicationGroup"]
    assert redis["TransitEncryptionEnabled"] is True
    assert "resolve:secretsmanager" in str(redis["AuthToken"])
    assert resources["RedisAuthSecret"]["KmsKeyId"] == {"Ref": "EncryptionKey"}


def test_the_resilient_backup_vault_uses_a_customer_managed_key():
    vault = _by_name(SAMPLE_CFN_RESILIENT)["BackupVault"]
    assert vault["EncryptionKeyArn"] == {"Fn::GetAtt": ["EncryptionKey", "Arn"]}
