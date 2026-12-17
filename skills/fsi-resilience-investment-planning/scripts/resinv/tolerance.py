"""金額の許容限界から、最大許容停止時間（MAD）を求める（C-11）。

BIA の許容限界は、時間ではなく金額（累積の損失額）で合意されることがある。
累積損失カーブ（C-02 と同じ読み方）が許容限界に達する、いちばん早い時間を
MAD とする。一時金（after_h を過ぎると加わる額）も含める。
"""

import math

_EPSILON = 1e-9


def _curve(points: list[tuple[float, float]], hourly: float | None
           ) -> list[tuple[float, float]]:
    """(0, 0) から始まる折れ線。1 時間あたりの損失だけなら直線にする。"""
    if points:
        return [(0.0, 0.0)] + points
    return [(0.0, 0.0), (1.0, hourly or 0.0)]


def _value(curve: list[tuple[float, float]], hours: float) -> float:
    """折れ線の値。最後の点より先は、最後の区間の傾きで延ばす。"""
    for (x0, y0), (x1, y1) in zip(curve, curve[1:]):
        if hours <= x1:
            return y0 + (y1 - y0) * (hours - x0) / (x1 - x0)
    (x0, y0), (x1, y1) = curve[-2], curve[-1]
    return y1 + (y1 - y0) / (x1 - x0) * (hours - x1)


def time_to_reach(points: list[tuple[float, float]], hourly: float | None,
                  one_time: list[tuple[float, float]], limit: float
                  ) -> tuple[float, bool] | None:
    """累積の損失が limit に達するいちばん早い時間（時間）と、延長したか。

    points は (時間, 累積の損失) の列（時間は増える順、(0, 0) は含めない）。
    one_time は (after_h, 額) の列。額は停止が after_h を超えると加わるので、
    after_h ちょうどの停止には含まれない。そこで、一時金で限界に達するときは
    after_h を返す（停止が after_h を超えると限界を超える）。
    いつまでも達しないとき（最後の傾きが 0 以下）は None。
    """
    curve = _curve(points, hourly)
    # 1 時間あたりの損失だけのときは直線なので、延長とはみなさない
    last = curve[-1][0] if points else math.inf
    breaks = sorted({x for x, _ in curve}
                    | {after for after, _ in one_time if after > 0})
    breaks = [x for x in breaks if x > 0] + [math.inf]
    start = 0.0
    for end in breaks:
        steps = sum(amount for after, amount in one_time if after <= start)
        low = _value(curve, start) + steps
        if low >= limit - _EPSILON:
            return start, start > last + _EPSILON
        if math.isinf(end):
            (x0, y0), (x1, y1) = curve[-2], curve[-1]
            slope = (y1 - y0) / (x1 - x0)
            if slope <= _EPSILON:
                return None
            hours = start + (limit - low) / slope
            return hours, hours > last + _EPSILON
        high = _value(curve, end) + steps
        if high >= limit - _EPSILON:
            hours = start + (limit - low) * (end - start) / (high - low)
            return hours, hours > last + _EPSILON
        start = end
    return None
