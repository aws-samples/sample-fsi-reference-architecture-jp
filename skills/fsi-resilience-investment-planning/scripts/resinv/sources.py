"""レポートの計算と判断の方法の出典（公開されている文書だけ）。

数字の根拠（ケースファイルの evidence）とは別に、「なぜこの式・この判断の
しかたなのか」を示す。各出典が何を裏付けるかは、messages.json の
src_<ID>_use に書く。一覧は references/sources.md と同じにする。
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Source:
    """方法の出典。formulas は、この出典が裏付ける式の番号。short は、
    ① 判断の要約・② 判断の理由で記号（S-xx）の代わりに出す短い名前。"""

    id: str
    title: str
    url: str
    retrieved_at: str
    # 短い名前（日本語、英語）
    short: tuple[str, str]
    formulas: tuple[str, ...] = ()


SOURCES = (
    Source("S-01",
           "AWS Well-Architected Framework, REL13-BP01 Define recovery "
           "objectives for downtime and data loss",
           "https://docs.aws.amazon.com/wellarchitected/latest/framework/"
           "rel13-bp01.html",
           "2026-11-26",
           ("AWS Well-Architected REL13-BP01",
            "AWS Well-Architected REL13-BP01"),
           ("C-01", "C-02", "C-06", "C-07")),
    Source("S-02",
           "AWS Well-Architected Framework, REL13-BP02 Use defined recovery "
           "strategies to meet the recovery objectives",
           "https://docs.aws.amazon.com/wellarchitected/latest/framework/"
           "rel13-bp02.html",
           "2026-11-26",
           ("AWS Well-Architected REL13-BP02",
            "AWS Well-Architected REL13-BP02")),
    Source("S-03",
           "AWS Well-Architected Framework, REL13-BP03 Test disaster "
           "recovery implementation to validate the implementation",
           "https://docs.aws.amazon.com/wellarchitected/latest/framework/"
           "rel13-bp03.html",
           "2026-11-26",
           ("AWS Well-Architected REL13-BP03",
            "AWS Well-Architected REL13-BP03")),
    Source("S-04",
           "AWS Cloud Operations Blog, Learn how the Flexibility of AWS "
           "Opens New Doors for Business Continuity",
           "https://aws.amazon.com/jp/blogs/mt/learn-how-the-flexibility-"
           "of-aws-opens-new-doors-for-business-continuity/",
           "2026-11-26",
           ("AWS Cloud Operations Blog（事業継続の記事）",
            "AWS Cloud Operations Blog (business continuity)"),
           ("C-03", "C-05", "C-09")),
    Source("S-05",
           "金融庁「オペレーショナル・レジリエンス確保に向けた基本的な考え方」"
           "（2023年4月）",
           "https://www.fsa.go.jp/news/r4/ginkou/20230427/02.pdf",
           "2026-11-30",
           ("金融庁 オペレーショナル・レジリエンス確保に向けた基本的な考え方",
            "FSA Japan, Basic approach to operational resilience"),
           ("C-06", "C-11")),
    Source("S-06",
           "AWS Resilience Hub User Guide (next generation): Key "
           "capabilities, How failure mode assessments work, Resilience "
           "testing",
           "https://docs.aws.amazon.com/resilience-hub/latest/userguide/"
           "next-gen-how-assessments-work.html",
           "2026-11-26",
           ("AWS Resilience Hub ユーザーガイド",
            "AWS Resilience Hub User Guide")),
    Source("S-07",
           "AWS Prescriptive Guidance, Resilience lifecycle framework, "
           "Stage 1: Set objectives",
           "https://docs.aws.amazon.com/prescriptive-guidance/latest/"
           "resilience-lifecycle-framework/stage-1.html",
           "2026-11-30",
           ("AWS Prescriptive Guidance Resilience lifecycle framework",
            "AWS Prescriptive Guidance, Resilience lifecycle framework")),
    Source("S-08",
           "AWS Whitepaper, Amazon Web Services' Approach to Operational "
           "Resilience in the Financial Sector & Beyond",
           "https://docs.aws.amazon.com/pdfs/whitepapers/latest/"
           "aws-operational-resilience/aws-operational-resilience.pdf",
           "2026-11-26",
           ("AWS ホワイトペーパー 金融業界のオペレーショナル・レジリエンス",
            "AWS whitepaper, Operational Resilience in the Financial "
            "Sector")),
    Source("S-09",
           "AWS Resilience Hub console help, Set RTO and RPO",
           "https://docs.aws.amazon.com/help-panel/resilience-hub/latest/"
           "console/rto-rpo-creation-a-b.html",
           "2026-11-26",
           ("AWS Resilience Hub コンソールのヘルプ（RTO と RPO）",
            "AWS Resilience Hub console help, Set RTO and RPO")),
    Source("S-10",
           "AWS Prescriptive Guidance, Resilience analysis framework",
           "https://docs.aws.amazon.com/prescriptive-guidance/latest/"
           "resilience-analysis-framework/overview.html",
           "2026-11-26",
           ("AWS Prescriptive Guidance Resilience analysis framework",
            "AWS Prescriptive Guidance, Resilience analysis framework")),
    Source("S-11",
           "AWS Whitepaper, Disaster Recovery of On-Premises Applications "
           "to AWS: Business impact analysis and risk assessment",
           "https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-"
           "of-on-premises-applications-to-aws/business-impact-analysis-and-"
           "risk-assessment.html",
           "2026-11-30",
           ("AWS ホワイトペーパー DR の BIA とリスク評価",
            "AWS whitepaper, DR business impact analysis and risk "
            "assessment"),
           ("C-08", "C-09")),
    Source("S-12",
           "AWS Whitepaper, Disaster Recovery of Workloads on AWS: Recovery "
           "in the Cloud, Business Continuity Plan (BCP)",
           "https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-"
           "workloads-on-aws/business-continuity-plan-bcp.html",
           "2026-11-30",
           ("AWS ホワイトペーパー Disaster Recovery of Workloads on AWS",
            "AWS whitepaper, Disaster Recovery of Workloads on AWS"),
           ("C-09",)),
    Source("S-13",
           "Basel Committee on Banking Supervision, Principles for "
           "operational resilience (March 2021)",
           "https://www.bis.org/bcbs/publ/d516.htm",
           "2026-11-30",
           ("バーゼル銀行監督委員会 オペレーショナル・レジリエンスのための"
            "諸原則",
            "BCBS, Principles for operational resilience")),
    Source("S-14",
           "金融庁「金融分野における IT レジリエンスに関する分析レポート」"
           "の概要（2025年6月）",
           "https://www.fsa.go.jp/news/r6/sonota/20250630-2/02.pdf",
           "2026-11-30",
           ("金融庁 金融分野における IT レジリエンスに関する分析レポート",
            "FSA Japan, Analysis report on IT resilience in the financial "
            "sector")),
)
SOURCE_IDS = tuple(source.id for source in SOURCES)
SOURCES_BY_ID = {source.id: source for source in SOURCES}


def short_name(sid: str, lang: str = "ja") -> str:
    """出典の短い名前（① 判断の要約・② 判断の理由で、記号の代わりに出す）。"""
    source = SOURCES_BY_ID.get(sid)
    if not source:
        return sid
    return source.short[0] if lang == "ja" else source.short[1]


def sources_for(formula: str) -> tuple[str, ...]:
    """式を裏付ける出典の番号。"""
    return tuple(s.id for s in SOURCES if formula in s.formulas)
