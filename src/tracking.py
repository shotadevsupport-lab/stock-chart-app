"""日々の予測ログ記録と、期限到来後の答え合わせによる精度トラッキング。

1. `log_today_predictions`: 本日時点のテクニカルスコア・AI上昇確率を
   `reports/predictions_log.csv` に記録する（予測時点では正解は分からない）。
2. `evaluate_pending_predictions`: 過去の予測のうち `target_date` を過ぎたものについて
   実際の値動きを取得し、的中したかどうかを記録する。
3. `update_accuracy_summary`: 評価済みの予測から的中率を集計し、
   `reports/accuracy_summary.csv` に日次で1行追記する。

CSVへの書き込みは常に同じ列・型（bool/None混在を避けるため evaluated=0/1,
correct系は 1.0/0.0/NaN）で行い、再読み込み時の型崩れを防ぐ。
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from . import ml_model
from .data_fetcher import fetch_completed_history, last_bar_date, split_factor_after
from .indicators import add_all_indicators
from .signals import score_latest
from .tickers import get_universe

REPORTS_DIR = Path(__file__).resolve().parent.parent / "reports"
PREDICTIONS_LOG = REPORTS_DIR / "predictions_log.csv"
SUMMARY_LOG = REPORTS_DIR / "accuracy_summary.csv"

# 1000円以下銘柄など、デフォルトのユニバースと分けて集計したいコホート用の出力先
LOW_PRICE_PREDICTIONS_LOG = REPORTS_DIR / "predictions_log_low_price.csv"
LOW_PRICE_SUMMARY_LOG = REPORTS_DIR / "accuracy_summary_low_price.csv"

# お気に入り銘柄コホート用の出力先
FAVORITES_PREDICTIONS_LOG = REPORTS_DIR / "predictions_log_favorites.csv"
FAVORITES_SUMMARY_LOG = REPORTS_DIR / "accuracy_summary_favorites.csv"

# 予測ログ（CSV）の列。予測した日に前半を書き、期限が来たら答え合わせで後半（actual_〜, 〜_correct）を埋める
LOG_COLUMNS = [
    "log_date",
    "ticker",
    "name",
    "market",
    "price_at_prediction",
    "horizon_days",
    "threshold_pct",
    "technical_score",
    "technical_label",
    "ai_probability_up",
    "target_date",
    "evaluated",
    "actual_price",
    "actual_return_pct",
    "technical_correct",
    "ai_correct",
]


def _market_of(ticker: str) -> str:
    """銘柄コードから市場を返す（末尾が .T なら日本株、それ以外は米国株）。"""
    return "日本株" if ticker.upper().endswith(".T") else "米国株"


def _load_log(log_path: Path = PREDICTIONS_LOG) -> pd.DataFrame:
    """予測ログを読む。まだファイルがなければ、列だけの空の表を返す。"""
    if log_path.exists():
        return pd.read_csv(log_path, parse_dates=["log_date", "target_date"])
    return pd.DataFrame(columns=LOG_COLUMNS)


def _save_log(df: pd.DataFrame, log_path: Path = PREDICTIONS_LOG) -> None:
    """予測ログを CSV に書く（フォルダがなければ作る）。"""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(log_path, index=False)


def log_today_predictions(
    tickers: list[str] | None = None,
    horizon: int = 5,
    threshold: float = 0.02,
    today: dt.date | None = None,
    universe: dict[str, str] | None = None,
    log_path: Path = PREDICTIONS_LOG,
) -> int:
    """本日時点でのテクニカル/AI予測を記録する。戻り値は新規記録件数。

    universe を指定すると銘柄名の解決にそのユニバースを使う（未指定時は主要銘柄ユニバース）。
    tickers を省略した場合は universe の全銘柄が対象になる。
    """
    today_date = today or dt.date.today()
    universe = universe if universe is not None else get_universe("両方")
    tickers = tickers or list(universe.keys())

    log = _load_log(log_path)
    already_logged = set(zip(log["log_date"].dt.date, log["ticker"], strict=True)) if not log.empty else set()

    rows = []
    for ticker in tickers:
        if (today_date, ticker) in already_logged:  # 同じ日に2回動いても二重に記録しない
            continue
        # 予測の基準は確定した終値。実行が取引時間中でも、途中の値は使わない
        df = fetch_completed_history(ticker, period="1y")
        if df.empty or len(df) < 90:
            continue
        df_ind = add_all_indicators(df)
        sig = score_latest(df_ind)
        pred = ml_model.train_and_predict(df_ind, horizon=horizon, threshold=threshold)
        # 期限は「基準にした終値の日」から horizon 営業日後（実行した日からではない）
        target_ts = (last_bar_date(df_ind) + pd.tseries.offsets.BDay(horizon)).normalize()
        rows.append(
            {
                "log_date": pd.Timestamp(today_date),
                "ticker": ticker,
                "name": universe.get(ticker, ""),
                "market": _market_of(ticker),
                "price_at_prediction": float(df_ind["Close"].iloc[-1]),
                "horizon_days": horizon,
                "threshold_pct": threshold * 100,
                "technical_score": sig.score,
                "technical_label": sig.label,
                "ai_probability_up": pred.probability_up,
                "target_date": target_ts,
                "evaluated": 0,
                "actual_price": np.nan,
                "actual_return_pct": np.nan,
                "technical_correct": np.nan,
                "ai_correct": np.nan,
            }
        )

    if not rows:
        return 0

    new_df = pd.DataFrame(rows)
    combined = pd.concat([log, new_df], ignore_index=True)
    _save_log(combined, log_path)
    return len(rows)


def evaluate_pending_predictions(today: dt.date | None = None, log_path: Path = PREDICTIONS_LOG) -> int:
    """target_dateを過ぎた未評価の予測を、実際の値動きで答え合わせする。戻り値は評価件数。"""
    today_ts = pd.Timestamp(today or dt.date.today())
    log = _load_log(log_path)
    if log.empty:
        return 0

    pending_mask = (log["evaluated"] == 0) & (log["target_date"] <= today_ts)
    if not pending_mask.any():
        return 0

    price_cache: dict[str, pd.DataFrame] = {}
    evaluated_count = 0

    for idx in log[pending_mask].index:
        row = log.loc[idx]
        ticker = row["ticker"]
        if ticker not in price_cache:
            price_cache[ticker] = fetch_completed_history(ticker, period="3mo")  # 期限の日の途中の値で答え合わせしない
        df = price_cache[ticker]
        if df.empty:
            continue

        naive_index = df.index.tz_localize(None) if df.index.tz is not None else df.index
        future = df.loc[naive_index >= row["target_date"]]
        if future.empty:
            continue  # 市場データがまだ target_date に追いついていない

        # 基準日の後に株式分割があれば、基準の株価と同じ株数に換算する（基準日 = 期限 − horizon 営業日）
        base_date = row["target_date"] - pd.tseries.offsets.BDay(int(row["horizon_days"]))
        actual_price = float(future["Close"].iloc[0]) * split_factor_after(ticker, base_date)
        price_at_prediction = float(row["price_at_prediction"])
        actual_return_pct = (actual_price / price_at_prediction - 1) * 100

        # テクニカル: スコアがプラスなら「上がる」と予測したとみなし、0%より上がったかで当たり外れを決める
        technical_predicted_up = row["technical_score"] > 0
        technical_correct = (technical_predicted_up and actual_return_pct > 0) or (
            not technical_predicted_up and actual_return_pct <= 0
        )

        # AI: 確率 50% 以上なら「閾値以上に上がる」と予測したとみなし、実際に閾値以上上がったかで決める
        ai_correct = np.nan
        if pd.notna(row["ai_probability_up"]):
            ai_predicted_up = row["ai_probability_up"] >= 0.5
            exceeded_threshold = actual_return_pct >= row["threshold_pct"]
            ai_correct = float(
                (ai_predicted_up and exceeded_threshold) or (not ai_predicted_up and not exceeded_threshold)
            )

        log.loc[idx, "actual_price"] = actual_price
        log.loc[idx, "actual_return_pct"] = actual_return_pct
        log.loc[idx, "technical_correct"] = float(technical_correct)
        log.loc[idx, "ai_correct"] = ai_correct
        log.loc[idx, "evaluated"] = 1
        evaluated_count += 1

    if evaluated_count:
        _save_log(log, log_path)
    return evaluated_count


def _hit_rate(series: pd.Series) -> float | None:
    """当たり(1)・外れ(0)の列から的中率(%)を出す。答え合わせの済んだ件数が 0 なら None。"""
    s = series.dropna()
    return float(s.mean() * 100) if len(s) else None


def _outcomes(evaluated: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """テクニカル・AIそれぞれの的中判定で「正解」とされる実際の結果（上がった=True）。

    テクニカルは0%より上がったか、AIは予測時の閾値以上上がったかで判定している
    （evaluate_pending_predictions と同じ基準）。
    """
    ret = evaluated["actual_return_pct"]
    return ret > 0, ret >= evaluated["threshold_pct"]


def _baseline_rate(outcome: pd.Series) -> float | None:
    """毎回同じ答え（多い方）を言い続けた場合の的中率。的中率はこれを上回って初めて意味がある。"""
    if outcome.empty:
        return None
    up = float(outcome.mean())
    return max(up, 1 - up) * 100


def _auc(outcome: pd.Series, score: pd.Series) -> float | None:
    """スコアの高い順に並べたとき、実際に上がった銘柄が上に来る度合い（0.5=当てずっぽう）。"""
    mask = score.notna()
    outcome, score = outcome[mask], score[mask]
    if outcome.nunique() < 2:
        return None
    return float(roc_auc_score(outcome, score))


def _accuracy_metrics(evaluated: pd.DataFrame, suffix: str) -> dict:
    """的中率・比べる基準（いつも同じ答えを言った場合）・AUC をまとめて出す。

    suffix は列名の後ろにつける期間の名前（"all"=全期間, "30d"=直近30日）。
    """
    tech_up, ai_up = _outcomes(evaluated)
    ai_rows = evaluated["ai_probability_up"].notna()
    return {
        f"technical_hit_rate_{suffix}_pct": _hit_rate(evaluated["technical_correct"]),
        f"ai_hit_rate_{suffix}_pct": _hit_rate(evaluated["ai_correct"]),
        f"technical_baseline_{suffix}_pct": _baseline_rate(tech_up),
        f"ai_baseline_{suffix}_pct": _baseline_rate(ai_up[ai_rows]),
        f"technical_auc_{suffix}": _auc(tech_up, evaluated["technical_score"]),
        f"ai_auc_{suffix}": _auc(ai_up, evaluated["ai_probability_up"]),
    }


def update_accuracy_summary(
    today: dt.date | None = None,
    log_path: Path = PREDICTIONS_LOG,
    summary_path: Path = SUMMARY_LOG,
) -> pd.Series:
    """評価済みの予測から日次の的中率サマリを1行追記（同日分は上書き）する。"""
    today_date = today or dt.date.today()
    log = _load_log(log_path)
    evaluated = log[log["evaluated"] == 1]

    # 全期間と、答え合わせの期限が直近30日に来た分の2通りで集計する
    recent = evaluated[evaluated["target_date"] >= pd.Timestamp(today_date) - pd.Timedelta(days=30)]

    row = {
        "date": pd.Timestamp(today_date),
        "cumulative_evaluated": len(evaluated),
        **_accuracy_metrics(evaluated, "all"),
        **_accuracy_metrics(recent, "30d"),
    }

    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_row = pd.DataFrame([row])
    # 1日1行にする。同じ日に何度実行しても、その日の行を置き換えるだけで行は増えない
    if summary_path.exists():
        prev = pd.read_csv(summary_path, parse_dates=["date"])
        prev = prev[prev["date"].dt.date != today_date]
        out = pd.concat([prev, summary_row], ignore_index=True)
    else:
        out = summary_row
    out = out.sort_values("date").reset_index(drop=True)
    out.to_csv(summary_path, index=False)
    return pd.Series(row)
