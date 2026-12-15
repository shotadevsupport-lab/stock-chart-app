"""「銘柄スクリーニング」タブ。多くの銘柄をまとめて採点し、総合スコアの順に並べる。"""

from __future__ import annotations

import streamlit as st

from src import screener, theme
from src.data_fetcher import normalize_ticker
from src.tickers import get_jp_prime_universe, get_universe


# ---- 銘柄スクリーニング ----
def render_screening_tab():
    """「銘柄スクリーニング」タブ。多くの銘柄を一度に採点し、総合スコアの高い順に並べる。"""
    st.subheader("これから上がりそうな銘柄をピック（スクリーニング）")
    st.caption(
        "テクニカルスコアとAI上昇確率を組み合わせた総合スコアでランキングします。銘柄数が多いほど時間がかかります。"
    )

    col1, col2 = st.columns([1, 2])
    with col1:
        market = st.radio("対象市場", ["日本株", "米国株", "両方"], horizontal=False)

    use_jp_prime_all = False
    if market in ("日本株", "両方"):
        use_jp_prime_all = st.checkbox("東証プライム全銘柄を対象にする（日本株、約1,600銘柄・完了まで数分かかります）")

    with col2:
        if use_jp_prime_all:
            jp_prime = get_jp_prime_universe()
            universe = dict(jp_prime)
            if market == "両方":
                universe.update(get_universe("米国株"))
            selected = list(universe.keys())
            st.caption(f"{len(selected)}銘柄すべてをスクリーニング対象にします（個別選択はできません）。")
            if len(selected) > 300:
                st.info("対象銘柄数が多いため、完了まで数分かかる場合があります。")
        else:
            universe = get_universe(market)
            default_codes = list(universe.keys())
            selected = st.multiselect(
                "スクリーニング対象銘柄（デフォルトは主要銘柄。増減できます）",
                options=default_codes,
                default=default_codes,
            )

    # ---- 入力欄（対象の銘柄・追加の銘柄・株価の範囲・配当の列）----
    extra = st.text_input("追加で調べたい銘柄（カンマ区切り、例: 9984,MSFT）", value="")
    extra_tickers = [normalize_ticker(t) for t in extra.split(",") if t.strip()]

    price_col1, price_col2 = st.columns(2)
    with price_col1:
        min_price = st.number_input("最低株価フィルター（これ未満は除外）", min_value=0.0, value=0.0, step=100.0)
    with price_col2:
        max_price = st.number_input("最高株価フィルター（これ超は除外、0で無効）", min_value=0.0, value=0.0, step=100.0)

    include_div = st.checkbox(
        "配当の情報も表示する（直近1年の配当・利回り・次回の権利付最終日。銘柄ごとに取得するので時間が少し延びます）",
        value=False,
        key="screening_include_div",
    )
    run = st.button("スクリーニングを実行", type="primary")

    # ---- 実行: 結果は session_state に入れて、ほかの操作で画面が描き直されても残す ----
    if run:
        all_tickers = list(dict.fromkeys(selected + extra_tickers))  # 重複を除く（順番は保つ）
        if not all_tickers:
            st.warning("対象銘柄を1つ以上選択してください。")
        else:
            horizon = st.session_state.get("ml_horizon", 5)
            threshold = st.session_state.get("ml_threshold", 2.0) / 100
            weight_technical = st.session_state.get("weight_technical", 50) / 100

            progress = st.progress(0.0)
            status = st.empty()

            def on_progress(i, total, ticker):
                # screener から1銘柄終わるごとに呼ばれ、進み具合のバーと文字を更新する
                progress.progress(i / total)
                status.text(f"分析中 ({i}/{total}): {ticker}")

            st.session_state["screening_result"] = screener.run_screening(
                all_tickers,
                name_map=universe,
                period="1y",
                horizon=horizon,
                up_threshold=threshold,
                weight_technical=weight_technical,
                min_price=min_price,
                max_price=max_price if max_price > 0 else None,
                progress_callback=on_progress,
                include_dividends=include_div,
            )

            progress.empty()
            status.empty()

    result = st.session_state.get("screening_result")
    if result is None:
        return

    if result.empty:
        st.warning("条件に合う銘柄が見つかりませんでした。")
        return

    st.success(f"{len(result)}銘柄を分析しました。総合スコア順に表示しています。")

    # ---- 結果: 上位5銘柄のカード → 全体の表 → CSV のダウンロード ----
    top = result.head(5)
    st.markdown("##### 上位ピック")
    cols = st.columns(min(5, len(top)))
    for i, (_, row) in enumerate(top.iterrows()):
        with cols[i % 5]:
            accent = theme.sentiment_color(row["総合スコア"])
            st.markdown(
                theme.metric_card_html(
                    row["銘柄名"] or row["銘柄コード"],
                    f"{row['株価']:,.1f}",
                    f"総合{row['総合スコア']:+.0f}点 / AI {row['AI上昇確率%']}%",
                    accent=accent,
                ),
                unsafe_allow_html=True,
            )
            st.markdown(
                theme.signal_badge_html(row["総合判定"], accent, size=".8rem"),
                unsafe_allow_html=True,
            )

    st.write("")
    st.markdown("##### ランキング全体")
    # 総合スコアの欄だけ、マイナス=赤〜プラス=青の背景色をつける
    st.dataframe(
        result.style.background_gradient(subset=["総合スコア"], cmap=theme.diverging_cmap(), vmin=-100, vmax=100),
        width="stretch",
        height=560,
    )

    csv = result.to_csv(index=False).encode("utf-8-sig")  # Excel で開いても文字化けしないように BOM をつける
    st.download_button("CSVをダウンロード", data=csv, file_name="screening_result.csv", mime="text/csv")
