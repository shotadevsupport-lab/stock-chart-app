"""買い目安・売り目安（`signals.suggest_trade_levels`）の精度トラッキング。

`src/tracking.py` の予測精度トラッキングと同じ3段構成:

1. `log_today_price_levels`: 本日算出した買い目安・利益確定目安・損切りラインを
   `reports/price_level_log.csv` に記録する（記録時点では結果は分からない）。
2. `evaluate_pending_price_levels`: `target_date` を過ぎた記録について、
   記録日〜target_date の実際の値動き（日足High/Low）をたどり、
   - 買い目安に到達したか（買えたか）
   - 買えた場合、利益確定ラインと損切りラインのどちらに先に到達したか
   を答え合わせする。
3. `update_price_level_accuracy_summary`: 評価済みの記録から
   買い目安の到達率・利益確定の勝率・平均リターンを集計し、
   `reports/price_level_accuracy_summary.csv` に日次で1行追記する。

買い目安・利益確定・損切りは「ある時点のスコア」ではなく「期間内に価格が
到達するか」という経路依存の予測のため、target_date時点の終値1点だけでなく
記録日からtarget_dateまでの日足High/Lowの経路全体を見て判定する。
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd

from .data_fetcher import fetch_completed_history, last_bar_date, split_factor_after
from .indicators import add_all_indicators
from .signals import score_latest, suggest_trade_levels
from .tickers import get_universe

REPORTS_DIR = Path(__file__).resolve().parent.parent / "reports"
PRICE_LEVEL_LOG = REPORTS_DIR / "price_level_log.csv"
PRICE_LEVEL_SUMMARY = REPORTS_DIR / "price_level_accuracy_summary.csv"

# 記録の列。記録した日に前半（〜target_date）を書き、期限が来たら答え合わせで後半を埋める。
#   buy_reached: 買い目安まで下がって「買えた」か（1/0）
#   sell_reached_after_buy: 買えた後、損切りより先に利益確定に届いたか（1/0。どちらにも届かなければ NaN）
#   outcome: 「利益確定」「損切り」「未達（保有中想定）」「買い未達成」のどれか
LOG_COLUMNS = [
    "log_date",
    "ticker",
    "name",
    "price_at_log",
    "buy_price",
    "sell_price",
    "stop_loss_price",
    "horizon_days",
    "target_date",
    "evaluated",
    "buy_reached",
    "buy_reached_date",
    "sell_reached_after_buy",
    "outcome",
    "trade_return_pct",
]


def _load_log() -> pd.DataFrame:
    """買い目安・売り目安の記録を読む。まだファイルがなければ、列だけの空の表を返す。"""
    if PRICE_LEVEL_LOG.exists():
        log = pd.read_csv(PRICE_LEVEL_LOG, parse_dates=["log_date", "target_date", "buy_reached_date"])
        # 全行が空文字の場合、CSV往復でoutcome列がfloat64(NaN)と誤推定されるのを防ぐ
        log["outcome"] = log["outcome"].fillna("").astype(str)
        return log
    return pd.DataFrame(columns=LOG_COLUMNS)


def _save_log(df: pd.DataFrame) -> None:
    """買い目安・売り目安の記録を CSV に書く。"""
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(PRICE_LEVEL_LOG, index=False)


def log_today_price_levels(
    tickers: list[str] | None = None,
    horizon: int = 20,
    today: dt.date | None = None,
    universe: dict[str, str] | None = None,
) -> int:
    """本日時点の買い目安・売り目安を記録する。戻り値は新規記録件数。

    horizon（既定20営業日≒約1ヶ月）は「押し目待ちで買い、利益確定/損切りに至る」
    までを見込む期間で、AI上昇確率のhorizon（既定5営業日）より長めに取る。
    """
    today_date = today or dt.date.today()
    universe = universe if universe is not None else get_universe("両方")
    tickers = tickers or list(universe.keys())

    log = _load_log()
    already_logged = set(zip(log["log_date"].dt.date, log["ticker"], strict=True)) if not log.empty else set()
    rows = []
    for ticker in tickers:
        if (today_date, ticker) in already_logged:  # 同じ日に2回動いても二重に記録しない
            continue
        df = fetch_completed_history(ticker, period="1y")  # 確定した終値だけを使う
        if df.empty or len(df) < 90:
            continue
        df_ind = add_all_indicators(df)
        sig = score_latest(df_ind)
        levels = suggest_trade_levels(df_ind, sig)
        if levels is None:
            continue
        # 期限は「基準にした終値の日」から horizon 営業日後（実行した日からではない）
        target_ts = (last_bar_date(df_ind) + pd.tseries.offsets.BDay(horizon)).normalize()
        rows.append(
            {
                "log_date": pd.Timestamp(today_date),
                "ticker": ticker,
                "name": universe.get(ticker, ""),
                "price_at_log": float(df_ind["Close"].iloc[-1]),
                "buy_price": levels.buy_price,
                "sell_price": levels.sell_price,
                "stop_loss_price": levels.stop_loss_price,
                "horizon_days": horizon,
                "target_date": target_ts,
                "evaluated": 0,
                "buy_reached": np.nan,
                "buy_reached_date": pd.NaT,
                "sell_reached_after_buy": np.nan,
                "outcome": "",
                "trade_return_pct": np.nan,
            }
        )

    if not rows:
        return 0

    new_df = pd.DataFrame(rows)
    combined = pd.concat([log, new_df], ignore_index=True)
    _save_log(combined)
    return len(rows)


def evaluate_pending_price_levels(today: dt.date | None = None) -> int:
    """target_dateを過ぎた未評価の買い目安・売り目安を、実際の値動きの経路で答え合わせする。

    戻り値は評価件数。判定ロジック:
    - 記録日〜target_dateの日足Lowが買い目安以下になった時点で「買えた」とみなす
    - 買えた後、日足Highが利益確定ライン以上になった日と、Lowが損切りライン以下に
      なった日を比較し、先に到達した方を結果とする（同日中の順序は日足からは
      判別できないため、同日到達は保守的に損切り優先で扱う）
    - 期間内にどちらにも到達しなければ「未達（保有中想定）」とし、target_date時点の
      終値ベースの含み損益を参考値として記録する
    """
    today_ts = pd.Timestamp(today or dt.date.today())
    log = _load_log()
    if log.empty:
        return 0

    pending_mask = (log["evaluated"] == 0) & (log["target_date"] <= today_ts)
    if not pending_mask.any():
        return 0

    # 同じ銘柄の記録が何日分もあるので、株価は銘柄ごとに1回だけ取得する
    price_cache: dict[str, pd.DataFrame] = {}
    evaluated_count = 0

    for idx in log[pending_mask].index:
        row = log.loc[idx]
        ticker = row["ticker"]
        if ticker not in price_cache:
            raw = fetch_completed_history(ticker, period="6mo")
            # 記録の日付（タイムゾーンなし）と比べられるように、株価の日付からタイムゾーンを外す
            if not raw.empty and raw.index.tz is not None:
                raw = raw.set_axis(raw.index.tz_localize(None))
            price_cache[ticker] = raw
        df = price_cache[ticker]
        if df.empty:
            continue

        if df.index.max() < row["target_date"]:
            continue  # 市場データがまだ target_date に追いついていない

        # 記録した日の翌日から期限の日までの値動き（記録した日の値は、目安を決めるのに使ったので含めない）
        window = df.loc[(df.index > row["log_date"]) & (df.index <= row["target_date"])]
        if window.empty:
            continue
        # 基準日の後に株式分割があれば、買い目安・売り目安と同じ株数に換算する（基準日 = 期限 − horizon 営業日）
        factor = split_factor_after(ticker, row["target_date"] - pd.tseries.offsets.BDay(int(row["horizon_days"])))
        if factor != 1.0:
            window = window.assign(**{c: window[c] * factor for c in ("Open", "High", "Low", "Close") if c in window})

        buy_price = float(row["buy_price"])
        sell_price = float(row["sell_price"])
        stop_loss_price = float(row["stop_loss_price"])

        # 1. 買えたか: その日の安値が買い目安以下になった最初の日に、買い目安の値段で買えたとみなす
        buy_touch = window[window["Low"] <= buy_price]
        buy_reached = not buy_touch.empty
        buy_reached_date = buy_touch.index[0] if buy_reached else pd.NaT

        outcome = "買い未達成"
        trade_return_pct = np.nan
        sell_reached_after_buy = np.nan

        # 2. 買えた後: 利益確定（高値が売り目安以上）と損切り（安値が損切りライン以下）の、先に起きたほうを結果にする。
        #    同じ日に両方起きたときは、日足ではどちらが先か分からないので、損切りとみなす（甘く見積もらないため）
        if buy_reached:
            after = window.loc[window.index >= buy_reached_date]
            sell_dates = after.index[after["High"] >= sell_price]
            stop_dates = after.index[after["Low"] <= stop_loss_price]
            first_sell = sell_dates[0] if len(sell_dates) else None
            first_stop = stop_dates[0] if len(stop_dates) else None

            if first_sell is not None and (first_stop is None or first_sell < first_stop):
                outcome = "利益確定"
                trade_return_pct = (sell_price / buy_price - 1) * 100
                sell_reached_after_buy = 1.0
            elif first_stop is not None:
                outcome = "損切り"
                trade_return_pct = (stop_loss_price / buy_price - 1) * 100
                sell_reached_after_buy = 0.0
            else:
                # どちらにも届かなかった: まだ持っているとみなし、期限の日の終値での損益を参考に記録する
                outcome = "未達（保有中想定）"
                last_close = float(window["Close"].iloc[-1])
                trade_return_pct = (last_close / buy_price - 1) * 100

        log.loc[idx, "buy_reached"] = float(buy_reached)
        log.loc[idx, "buy_reached_date"] = buy_reached_date
        log.loc[idx, "sell_reached_after_buy"] = sell_reached_after_buy
        log.loc[idx, "outcome"] = outcome
        log.loc[idx, "trade_return_pct"] = trade_return_pct
        log.loc[idx, "evaluated"] = 1
        evaluated_count += 1

    if evaluated_count:
        _save_log(log)
    return evaluated_count


def _rate(series: pd.Series) -> float | None:
    """1/0 の列の割合(%)。値が1つもなければ None。"""
    s = series.dropna()
    return float(s.mean() * 100) if len(s) else None


def _mean(series: pd.Series) -> float | None:
    """列の平均。値が1つもなければ None。"""
    s = series.dropna()
    return float(s.mean()) if len(s) else None


def update_price_level_accuracy_summary(today: dt.date | None = None) -> pd.Series:
    """評価済みの買い目安・売り目安から日次の精度サマリを1行追記（同日分は上書き）する。"""
    today_date = today or dt.date.today()
    log = _load_log()
    evaluated = log[log["evaluated"] == 1]
    # 全期間と、期限が直近30日の分の2通りで集計する（最近だけ調子が違うかを見るため）
    recent = evaluated[evaluated["target_date"] >= pd.Timestamp(today_date) - pd.Timedelta(days=30)]

    row = {
        "date": pd.Timestamp(today_date),
        "cumulative_evaluated": len(evaluated),
        "buy_hit_rate_all_pct": _rate(evaluated["buy_reached"]),
        "buy_hit_rate_30d_pct": _rate(recent["buy_reached"]),
        "sell_win_rate_all_pct": _rate(evaluated["sell_reached_after_buy"]),
        "sell_win_rate_30d_pct": _rate(recent["sell_reached_after_buy"]),
        "avg_trade_return_all_pct": _mean(evaluated["trade_return_pct"]),
        "avg_trade_return_30d_pct": _mean(recent["trade_return_pct"]),
    }

    # 1日1行で追記する。同じ日にもう一度動いたときは、その日の行を置き換える
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    summary_row = pd.DataFrame([row])
    if PRICE_LEVEL_SUMMARY.exists():
        prev = pd.read_csv(PRICE_LEVEL_SUMMARY, parse_dates=["date"])
        prev = prev[prev["date"].dt.date != today_date]
        out = pd.concat([prev, summary_row], ignore_index=True)
    else:
        out = summary_row
    out = out.sort_values("date").reset_index(drop=True)
    out.to_csv(PRICE_LEVEL_SUMMARY, index=False)
    return pd.Series(row)
