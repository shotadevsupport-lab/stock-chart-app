"""テクニカル指標を特徴量とした機械学習による株価上昇確率の予測。

銘柄ごとに過去の値動きからGradientBoostingを学習し、
「今後N営業日で株価が一定以上上昇するか」を確率で出力する。
市場全体で1つのモデルを使い回すのではなく、銘柄固有の値動きの癖に
対応するため銘柄ごとに軽量なモデルをその場で学習する設計。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier

# AI モデルに渡す特徴量（indicators.add_all_indicators が作る列）。
# 株価の水準そのもの（何円か）は銘柄ごとに違いすぎるので入れず、比率・位置・変化率だけを使う。
FEATURE_COLUMNS = [
    "RSI14",
    "MACD",
    "Signal",
    "Hist",
    "BB_PercentB",
    "Stoch_K",
    "Stoch_D",
    "Volume_Ratio",
    "Return_1D",
    "Return_5D",
    "Dist_From_SMA25",
]

# 学習に使える行がこれより少ないと、予測が不安定なので AI 予測を出さない
MIN_SAMPLES = 80


@dataclass
class MLPrediction:
    """AI 予測の結果。予測できなかったときは probability_up が None で、理由を note に入れる。"""

    probability_up: float | None  # 今後N営業日で上昇する確率 (0〜1)
    backtest_accuracy: float | None  # ホールドアウトでの的中率
    n_samples: int
    feature_importance: dict[str, float]
    note: str = ""


def build_dataset(
    df_ind: pd.DataFrame, horizon: int = 5, threshold: float = 0.0
) -> tuple[pd.DataFrame, pd.Series, pd.DataFrame]:
    """指標付きDataFrameから学習用の特徴量Xとラベルyを作る。

    戻り値: (X_train_pool, y_train_pool, X_latest)
    X_latest は予測対象となる最新1行（ラベルが未確定な行）。
    """
    data = df_ind.copy()
    # 正解ラベル: horizon 営業日後の終値が、今日より threshold を超えて上がっていれば 1、そうでなければ 0。
    # 最後の horizon 日分は「まだ答えが出ていない」ので NaN にして、学習には使わず予測の対象にする。
    future_return = data["Close"].shift(-horizon) / data["Close"] - 1
    data["Label"] = (future_return > threshold).astype(float)
    data.loc[future_return.isna(), "Label"] = np.nan

    feature_df = data[FEATURE_COLUMNS]
    valid_features = feature_df.notna().all(axis=1)

    latest_mask = valid_features & data["Label"].isna()
    train_mask = valid_features & data["Label"].notna()

    X_train_pool = feature_df[train_mask]
    y_train_pool = data.loc[train_mask, "Label"].astype(int)
    X_latest = feature_df[latest_mask].tail(1)

    return X_train_pool, y_train_pool, X_latest


def train_and_predict(df_ind: pd.DataFrame, horizon: int = 5, threshold: float = 0.02) -> MLPrediction:
    """銘柄1件分の指標付きDataFrameからML予測を行う。"""
    X, y, X_latest = build_dataset(df_ind, horizon=horizon, threshold=threshold)

    if len(X) < MIN_SAMPLES or X_latest.empty:
        return MLPrediction(
            probability_up=None,
            backtest_accuracy=None,
            n_samples=len(X),
            feature_importance={},
            note="データ不足のためML予測をスキップしました",
        )

    if y.nunique() < 2:
        return MLPrediction(
            probability_up=None,
            backtest_accuracy=None,
            n_samples=len(X),
            feature_importance={},
            note="値動きが偏っておりML予測が学習できませんでした",
        )

    # 時系列の末尾20%をホールドアウトにして簡易バックテスト。
    # ランダムに分けると「未来のデータで学習して過去を当てる」ことになり精度が高く出すぎるので、時間の順で分ける。
    split = int(len(X) * 0.8)
    X_train, X_test = X.iloc[:split], X.iloc[split:]
    y_train, y_test = y.iloc[:split], y.iloc[split:]

    model = GradientBoostingClassifier(n_estimators=150, max_depth=3, learning_rate=0.08, random_state=42)

    backtest_accuracy = None
    if len(X_test) >= 10 and y_train.nunique() >= 2 and y_test.nunique() >= 1:
        model.fit(X_train, y_train)
        backtest_accuracy = float(model.score(X_test, y_test))

    # 最終予測は全データで再学習（いちばん新しい値動きも学習に入れるため）
    model.fit(X, y)
    proba_up = float(model.predict_proba(X_latest)[0, 1])

    importance = dict(zip(FEATURE_COLUMNS, model.feature_importances_.tolist(), strict=True))

    return MLPrediction(
        probability_up=proba_up,
        backtest_accuracy=backtest_accuracy,
        n_samples=len(X),
        feature_importance=importance,
    )
