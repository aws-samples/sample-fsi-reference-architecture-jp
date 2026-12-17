"""Example: a fictitious serverless web application.

Draw ONE base diagram (base) and derive per-topic figures with focus() and
role-line overrides. Resources are icon + name (node()); boxes are only for
groups (group()). Writes example_base.svg / example_focus.svg to the current
directory (generated figures embed icons: keep them out of the skill folder).

    uv run --project scripts scripts/example.py
    uv run --project scripts --extra png scripts/render.py example_base.svg
"""

from pathlib import Path

import diagram as D
from diagram import C

W, H = 830, 480
REQ, DATA, MON = C["network"], C["database"], C["mgmt"]
# Row of the request path and of the side services; columns of the resources.
Y_TOP, Y_API = 150, 290
X_USER, X_CF, X_S3, X_API, X_FN, X_DB = 60, 200, 400, 400, 550, 700


def base(k: str, sub: dict | None = None) -> str:
    """Base diagram. sub overrides role lines: {key: (text, color)}."""
    sub = sub or {}

    def role(key, default):
        return sub.get(key, (default, None))

    defs, m = D.markers(k, {"req": REQ, "data": DATA, "mon": MON})
    s = defs
    # groups first (filled areas cover what is drawn before them)
    s += D.group("cloud", 110, 40, 700, 330, "AWS クラウド", bold=True)
    s += D.group("region", 250, 72, 540, 282, "リージョン")
    # arrows before icons; step numbers on the line
    s += D.connect(D.edge(X_USER, Y_API, side="right"), D.edge(X_CF, Y_API, side="left"),
                   REQ, m["req"])
    s += D.step(145, Y_API, 1, REQ)
    s += D.caption(145, Y_API - 12, "HTTPS", REQ)
    s += D.connect(D.edge(X_CF, Y_API, side="top"), D.edge(X_S3, Y_TOP, side="left"),
                   REQ, m["req"], path="vh")
    s += D.step(312, Y_TOP, 2, REQ)
    s += D.caption(312, Y_TOP - 12, "静的ファイル", REQ)
    s += D.connect(D.edge(X_CF, Y_API, side="right"), D.edge(X_API, Y_API, side="left"),
                   REQ, m["req"])
    s += D.step(312, Y_API, 3, REQ)
    s += D.caption(312, Y_API - 12, "/api/*", REQ)
    s += D.connect(D.edge(X_API, Y_API, side="right"), D.edge(X_FN, Y_API, side="left"),
                   REQ, m["req"])
    s += D.step(475, Y_API, 4, REQ)
    s += D.caption(475, Y_API - 12, "呼び出し", REQ)
    s += D.connect(D.edge(X_FN, Y_API, side="right"), D.edge(X_DB, Y_API, side="left"),
                   DATA, m["data"])
    s += D.step(625, Y_API, 5, DATA)
    s += D.caption(625, Y_API - 12, "読み書き", DATA)
    s += D.connect(D.edge(X_FN, Y_API, side="top"), D.edge(X_FN, Y_TOP, side="bottom", below=26),
                   MON, m["mon"], dashed=True)
    # resources
    s += D.node(X_USER, Y_API, "r_users", "利用者", "ブラウザ")
    s += D.node(X_CF, Y_API, "cloudfront", "Amazon CloudFront", "配信・キャッシュ")
    s += D.node(X_S3, Y_TOP, "s3", "Amazon S3", "静的サイト")
    text, color = role("api", "REST API")
    s += D.node(X_API, Y_API, "apigw", "Amazon API Gateway", text, role_color=color)
    text, color = role("fn", "注文処理")
    s += D.node(X_FN, Y_API, "lambda", "AWS Lambda", text, role_color=color)
    s += D.node(X_FN, Y_TOP, "cloudwatch", "Amazon CloudWatch", "ログ・メトリクス")
    text, color = role("db", "注文テーブル")
    s += D.node(X_DB, Y_API, "dynamodb", "Amazon DynamoDB", text, role_color=color)
    s += D.legend(
        110,
        384,
        None,
        [
            ("arrow", REQ, "リクエスト"),
            ("arrow", DATA, "データの読み書き"),
            ("dash", MON, "ログ・メトリクスの送信"),
        ],
    )
    return s


# The title is the accessible name only (not drawn), so the drawing moves up into its band.
UP = 24
FIG_BASE = D.svg("サーバーレスの Web アプリケーション（記入例）",
                 D.translate(0, -UP, base("f1")), W, H - UP)
FIG_FOCUS = D.svg(
    "注文 API の経路：同時実行数とスループットの上限を確認する（記入例）",
    D.translate(0, -UP, base(
        "f2",
        {
            "fn": ("同時実行数の上限", C["compute"]),
            "db": ("書き込みキャパシティ", C["compute"]),
        },
    )
        + D.focus("f2", [(340, 236, 420, 108)], W, H - 28)),
    W,
    H - UP,
)

if __name__ == "__main__":
    here = Path.cwd()
    for name, s in (("example_base.svg", FIG_BASE), ("example_focus.svg", FIG_FOCUS)):
        (here / name).write_text(s, encoding="utf-8")
        print("wrote", name, len(s), "bytes")
