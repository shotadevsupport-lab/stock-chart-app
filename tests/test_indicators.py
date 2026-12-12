"""src/indicators.py のテスト: 指標の値を、手で計算した値と比べる。"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src import indicators


def test_sma_is_mean_of_last_n_days():
    """移動平均が直近 n 日の平均になり、n 日たまる前は値を出さないこと。"""
    s = pd.Series([1, 2, 3, 4, 5], dtype=float)
    out = indicators.sma(s, 3)
    assert out.isna().tolist() == [True, True, False, False, False]  # 3日たまるまでは出さない
    assert out.iloc[2:].tolist() == [2.0, 3.0, 4.0]


def test_rsi_matches_hand_calculation():
    """RSI が、Wilder の平均で1日ずつ手計算した値と一致すること（計算式の取り違えを防ぐ）。"""
    # 上げ・下げの混ざった値動き。Wilder の平均（alpha=1/window）で手計算した値と比べる
    s = pd.Series([10, 11, 10.5, 12, 11, 11.5, 13], dtype=float)
    window = 3
    delta = s.diff()
    gain, loss = delta.clip(lower=0), -delta.clip(upper=0)
    a = 1 / window
    avg_g = avg_l = None
    expected = []
    for i in range(1, len(s)):
        g, lo = gain.iloc[i], loss.iloc[i]
        avg_g = g if avg_g is None else (1 - a) * avg_g + a * g
        avg_l = lo if avg_l is None else (1 - a) * avg_l + a * lo
        expected.append(100 - 100 / (1 + avg_g / avg_l) if avg_l else np.nan)
    out = indicators.rsi(s, window)
    # 最初の window 日はまだ平均が出ないので 50（中立）で埋める決まり
    assert out.iloc[:window].tolist() == [50.0] * window
    assert out.iloc[window:].to_numpy() == pytest.approx(expected[window - 1 :])


def test_rsi_is_100_when_price_only_rises_and_50_when_flat():
    """一度も下げない値動きでは RSI が 100、まったく動かないときは 50 になること。"""
    rising = indicators.rsi(pd.Series(np.arange(1.0, 31.0)), 14)
    assert rising.iloc[14:].tolist() == [100.0] * 16
    flat = indicators.rsi(pd.Series([100.0] * 30), 14)
    assert flat.tolist() == [50.0] * 30


def test_rsi_stays_between_0_and_100(random_prices):
    """どんな値動きでも RSI が 0〜100 の範囲に収まること。"""
    out = indicators.rsi(random_prices["Close"])
    assert out.between(0, 100).all()


def test_macd_histogram_is_macd_minus_signal(random_prices):
    """MACD のヒストグラムが「MACD − シグナル」になっていること。"""
    m = indicators.macd(random_prices["Close"]).dropna()
    assert (m["Hist"] - (m["MACD"] - m["Signal"])).abs().max() < 1e-9


def test_bollinger_percent_b_is_half_at_the_middle():
    """%B が、価格が帯の真ん中にあるとき 0.5 になること。"""
    # 上下に同じ幅で揺れる値動きなら、最後の値（平均ちょうど）の %B は 0.5
    s = pd.Series([100, 102, 98, 102, 98, 100], dtype=float)
    bb = indicators.bollinger_bands(s, window=5)
    assert bb["BB_PercentB"].iloc[-1] == pytest.approx(0.5)
    assert bb["BB_Upper"].iloc[-1] > bb["BB_Mid"].iloc[-1] > bb["BB_Lower"].iloc[-1]


def test_atr_counts_gaps_from_previous_close():
    """ATR が、前日の終値からの窓（ギャップ）も値幅に数えること。"""
    # 2日目は前日の終値 100 から窓を開けて 110〜111 で動いた。値幅は「高値 − 前日終値」= 11
    df = pd.DataFrame(
        {"High": [101.0, 111.0], "Low": [99.0, 110.0], "Close": [100.0, 110.5]},
        index=pd.bdate_range("2026-01-05", periods=2),
    )
    assert indicators.atr(df, window=1).iloc[-1] == pytest.approx(11.0)


def test_add_all_indicators_adds_columns_without_changing_input(random_prices):
    """指標をまとめて足す関数が、必要な列を足し、渡した表は書き換えないこと。"""
    before = random_prices.copy()
    out = indicators.add_all_indicators(random_prices)
    pd.testing.assert_frame_equal(random_prices, before)  # 元の表は書き換えない
    for col in ["SMA5", "SMA25", "RSI14", "MACD", "BB_PercentB", "Stoch_K", "ATR14", "Return_5D"]:
        assert col in out.columns
    assert out["Return_5D"].iloc[-1] == pytest.approx(
        random_prices["Close"].iloc[-1] / random_prices["Close"].iloc[-6] - 1
    )
