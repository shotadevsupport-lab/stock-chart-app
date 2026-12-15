"""「市場の状況」タブ。株価指数・金利・為替の動き、市場全体の予定、株価材料の検証結果。"""

from __future__ import annotations

import datetime as dt

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from src import market_calendar, market_context, theme
from ui.common import PROJECT_ROOT, direction_color, fmt_change, fmt_level

VALIDATION_CSV = PROJECT_ROOT / "reports" / "catalyst_validation.csv"


# ---- 市場の状況 ----
def render_catalyst_validation() -> None:
    """株価材料ごとの過去10年の検証結果（scripts/validate_catalysts.py の出力）を表示する。"""
    st.markdown("##### 情報ごとの検証結果（過去10年）")
    if not VALIDATION_CSV.exists():
        st.info("まだ検証していません。`python scripts/validate_catalysts.py` を実行すると表示されます。")
        return
    v = pd.read_csv(VALIDATION_CSV)
    kind = st.radio(
        "表示する検証",
        ["すべて", "同時（情報が出たときに一緒に動くか）", "予測（情報を見てから売買して取れるか）"],
        horizontal=True,
        key="validation_kind",
    )
    # 「見かけ」は、予測に見えるが重複などを補正すると消える結果。予測の側にまとめて出す
    if kind.startswith("同時"):
        v = v[v["種類"] == "同時"]
    elif kind.startswith("予測"):
        v = v[v["種類"].isin(["予測", "見かけ"])]
    cols = [
        "区分",
        "情報",
        "検証内容",
        "種類",
        "件数",
        "効果",
        "単位",
        "t値(全期間)",
        "t値(前半)",
        "t値(後半)",
        "判定",
        "補足",
    ]
    st.dataframe(v[[c for c in cols if c in v.columns]], hide_index=True, width="stretch")
    first = pd.read_csv(VALIDATION_CSV, nrows=1)  # 検証日と期間は全行で同じなので、先頭行から読む
    st.caption(
        f"検証日 {first['検証日'].iloc[0]}・期間 {first['期間'].iloc[0]}（scripts/validate_catalysts.py）。"
        "「同時」は情報が出たときに株価も動くか（予測ではない）、「予測」は情報を見てから売買してその後の値動きを取れるか。"
        "予測は、重複を補正したt値で全期間|t|≥3、前半・後半とも同じ向きで|t|≥2、効果が売買コスト（往復0.2%）を上回るときだけ"
        "「予測に使える可能性あり」としています（市場全体・マクロの行は市場平均を予測するもので、コストの条件は当てていません）。"
        "効果の単位は行ごとに違います（%、倍、相関など。マクロの行は「指標が1標準偏差高いときの、その後5日の平均リターン」、"
        "前夜の米国市場の行は相関で、t値は回帰の傾きのもの）。項目が多いので、|t|が2前後の結果は偶然でも出ます。"
        "対象は現在の主要銘柄で、上場廃止などで消えた銘柄は入っていません。"
    )


def render_market_tab():
    """「市場の状況」タブ。主な指数・為替・金利などの今の値と推移、市場全体の予定を表示する。"""
    st.subheader("市場の状況")
    st.caption(
        "株価指数・為替・金利・商品の最新値と、市場全体の予定です。個別株の値動きの多くは市場全体と一緒に動きます。"
        "Yahoo Finance のデータで、遅れることがあります。"
    )
    with st.spinner("市場のデータを取得しています..."):
        closes = market_context.fetch_market_closes("2y")
    if closes.empty:
        st.error("市場のデータを取得できませんでした。")
        return
    # ---- 指標のカード: 5枚ずつ横に並べる。色は前日比の向き（上昇=青、下落=赤）----
    snap = market_context.market_snapshot(closes)
    for i in range(0, len(snap), 5):
        cols = st.columns(5)
        for col, (_, r) in zip(cols, snap.iloc[i : i + 5].iterrows(), strict=False):
            with col:
                st.markdown(
                    theme.metric_card_html(
                        r["指標"],
                        fmt_level(r["最新値"], r["単位"]),
                        f"前日比 {fmt_change(r['前日比'], r['金利'])} / 1か月 {fmt_change(r['1か月'], r['金利'])}（{r['日付']:%m/%d}）",
                        accent=direction_color(r["前日比"]),
                    ),
                    unsafe_allow_html=True,
                )
    st.caption(
        "TOPIXは指数そのものを取得できないため、連動ETF（1306）で代用しています。米国の株価指数・VIX・金利は、日本時間の朝に確定した前日分です。"
        "ドル円・原油・金は取引時間が長く、取得した時点の値です。"
        "米10年金利の変化は%ポイント（pt）。カードの色は前日からの向き（青=上昇、赤=下落）で、良し悪しではありません。"
    )

    # ---- 推移のグラフ: 単位の違う指数を比べられるよう、1年前を100にそろえる ----
    last_year = closes[closes.index >= closes.index.max() - pd.Timedelta(days=365)]
    st.markdown("##### 株価指数の推移（1年前=100）")
    fig = go.Figure()
    # 指数の区別は値動きの意味を持たないので、赤・青ではなくティール・ゴールド系を使う
    palette = [theme.TEAL, theme.TEAL_LIGHT, theme.GOLD, theme.GOLD_BRIGHT, theme.MUTED]
    for sym, color in zip(["^N225", "1306.T", "^GSPC", "^IXIC", "^SOX"], palette, strict=True):
        if sym not in last_year:
            continue
        s = last_year[sym].dropna()
        if s.empty:
            continue
        fig.add_trace(
            go.Scatter(
                x=s.index,
                y=s / s.iloc[0] * 100,
                name=market_context.SERIES_BY_SYMBOL[sym].label,
                line=dict(color=color, width=1.6),
            )
        )
    theme.apply_plotly_theme(fig, height=380)
    st.plotly_chart(fig, width="stretch")

    st.markdown("##### 為替・金利・VIX・商品の推移（1年）")
    # 為替・金利・VIX・原油・金は単位がばらばらなので、1つずつ別の小さなグラフ（2行×3列）に描く
    macro_syms = [s for s in ["USDJPY=X", "^TNX", "^VIX", "CL=F", "GC=F"] if s in last_year]
    fig2 = make_subplots(
        rows=2,
        cols=3,
        subplot_titles=[market_context.SERIES_BY_SYMBOL[s].label for s in macro_syms],
        vertical_spacing=0.18,
    )
    for i, sym in enumerate(macro_syms):
        s = last_year[sym].dropna()
        fig2.add_trace(
            go.Scatter(
                x=s.index,
                y=s,
                name=market_context.SERIES_BY_SYMBOL[sym].label,
                line=dict(color=theme.GOLD, width=1.4),
                showlegend=False,
            ),
            row=i // 3 + 1,
            col=i % 3 + 1,
        )
    theme.apply_plotly_theme(fig2, height=480)
    st.plotly_chart(fig2, width="stretch")

    st.markdown("##### 市場全体の予定（60日先まで）")
    today = dt.date.today()
    ev = market_calendar.market_events(today, today + dt.timedelta(days=60))
    if ev.empty:
        st.info("予定がありません。")
    else:
        ev.insert(1, "曜日", ["月火水木金土日"[d.weekday()] for d in ev["日付"]])
        ev.insert(2, "あと", ["今日" if (d - today).days == 0 else f"{(d - today).days}日" for d in ev["日付"]])
        st.dataframe(ev, hide_index=True, width="stretch")
    st.caption(
        "SQ日・オプションの満期日・権利付最終日は計算で出した日付です（日本の祝日を考慮。米国は Good Friday と Juneteenth のみ考慮）。"
        "FOMC・日銀会合は公式サイトの日程です（scripts/update_macro_calendar.py で年1回更新）。"
        "米国の雇用統計・消費者物価指数の日程は、取得元が自動取得を受け付けないため載せていません。"
    )

    render_catalyst_validation()
