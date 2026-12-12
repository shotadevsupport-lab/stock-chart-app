"""テクニカル指標に基づく売買シグナルの判定ロジック。

`add_all_indicators` 済みのDataFrameを受け取り、
- 直近時点の総合スコア（-100〜+100）とラベル
- 各サブ指標の内訳
- チャート上に打つ売買マーカー（ゴールデンクロス等のイベント）
を算出する。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass
class SignalResult:
    """テクニカル判定の結果。breakdown は採点の内訳、comments は画面に出す説明文。"""

    score: float  # -100 (強い売り) 〜 +100 (強い買い)
    label: str
    breakdown: dict[str, float] = field(default_factory=dict)
    comments: list[str] = field(default_factory=list)


@dataclass
class TradeLevels:
    """買い目安・利益確定の目安・損切りの目安の価格。"""

    buy_price: float  # 買い候補水準
    buy_zone_low: float
    buy_zone_high: float
    sell_price: float  # 利益確定の目安水準
    stop_loss_price: float  # 損切りの目安水準
    risk_reward_ratio: float | None
    comments: list[str] = field(default_factory=list)


def _clip(x: float, lo: float = -100, hi: float = 100) -> float:
    """値を lo〜hi の範囲に収める（スコアを ±100 点に収めるため）。"""
    return float(max(lo, min(hi, x)))


def score_latest(df: pd.DataFrame) -> SignalResult:
    """指標付きDataFrameの最終行を評価し、総合シグナルを返す。"""
    if df.empty or len(df) < 30:
        return SignalResult(score=0.0, label="データ不足", comments=["データが少なく判定できません"])

    last = df.iloc[-1]
    breakdown: dict[str, float] = {}
    comments: list[str] = []

    # 採点は「直近5日の値動きの逆」だけで行う（5日で1%下がるごとに+10点、上がるごとに-10点、上限±100点）。
    # 以前から知られた短期リバーサル（直近に下げた銘柄は、ほかの銘柄と比べてその後が相対的に強め）を使う。
    # 検証（scripts/backtest_technical.py --reversal）で分かるのは「ほかの銘柄と比べた相対の強さ」の傾向で、
    # 株価そのものが上がるか下がるかは当てられない（符号での的中率は「いつも上がる」と答えた場合を下回る）。
    # 傾向もわずかで統計的に確かではなく、売買コストを引くと日本株ではほぼ残らない。
    # 検証は現在の銘柄リストで行っているため、途中で消えた銘柄が入っていない（生存者バイアス）。
    # 以前の「ボリンジャーバンド−MACD−ストキャスティクス」と成績の差はなく、決める数値が少ないため 2026-10-14 に切り替えた。
    ret5 = last.get("Return_5D")
    if pd.notna(ret5):
        breakdown["直近5日の値動き(逆張り)"] = _clip(-ret5 * 100 * 10)
        if ret5 <= -0.02:
            comments.append(
                f"直近5日で{ret5 * 100:.1f}%下落（過去の検証では、ほかの銘柄と比べてその後が相対的に強めになる傾向がわずかに見られた。統計的に確かではない）"
            )
        elif ret5 >= 0.02:
            comments.append(
                f"直近5日で+{ret5 * 100:.1f}%上昇（過去の検証では、ほかの銘柄と比べてその後が相対的に弱めになる傾向がわずかに見られた。統計的に確かではない）"
            )
    else:
        breakdown["直近5日の値動き(逆張り)"] = 0.0

    # 以下は採点しない参考情報
    if pd.notna(last.get("SMA5")) and pd.notna(last.get("SMA25")) and pd.notna(last.get("SMA75")):
        if last["SMA5"] > last["SMA25"] > last["SMA75"]:
            comments.append("（参考）短期・中期移動平均が上向きに並び、上昇トレンド")
        elif last["SMA5"] < last["SMA25"] < last["SMA75"]:
            comments.append("（参考）移動平均が下向きに並び、下降トレンド")
    pb = last.get("BB_PercentB")
    if pd.notna(pb):
        if pb <= 0.05:
            comments.append("（参考）株価がボリンジャーバンド下限近辺")
        elif pb >= 0.95:
            comments.append("（参考）株価がボリンジャーバンド上限近辺")
    rsi_val = last.get("RSI14")
    if pd.notna(rsi_val):
        if rsi_val <= 30:
            comments.append(f"（参考）RSI={rsi_val:.0f}で売られすぎ水準")
        elif rsi_val >= 70:
            comments.append(f"（参考）RSI={rsi_val:.0f}で買われすぎ水準")

    # 内訳を合計して ±100 点に収め、点数の範囲ごとに言葉のラベルをつける
    total = sum(breakdown.values())
    total = _clip(total)

    if total >= 60:
        label = "強い買い"
    elif total >= 20:
        label = "買い"
    elif total > -20:
        label = "中立"
    elif total > -60:
        label = "売り"
    else:
        label = "強い売り"

    return SignalResult(score=total, label=label, breakdown=breakdown, comments=comments)


def suggest_trade_levels(df: pd.DataFrame, sig: SignalResult, lookback: int = 20) -> TradeLevels | None:
    """直近の支持線・抵抗線とATRから、買い目安・利益確定目安・損切りラインを算出する。

    支持線/抵抗線は「直近安値・高値」と「ボリンジャーバンド上下限」のうち、
    現在値により近い方（＝より近い将来に効きそうな水準）を採用する。
    テクニカルが既に買いシグナルなら現在値付近を、そうでなければ支持線への
    調整（押し目）を待つのを買い目安とし、損益比（リスクリワード）も併記する。
    """
    if df.empty or len(df) < lookback + 5:
        return None

    last = df.iloc[-1]
    last_price = float(last["Close"])
    atr = last.get("ATR14")
    if pd.isna(atr) or atr <= 0:
        return None

    recent = df.tail(lookback)
    recent_low = float(recent["Low"].min())
    recent_high = float(recent["High"].max())
    bb_lower = last.get("BB_Lower")
    bb_upper = last.get("BB_Upper")

    # 支持線（下値の目安）: 今の株価より下にある候補のうち、いちばん近いもの。候補がなければ ATR の1.5倍下。
    # 抵抗線（上値の目安）: 今の株価より上にある候補のうち、いちばん近いもの。候補がなければ ATR の2倍上。
    support_candidates = [v for v in (recent_low, bb_lower) if pd.notna(v) and v < last_price]
    support = max(support_candidates) if support_candidates else last_price - 1.5 * atr

    resistance_candidates = [v for v in (recent_high, bb_upper) if pd.notna(v) and v > last_price]
    resistance = min(resistance_candidates) if resistance_candidates else last_price + 2.0 * atr

    comments: list[str] = []

    if sig.score >= 20:
        buy_price = last_price
        buy_zone_low = max(support, last_price - 1.0 * atr)
        buy_zone_high = last_price
        comments.append(f"テクニカルは既に買いシグナルのため、現在値({last_price:.1f})付近をエントリー目安とします")
    else:
        buy_price = support
        buy_zone_low = support - 0.5 * atr
        buy_zone_high = support + 0.5 * atr
        comments.append(
            f"現状は明確な買いシグナルがないため、支持線({support:.1f})付近への調整（押し目）を待つのが目安です"
        )

    # 損切りは「買値から ATR 1本分下」と「支持線を少し割った所」の低いほう（普段の揺れで切られないように）
    stop_loss_price = min(buy_price - 1.0 * atr, support - 0.3 * atr)

    if resistance > buy_price:
        sell_price = resistance
        comments.append(f"直近高値・ボリンジャーバンド上限などの抵抗線({resistance:.1f})を利益確定の目安とします")
    else:
        sell_price = buy_price + 1.5 * atr
        comments.append(f"明確な抵抗線がないため、ATRベースの水準({sell_price:.1f})を利益確定の目安とします")

    risk = buy_price - stop_loss_price
    reward = sell_price - buy_price
    risk_reward_ratio = round(reward / risk, 2) if risk > 0 else None
    if risk_reward_ratio is not None:
        comments.append(f"想定リスクリワード比: 約{risk_reward_ratio:.1f}倍")

    return TradeLevels(
        buy_price=round(buy_price, 2),
        buy_zone_low=round(buy_zone_low, 2),
        buy_zone_high=round(buy_zone_high, 2),
        sell_price=round(sell_price, 2),
        stop_loss_price=round(stop_loss_price, 2),
        risk_reward_ratio=risk_reward_ratio,
        comments=comments,
    )


def detect_signal_events(df: pd.DataFrame) -> pd.DataFrame:
    """時系列全体からゴールデンクロス等の売買イベントを検出し、チャート描画用に返す。

    戻り値: index=Date, columns=[Type('BUY'/'SELL'), Reason, Price]
    """
    if df.empty or len(df) < 30:
        return pd.DataFrame(columns=["Type", "Reason", "Price"])

    events = []

    # クロスは「前日は下（上）にあって、今日は上（下）に抜けた」日として見つける
    sma5, sma25 = df["SMA5"], df["SMA25"]
    golden = (sma5.shift(1) <= sma25.shift(1)) & (sma5 > sma25)
    dead = (sma5.shift(1) >= sma25.shift(1)) & (sma5 < sma25)
    for dt in df.index[golden.fillna(False)]:
        events.append((dt, "BUY", "ゴールデンクロス(SMA5>SMA25)", df.loc[dt, "Close"]))
    for dt in df.index[dead.fillna(False)]:
        events.append((dt, "SELL", "デッドクロス(SMA5<SMA25)", df.loc[dt, "Close"]))

    macd_line, signal_line = df["MACD"], df["Signal"]
    macd_up = (macd_line.shift(1) <= signal_line.shift(1)) & (macd_line > signal_line)
    macd_down = (macd_line.shift(1) >= signal_line.shift(1)) & (macd_line < signal_line)
    for dt in df.index[macd_up.fillna(False)]:
        events.append((dt, "BUY", "MACDゴールデンクロス", df.loc[dt, "Close"]))
    for dt in df.index[macd_down.fillna(False)]:
        events.append((dt, "SELL", "MACDデッドクロス", df.loc[dt, "Close"]))

    rsi = df["RSI14"]
    rsi_up = (rsi.shift(1) <= 30) & (rsi > 30)
    rsi_down = (rsi.shift(1) >= 70) & (rsi < 70)
    for dt in df.index[rsi_up.fillna(False)]:
        events.append((dt, "BUY", "RSIが売られすぎ圏から回復", df.loc[dt, "Close"]))
    for dt in df.index[rsi_down.fillna(False)]:
        events.append((dt, "SELL", "RSIが買われすぎ圏から低下", df.loc[dt, "Close"]))

    if not events:
        return pd.DataFrame(columns=["Type", "Reason", "Price"])

    out = pd.DataFrame(events, columns=["Date", "Type", "Reason", "Price"]).set_index("Date")
    out = out.sort_index()
    return out
