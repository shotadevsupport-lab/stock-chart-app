"""src/tracking.py のテスト: 予測の答え合わせと、的中率の集計。

株価の取得と株式分割の取得は、テストの中で作った値に差し替える（ネットワークを使わない）。
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src import tracking
from tests.conftest import make_ohlcv


def _write_log(path, rows):
    df = pd.DataFrame(rows, columns=tracking.LOG_COLUMNS)
    df.to_csv(path, index=False)


def _pending(ticker, price, tech_score, ai_prob, target_date, threshold_pct=2.0):
    return {
        "log_date": "2026-01-05",
        "ticker": ticker,
        "name": "",
        "market": "日本株",
        "price_at_prediction": price,
        "horizon_days": 5,
        "threshold_pct": threshold_pct,
        "technical_score": tech_score,
        "technical_label": "",
        "ai_probability_up": ai_prob,
        "target_date": target_date,
        "evaluated": 0,
        "actual_price": np.nan,
        "actual_return_pct": np.nan,
        "technical_correct": np.nan,
        "ai_correct": np.nan,
    }


@pytest.fixture
def fake_market(monkeypatch):
    """株価: 2026-01-05 から 1000 円で始まり、毎営業日 1% ずつ上がる。株式分割はなし。"""
    prices = make_ohlcv(1000 * 1.01 ** np.arange(30))
    monkeypatch.setattr(tracking, "fetch_completed_history", lambda ticker, period="3mo": prices)
    monkeypatch.setattr(tracking, "split_factor_after", lambda ticker, base: 1.0)
    return prices


def test_evaluates_only_predictions_past_their_target_date(tmp_path, fake_market):
    """答え合わせが、期限の来た予測だけに行われること。"""
    log = tmp_path / "log.csv"
    _write_log(
        log,
        [
            _pending("A.T", 1000.0, 30, 0.7, "2026-01-12"),  # 期限が来ている
            _pending("B.T", 1000.0, 30, 0.7, "2026-03-31"),  # まだ期限前
        ],
    )
    n = tracking.evaluate_pending_predictions(today=pd.Timestamp("2026-01-20").date(), log_path=log)
    out = pd.read_csv(log)
    assert n == 1
    assert out["evaluated"].tolist() == [1, 0]


def test_hit_or_miss_is_judged_by_the_actual_move(tmp_path, fake_market):
    """当たり・外れが、期限の日の実際の終値で判定されること。"""
    log = tmp_path / "log.csv"
    _write_log(
        log,
        [
            _pending("A.T", 1000.0, 30, 0.7, "2026-01-12"),  # 上がると予測 → 当たり
            _pending("B.T", 1000.0, -30, 0.2, "2026-01-12"),  # 下がると予測 → 外れ
        ],
    )
    tracking.evaluate_pending_predictions(today=pd.Timestamp("2026-01-20").date(), log_path=log)
    out = pd.read_csv(log)
    # 2026-01-12 は 5 営業日目なので 1000 × 1.01^5
    assert out["actual_price"].iloc[0] == pytest.approx(1000 * 1.01**5)
    assert out["technical_correct"].tolist() == [1.0, 0.0]
    # AI は「+2% 以上上がるか」で判定する。実際は約 +5.1% なので、0.7（上がる）が当たり
    assert out["ai_correct"].tolist() == [1.0, 0.0]


def test_stock_split_is_adjusted(tmp_path, fake_market, monkeypatch):
    """予測の後に株式分割があっても、値動きを正しく計算できること。"""
    # 予測した後に 1株→2株 の分割があると、yfinance の株価は半分になる。2倍して元の株数に直す
    monkeypatch.setattr(tracking, "split_factor_after", lambda ticker, base: 2.0)
    split_prices = fake_market.copy()
    split_prices[["Open", "High", "Low", "Close"]] /= 2
    monkeypatch.setattr(tracking, "fetch_completed_history", lambda ticker, period="3mo": split_prices)
    log = tmp_path / "log.csv"
    _write_log(log, [_pending("A.T", 1000.0, 30, 0.7, "2026-01-12")])
    tracking.evaluate_pending_predictions(today=pd.Timestamp("2026-01-20").date(), log_path=log)
    out = pd.read_csv(log)
    assert out["actual_return_pct"].iloc[0] == pytest.approx((1.01**5 - 1) * 100)


def test_baseline_is_the_rate_of_always_giving_the_majority_answer():
    """比べる基準（いつも多い方を答えた場合の的中率）が正しく出ること。"""
    # 4 回中 3 回上がったなら、「いつも上がる」と言えば 75% 当たる
    assert tracking._baseline_rate(pd.Series([True, True, True, False])) == pytest.approx(75.0)


def test_auc_is_1_when_scores_rank_perfectly_and_none_without_both_outcomes():
    """AUC が、完全に並べ分けたとき 1 になり、上げ・下げの片方しかないときは計算しないこと。"""
    up = pd.Series([False, False, True, True])
    assert tracking._auc(up, pd.Series([0.1, 0.2, 0.8, 0.9])) == pytest.approx(1.0)
    assert tracking._auc(pd.Series([True, True]), pd.Series([0.1, 0.9])) is None


def test_summary_has_one_row_per_day(tmp_path, fake_market):
    """精度の集計を同じ日に2回作っても、1日1行のままになること。"""
    log, summary = tmp_path / "log.csv", tmp_path / "summary.csv"
    _write_log(log, [_pending("A.T", 1000.0, 30, 0.7, "2026-01-12")])
    day = pd.Timestamp("2026-01-20").date()
    tracking.evaluate_pending_predictions(today=day, log_path=log)
    tracking.update_accuracy_summary(today=day, log_path=log, summary_path=summary)
    tracking.update_accuracy_summary(today=day, log_path=log, summary_path=summary)  # 同じ日にもう一度
    out = pd.read_csv(summary)
    assert len(out) == 1  # 同じ日の分は上書きする
    assert out["technical_hit_rate_all_pct"].iloc[0] == pytest.approx(100.0)
