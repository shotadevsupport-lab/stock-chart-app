"""src/ml_model.py のテスト: 学習データの作り方（未来の答えが混ざらないこと）。"""

from __future__ import annotations

from src import ml_model
from src.indicators import add_all_indicators


def test_latest_row_is_kept_out_of_training(random_prices):
    """まだ答えの出ていない最後の日々を学習に入れないこと（未来の情報の混入＝リークを防ぐ）。"""
    df = add_all_indicators(random_prices)
    horizon = 5
    X, y, X_latest = ml_model.build_dataset(df, horizon=horizon, threshold=0.0)
    # 最後の horizon 日はまだ答えが出ていないので、学習に入れない
    assert X.index.max() == df.index[-horizon - 1]
    # 予測するのは、いちばん新しい1行
    assert list(X_latest.index) == [df.index[-1]]
    assert set(y.unique()) <= {0, 1}


def test_label_means_rise_above_threshold(random_prices):
    """正解ラベルが「horizon 日後に threshold より上がったら 1」になっていること。"""
    df = add_all_indicators(random_prices)
    X, y, _ = ml_model.build_dataset(df, horizon=5, threshold=0.02)
    future = df["Close"].shift(-5) / df["Close"] - 1
    assert (y == (future.loc[y.index] > 0.02).astype(int)).all()


def test_prediction_is_a_probability(random_prices):
    """AI の予測が 0〜1 の確率として返ること。"""
    pred = ml_model.train_and_predict(add_all_indicators(random_prices), horizon=5, threshold=0.02)
    assert pred.probability_up is not None
    assert 0.0 <= pred.probability_up <= 1.0
