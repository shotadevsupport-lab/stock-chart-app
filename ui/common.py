"""画面の部品で共通に使うもの（表示用の書式、値動きの大きさの予想のカード、期間の選択肢など）。"""

from __future__ import annotations

import datetime as dt
import logging
from pathlib import Path

import pandas as pd
import streamlit as st

from src import events as corp_events
from src import theme, volatility
from src.data_fetcher import drop_unfinished_bar

logger = logging.getLogger(__name__)

# プロジェクトの最上位のフォルダ（reports/ などを指すときに使う。このファイルは ui/ の中にあるので2つ上）
PROJECT_ROOT = Path(__file__).resolve().parent.parent


PERIOD_OPTIONS = {"6ヶ月": "6mo", "1年": "1y", "2年": "2y", "5年": "5y"}


def days_until(when: pd.Timestamp | None, today: pd.Timestamp | None = None) -> str:
    """予定日までの日数。today は市場の現地の今日（米国株の予定日は米国の日付のため）。"""
    if when is None:
        return ""
    base = pd.Timestamp(today if today is not None else dt.date.today()).normalize()
    n = (pd.Timestamp(when).normalize() - base).days
    return "今日" if n == 0 else f"あと{n}日"


def fmt_level(v: float, unit: str) -> str:
    """指標の値を表示用の文字にする（% の指標は小数2桁、1000以上は桁区切りの整数）。"""
    if unit == "%":
        return f"{v:.2f}%"
    return f"{v:,.0f}" if abs(v) >= 1000 else f"{v:,.2f}"


def fmt_change(v, is_rate: bool) -> str:
    """変化を表示用の文字にする（金利は %pt、それ以外は %）。値がなければ「―」。"""
    if v is None or pd.isna(v):
        return "―"
    return f"{v:+.2f}pt" if is_rate else f"{v:+.2f}%"


def direction_color(v) -> str:
    """値の向きの色（プラス=青、マイナス=赤、0 や値なし=灰色）。"""
    if v is None or pd.isna(v) or v == 0:
        return theme.MUTED
    return theme.UP if v > 0 else theme.DOWN


def fmt_price(v: float) -> str:
    """株価を表示用の文字にする（1000以上は桁区切りの整数、それ未満は小数2桁）。"""
    return f"{v:,.0f}" if abs(v) >= 1000 else f"{v:,.2f}"


# 値動きの大きさの予想の帯の下に出す説明文
MOVE_HELP = (
    "上がるか下がるかではなく、今後5営業日の値動きの大きさ（上下どちらにも）の予想です。"
    "最近の値動きの荒さと、5営業日以内の決算発表から計算しています。"
    "過去5年の検証（主要121銘柄）では、実際の値動きがこの幅に収まったのは約3回に2回でした。"
    "決算が理由で「大きく動きそう」と出た日は、普段の1.5倍以上動いた割合が「普段どおり」の日の約4倍でした。"
    "最近の荒さだけが理由のときは約1.7〜2倍で、予想ほどは動かないことが多く、幅は広めに出ます。"
    "上がるか下がるかは分かりません（「大きく動きそう」の日に上がった割合は、日ごとにならすと約5割でした）。"
)


def move_accent(level: str) -> str:
    """値動きの大きさの予想のカードにつける色。"""
    # 値動きの大きさには上下の意味がないので、赤・青は使わない
    return theme.GOLD if level in (volatility.LEVEL_BIG, volatility.LEVEL_MID) else theme.MUTED


def move_forecast_for(ticker: str, close: pd.Series, next_earnings=None):
    """銘柄の値動きの大きさの予想。決算日は過去の発表日と予定日（calendar）を使う。"""
    try:
        ed = corp_events.fetch_earnings_dates(ticker)
        if ed.empty:
            dates = []
        else:
            # 発表済みの行は発表時刻つきで使う。先の予定の行は時刻が仮の値（米国株で15:00など）なので、
            # カレンダーの予定日があればそちらを使い、なければ日付だけ（時刻不明）として使う
            done = ed[ed["eps_actual"].notna()]
            future = ed[ed["eps_actual"].isna()]
            dates = list(done.index)
            if next_earnings is None:
                dates += [d.normalize() for d in future.index]
        # 予想は確定した終値で計算する（過去の検証と同じ条件。取引時間中の途中の値は使わない）
        close = drop_unfinished_bar(close, ticker)
        return volatility.latest_forecast(close, dates, next_earnings, jp=ticker.upper().endswith(".T"))
    except Exception:
        logger.warning("%s の値動きの幅を計算できませんでした", ticker, exc_info=True)
        return None


def render_move_forecast(move) -> None:
    """個別銘柄分析の「今後5営業日の値動きの大きさ（予想）」の帯。"""
    if move is None:
        return
    # 「大きく動きそう」だけ注意の印をつける。決算が理由でないときは、当たりにくいことも書き添える
    icon = "⚠ " if move.level == volatility.LEVEL_BIG else ""
    reasons = "・".join(move.reasons)
    if move.level == volatility.LEVEL_BIG and not move.earnings:
        reasons += "（荒さだけが理由のときは、予想ほど動かないことが多い）"
    sub = f"{icon}{move.level}（普段の{move.ratio:.1f}倍）" + (f" — {reasons}" if reasons else "")
    st.markdown(
        theme.metric_card_html(
            "今後5営業日の値動きの大きさ（予想）",
            f"±{move.expected_pct:.1f}%（{fmt_price(move.low_price)}〜{fmt_price(move.high_price)}）",
            sub,
            accent=move_accent(move.level),
        ),
        unsafe_allow_html=True,
    )
    st.caption(MOVE_HELP)
