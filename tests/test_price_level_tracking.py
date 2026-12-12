"""src/price_level_tracking.py のテスト: 買い目安・売り目安の答え合わせ。

株価の取得と株式分割の取得は、テストの中で作った値に差し替える（ネットワークを使わない）。
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src import price_level_tracking as plt_

BUY, SELL, STOP = 990.0, 1050.0, 950.0


def _bars(rows, start="2026-01-05"):
    """(高値, 安値, 終値) の並びから、営業日ごとの株価を作る。1行目は記録した日（答え合わせには使わない）。"""
    idx = pd.bdate_range(start, periods=len(rows), name="Date")
    high, low, close = zip(*rows, strict=True)
    return pd.DataFrame({"Open": close, "High": high, "Low": low, "Close": close, "Volume": 1000.0}, index=idx)


# 銘柄ごとの値動き（1行目は記録した日 2026-01-05）
PRICES = {
    # 2日目に買い目安まで下がって買え、4日目に売り目安に届く → 利益確定
    "PROFIT": _bars([(1000, 1000, 1000), (1000, 985, 995), (1020, 1000, 1010), (1060, 1010, 1055), (1050, 1030, 1040)]),
    # 2日目に買え、3日目に売り目安と損切りの両方に届く → 日足では順番が分からないので損切りとみなす
    "SAME_DAY": _bars([(1000, 1000, 1000), (1000, 985, 995), (1060, 940, 1000), (1000, 990, 995), (1000, 990, 995)]),
    # 一度も買い目安まで下がらない → 買い未達成
    "NO_BUY": _bars(
        [(1000, 1000, 1000), (1010, 995, 1005), (1020, 1000, 1010), (1030, 1005, 1020), (1030, 1010, 1020)]
    ),
    # 買えたあと、どちらにも届かない → 未達（期限の日の終値で損益を出す）
    "HOLD": _bars([(1000, 1000, 1000), (1000, 985, 995), (1010, 980, 1000), (1020, 990, 1010), (1020, 1000, 1005)]),
}


@pytest.fixture
def log_path(tmp_path, monkeypatch):
    """記録のファイルを一時フォルダに置き、株価の取得と株式分割の取得を差し替える。"""
    path = tmp_path / "price_level_log.csv"
    monkeypatch.setattr(plt_, "PRICE_LEVEL_LOG", path)
    monkeypatch.setattr(plt_, "REPORTS_DIR", tmp_path)
    monkeypatch.setattr(plt_, "fetch_completed_history", lambda ticker, period="6mo": PRICES[ticker])
    monkeypatch.setattr(plt_, "split_factor_after", lambda ticker, base: 1.0)
    rows = [
        {
            "log_date": "2026-01-05", "ticker": t, "name": "", "price_at_log": 1000.0,
            "buy_price": BUY, "sell_price": SELL, "stop_loss_price": STOP,
            "horizon_days": 4, "target_date": "2026-01-09", "evaluated": 0,
            "buy_reached": np.nan, "buy_reached_date": None, "sell_reached_after_buy": np.nan,
            "outcome": "", "trade_return_pct": np.nan,
        }
        for t in PRICES
    ]  # fmt: skip
    pd.DataFrame(rows, columns=plt_.LOG_COLUMNS).to_csv(path, index=False)
    return path


def _evaluate(log_path) -> pd.DataFrame:
    n = plt_.evaluate_pending_price_levels(today=pd.Timestamp("2026-01-20").date())
    assert n == len(PRICES)
    return pd.read_csv(log_path).set_index("ticker")


def test_take_profit_when_sell_price_is_reached_first(log_path):
    """買えたあと、損切りより先に売り目安に届けば「利益確定」で、損益は売り目安 ÷ 買い目安 − 1 になること。"""
    out = _evaluate(log_path)
    assert out.loc["PROFIT", "outcome"] == "利益確定"
    assert out.loc["PROFIT", "trade_return_pct"] == pytest.approx((SELL / BUY - 1) * 100)
    assert out.loc["PROFIT", "buy_reached_date"].startswith("2026-01-06")


def test_same_day_touch_is_counted_as_stop_loss(log_path):
    """同じ日に売り目安と損切りの両方に届いたときは、甘く見積もらないよう「損切り」とすること。"""
    out = _evaluate(log_path)
    assert out.loc["SAME_DAY", "outcome"] == "損切り"
    assert out.loc["SAME_DAY", "trade_return_pct"] == pytest.approx((STOP / BUY - 1) * 100)


def test_no_trade_when_buy_price_is_never_reached(log_path):
    """一度も買い目安まで下がらなければ「買い未達成」で、損益は出さないこと。"""
    out = _evaluate(log_path)
    assert out.loc["NO_BUY", "outcome"] == "買い未達成"
    assert out.loc["NO_BUY", "buy_reached"] == 0
    assert np.isnan(out.loc["NO_BUY", "trade_return_pct"])


def test_open_position_uses_the_close_on_the_target_date(log_path):
    """買えたあとどちらにも届かなければ「未達」で、損益は期限の日の終値で計算すること。"""
    out = _evaluate(log_path)
    assert out.loc["HOLD", "outcome"] == "未達（保有中想定）"
    assert out.loc["HOLD", "trade_return_pct"] == pytest.approx((1005 / BUY - 1) * 100)


def test_the_day_of_logging_is_not_used(log_path, monkeypatch):
    """記録した日の安値は、目安を決めるのに使った日なので、答え合わせには使わないこと。"""
    prices = dict(PRICES)
    # 記録した日だけ安値が買い目安を下回り、そのあとは一度も下回らない
    prices["NO_BUY"] = _bars(
        [(1000, 900, 1000), (1010, 995, 1005), (1020, 1000, 1010), (1030, 1005, 1020), (1030, 1010, 1020)]
    )
    monkeypatch.setattr(plt_, "fetch_completed_history", lambda ticker, period="6mo": prices[ticker])
    out = _evaluate(log_path)
    assert out.loc["NO_BUY", "outcome"] == "買い未達成"
