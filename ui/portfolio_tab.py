"""「保有銘柄」タブ。保有株の評価損益と売却スコア、売却スコアの記録。"""

from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

from src import events as corp_events
from src import portfolio, theme, volatility
from src.data_fetcher import fetch_history, normalize_ticker
from ui.common import MOVE_HELP, fmt_price, move_forecast_for


# ---- 保有銘柄 ----
def render_portfolio_tab():
    """「保有銘柄」タブ。持っている株の損益と売却スコアを表示し、登録・編集・削除ができる。"""
    st.subheader("保有銘柄の管理・売却スコア")
    st.caption(
        "保有している銘柄・株数・取得単価を記録すると、現在の評価損益とテクニカル+AI分析を"
        "組み合わせた売却スコア（0〜100点）を算出します。スコアが高いほど、利益確定または"
        "損切りを検討すべき水準にあることを示す参考指標です（投資助言ではありません）。"
    )

    # ---- 追加のフォーム（まだ1件も登録がなければ、最初から開いておく）----
    with st.expander("保有銘柄を追加", expanded=portfolio.load_holdings().empty):
        with st.form("add_holding_form", clear_on_submit=True):
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                new_ticker = st.text_input("銘柄コード / ティッカー", key="new_holding_ticker")
            with c2:
                new_shares = st.number_input("保有株数", min_value=0.0, step=1.0, value=100.0)
            with c3:
                new_buy_price = st.number_input("取得単価", min_value=0.0, step=1.0, value=0.0)
            with c4:
                new_buy_date = st.date_input("取得日", value=dt.date.today())
            new_note = st.text_input("メモ（任意）", value="")
            submitted = st.form_submit_button("追加する", type="primary")

        if submitted:
            if not new_ticker.strip() or new_shares <= 0 or new_buy_price <= 0:
                st.warning("銘柄コード・保有株数・取得単価を正しく入力してください。")
            else:
                ticker = normalize_ticker(new_ticker)
                with st.spinner(f"{ticker} の情報を取得しています..."):
                    portfolio.add_holding(
                        ticker=ticker,
                        shares=new_shares,
                        buy_price=new_buy_price,
                        buy_date=new_buy_date,
                        note=new_note,
                    )
                st.success(f"{ticker} を追加しました。")
                st.rerun()

    holdings = portfolio.load_holdings()
    if holdings.empty:
        st.info("保有銘柄がまだ登録されていません。上の「保有銘柄を追加」から登録してください。")
        return

    horizon = st.session_state.get("ml_horizon", 5)
    threshold = st.session_state.get("ml_threshold", 2.0) / 100
    weight_technical = st.session_state.get("weight_technical", 50) / 100

    refresh_col, info_col = st.columns([1, 3])
    with refresh_col:
        if st.button(
            "🔄 最新データに更新", key="portfolio_refresh", help="株価キャッシュを破棄して最新値を再取得します"
        ):
            fetch_history.clear()  # st.cache_data のキャッシュを捨てて、次の取得で最新の株価を取り直す
            st.rerun()
    with info_col:
        st.caption(
            "株価データは最大30分キャッシュされます。取得直後の値で売却スコアを再計算したい場合は"
            "「最新データに更新」を押してください。"
        )

    progress = st.progress(0.0)
    status = st.empty()

    def on_progress(i, total, ticker):
        progress.progress(i / total)
        status.text(f"分析中 ({i}/{total}): {ticker}")

    # 保有銘柄ごとに損益・テクニカル・AI・売却スコアを計算する（画面を開くたびに計算する）
    analysis = portfolio.analyze_holdings(
        horizon=horizon,
        threshold=threshold,
        weight_technical=weight_technical,
        progress_callback=on_progress,
    )
    progress.empty()
    status.empty()

    if analysis.empty:
        st.warning("保有銘柄の株価データを取得できませんでした。")
        return

    st.caption(f"算出時刻: {dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    # ---- 4枚のカード: 取得金額 / 評価額 / 評価損益（プラス=青・マイナス=赤）/ 売却検討の銘柄数 ----
    total_cost = analysis["取得金額"].sum()
    total_value = analysis["評価額"].sum()
    total_pnl = total_value - total_cost
    total_pnl_pct = (total_value / total_cost - 1) * 100 if total_cost else 0.0

    m1, m2, m3, m4 = st.columns(4)
    with m1:
        st.markdown(theme.metric_card_html("取得金額合計", f"{total_cost:,.0f}"), unsafe_allow_html=True)
    with m2:
        st.markdown(theme.metric_card_html("評価額合計", f"{total_value:,.0f}"), unsafe_allow_html=True)
    with m3:
        accent = theme.UP if total_pnl > 0 else (theme.DOWN if total_pnl < 0 else theme.NEUTRAL)
        st.markdown(
            theme.metric_card_html("評価損益合計", f"{total_pnl:+,.0f}", f"{total_pnl_pct:+.2f}%", accent=accent),
            unsafe_allow_html=True,
        )
    with m4:
        n_sell_alert = int((analysis["売却スコア"] >= 50).sum())
        st.markdown(
            theme.metric_card_html(
                "売却検討 銘柄数",
                f"{n_sell_alert}銘柄",
                accent=theme.DOWN if n_sell_alert else theme.NEUTRAL,
            ),
            unsafe_allow_html=True,
        )

    # 配当・値動きの予想で使う予定（銘柄ごとに1回だけ取る）
    holding_prices = {}
    holding_upcoming = {}
    for t in analysis["銘柄コード"]:
        px = fetch_history(t, period="2y")
        if px.empty:
            continue
        holding_prices[t] = px
        holding_upcoming[t] = corp_events.upcoming_events(t, px)
    # 一覧の表に、配当利回り・年間の受取配当・次回の権利付最終日の列を足す
    analysis = analysis.copy()
    yields, annual, next_right = [], [], []
    for t, shares in zip(analysis["銘柄コード"], analysis["保有株数"], strict=True):
        up = holding_upcoming.get(t)  # 株価が取れなかった銘柄は None（3つの列とも空欄にする）
        yields.append(round(up.dividend_yield_pct, 2) if up and up.dividend_yield_pct is not None else None)
        annual.append(round(up.annual_dividend * shares, 0) if up and up.annual_dividend is not None else None)
        next_right.append(
            up.next_last_with_right.strftime("%Y-%m-%d") if up and up.next_last_with_right is not None else None
        )
    analysis["配当利回り%"] = yields
    analysis["年間の受取配当（目安）"] = annual
    analysis["次回の権利付最終日"] = next_right

    st.write("")
    st.markdown("##### 保有銘柄一覧（売却スコア順）")
    display_cols = [
        "銘柄コード",
        "銘柄名",
        "保有株数",
        "取得単価",
        "現在値",
        "評価損益",
        "評価損益%",
        "テクニカル判定",
        "AI上昇確率%",
        "総合スコア",
        "売却スコア",
        "売却判定",
        "配当利回り%",
        "年間の受取配当（目安）",
        "次回の権利付最終日",
        "コメント",
    ]
    st.dataframe(
        analysis[display_cols].style.background_gradient(
            # 売却スコアは高いほど「売り」の方向なので、高いほど赤（色の決まりは theme.py）
            subset=["売却スコア"],
            cmap=theme.diverging_cmap().reversed(),
            vmin=0,
            vmax=100,
        ),
        width="stretch",
        height=min(420, 70 + 40 * len(analysis)),  # 銘柄が少なければ表を低く、多ければ最大 420px でスクロール
    )

    st.write("")
    st.markdown("##### 保有銘柄の今後5営業日の値動きの大きさ（予想）")
    move_rows = []
    for _, row in analysis.iterrows():
        t = row["銘柄コード"]
        if t not in holding_prices:
            continue
        px, up = holding_prices[t], holding_upcoming[t]
        mv = move_forecast_for(t, px["Close"], up.next_earnings)
        if mv is None:
            continue
        value = float(row["評価額"])
        move_rows.append(
            {
                "銘柄コード": t,
                "銘柄名": row["銘柄名"],
                "予想の幅": f"±{mv.expected_pct:.1f}%",
                "価格の幅": f"{fmt_price(mv.low_price)}〜{fmt_price(mv.high_price)}",
                "評価額の振れ幅": f"±{value * mv.expected_pct / 100:,.0f}",  # 評価額 × 予想の幅（%）
                "大きさ": ("⚠ " if mv.level == volatility.LEVEL_BIG else "") + mv.level,
                "普段の何倍": round(mv.ratio, 2),
                "理由": "・".join(mv.reasons),
            }
        )
    if move_rows:
        mdf = pd.DataFrame(move_rows).sort_values("普段の何倍", ascending=False)
        st.dataframe(mdf, hide_index=True, width="stretch")
        n_big = int((mdf["大きさ"].str.contains(volatility.LEVEL_BIG)).sum())
        if n_big:
            st.warning(
                f"⚠ {n_big}銘柄が今後5営業日に大きく動きそうです（上がるか下がるかは分かりません）。買い増し・損切りの幅などの参考にしてください。"
            )
        st.caption(MOVE_HELP + "「評価額の振れ幅」は、今の評価額がこの予想の幅で動いた場合の金額の目安です。")

    csv = analysis[display_cols].to_csv(index=False).encode("utf-8-sig")
    dl_col, log_col = st.columns([1, 2])
    with dl_col:
        st.download_button("CSVをダウンロード", data=csv, file_name="portfolio_analysis.csv", mime="text/csv")
    with log_col:
        if st.button("本日の売却スコアを記録する（精度検証用）"):
            # 画面の集計（analysis）は渡さない。記録は確定した終値で計算し直す
            n_logged = portfolio.log_today_sell_scores(
                horizon=horizon, threshold=threshold, weight_technical=weight_technical
            )
            st.success(
                f"{n_logged}件を記録しました。約{horizon}営業日後に「精度トラッキング」タブで的中率を確認できます。"
                if n_logged
                else "本日分はすでに記録済みです。"
            )

    # ---- 編集・削除: 銘柄ごとに折りたたみを1つ作る。widget の key に id を入れて、銘柄どうしで重ならないようにする ----
    st.write("")
    st.markdown("##### 保有銘柄の編集・削除")
    for _, row in analysis.iterrows():
        title = f"{row['銘柄名'] or row['銘柄コード']}（{row['銘柄コード']}）- 売却判定: {row['売却判定']}"
        with st.expander(title):
            ec1, ec2, ec3 = st.columns([1, 1, 1])
            with ec1:
                edit_shares = st.number_input(
                    "保有株数",
                    min_value=0.0,
                    step=1.0,
                    value=float(row["保有株数"]),
                    key=f"edit_shares_{row['id']}",
                )
            with ec2:
                edit_price = st.number_input(
                    "取得単価",
                    min_value=0.0,
                    step=1.0,
                    value=float(row["取得単価"]),
                    key=f"edit_price_{row['id']}",
                )
            with ec3:
                st.write("")
                bcol1, bcol2 = st.columns(2)
                with bcol1:
                    if st.button("更新", key=f"update_{row['id']}", width="stretch"):
                        portfolio.update_holding(int(row["id"]), shares=edit_shares, buy_price=edit_price)
                        st.rerun()
                with bcol2:
                    if st.button("削除", key=f"delete_{row['id']}", width="stretch"):
                        portfolio.delete_holding(int(row["id"]))
                        st.rerun()
