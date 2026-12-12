"""src/signals.py のテスト: テクニカルスコア（直近5日の値動きの逆）と売買の目安。"""

from __future__ import annotations

import numpy as np
import pytest

from src.indicators import add_all_indicators
from src.signals import score_latest, suggest_trade_levels
from tests.conftest import make_ohlcv


def _prices_with_last_5d_return(ret5: float):
    # 60日は横ばいで、最後の5日で ret5 だけ動いた株価
    closes = [1000.0] * 60 + list(np.linspace(1000, 1000 * (1 + ret5), 6)[1:])
    return add_all_indicators(make_ohlcv(closes))


def test_score_is_minus_10_points_per_1pct_move_in_5_days():
    """採点が「直近5日で1%動くごとに逆向きに10点」になっていること。"""
    # 5日で 3% 下がると +30 点（逆張り）、3% 上がると −30 点
    assert score_latest(_prices_with_last_5d_return(-0.03)).score == pytest.approx(30)
    assert score_latest(_prices_with_last_5d_return(0.03)).score == pytest.approx(-30)


def test_score_is_capped_at_100():
    """大きく動いても採点が ±100 点で止まり、ラベルも合うこと。"""
    res = score_latest(_prices_with_last_5d_return(-0.20))
    assert res.score == 100
    assert res.label == "強い買い"


def test_too_little_data_is_not_scored():
    """日数が足りないときは採点せず「データ不足」を返すこと。"""
    res = score_latest(add_all_indicators(make_ohlcv([1000.0] * 10)))
    assert res.label == "データ不足"


def test_trade_levels_are_in_a_sensible_order(random_prices):
    """売買の目安価格が、損切り < 買い目安 < 利益確定 の順に並ぶこと。"""
    df = add_all_indicators(random_prices)
    lv = suggest_trade_levels(df, score_latest(df))
    assert lv is not None
    # 損切り < 買い目安 < 利益確定 の順になっていること
    assert lv.stop_loss_price < lv.buy_price < lv.sell_price
    assert lv.buy_zone_low <= lv.buy_price <= lv.buy_zone_high
