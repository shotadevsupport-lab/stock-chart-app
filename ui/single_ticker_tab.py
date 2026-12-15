"""「個別銘柄分析」タブ。銘柄コードを入れると、チャート・採点・AI 予測・売買の目安と、関連する情報を出す。"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src import events as corp_events
from src import favorites, ml_model, screener, theme
from src.data_fetcher import fetch_history, normalize_ticker
from src.indicators import add_all_indicators
from src.signals import detect_signal_events, score_latest, suggest_trade_levels
from ui.chart import render_chart
from ui.common import PERIOD_OPTIONS, move_forecast_for, render_move_forecast
from ui.stock_details import render_company_data, render_corporate_events, render_market_comparison


# ---- 個別銘柄分析 ----
def render_single_ticker_tab():
    """「個別銘柄分析」タブ。銘柄を1つ選び、チャート・テクニカル判定・AI 予測・売買の目安などを表示する。"""
    st.subheader("個別銘柄のチャート分析・売買タイミング予測")
    st.caption("日本株は4桁コード（例: 7203）または 7203.T、米国株はティッカー（例: AAPL）で入力できます。")

    # ---- 入力欄（銘柄コード・表示期間・分析ボタン）----
    col1, col2, col3 = st.columns([2, 1, 1])
    with col1:
        raw_ticker = st.text_input("銘柄コード / ティッカー", value="7203")
    with col2:
        period_label = st.selectbox("表示期間", list(PERIOD_OPTIONS.keys()), index=1)
    with col3:
        analyze = st.button("分析する", type="primary", width="stretch")

    # Streamlit は画面を操作するたびに上から全部やり直す。ほかのボタン（お気に入り登録など）を押しても
    # 分析結果が消えないように、最後に分析した銘柄と期間を session_state に覚えておき、それを表示し続ける
    if not (analyze or st.session_state.get("last_ticker")):
        return

    if analyze:
        st.session_state["last_ticker"] = raw_ticker
        st.session_state["last_period"] = period_label

    ticker = normalize_ticker(st.session_state.get("last_ticker", raw_ticker))
    period = PERIOD_OPTIONS[st.session_state.get("last_period", period_label)]

    # ---- データの取得と計算（ここで全部計算してから、下で表示する）----
    with st.spinner(f"{ticker} のデータを取得・分析しています..."):
        df = fetch_history(ticker, period=period)
        if df.empty:
            st.error("データを取得できませんでした。銘柄コードをご確認ください。")
            return
        df_ind = add_all_indicators(df)
        events = detect_signal_events(df_ind)
        sig = score_latest(df_ind)
        levels = suggest_trade_levels(df_ind, sig)

        # 予測期間と閾値はサイドバーのスライダーの値（main() で key をつけて session_state に入れている）
        horizon = st.session_state.get("ml_horizon", 5)
        threshold = st.session_state.get("ml_threshold", 2.0) / 100
        pred = ml_model.train_and_predict(df_ind, horizon=horizon, threshold=threshold)

        # 決算・配当の過去の反応や値動きの予想は、表示期間より長い株価（10年）で計算する
        long_prices = corp_events.reaction_prices(ticker)
        if long_prices.empty:
            long_prices = df
        earnings_df = corp_events.earnings_table(ticker, long_prices)
        dividends_df = corp_events.dividend_table(ticker, long_prices)
        upcoming = corp_events.upcoming_events(ticker, df)
        move = move_forecast_for(ticker, long_prices["Close"], upcoming.next_earnings)

    last_price = df_ind["Close"].iloc[-1]
    prev_price = df_ind["Close"].iloc[-2] if len(df_ind) >= 2 else last_price
    change_pct = (last_price / prev_price - 1) * 100 if prev_price else 0.0

    # 総合スコア: テクニカルと AI を、サイドバーの重みで足し合わせる（スクリーニングと同じ関数で計算する）
    weight_technical = st.session_state.get("weight_technical", 50) / 100
    combined = screener.combined_score(sig.score, pred.probability_up, weight_technical)
    combined_label = screener.recommendation_label(combined)

    price_color = theme.UP if change_pct > 0 else (theme.DOWN if change_pct < 0 else theme.NEUTRAL)
    ai_text = f"{pred.probability_up * 100:.1f}%" if pred.probability_up is not None else "算出不可"

    # ---- 表示: 銘柄名とお気に入りボタン ----
    title_col, fav_col = st.columns([5, 1])
    with title_col:
        st.markdown(f"#### {ticker}")
    with fav_col:
        if favorites.is_favorite(ticker):
            if st.button("★ お気に入り解除", key=f"unfav_{ticker}", width="stretch"):
                favorites.remove_favorite(ticker)
                st.rerun()  # ボタンの表示（登録 ⇔ 解除）をすぐに切り替えるため、画面を描き直す
        else:
            if st.button("☆ お気に入り登録", key=f"fav_{ticker}", width="stretch"):
                favorites.add_favorite(ticker)
                st.rerun()

    # ---- 表示: 4枚のカード（現在値 / テクニカル判定 / AI 上昇確率 / 総合判定）----
    m1, m2, m3, m4 = st.columns(4)
    with m1:
        st.markdown(
            theme.metric_card_html("現在値", f"{last_price:,.2f}", f"前日比 {change_pct:+.2f}%", accent=price_color),
            unsafe_allow_html=True,
        )
    with m2:
        st.markdown(
            theme.metric_card_html(
                "テクニカル判定",
                sig.label,
                f"{sig.score:+.0f}点",
                accent=theme.sentiment_color(sig.score),
                mono_value=False,
            ),
            unsafe_allow_html=True,
        )
    with m3:
        st.markdown(
            theme.metric_card_html(
                f"AI上昇確率（次{horizon}営業日）",
                ai_text,
                f"閾値 {threshold * 100:.1f}%以上",
                accent=theme.GOLD,
            ),
            unsafe_allow_html=True,
        )
    with m4:
        st.markdown(
            theme.metric_card_html(
                "総合判定",
                combined_label,
                f"{combined:+.0f}点",
                accent=theme.sentiment_color(combined),
                mono_value=False,
            ),
            unsafe_allow_html=True,
        )

    # ---- 表示: 値動きの大きさの予想 → チャート → 配当・決算 → 市場との比較 → 企業データ ----
    st.write("")
    render_move_forecast(move)
    st.plotly_chart(
        render_chart(
            df_ind,
            events,
            ticker,
            levels=levels,
            earnings=earnings_df,
            dividends=dividends_df,
            upcoming=upcoming,
            move=move,
        ),
        width="stretch",
    )

    render_corporate_events(ticker, long_prices, earnings_df, dividends_df, upcoming)
    render_market_comparison(ticker, df, long_prices)
    render_company_data(ticker, df)

    # ---- 表示: 売買価格の目安（買い=青、売り=赤。色の決まりは theme.py）----
    st.markdown("##### 売買価格の目安")
    if levels is None:
        st.info("データが不足しているため、売買価格の目安を算出できませんでした。")
    else:
        p1, p2, p3, p4 = st.columns(4)
        with p1:
            st.markdown(
                theme.metric_card_html(
                    "買い目安",
                    f"{levels.buy_price:,.1f}",
                    f"レンジ {levels.buy_zone_low:,.1f}〜{levels.buy_zone_high:,.1f}",
                    accent=theme.UP,
                ),
                unsafe_allow_html=True,
            )
        with p2:
            st.markdown(
                theme.metric_card_html("売り目安（利益確定）", f"{levels.sell_price:,.1f}", accent=theme.DOWN),
                unsafe_allow_html=True,
            )
        with p3:
            st.markdown(
                theme.metric_card_html("損切りライン", f"{levels.stop_loss_price:,.1f}", accent=theme.MUTED),
                unsafe_allow_html=True,
            )
        with p4:
            rr_text = f"約{levels.risk_reward_ratio:.1f}倍" if levels.risk_reward_ratio is not None else "―"
            st.markdown(
                theme.metric_card_html("リスクリワード比", rr_text, accent=theme.GOLD),
                unsafe_allow_html=True,
            )
        for c in levels.comments:
            st.write("・" + c)
        st.caption(
            "支持線・抵抗線（直近安値高値・ボリンジャーバンド）とATR（値動きの大きさ）から算出した"
            "参考値であり、将来の到達を保証するものではありません。"
        )

    # ---- 表示: 左にテクニカルの内訳、右に AI の予測の詳しい内容 ----
    col_left, col_right = st.columns(2)
    with col_left:
        st.markdown("##### テクニカル判定の内訳")
        for k, v in sig.breakdown.items():
            # -100〜+100 点を、進み具合のバー（0〜1）に直して見せる
            st.progress(min(max((v + 100) / 200, 0.0), 1.0), text=f"{k}: {v:+.0f}点")
        if sig.comments:
            for c in sig.comments:
                st.write("・" + c)

    with col_right:
        st.markdown("##### AIモデルによる予測")
        if pred.probability_up is not None:
            st.write(
                f"今後 **{horizon}営業日** で株価が **{threshold * 100:.1f}%以上** 上昇する確率: "
                f"**{pred.probability_up * 100:.1f}%**"
            )
            if pred.backtest_accuracy is not None:
                st.write(f"過去データでのバックテスト的中率: {pred.backtest_accuracy * 100:.1f}%（参考値）")
            st.caption(f"学習サンプル数: {pred.n_samples}件")
            if pred.feature_importance:
                imp_df = pd.Series(pred.feature_importance, name="重要度").sort_values(ascending=True).to_frame()
                st.bar_chart(imp_df, color=theme.GOLD)
        else:
            st.info(pred.note or "AI予測を算出できませんでした。")

    st.markdown("##### 検出された売買シグナル履歴")
    if events.empty:
        st.write("直近の期間内で明確な売買シグナルは検出されませんでした。")
    else:
        show = events.copy()
        show.index = show.index.strftime("%Y-%m-%d")
        st.dataframe(show[::-1], width="stretch")  # 新しい順に並べる
