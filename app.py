"""株チャート予測アプリ（起動するファイル）

- 個別銘柄のチャート表示とテクニカル+AIによる売買タイミング予測
- 複数銘柄を横断してスコアリングする銘柄スクリーニング（ピック機能）

投資助言ではありません。参考情報としてご利用ください。

起動: streamlit run app.py

このファイルは、画面全体の設定（ログ・ページ設定・サイドバー）と、8つのタブを並べることだけを受け持つ。
  - 各タブの画面: ui/〇〇_tab.py（タブごとに1ファイル。チャートは ui/chart.py、共通の部品は ui/common.py）
  - 計算・データの取得: src/（画面に依存しないので、毎朝の自動実行や検証のスクリプトからも使う）

色はすべて src/theme.py のトークンを使う（プラス=青 theme.UP、マイナス=赤 theme.DOWN）。
"""

from __future__ import annotations

import logging

import streamlit as st

from src import theme
from ui.favorites_tab import render_favorites_tab
from ui.help_tab import render_help_tab
from ui.ipo_tab import render_ipo_tab
from ui.market_tab import render_market_tab
from ui.portfolio_tab import render_portfolio_tab
from ui.screening_tab import render_screening_tab
from ui.single_ticker_tab import render_single_ticker_tab
from ui.tracking_tab import render_tracking_tab

# 取得や計算に失敗したときの記録（src/ と ui/ の各モジュールが logging で残す）の出し方。
# 記録は streamlit run を動かした端末に、時刻・重さ・どのモジュールかを添えて出る
logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# Streamlit の決まりで、ほかの st.〇〇 より先に呼ぶ必要がある
st.set_page_config(page_title="株チャート予測アプリ", page_icon="📈", layout="wide")


def render_hero():
    """画面のいちばん上の見出し（アプリ名と「投資助言ではありません」の表示）。"""
    st.markdown(
        f"""
        <div class="app-hero">
            <div>
                <h1>📈 株チャート予測アプリ</h1>
                <div class="subtitle">TECHNICAL ANALYSIS × AI PREDICTION — 日本株・米国株</div>
            </div>
            <div class="compliance-badge">Not Investment Advice / 投資助言ではありません</div>
        </div>
        {theme.section_divider_html()}
        """,
        unsafe_allow_html=True,
    )


def main():
    """画面全体を組み立てる。サイドバーの設定と、8つのタブを作り、それぞれのタブの関数を呼ぶ。"""
    st.markdown(theme.global_css(), unsafe_allow_html=True)
    render_hero()

    # サイドバーの値は key で session_state に入り、各タブは st.session_state.get("ml_horizon") などで読む
    with st.sidebar:
        st.header("設定")
        st.slider("予測期間（営業日先）", min_value=1, max_value=20, value=5, key="ml_horizon")
        st.slider("上昇判定の閾値（%）", min_value=0.5, max_value=10.0, value=2.0, step=0.5, key="ml_threshold")
        st.slider(
            "テクニカル重視 ⇔ AI重視",
            min_value=0,
            max_value=100,
            value=50,
            key="weight_technical",
            help="総合スコアにおけるテクニカル分析の比重(%)。残りはAI予測の比重です。",
        )
        st.caption("キャッシュ: 株価データは30分、企業情報は60分保持されます。")

    # Streamlit は全タブの中身を毎回すべて実行する（表示していないタブも）。重い処理はキャッシュかボタンの後に置く
    tab1, tab_market, tab2, tab3, tab4, tab_ipo, tab5, tab6 = st.tabs(
        [
            "個別銘柄分析",
            "市場の状況",
            "お気に入り",
            "保有銘柄（売却スコア）",
            "銘柄スクリーニング（ピック）",
            "IPO（新規上場）",
            "精度トラッキング",
            "使い方・免責事項",
        ]
    )
    with tab1:
        render_single_ticker_tab()
    with tab_market:
        render_market_tab()
    with tab2:
        render_favorites_tab()
    with tab3:
        render_portfolio_tab()
    with tab4:
        render_screening_tab()
    with tab_ipo:
        render_ipo_tab()
    with tab5:
        render_tracking_tab()
    with tab6:
        render_help_tab()


if __name__ == "__main__":
    main()
