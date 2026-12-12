"""テクニカル指標の計算。pandasのみで完結させ、外部TAライブラリに依存しない。"""

from __future__ import annotations

import numpy as np
import pandas as pd


def sma(series: pd.Series, window: int) -> pd.Series:
    """単純移動平均（SMA）。直近 window 日の平均。データが window 日に満たない所は NaN。"""
    return series.rolling(window=window, min_periods=window).mean()


def ema(series: pd.Series, span: int) -> pd.Series:
    """指数移動平均（EMA）。新しい日ほど重く平均する。MACD の計算に使う。"""
    return series.ewm(span=span, adjust=False, min_periods=span).mean()


def rsi(series: pd.Series, window: int = 14) -> pd.Series:
    """RSI（相対力指数, 0〜100）。上げ幅と下げ幅の平均の比から、買われすぎ・売られすぎを見る。

    平均は Wilder の方法（alpha=1/window の指数平均）で取る。
    下げ幅の平均が 0 のとき（一度も下げていない）は、割り算をせずに決める:
    上げがあれば 100（上げしかない）、上げも下げもなければ 50（中立）。
    最初の window 日は平均がまだ出ないので、50 で埋める。
    """
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / window, min_periods=window, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / window, min_periods=window, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    out = 100 - (100 / (1 + rs))
    # 下げ幅の平均が 0 の所（上の割り算では NaN になる）を、上げがあれば 100、なければ 50 にする
    no_loss = avg_loss == 0
    out = out.mask(no_loss & (avg_gain > 0), 100.0).mask(no_loss & (avg_gain == 0), 50.0)
    return out.fillna(50)


def macd(series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    """MACD。短期 EMA − 長期 EMA（MACD 線）と、その EMA（シグナル線）、両者の差（ヒストグラム）を返す。"""
    ema_fast = ema(series, fast)
    ema_slow = ema(series, slow)
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    hist = macd_line - signal_line
    return pd.DataFrame({"MACD": macd_line, "Signal": signal_line, "Hist": hist})


def bollinger_bands(series: pd.Series, window: int = 20, num_std: float = 2.0) -> pd.DataFrame:
    """ボリンジャーバンド。移動平均 ± num_std × 標準偏差 の帯と、%B を返す。

    %B は帯の中の位置（下限=0, 上限=1）。帯の幅が 0 のときは NaN にする。
    """
    mid = sma(series, window)
    std = series.rolling(window=window, min_periods=window).std()
    upper = mid + num_std * std
    lower = mid - num_std * std
    percent_b = (series - lower) / (upper - lower).replace(0, np.nan)
    return pd.DataFrame({"BB_Mid": mid, "BB_Upper": upper, "BB_Lower": lower, "BB_PercentB": percent_b})


def stochastic(df: pd.DataFrame, k_window: int = 14, d_window: int = 3) -> pd.DataFrame:
    """ストキャスティクス。直近 k_window 日の高値〜安値の幅の中で、終値がどこにあるか（%K, 0〜100）と、その平均（%D）。"""
    low_min = df["Low"].rolling(window=k_window, min_periods=k_window).min()
    high_max = df["High"].rolling(window=k_window, min_periods=k_window).max()
    percent_k = 100 * (df["Close"] - low_min) / (high_max - low_min).replace(0, np.nan)
    percent_d = percent_k.rolling(window=d_window, min_periods=d_window).mean()
    return pd.DataFrame({"Stoch_K": percent_k, "Stoch_D": percent_d})


def atr(df: pd.DataFrame, window: int = 14) -> pd.Series:
    """ATR（平均的な値幅）。1日の値動きの大きさの平均で、損切り・利確の幅の目安に使う。

    1日の値幅（True Range）は、次の3つのうち最大のもの。
    「高値−安値」「高値−前日終値」「前日終値−安値」（窓を開けた日の動きも含めるため）。
    """
    high, low, close = df["High"], df["Low"], df["Close"]
    prev_close = close.shift(1)
    tr = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, min_periods=window, adjust=False).mean()


def add_all_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """OHLCVのDataFrameに主要テクニカル指標列を付与して返す。"""
    out = df.copy()  # 元の DataFrame を書き換えないように写しを使う
    close = out["Close"]

    out["SMA5"] = sma(close, 5)
    out["SMA25"] = sma(close, 25)
    out["SMA75"] = sma(close, 75)
    out["EMA12"] = ema(close, 12)
    out["EMA26"] = ema(close, 26)
    out["RSI14"] = rsi(close, 14)

    macd_df = macd(close)
    out = out.join(macd_df)

    bb_df = bollinger_bands(close)
    out = out.join(bb_df)

    stoch_df = stochastic(out)
    out = out.join(stoch_df)

    out["ATR14"] = atr(out)
    # 出来高が普段（20日平均）の何倍か、と、AI モデルの特徴量に使う値動き・移動平均からの離れ具合
    out["Volume_SMA20"] = sma(out["Volume"], 20)
    out["Volume_Ratio"] = out["Volume"] / out["Volume_SMA20"].replace(0, np.nan)
    out["Return_1D"] = close.pct_change(1)
    out["Return_5D"] = close.pct_change(5)
    out["Dist_From_SMA25"] = (close - out["SMA25"]) / out["SMA25"]

    return out
