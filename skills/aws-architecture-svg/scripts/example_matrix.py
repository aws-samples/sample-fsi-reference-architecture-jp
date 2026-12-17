"""記入例：表に矢印を重ねる図（互換表・状態の遷移）。

架空の「Python 3.9 ＋ ライブラリ X 1.x で動くアプリを、各段階の組み合わせがサポート対象に
収まるように更新する」例。マス＝状態、点＝通る状態、矢印 1 本＝更新 1 回、行を飛ばす更新は弧。
サポート可否の値は記入例であり、実際の可否は製品の公開情報で確認すること。

    uv run --project scripts scripts/example_matrix.py
"""

from pathlib import Path

import diagram as A
from diagram import C

C_RT, C_LIB, C_OK = "#0B6BCB", C["database"], "#1e7c34"
X0, Y0, CW, RH, HW = 190, 74, 150, 100, 180  # 表の左端・上端、列幅、行高、見出し列の幅
COLS = ("ライブラリ X 1.x", "ライブラリ X 2.x", "ライブラリ X 3.x", "ライブラリ X 4.x")
ROWS = (
    "Python 3.9",
    "Python 3.11",
    "Python 3.12",
    "Python 3.13",
)
OK = {
    (0, 0), (0, 1),
    (1, 0), (1, 1), (1, 2), (1, 3),
    (2, 1), (2, 2), (2, 3),
    (3, 1), (3, 2), (3, 3),
}
LEGEND = [
    ("arrow", C_RT, "Python の更新"),
    ("arrow", C_LIB, "ライブラリ X の更新"),
    ("box", C_OK, "目標の例（右の数字は更新の回数。③a・③b はどちらか一方）"),
]
LY = Y0 + RH * len(ROWS) + 16  # 凡例は表のすぐ下
W = X0 + CW * len(COLS) + 20
H = LY + A.legend_size(LEGEND)[1] + 20


def X(i):
    return X0 + CW * i + 100


def Y(j):
    return Y0 + RH * j + 46


def matrix(k: str) -> str:
    defs_w, mw = A.marker(k, "w", C_RT)
    defs_s, ms = A.marker(k, "s", C_LIB)
    s = defs_w + defs_s
    head = "#f0f2f4"
    s += A.cell(X0 - HW, Y0 - 36, HW, 36, head)
    for i, c in enumerate(COLS):
        s += A.cell(X0 + CW * i, Y0 - 36, CW, 36, head, name=c)
        s += A.t(X0 + CW * i + CW / 2, Y0 - 14, c, 9.6, bold=True, anchor="middle")
    for j, r in enumerate(ROWS):
        y = Y0 + RH * j
        s += A.cell(X0 - HW, y, HW, RH, head, name=r)
        s += A.t(X0 - HW + 10, y + RH / 2 + 4, r, 9.6, bold=True)
        for i in range(len(COLS)):
            ok = (j, i) in OK
            s += A.cell(X0 + CW * i, y, CW, RH, "#e6f4ea" if ok else "#f6f7f8")
            # マスの文字は左上。点と矢印はマスの右寄り（x+100）に置いて重ねない
            s += A.t(X0 + CW * i + 10, y + 20, "可" if ok else "不可", 9.2,
                     C_OK if ok else "#8a939c", True)

    def frame(j, i, col, lab=""):
        x, y = X0 + CW * i, Y0 + RH * j
        out = A.cell(x + 2, y + 2, CW - 4, RH - 4, "none", col, 2.2)
        return out + (A.t(x + 10, y + RH - 11, lab, 8.6, col, True) if lab else "")

    s += frame(0, 0, C["ink"], "現行") + frame(1, 1, C_OK) + frame(2, 1, C_OK) + frame(3, 1, C_OK)
    # ① 下に 1 マス、② 右に 1 マス、③a 下に 1 マス、③b 行を飛ばす更新は弧
    # （途中のマスに点を置かない）。③a と ③b はどちらか一方
    s += A.arrow(f"{X(0)},{Y(0) + 7} {X(0)},{Y(1) - 7}", C_RT, mw, width=2)
    s += A.pill(X(0), Y(0) + 28, "① 検証 1 日", C_RT)
    s += A.arrow(f"{X(0) + 7},{Y(1)} {X(1) - 7},{Y(1)}", C_LIB, ms, width=2)
    s += A.pill((X(0) + X(1)) / 2, Y(1), "② 検証 2 日", C_LIB)
    s += A.arrow(f"{X(1)},{Y(1) + 7} {X(1)},{Y(2) - 7}", C_RT, mw, width=2)
    s += A.pill(X(1), Y(1) + 36, "③a 検証 1 日", C_RT)
    path, mx, my = A.arc(X(1) - 6, Y(1) + 6, X(1) - 6, Y(3) - 6, -80, C_RT, mw)
    s += path + A.pill(mx, my, "③b 検証 1 日", C_RT)
    for i, j, col in ((0, 0, C["ink"]), (0, 1, C_RT), (1, 1, C_OK), (1, 2, C_OK), (1, 3, C_OK)):
        s += A.dot(X(i), Y(j), col)
    for j, n in ((1, 2), (2, 3), (3, 3)):
        s += A.t(X(1) + 10, Y(j) + 4, f"計 {n} 回", 8.6, C_OK, True)
    s += A.legend(X0 - HW, LY, None, LEGEND)
    return s


UP = 22  # the title is not drawn; move the table up into its band
FIG_MATRIX = A.svg("緑のマスだけを通って目標へ：矢印 1 本が更新 1 回（記入例）",
                   A.translate(0, -UP, matrix("mx")), W, H - UP)

if __name__ == "__main__":
    out = Path.cwd() / "example_matrix.svg"
    out.write_text(FIG_MATRIX, encoding="utf-8")
    print("wrote", out.name, len(FIG_MATRIX), "bytes")
