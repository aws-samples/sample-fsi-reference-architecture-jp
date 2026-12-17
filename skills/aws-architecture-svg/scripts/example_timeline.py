"""記入例：方式ごとに、どの作業が停止枠の内か外かを示すタイムライン。

架空の「データベースのメジャーバージョンを上げる」例。横＝時期（事前／当日の停止枠／稼働後）、
縦＝作業の主体。方式ごとにパネルを縦に並べる。所要時間は環境で変わるので箱の幅は時間に比例させない。
同じ資料に構成図があるなら、箱の番号と色はその図と揃える。

    uv run --project scripts scripts/example_timeline.py
"""

from pathlib import Path

import diagram as A
from diagram import C

DB, CUS = C["database"], C["line"]
FILLS = {DB: "#fbf0fc", CUS: "#f6f7f8"}

COLUMNS = (
    (140, 500, "事前（停止枠の外）", "#eaf2fb", "#0b6bcb"),
    (510, 880, "当日（停止枠）", "#fdecea", "#b3261e"),
    (890, 1060, "稼働後", "#f0f2f4", CUS),
)
ROWS = ("Amazon RDS", "お客様の作業")
PANELS = (
    (
        "方式 A　インプレースでアップグレードする",
        (
            (0, 145, 300, "スナップショット取得", DB, False),
            (0, 575, 775, "アップグレード（停止あり）", DB, False),
            (0, 895, 1055, "統計情報の更新\n（必要な場合）", DB, True),
            (1, 145, 495, "検証環境で事前に確認", CUS, False),
            (1, 515, 570, "アプリ\n停止", CUS, False),
            (1, 780, 875, "動作確認", CUS, False),
        ),
    ),
    (
        "方式 B　Blue/Green Deployments で事前に新環境を用意する",
        (
            (0, 145, 380, "新環境（グリーン）を作成・複製", DB, False),
            (0, 385, 495, "統計情報の更新\n（必要な場合）", DB, True),
            (0, 575, 690, "切り替え", DB, False),
            (1, 385, 495, "グリーンで\n動作確認", CUS, False),
            (1, 515, 570, "書き込み\n停止", CUS, False),
            (1, 695, 875, "動作確認", CUS, False),
        ),
    ),
)

FIG = A.timeline(
    "方式ごとの停止枠に入る作業（記入例）",
    COLUMNS,
    PANELS,
    ROWS,
    boundaries=(505, 885),
    legend_items=((DB, "Amazon RDS が実行"), (CUS, "お客様の作業")),
    notes=((975, 1, 0, "追加の停止なし"),),
    fills=FILLS,
    dash_label="破線：条件付きの作業",
    boundary_label="停止枠の境界",
)

if __name__ == "__main__":
    out = Path.cwd() / "example_timeline.svg"
    out.write_text(FIG, encoding="utf-8")
    print("wrote", out.name, len(FIG), "bytes")
