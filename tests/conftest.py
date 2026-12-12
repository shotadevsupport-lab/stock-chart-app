"""テストの共通部品。

テストはネットワークにつながずに動くように、株価は乱数で作った値を使う。
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

# `from src import ...` ができるように、プロジェクトのフォルダを import の検索先に入れる
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def make_ohlcv(closes, start: str = "2026-01-05") -> pd.DataFrame:
    """終値の並びから、営業日ごとの OHLCV（始値・高値・安値・終値・出来高）を作る。"""
    close = pd.Series(closes, dtype=float)
    idx = pd.bdate_range(start, periods=len(close), name="Date")
    return pd.DataFrame(
        {
            "Open": close.to_numpy(),
            "High": close.to_numpy() * 1.01,
            "Low": close.to_numpy() * 0.99,
            "Close": close.to_numpy(),
            "Volume": np.full(len(close), 1000.0),
        },
        index=idx,
    )


@pytest.fixture
def random_prices() -> pd.DataFrame:
    """250 営業日分の、ランダムに上下する株価（乱数の種を固定して毎回同じ値にする）。"""
    rng = np.random.default_rng(0)
    closes = 1000 * np.cumprod(1 + rng.normal(0, 0.02, 250))
    return make_ohlcv(closes)
