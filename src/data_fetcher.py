"""yfinance を用いた株価データ取得まわり。"""

from __future__ import annotations

import datetime as dt
import logging
import re

import pandas as pd
import streamlit as st
import yfinance as yf

# 取得や計算に失敗したときの記録（画面は止めずに空の結果を返すので、理由はここに残す）
logger = logging.getLogger(__name__)


def normalize_ticker(ticker: str) -> str:
    """入力補助: 日本株は数字4桁のみなら '.T' を自動付与する。

    2024年からの英字入りのコード（例: 285A、130A）も日本株として扱う（1文字目と3文字目が数字）。
    """
    t = ticker.strip().upper()
    # 4文字で「数字・数字か英字・数字・数字か英字」なら東証のコードとみなし、yfinance の書き方（末尾 .T）にする
    if len(t) == 4 and re.fullmatch(r"[0-9][0-9A-Z][0-9][0-9A-Z]", t):
        return f"{t}.T"
    return t


@st.cache_data(ttl=60 * 30, show_spinner=False)
def fetch_history(ticker: str, period: str = "2y", interval: str = "1d") -> pd.DataFrame:
    """指定銘柄のOHLCVを取得する。取得できない場合は空のDataFrameを返す。"""
    ticker = normalize_ticker(ticker)
    try:
        df = yf.Ticker(ticker).history(period=period, interval=interval, auto_adjust=False)
    except Exception as e:
        logger.warning("%s の株価を取得できませんでした: %s", ticker, e)
        return pd.DataFrame()

    if df is None or df.empty:
        return pd.DataFrame()

    # 列名をそろえ（open → Open など）、使う5列だけ残す。終値のない行（取引のなかった日など）は捨てる
    df = df.rename(columns=str.title)
    keep = [c for c in ["Open", "High", "Low", "Close", "Volume"] if c in df.columns]
    df = df[keep].dropna(subset=["Close"])
    df.index.name = "Date"
    return df


@st.cache_data(ttl=60 * 60, show_spinner=False)
def fetch_info(ticker: str) -> dict:
    """銘柄の基本情報（会社名・通貨など）を取得する。"""
    ticker = normalize_ticker(ticker)
    try:
        info = yf.Ticker(ticker).get_info()
    except Exception as e:
        logger.warning("%s の企業情報を取得できませんでした: %s", ticker, e)
        info = {}
    return info or {}


def fetch_many(tickers: list[str], period: str = "1y", interval: str = "1d") -> dict[str, pd.DataFrame]:
    """複数銘柄をまとめて取得する（スクリーニング用）。"""
    result: dict[str, pd.DataFrame] = {}
    for t in tickers:
        df = fetch_history(t, period=period, interval=interval)
        if not df.empty:
            result[t] = df
    return result


# 取引が終わったとみなす時刻（現地）。終値が確定するまで少し余裕を見る
_MARKET_DONE = {"JP": ("Asia/Tokyo", dt.time(16, 0)), "US": ("America/New_York", dt.time(16, 30))}


def drop_unfinished_bar(df: pd.DataFrame, ticker: str, now: pd.Timestamp | None = None) -> pd.DataFrame:
    """最後の行が「今日の取引中の値」なら取り除く（記録・答え合わせには確定した終値だけを使う）。

    取引時間中に yfinance で取ると、最後の行は今日の途中の値になる。予測の基準や答え合わせに使うと、
    実行する時刻によって結果が変わってしまう。日本株は 16:00（東京）、米国株は 16:30（ニューヨーク）より
    前に取った今日の行を、未確定とみなす。
    """
    if df.empty:
        return df
    # 最後の行が「市場の現地時刻で今日」で、まだ取引終了の時刻前なら、途中の値なので外す
    tz, done = _MARKET_DONE["JP" if normalize_ticker(ticker).endswith(".T") else "US"]
    now = now.tz_convert(tz) if now is not None else pd.Timestamp.now(tz=tz)
    last = pd.Timestamp(df.index[-1])
    last_date = (last.tz_convert(tz) if last.tzinfo is not None else last).date()
    if last_date == now.date() and now.time() < done:
        return df.iloc[:-1]
    return df


def fetch_completed_history(ticker: str, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
    """fetch_history から、まだ確定していない今日の行を除いたもの。記録・答え合わせ用。"""
    return drop_unfinished_bar(fetch_history(ticker, period=period, interval=interval), ticker)


def last_bar_date(df: pd.DataFrame) -> pd.Timestamp:
    """最後の行の日付（現地の日付、tz なし）。"""
    last = pd.Timestamp(df.index[-1])
    return (last.tz_localize(None) if last.tzinfo is not None else last).normalize()


@st.cache_data(ttl=60 * 60 * 6, show_spinner=False)
def fetch_splits(ticker: str) -> pd.Series:
    """株式分割（index=分割の日・tzなし、値=分割比率。例: 1株→5株なら 5.0）。取れなければ空。"""
    try:
        s = yf.Ticker(normalize_ticker(ticker)).splits
    except Exception as e:
        logger.warning("%s の株式分割を取得できませんでした: %s", ticker, e)
        return pd.Series(dtype=float)
    if s is None or s.empty:
        return pd.Series(dtype=float)
    idx = pd.DatetimeIndex(s.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    return pd.Series(s.to_numpy(dtype=float), index=idx.normalize())


def split_factor_after(ticker: str, base_date) -> float:
    """base_date より後に起きた株式分割の比率の積（分割がなければ 1.0）。

    yfinance の株価は、分割があると過去の分も分割後の株数に直される。記録しておいた基準の株価は
    基準日の株数のままなので、答え合わせでは「取得した株価 × この値」で基準日の株数に換算してから比べる。
    """
    s = fetch_splits(ticker)
    if s.empty:
        return 1.0
    after = s[s.index > pd.Timestamp(base_date).normalize()]
    return float(after.prod()) if len(after) else 1.0
