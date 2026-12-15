"""「精度トラッキング」タブ。毎日の予測の答え合わせの結果（的中率とその推移、記録の一覧）。"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src import favorites, portfolio, price_level_tracking, theme
from src.tracking import (
    FAVORITES_PREDICTIONS_LOG,
    FAVORITES_SUMMARY_LOG,
    PREDICTIONS_LOG,
    SUMMARY_LOG,
    evaluate_pending_predictions,
    log_today_predictions,
    update_accuracy_summary,
)

# ---- 精度トラッキング ----
# 予測ログの列名（英語）を、画面の表に出す日本語に直す対応表
TRACKING_COLUMN_LABELS_JA = {
    "log_date": "記録日",
    "ticker": "銘柄コード",
    "name": "銘柄名",
    "market": "市場",
    "price_at_prediction": "記録時株価",
    "price_at_log": "記録時株価",
    "horizon_days": "予測期間(営業日)",
    "threshold_pct": "閾値(%)",
    "technical_score": "テクニカルスコア",
    "technical_label": "テクニカル判定",
    "ai_probability_up": "AI上昇確率",
    "target_date": "判定期日",
    "evaluated": "判定状況",
    "actual_price": "実際の株価",
    "actual_return_pct": "実際の騰落率(%)",
    "technical_correct": "テクニカル的中",
    "ai_correct": "AI的中",
    "holding_id": "保有ID",
    "shares": "保有株数",
    "profit_pct_at_log": "記録時含み損益(%)",
    "combined_score": "総合スコア",
    "sell_score": "売却スコア",
    "sell_label": "売却判定",
    "sell_call_correct": "売却判定的中",
    "stop_loss_price": "損切りライン",
    "buy_reached": "買い目安到達",
    "buy_reached_date": "買い目安到達日",
    "sell_reached_after_buy": "買い後の売り目安到達",
    "outcome": "結果",
    "trade_return_pct": "トレードリターン(%)",
}

# buy_price/sell_price は保有銘柄ログ（取得単価）と売買価格ログ（買い目安・売り目安）で意味が異なる
SELL_LOG_COLUMN_LABELS_JA = {**TRACKING_COLUMN_LABELS_JA, "buy_price": "取得単価"}
PRICE_LEVEL_COLUMN_LABELS_JA = {
    **TRACKING_COLUMN_LABELS_JA,
    "buy_price": "買い目安",
    "sell_price": "売り目安",
}


def _hit_rate_card(latest: pd.Series, kind: str, label: str, accent: str) -> str:
    """的中率カード。毎回同じ答えを言うだけの基準とAUCを添え、的中率だけで良し悪しを判断しないようにする。"""
    hit = latest.get(f"{kind}_hit_rate_all_pct")
    val = f"{hit:.1f}%" if pd.notna(hit) else "―"
    base = latest.get(f"{kind}_baseline_all_pct")
    auc = latest.get(f"{kind}_auc_all")
    parts = []
    if pd.notna(base):
        parts.append(f"基準 {base:.1f}%（差 {hit - base:+.1f}pt）" if pd.notna(hit) else f"基準 {base:.1f}%")
    if pd.notna(auc):
        parts.append(f"AUC {auc:.3f}")
    return theme.metric_card_html(label, val, sub=" / ".join(parts), accent=accent)


ACCURACY_CAPTION = (
    "基準 = 毎回同じ答え（多い方）を言い続けた場合の的中率。的中率が基準を下回るなら、予測しない方がよく当たっています。"
    "AUC = スコアの高い順に並べたとき実際に上がった銘柄が上に来る度合いで、0.5は当てずっぽう、"
    "株の短期予測では0.53〜0.55でも意味のある水準です。"
    "テクニカルは「0%より上がるか」、AIは「閾値以上上がるか」で判定しているため、的中率どうしではなく基準との差とAUCで比べてください。"
)


def render_tracking_tab():
    """「精度トラッキング」タブ。毎日記録した予測の答え合わせの結果（的中率の推移など）を表示する。"""
    st.subheader("AI予測精度のトラッキング")
    st.caption(
        "毎日の予測（テクニカルスコア・AI上昇確率）を記録し、予測期間が経過した後に実際の値動きと"
        "答え合わせすることで、的中率の推移を可視化します。"
    )

    # 毎朝の自動実行（scripts/daily_tracking.py）と同じ処理を、手動で行うボタン。
    # 順番は「過去の分の答え合わせ → 本日分の記録 → 集計の更新」。これを4種類の記録それぞれで行う。
    if st.button("今すぐ記録・答え合わせを実行", type="primary"):
        # 予測期間・閾値は、サイドバーの設定（session_state）を使う。まだ開いていなければ既定値
        horizon = st.session_state.get("ml_horizon", 5)
        threshold = st.session_state.get("ml_threshold", 2.0) / 100
        weight_technical = st.session_state.get("weight_technical", 50) / 100
        with st.spinner("過去の予測を答え合わせし、本日分を記録しています..."):
            n_evaluated = evaluate_pending_predictions()
            n_logged = log_today_predictions(horizon=horizon, threshold=threshold)
            update_accuracy_summary()

            n_sell_evaluated = portfolio.evaluate_pending_sell_scores()
            n_sell_logged = portfolio.log_today_sell_scores(
                horizon=horizon, threshold=threshold, weight_technical=weight_technical
            )
            portfolio.update_sell_score_accuracy_summary()

            # お気に入りが1件もなければ、お気に入りと売買価格の記録はしない
            fav_map = favorites.get_favorites_map()
            n_fav_evaluated = n_fav_logged = 0
            n_pl_evaluated = n_pl_logged = 0
            if fav_map:
                n_fav_evaluated = evaluate_pending_predictions(log_path=FAVORITES_PREDICTIONS_LOG)
                n_fav_logged = log_today_predictions(
                    tickers=list(fav_map.keys()),
                    horizon=horizon,
                    threshold=threshold,
                    universe=fav_map,
                    log_path=FAVORITES_PREDICTIONS_LOG,
                )
                update_accuracy_summary(log_path=FAVORITES_PREDICTIONS_LOG, summary_path=FAVORITES_SUMMARY_LOG)

                n_pl_evaluated = price_level_tracking.evaluate_pending_price_levels()
                n_pl_logged = price_level_tracking.log_today_price_levels(
                    tickers=list(fav_map.keys()), universe=fav_map
                )
                price_level_tracking.update_price_level_accuracy_summary()
        st.success(
            f"スクリーニング予測 — 答え合わせ: {n_evaluated}件 / 本日の新規記録: {n_logged}件\n\n"
            f"保有銘柄の売却スコア — 答え合わせ: {n_sell_evaluated}件 / 本日の新規記録: {n_sell_logged}件\n\n"
            f"お気に入り銘柄 — 答え合わせ: {n_fav_evaluated}件 / 本日の新規記録: {n_fav_logged}件\n\n"
            f"買い目安・売り目安 — 答え合わせ: {n_pl_evaluated}件 / 本日の新規記録: {n_pl_logged}件"
        )

    # 4種類の記録は、それぞれ別の関数で表示する。
    # 1つの記録がまだなくても（例: 保有銘柄を登録していない）、ほかの記録は表示されるようにするため
    _render_screening_accuracy()
    _render_sell_score_accuracy()
    _render_favorites_accuracy()
    _render_price_level_accuracy()


# st.line_chart の color は、Streamlit の型ヒントが「色の型を並べた union の list」なので、
# list[str] を渡すと mypy が list の型の違い（invariance）として指摘する。動きには問題がないので、その指摘だけを外す


def _render_screening_accuracy() -> None:
    """1. スクリーニング予測（主要銘柄）の的中率。"""
    if not SUMMARY_LOG.exists():
        st.info(
            "まだ記録がありません。上のボタンで記録を開始するか、"
            "`python scripts/daily_tracking.py` を毎日実行してください（タスクスケジューラでの自動化も可能です）。"
        )
        return

    # 集計ファイルの最後の行 = 最新の値
    summary = pd.read_csv(SUMMARY_LOG, parse_dates=["date"])
    if summary.empty:
        st.info("記録がまだ蓄積されていません。")
        return

    # 3枚のカード: 答え合わせが済んだ件数 / テクニカルの的中率 / AI の的中率
    latest = summary.iloc[-1]
    m1, m2, m3 = st.columns(3)
    with m1:
        st.markdown(
            theme.metric_card_html("累計評価件数", f"{int(latest['cumulative_evaluated'])}件"),
            unsafe_allow_html=True,
        )
    with m2:
        st.markdown(
            _hit_rate_card(latest, "technical", "テクニカル的中率（全期間）", theme.TEAL),
            unsafe_allow_html=True,
        )
    with m3:
        st.markdown(
            _hit_rate_card(latest, "ai", "AI的中率（全期間）", theme.GOLD),
            unsafe_allow_html=True,
        )
    st.caption(ACCURACY_CAPTION)

    st.write("")
    st.markdown("##### 的中率の推移")
    # 全期間と直近30日を並べる（直近30日が全期間から離れていれば、最近の当たり方が変わったと分かる）
    chart_df = summary.set_index("date")[
        [
            "technical_hit_rate_all_pct",
            "technical_hit_rate_30d_pct",
            "ai_hit_rate_all_pct",
            "ai_hit_rate_30d_pct",
        ]
    ].rename(
        columns={
            "technical_hit_rate_all_pct": "テクニカル(全期間)",
            "technical_hit_rate_30d_pct": "テクニカル(直近30日)",
            "ai_hit_rate_all_pct": "AI(全期間)",
            "ai_hit_rate_30d_pct": "AI(直近30日)",
        }
    )
    st.line_chart(chart_df, color=theme.CHART_CATEGORICAL[:4])  # type: ignore[arg-type]  # 色は値動きの意味を持たない系列用の並び

    if PREDICTIONS_LOG.exists():
        st.markdown("##### 直近の予測ログ")
        log = pd.read_csv(PREDICTIONS_LOG, parse_dates=["log_date", "target_date"])
        # 新しい順に50件だけ出す（ログ全体は数千行になるため）
        show = log.sort_values("log_date", ascending=False).head(50).copy()
        show["evaluated"] = show["evaluated"].map({1: "済", 0: "判定待ち"})
        show = show.rename(columns=TRACKING_COLUMN_LABELS_JA)
        st.dataframe(show, width="stretch", height=400)


def _render_sell_score_accuracy() -> None:
    """2. 保有銘柄の売却スコアの的中率。"""
    st.write("")
    st.divider()
    st.markdown("##### 保有銘柄: 売却スコアの的中率")
    st.caption(
        "保有銘柄タブで「本日の売却スコアを記録する」を押すと、その時点の売却スコアが記録されます。"
        "予測期間の経過後、「売却検討（50点以上）」と判定した銘柄はその後値下がりしていれば的中、"
        "「保有継続（50点未満）」と判定した銘柄はその後値上がりしていれば的中、として集計します。"
    )

    if not portfolio.SELL_SCORE_SUMMARY.exists():
        st.info(
            "まだ記録がありません。「保有銘柄」タブで売却スコアを記録するか、"
            "`python scripts/daily_tracking.py` を毎日実行してください。"
        )
        return

    sell_summary = pd.read_csv(portfolio.SELL_SCORE_SUMMARY, parse_dates=["date"])
    if sell_summary.empty:
        st.info("記録がまだ蓄積されていません。")
        return

    # 3枚のカード: 件数 / 的中率（全期間） / 的中率（直近30日）。まだ答え合わせが済んでいない間は「―」
    sell_latest = sell_summary.iloc[-1]
    sm1, sm2, sm3 = st.columns(3)
    with sm1:
        st.markdown(
            theme.metric_card_html("累計評価件数", f"{int(sell_latest['cumulative_evaluated'])}件"),
            unsafe_allow_html=True,
        )
    with sm2:
        val = (
            f"{sell_latest['sell_score_hit_rate_all_pct']:.1f}%"
            if pd.notna(sell_latest["sell_score_hit_rate_all_pct"])
            else "―"
        )
        st.markdown(
            theme.metric_card_html("売却スコア的中率（全期間）", val, accent=theme.GOLD),
            unsafe_allow_html=True,
        )
    with sm3:
        val = (
            f"{sell_latest['sell_score_hit_rate_30d_pct']:.1f}%"
            if pd.notna(sell_latest["sell_score_hit_rate_30d_pct"])
            else "―"
        )
        st.markdown(
            theme.metric_card_html("売却スコア的中率（直近30日）", val, accent=theme.TEAL),
            unsafe_allow_html=True,
        )

    st.write("")
    sell_chart_df = sell_summary.set_index("date")[
        ["sell_score_hit_rate_all_pct", "sell_score_hit_rate_30d_pct"]
    ].rename(
        columns={
            "sell_score_hit_rate_all_pct": "売却スコア(全期間)",
            "sell_score_hit_rate_30d_pct": "売却スコア(直近30日)",
        }
    )
    st.line_chart(sell_chart_df, color=theme.CHART_CATEGORICAL[:2])  # type: ignore[arg-type]

    # 記録そのもの（銘柄ごとの行）は、新しい順に50件だけ出す
    if portfolio.SELL_SCORE_LOG.exists():
        st.markdown("##### 直近の売却スコアログ")
        sell_log = pd.read_csv(portfolio.SELL_SCORE_LOG, parse_dates=["log_date", "target_date"])
        sell_show = sell_log.sort_values("log_date", ascending=False).head(50).copy()
        sell_show["evaluated"] = sell_show["evaluated"].map({1: "済", 0: "判定待ち"})
        sell_show = sell_show.rename(columns=SELL_LOG_COLUMN_LABELS_JA)
        st.dataframe(sell_show, width="stretch", height=400)


def _render_favorites_accuracy() -> None:
    """3. お気に入り銘柄の予測の的中率（1. と同じ形の記録を、別のファイルに持っている）。"""
    st.write("")
    st.divider()
    st.markdown("##### お気に入り銘柄の的中率")
    st.caption(
        "「お気に入り」タブで「本日の予測を記録する」を押すと、その時点のテクニカルスコア・"
        "AI上昇確率が記録されます。予測期間の経過後、実際の値動きと答え合わせされます。"
    )

    if not FAVORITES_SUMMARY_LOG.exists():
        st.info(
            "まだ記録がありません。「お気に入り」タブで予測を記録するか、"
            "`python scripts/daily_tracking.py` を毎日実行してください。"
        )
        return

    fav_summary = pd.read_csv(FAVORITES_SUMMARY_LOG, parse_dates=["date"])
    if fav_summary.empty:
        st.info("記録がまだ蓄積されていません。")
        return

    # 主要銘柄（1.）と同じ3枚のカードと推移のグラフ。読むファイルだけが違う
    fav_latest = fav_summary.iloc[-1]
    fm1, fm2, fm3 = st.columns(3)
    with fm1:
        st.markdown(
            theme.metric_card_html("累計評価件数", f"{int(fav_latest['cumulative_evaluated'])}件"),
            unsafe_allow_html=True,
        )
    with fm2:
        st.markdown(
            _hit_rate_card(fav_latest, "technical", "テクニカル的中率（全期間）", theme.TEAL),
            unsafe_allow_html=True,
        )
    with fm3:
        st.markdown(
            _hit_rate_card(fav_latest, "ai", "AI的中率（全期間）", theme.GOLD),
            unsafe_allow_html=True,
        )
    st.caption(ACCURACY_CAPTION)

    st.write("")
    fav_chart_df = fav_summary.set_index("date")[
        [
            "technical_hit_rate_all_pct",
            "technical_hit_rate_30d_pct",
            "ai_hit_rate_all_pct",
            "ai_hit_rate_30d_pct",
        ]
    ].rename(
        columns={
            "technical_hit_rate_all_pct": "テクニカル(全期間)",
            "technical_hit_rate_30d_pct": "テクニカル(直近30日)",
            "ai_hit_rate_all_pct": "AI(全期間)",
            "ai_hit_rate_30d_pct": "AI(直近30日)",
        }
    )
    st.line_chart(fav_chart_df, color=theme.CHART_CATEGORICAL[:4])  # type: ignore[arg-type]

    if FAVORITES_PREDICTIONS_LOG.exists():
        st.markdown("##### 直近のお気に入り予測ログ")
        fav_log = pd.read_csv(FAVORITES_PREDICTIONS_LOG, parse_dates=["log_date", "target_date"])
        fav_show = fav_log.sort_values("log_date", ascending=False).head(50).copy()
        fav_show["evaluated"] = fav_show["evaluated"].map({1: "済", 0: "判定待ち"})
        fav_show = fav_show.rename(columns=TRACKING_COLUMN_LABELS_JA)
        st.dataframe(fav_show, width="stretch", height=400)


def _render_price_level_accuracy() -> None:
    """4. 買い目安・売り目安の答え合わせ（price_level_tracking.py）。"""
    # 「買い目安まで下がって買えたか」と「買えた後に利益確定と損切りのどちらに先に届いたか」の2段で見る
    st.write("")
    st.divider()
    st.markdown("##### 買い目安・売り目安の的中率")
    st.caption(
        "「お気に入り」タブで「本日の売買価格を記録する」を押すと、その時点の買い目安・"
        "利益確定目安・損切りラインが記録されます。記録から約1ヶ月（20営業日）後、"
        "実際にその期間内の値動き（日足の高値・安値）が各水準に到達したかどうかで答え合わせします。"
    )

    if not price_level_tracking.PRICE_LEVEL_SUMMARY.exists():
        st.info(
            "まだ記録がありません。「お気に入り」タブで売買価格を記録するか、"
            "`python scripts/daily_tracking.py` を毎日実行してください。"
        )
        return

    pl_summary = pd.read_csv(price_level_tracking.PRICE_LEVEL_SUMMARY, parse_dates=["date"])
    if pl_summary.empty:
        st.info("記録がまだ蓄積されていません。")
        return

    # 4枚のカード: 件数 / 買い目安まで下がった割合 / 買えた後に利益確定が先に来た割合 / 買えた後の平均の損益
    pl_latest = pl_summary.iloc[-1]
    pm1, pm2, pm3, pm4 = st.columns(4)
    with pm1:
        st.markdown(
            theme.metric_card_html("累計評価件数", f"{int(pl_latest['cumulative_evaluated'])}件"),
            unsafe_allow_html=True,
        )
    with pm2:
        val = f"{pl_latest['buy_hit_rate_all_pct']:.1f}%" if pd.notna(pl_latest["buy_hit_rate_all_pct"]) else "―"
        st.markdown(
            theme.metric_card_html("買い目安 到達率（全期間）", val, accent=theme.TEAL),
            unsafe_allow_html=True,
        )
    with pm3:
        val = f"{pl_latest['sell_win_rate_all_pct']:.1f}%" if pd.notna(pl_latest["sell_win_rate_all_pct"]) else "―"
        st.markdown(
            theme.metric_card_html("利益確定 勝率（買えた場合）", val, accent=theme.GOLD),
            unsafe_allow_html=True,
        )
    with pm4:
        val = (
            f"{pl_latest['avg_trade_return_all_pct']:+.2f}%" if pd.notna(pl_latest["avg_trade_return_all_pct"]) else "―"
        )
        # 平均リターンがプラスなら青、0以下・未計算なら赤（色の決まりは theme.py）
        accent = (
            theme.UP
            if pd.notna(pl_latest["avg_trade_return_all_pct"]) and pl_latest["avg_trade_return_all_pct"] > 0
            else theme.DOWN
        )
        st.markdown(
            theme.metric_card_html("平均トレードリターン（買えた場合）", val, accent=accent),
            unsafe_allow_html=True,
        )

    st.write("")
    pl_chart_df = pl_summary.set_index("date")[
        ["buy_hit_rate_all_pct", "buy_hit_rate_30d_pct", "sell_win_rate_all_pct", "sell_win_rate_30d_pct"]
    ].rename(
        columns={
            "buy_hit_rate_all_pct": "買い目安到達率(全期間)",
            "buy_hit_rate_30d_pct": "買い目安到達率(直近30日)",
            "sell_win_rate_all_pct": "利益確定勝率(全期間)",
            "sell_win_rate_30d_pct": "利益確定勝率(直近30日)",
        }
    )
    st.line_chart(pl_chart_df, color=theme.CHART_CATEGORICAL[:4])  # type: ignore[arg-type]

    if price_level_tracking.PRICE_LEVEL_LOG.exists():
        st.markdown("##### 直近の売買価格ログ")
        pl_log = pd.read_csv(price_level_tracking.PRICE_LEVEL_LOG, parse_dates=["log_date", "target_date"])
        pl_show = pl_log.sort_values("log_date", ascending=False).head(50).copy()
        pl_show["evaluated"] = pl_show["evaluated"].map({1: "済", 0: "判定待ち"})
        pl_show = pl_show.rename(columns=PRICE_LEVEL_COLUMN_LABELS_JA)
        st.dataframe(pl_show, width="stretch", height=400)
