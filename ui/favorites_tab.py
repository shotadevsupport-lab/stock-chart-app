"""「お気に入り」タブ。登録した銘柄の一覧と、予測・売買価格の記録。"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src import events as corp_events
from src import favorites, price_level_tracking, screener, theme, volatility
from src.data_fetcher import fetch_history, normalize_ticker
from src.tracking import FAVORITES_PREDICTIONS_LOG, log_today_predictions
from ui.common import days_until, move_forecast_for


# ---- お気に入り ----
def render_favorites_tab():
    """「お気に入り」タブ。登録した銘柄の管理・メモ・今後の予定・採点の順位を表示する。"""
    st.subheader("お気に入り銘柄")
    st.caption(
        "気になる銘柄を登録しておくと、ここで一覧のテクニカル・AI判定を確認できます。"
        "「個別銘柄分析」タブの ☆お気に入り登録 ボタンからも追加できます。"
        "登録した銘柄は「精度トラッキング」タブでの精度検証コホートにもなります。"
    )

    # ---- 追加のフォーム（form にすると、ボタンを押すまで入力のたびに画面が描き直されない）----
    with st.form("add_favorite_form", clear_on_submit=True):
        c1, c2 = st.columns([3, 1])
        with c1:
            new_ticker = st.text_input("銘柄コード / ティッカー（カンマ区切りで複数追加可）", key="new_favorite_ticker")
        with c2:
            st.write("")
            submitted = st.form_submit_button("お気に入りに追加", type="primary", width="stretch")

    if submitted:
        codes = [normalize_ticker(t) for t in new_ticker.split(",") if t.strip()]
        if not codes:
            st.warning("銘柄コードを入力してください。")
        else:
            n_added = sum(1 for c in codes if favorites.add_favorite(c))
            st.success(f"{n_added}銘柄を追加しました。" if n_added else "指定した銘柄はすでに登録済みです。")
            st.rerun()

    favs = favorites.load_favorites()
    if favs.empty:
        st.info("お気に入り銘柄がまだ登録されていません。上のフォームから追加してください。")
        return

    st.write("")
    st.markdown("##### 登録銘柄の管理・メモ")
    # 新しく登録した順に、銘柄ごとの折りたたみ欄を作る。ボタンの key は銘柄ごとに変える（Streamlit は key の重複を許さない）
    for _, row in favs.sort_values("added_at", ascending=False).iterrows():
        ticker = row["ticker"]
        memo_preview = f" - {row['memo']}" if row["memo"] else ""
        title = f"{row['name'] or ticker}（{ticker}）{memo_preview}"
        with st.expander(title):
            memo_val = st.text_area(
                "メモ",
                value=row["memo"],
                key=f"memo_{ticker}",
                placeholder="気になっている理由や監視ポイントなど自由に記録できます",
            )
            bc1, bc2 = st.columns(2)
            with bc1:
                if st.button("メモを保存", key=f"save_memo_{ticker}", width="stretch"):
                    favorites.update_favorite_memo(ticker, memo_val)
                    st.success("メモを保存しました。")
            with bc2:
                if st.button("削除", key=f"remove_fav_{ticker}", width="stretch"):
                    favorites.remove_favorite(ticker)
                    st.rerun()

    st.write("")
    st.markdown("##### 今後の決算・配当の予定と、値動きの大きさの予想")
    # 登録銘柄ごとに、次の決算・権利付最終日と値動きの大きさの予想を1行にまとめる
    with st.spinner("決算・配当の予定を取得しています..."):
        sched_rows = []
        for _, row in favs.iterrows():
            t = row["ticker"]
            prices = fetch_history(t, period="2y")
            if prices.empty:
                continue
            up = corp_events.upcoming_events(t, prices)
            mv = move_forecast_for(t, prices["Close"], up.next_earnings)
            sched_rows.append(
                {
                    "銘柄コード": t,
                    "銘柄名": row["name"],
                    "次回決算": up.next_earnings.strftime("%Y-%m-%d") if up.next_earnings is not None else None,
                    "決算まで": days_until(up.next_earnings, up.market_today) or None,
                    "次回の権利付最終日": up.next_last_with_right.strftime("%Y-%m-%d")
                    if up.next_last_with_right is not None
                    else None,
                    "権利付最終日まで": days_until(up.next_last_with_right, up.market_today) or None,
                    "配当利回り%": round(up.dividend_yield_pct, 2) if up.dividend_yield_pct is not None else None,
                    "5営業日の値動き予想": f"±{mv.expected_pct:.1f}%" if mv else None,
                    "大きさ": (("⚠ " if mv.level == volatility.LEVEL_BIG else "") + mv.level) if mv else None,
                }
            )
    if sched_rows:
        sched = pd.DataFrame(sched_rows).sort_values("次回決算", na_position="last")
        st.dataframe(sched, width="stretch", hide_index=True)
        st.caption(
            "予定日はYahoo Financeの推定を含みます。配当利回りは直近1年の配当と現在値から計算しています。"
            "「5営業日の値動き予想」は上下どちらにも動く幅で、向きは分かりません（詳しくは個別銘柄分析の説明）。"
        )

    # ---- スコアリング: スクリーニングと同じ計算を、お気に入りの銘柄だけで行う ----
    st.write("")
    run = st.button("お気に入り銘柄をスコアリング", type="primary")

    if run:
        horizon = st.session_state.get("ml_horizon", 5)
        threshold = st.session_state.get("ml_threshold", 2.0) / 100
        weight_technical = st.session_state.get("weight_technical", 50) / 100
        fav_map = favorites.get_favorites_map()

        progress = st.progress(0.0)
        status = st.empty()

        def on_progress(i, total, ticker):
            progress.progress(i / total)
            status.text(f"分析中 ({i}/{total}): {ticker}")

        st.session_state["favorites_result"] = screener.run_screening(
            list(fav_map.keys()),
            name_map=fav_map,
            period="1y",
            horizon=horizon,
            up_threshold=threshold,
            weight_technical=weight_technical,
            progress_callback=on_progress,
            include_dividends=True,  # お気に入りは銘柄が少ないので、配当の列もいつも出す
        )
        progress.empty()
        status.empty()

    result = st.session_state.get("favorites_result")
    if result is None:
        return

    if result.empty:
        st.warning("お気に入り銘柄のデータを取得できませんでした。")
        return

    st.write("")
    st.markdown("##### お気に入り銘柄ランキング")
    st.dataframe(
        result.style.background_gradient(subset=["総合スコア"], cmap=theme.diverging_cmap(), vmin=-100, vmax=100),
        width="stretch",
        height=min(560, 70 + 40 * len(result)),
    )

    csv = result.to_csv(index=False).encode("utf-8-sig")
    dl_col, log_col, log_col2 = st.columns([1, 1, 1])
    with dl_col:
        st.download_button("CSVをダウンロード", data=csv, file_name="favorites_result.csv", mime="text/csv")
    # 手動で記録するボタン（毎朝の自動実行でも同じ記録をする。同じ日の分は二重に記録されない）
    with log_col:
        if st.button("本日の予測を記録する（精度検証用）"):
            horizon = st.session_state.get("ml_horizon", 5)
            threshold = st.session_state.get("ml_threshold", 2.0) / 100
            fav_map = favorites.get_favorites_map()
            n_logged = log_today_predictions(
                tickers=list(fav_map.keys()),
                horizon=horizon,
                threshold=threshold,
                universe=fav_map,
                log_path=FAVORITES_PREDICTIONS_LOG,
            )
            st.success(
                f"{n_logged}件を記録しました。約{horizon}営業日後に「精度トラッキング」タブで的中率を確認できます。"
                if n_logged
                else "本日分はすでに記録済みです。"
            )
    with log_col2:
        if st.button("本日の売買価格を記録する（精度検証用）"):
            fav_map = favorites.get_favorites_map()
            n_logged = price_level_tracking.log_today_price_levels(tickers=list(fav_map.keys()), universe=fav_map)
            st.success(
                f"{n_logged}件を記録しました。「精度トラッキング」タブで買い目安・売り目安の的中率を確認できます。"
                if n_logged
                else "本日分はすでに記録済みです。"
            )
