"""個別銘柄分析タブの、チャートの下に並ぶ欄（配当・決算、市場との比較、アナリスト・企業データ、信用残、米国株の需給）。"""

from __future__ import annotations

import datetime as dt

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import company_data, margin_jp, market_calendar, market_context, theme
from src import events as corp_events
from ui.common import days_until, fmt_price


def render_corporate_events(
    ticker: str,
    prices: pd.DataFrame,
    earnings: pd.DataFrame,
    dividends: pd.DataFrame,
    upcoming: corp_events.UpcomingEvents,
) -> None:
    """配当・決算の予定と、過去の決算・権利落ち日の前後の値動き。"""
    st.markdown("##### 配当・決算")

    # 上段: 4枚のカード（次回決算 / 次回の権利付最終日 / 直近1年の配当 / 決算での値動きの大きさ）
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        if upcoming.next_earnings is not None:
            val = upcoming.next_earnings.strftime("%Y-%m-%d")
            sub = f"{days_until(upcoming.next_earnings, upcoming.market_today)}（予定。現地の日付）"
            if upcoming.next_earnings_alt is not None:
                sub += f" 別の情報源では {upcoming.next_earnings_alt:%m/%d}"
        else:
            val, sub = "―", "予定を取得できませんでした"
        st.markdown(theme.metric_card_html("次回決算", val, sub, accent=theme.GOLD), unsafe_allow_html=True)
    with c2:
        if upcoming.next_last_with_right is not None:
            val = upcoming.next_last_with_right.strftime("%Y-%m-%d")
            holiday_note = "" if ticker.upper().endswith(".T") else "。祝日は考えない目安"
            sub = (
                f"{days_until(upcoming.next_last_with_right, upcoming.market_today)}"
                f"（権利落ち日 {upcoming.next_ex_date:%Y-%m-%d}・予定{holiday_note}）"
            )
        else:
            val, sub = "―", "予定を取得できませんでした"
        st.markdown(theme.metric_card_html("次回の権利付最終日", val, sub, accent=theme.TEAL), unsafe_allow_html=True)
    with c3:
        if upcoming.annual_dividend is not None:
            val = f"{upcoming.annual_dividend:,.2f}"
            sub = f"配当利回り {upcoming.dividend_yield_pct:.2f}%（現在値で計算）"
        else:
            val, sub = "―", "直近1年の配当なし"
        st.markdown(theme.metric_card_html("直近1年の1株配当", val, sub, accent=theme.TEAL), unsafe_allow_html=True)
    with c4:
        # 過去の決算での値動き（絶対値の中央値）と、普段の同じ日数の値動きを並べて、決算でどれだけ動きやすいかを見せる
        window = corp_events.reaction_window_days(ticker)
        moves = earnings["決算での値動き%"].dropna() if not earnings.empty else pd.Series(dtype=float)
        typical = corp_events.typical_move_pct(prices, window)
        if len(moves) and typical is not None:
            val = f"{moves.abs().median():.2f}%"
            usual = "普段の1日" if window == 1 else f"普段の{window}日間"
            sub = f"{usual} {typical:.2f}%（過去{len(moves)}回の中央値）"
        else:
            val, sub = "―", "過去の決算データなし"
        label = "決算での値動きの大きさ" + ("（2日間・推定）" if window == 2 else "")
        st.markdown(theme.metric_card_html(label, val, sub, accent=theme.GOLD), unsafe_allow_html=True)

    # 下段: 過去の決算・配当の一覧（タブで切り替え）
    tab_e, tab_d = st.tabs(["過去の決算", "過去の配当"])
    days_col = f"{corp_events.POST_EARNINGS_DAYS}営業日の値動き%"
    with tab_e:
        if earnings.empty:
            st.info("決算データを取得できませんでした。")
        else:
            # 表の値はそのまま残し、表示の形（桁数・符号）だけを Styler で決める。値がない所は「―」
            st.dataframe(
                earnings.style.format(
                    {
                        "EPS予想": "{:,.2f}",
                        "EPS実績": "{:,.2f}",
                        "サプライズ%": "{:+.1f}",
                        "決算での値動き%": "{:+.2f}",
                        days_col: "{:+.2f}",
                    },
                    na_rep="―",
                ),
                width="stretch",
                hide_index=True,
            )
            st.caption(
                "サプライズ% = EPS実績が市場予想をどれだけ上回ったか。値動きは「値動きを見た期間」の"
                "最初の日の終値からの変化（未調整の終値）。"
                "米国株: 発表日時は現地時刻で、取引終了（16:00）以降の発表は翌営業日の1日分を見ています。"
                "日本株: Yahoo Financeの発表時刻の多くが仮の値で、取引時間中か終了後かを決められないため、"
                "発表日とその翌営業日の2日分を見ています（推定）。発表日・予想もYahoo Financeのデータで、"
                "実際とずれることがあります。"
            )
    with tab_d:
        if dividends.empty:
            st.info("配当の記録がありません（無配、またはデータを取得できませんでした）。")
        else:
            st.dataframe(
                dividends.style.format(
                    {
                        "1株配当": "{:,.2f}",
                        "配当利回り%": "{:.2f}",
                        "権利落ち日の値動き%": "{:+.2f}",
                        "配当分を除いた値動き%": "{:+.2f}",
                    },
                    na_rep="―",
                ),
                width="stretch",
                hide_index=True,
            )
            st.caption(
                "権利付最終日の取引終了時に株を持っていれば配当の権利があります。権利落ち日は理論上、"
                "配当の分だけ株価が下がります。「配当分を除いた値動き」は、権利落ち日の値動きに配当利回りを"
                "足し戻したもの（プラスなら配当落ち以上に値を保った）。権利確定日（日本株）は権利付最終日に"
                "買った株の受渡日から求めた目安で、基準日が休日（例: 3/31が日曜）のときは実際の基準日と異なります。"
            )
    st.caption(
        "過去の決算・権利落ち日の値動きは件数が少なく、次回も同じように動くとは限りません。"
        "予定日はYahoo Financeの推定を含み、会社の発表で変わることがあります。"
    )


def render_market_comparison(ticker: str, prices: pd.DataFrame, long_prices: pd.DataFrame) -> None:
    """銘柄と市場全体の比較（相対的な推移、指標との連動）と、市場全体の近い予定。"""
    st.markdown("##### 市場との比較")
    closes = market_context.fetch_market_closes("2y")
    if closes.empty:
        st.info("市場の指標を取得できませんでした。")
        return
    bench = market_context.benchmark_for(ticker)
    bench_label = market_context.SERIES_BY_SYMBOL[bench].label
    # 左: 銘柄と比較対象の指数の推移（最初の日=100）、右: 市場の指標との週ごとの相関
    left, right = st.columns([3, 2])
    with left:
        rel = market_context.relative_performance(prices["Close"], closes[bench]) if bench in closes else pd.DataFrame()
        if rel.empty:
            st.info("比較対象の指数と重なる期間がありません。")
        else:
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=rel.index, y=rel["銘柄"], name=ticker, line=dict(color=theme.GOLD, width=1.8)))
            fig.add_trace(
                go.Scatter(x=rel.index, y=rel["比較対象"], name=bench_label, line=dict(color=theme.MUTED, width=1.4))
            )
            theme.apply_plotly_theme(fig, height=320)
            st.plotly_chart(fig, width="stretch")
            diff = rel["銘柄"].iloc[-1] - rel["比較対象"].iloc[-1]
            st.caption(
                f"表示期間の最初を100とした推移。期間中に{bench_label}を{abs(diff):.1f}ポイント"
                f"{'上回って' if diff >= 0 else '下回って'}います。"
            )
    with right:
        # 相関は表示期間ではなく長めの株価（long_prices）で計算する（週ごとなので、短いと週の数が足りない）
        sens = market_context.weekly_sensitivity(long_prices["Close"], closes, ticker)
        if sens.empty:
            st.info("連動を計算できるだけのデータがありません。")
        else:
            show = sens.head(6).copy()
            show["強さ"] = show["相関"].map(market_context.correlation_strength)
            show["相関"] = show["相関"].map(lambda v: f"{v:+.2f}")
            show["ベータ"] = show["ベータ"].map(lambda v: f"{v:.2f}" if pd.notna(v) else "")
            st.dataframe(show[["指標", "相関", "強さ", "ベータ"]], hide_index=True, width="stretch")
            st.caption(
                f"週ごとの値動きの相関（直近{int(sens['週数'].max())}週）。＋は同じ向き、−は逆向きに動きやすい。"
                "ベータは比較対象が1%動いたときの平均の動き。相関は一緒に動く度合いで、先回りして予測できることは意味しません。"
            )
    # 最後に、その銘柄の市場の30日以内の予定を1行で出す（FOMC は日本株にも影響するので両方に出す）
    market = "日本" if ticker.upper().endswith(".T") else "米国"
    today = dt.date.today()
    ev = market_calendar.market_events(today, today + dt.timedelta(days=30))
    if not ev.empty:
        ev = ev[(ev["市場"] == market) | (ev["予定"] == "FOMC")]
        if not ev.empty:
            st.caption(
                "市場全体の予定（30日以内）: "
                + "、".join(f"{d:%m/%d} {e}" for d, e in zip(ev["日付"], ev["予定"], strict=True))
                + "（詳しくは「市場の状況」タブ）"
            )


def render_company_data(ticker: str, prices: pd.DataFrame) -> None:
    """アナリストの見方・企業データと、日本株は信用残、米国株は空売り・役員の売買・ニュース。"""
    st.markdown("##### アナリスト・企業データ")
    with st.spinner("アナリスト・企業データを取得しています..."):
        a = company_data.fetch_analyst(ticker)
        f = company_data.fundamentals(ticker)
    last_price = float(prices["Close"].iloc[-1])

    # 4枚のカード: 目標株価 / アナリストの評価の人数 / 今期の予想EPS / PER・PBR・ROE
    c1, c2, c3, c4 = st.columns(4)
    # Yahoo Finance のデータは銘柄によって項目が欠けるので、どのカードも「なければ ― を出す」形にしてある
    with c1:
        tgt = a.get("target") or {}
        if tgt.get("mean"):
            gap = (tgt["mean"] / last_price - 1) * 100
            sub = f"現在値との差 {gap:+.1f}%（最高 {fmt_price(tgt['high'])} / 最低 {fmt_price(tgt['low'])}）"
            st.markdown(
                theme.metric_card_html("目標株価（平均）", fmt_price(tgt["mean"]), sub, accent=theme.GOLD),
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                theme.metric_card_html("目標株価（平均）", "―", "データなし", accent=theme.GOLD), unsafe_allow_html=True
            )
    with c2:
        # 今と3か月前の人数を並べ、アナリストの見方が強気・弱気のどちらに動いたかを見せる
        now = company_data.rating_counts(a.get("rec"))
        before = company_data.rating_counts(a.get("rec_3m"))
        if now:
            val = f"買い{now[0]} / 中立{now[1]} / 売り{now[2]}"
            sub = f"3か月前: 買い{before[0]} / 中立{before[1]} / 売り{before[2]}" if before else f"計{sum(now)}人"
            st.markdown(
                theme.metric_card_html("アナリストの評価（人数）", val, sub, accent=theme.GOLD, mono_value=False),
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                theme.metric_card_html("アナリストの評価（人数）", "―", "データなし", accent=theme.GOLD),
                unsafe_allow_html=True,
            )
    with c3:
        # "0y" は今期の予想。90日前の予想と比べた変化と、直近30日で予想を上げた・下げた人数を出す
        eps = (a.get("eps") or {}).get("0y") or {}
        rev = a.get("revisions") or {}
        if eps.get("current"):
            parts = []
            if eps.get("90daysAgo"):
                parts.append(f"90日前から {(eps['current'] / eps['90daysAgo'] - 1) * 100:+.1f}%")
            if rev:
                parts.append(f"直近30日の修正 上げ{rev['up30']}人・下げ{rev['down30']}人")
            st.markdown(
                theme.metric_card_html("今期の予想EPS", f"{eps['current']:,.2f}", " / ".join(parts), accent=theme.GOLD),
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                theme.metric_card_html("今期の予想EPS", "―", "データなし", accent=theme.GOLD), unsafe_allow_html=True
            )
    with c4:
        pe, pbr, roe = f.get("trailingPE"), f.get("priceToBook"), f.get("returnOnEquity")
        # 予想PERは Yahoo の forwardPE が予想EPSと合わない銘柄があるため、表示中の今期予想EPSから計算する
        eps0y = ((a.get("eps") or {}).get("0y") or {}).get("current")
        fpe = last_price / eps0y if eps0y and eps0y > 0 else None
        val = f"PER {pe:.1f}倍" if pe else "PER ―"
        sub = " / ".join(
            x
            for x in [
                f"予想PER {fpe:.1f}倍" if fpe else "",
                f"PBR {pbr:.2f}倍" if pbr else "",
                f"ROE {roe * 100:.1f}%" if roe else "",
            ]
            if x
        )
        st.markdown(
            theme.metric_card_html("割安さ・収益力", val, sub or "データなし", accent=theme.MUTED, mono_value=False),
            unsafe_allow_html=True,
        )
    sector = " / ".join(x for x in [f.get("sector"), f.get("industry")] if x)
    st.caption(
        (f"業種: {sector}。" if sector else "")
        + "Yahoo Finance に集まったアナリストの予想（目標株価は12か月先）。日本株は人数が少ないことがあります。"
        "PERは実績、予想PERは現在値 ÷ 今期の予想EPS（決算期末から決算発表までは、終わったばかりの期の予想を指します）。"
        "どれも今の値だけで、過去の推移は毎日の記録（精度トラッキング）で貯めています。"
    )

    # 需給のデータは日本と米国で取れるものが違うので、表示を分ける
    if ticker.upper().endswith(".T"):
        _render_margin(ticker, prices)
    else:
        _render_us_extras(ticker, f)


def _render_margin(ticker: str, prices: pd.DataFrame) -> None:
    """日本株の信用取引の残高（買い残・売り残・信用倍率）の推移を表示する。"""
    st.markdown("###### 信用取引の残高（JPX）")
    h = margin_jp.margin_history(ticker)
    if h.empty:
        st.info(
            "信用残の記録がありません（信用取引の対象外の銘柄か、まだ取り込んでいません。毎日の自動記録で取り込みます）。"
        )
        return
    last = h.iloc[-1]  # いちばん新しい日の信用残
    vol20 = float(prices["Volume"].tail(20).mean()) if "Volume" in prices else 0.0
    # 4枚のカード: 買い残 / 売り残 / 信用倍率 / 買い残が出来高の何日分か
    c1, c2, c3, c4 = st.columns(4)
    as_of = pd.Timestamp(last["as_of"])
    with c1:
        st.markdown(
            theme.metric_card_html(
                "信用買い残",
                f"{last['buy_shares']:,.0f}株",
                f"前日比 {last['buy_change']:+,.0f}株（{as_of:%m/%d}申込み分）",
                accent=theme.TEAL,
            ),
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            theme.metric_card_html(
                "信用売り残",
                f"{last['sell_shares']:,.0f}株",
                f"前日比 {last['sell_change']:+,.0f}株",
                accent=theme.TEAL,
            ),
            unsafe_allow_html=True,
        )
    with c3:
        ratio = last["margin_ratio"]
        st.markdown(
            theme.metric_card_html(
                "信用倍率",
                f"{ratio:.2f}倍" if pd.notna(ratio) else "―",
                "買い残 ÷ 売り残。高いほど将来の返済売りが控えている",
                accent=theme.TEAL,
            ),
            unsafe_allow_html=True,
        )
    with c4:
        days = last["buy_shares"] / vol20 if vol20 else None
        st.markdown(
            theme.metric_card_html(
                "買い残の日数",
                f"{days:.1f}日分" if days else "―",
                "買い残 ÷ 直近20日の平均出来高（目安）",
                accent=theme.TEAL,
            ),
            unsafe_allow_html=True,
        )
    if len(h) >= 2:  # 2日分以上たまったら推移のグラフを出す
        fig = go.Figure()
        fig.add_trace(
            go.Scatter(x=h["as_of"], y=h["buy_shares"], name="買い残", line=dict(color=theme.TEAL, width=1.6))
        )
        fig.add_trace(
            go.Scatter(x=h["as_of"], y=h["sell_shares"], name="売り残", line=dict(color=theme.GOLD, width=1.6))
        )
        theme.apply_plotly_theme(fig, height=240)
        st.plotly_chart(fig, width="stretch")
    st.caption(
        f"JPX「銘柄別信用取引残高」（前営業日の申込み分、毎日16時ごろ公表）。JPXは直近5日分しか公開していないため、"
        f"履歴は記録を始めた {h['as_of'].min():%Y-%m-%d} 分から貯まります（今 {len(h)}日分）。"
    )


def _render_us_extras(ticker: str, f: dict) -> None:
    """米国株の需給とニュース（発行済株式数の変化・役員の売買・格付け変更・空売り・ニュース）を表示する。"""
    st.markdown("###### 需給・ニュース（米国株）")
    with st.spinner("空売り・役員の売買・ニュースを取得しています..."):
        shares_chg = company_data.shares_outstanding_change_pct(ticker)
        ins = company_data.fetch_insider_trades(ticker)
        ratings = company_data.fetch_rating_changes(ticker)
        news = company_data.fetch_news(ticker)
    # 4枚のカード: 空売り比率 / 発行済株式数の変化 / 役員の売買 / 機関投資家の保有比率
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        sp = f.get("shortPercentOfFloat")
        if sp is not None:
            parts = []
            if f.get("shortRatio"):
                parts.append(f"買い戻しに{f['shortRatio']:.1f}日分")
            if f.get("sharesShort") and f.get("sharesShortPriorMonth"):
                parts.append(f"前月比 {(f['sharesShort'] / f['sharesShortPriorMonth'] - 1) * 100:+.1f}%")
            if f.get("dateShortInterest"):
                # 空売りの集計日は UNIX 時刻（秒）で入っている
                parts.append(f"{dt.datetime.fromtimestamp(f['dateShortInterest'], dt.UTC):%m/%d}時点")
            st.markdown(
                theme.metric_card_html(
                    "空売り比率（浮動株比）", f"{sp * 100:.2f}%", " / ".join(parts), accent=theme.TEAL
                ),
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                theme.metric_card_html("空売り比率（浮動株比）", "―", "データなし", accent=theme.TEAL),
                unsafe_allow_html=True,
            )
    with c2:
        st.markdown(
            theme.metric_card_html(
                "発行済株式数（4四半期前比）",
                f"{shares_chg:+.2f}%" if shares_chg is not None else "―",
                "減少は自社株買い、増加は増資・株式報酬など",
                accent=theme.TEAL,
            ),
            unsafe_allow_html=True,
        )
    with c3:
        if not ins.empty:
            # 直近6か月（182日）の届出だけを数える
            recent = ins[pd.to_datetime(ins["日付"]) >= pd.Timestamp(dt.date.today() - dt.timedelta(days=182))]
            nb, ns = int((recent["種類"] == "買い").sum()), int((recent["種類"] == "売り").sum())
            st.markdown(
                theme.metric_card_html(
                    "役員の売買（直近6か月）",
                    f"買い{nb}件 / 売り{ns}件",
                    "報酬の株を計画的に売ることが多く、売りだけで弱気とは限らない",
                    accent=theme.TEAL,
                    mono_value=False,
                ),
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                theme.metric_card_html("役員の売買（直近6か月）", "―", "データなし", accent=theme.TEAL),
                unsafe_allow_html=True,
            )
    with c4:
        inst, insider = f.get("heldPercentInstitutions"), f.get("heldPercentInsiders")
        st.markdown(
            theme.metric_card_html(
                "機関投資家の保有比率",
                f"{inst * 100:.1f}%" if inst is not None else "―",
                f"役員・大株主 {insider * 100:.1f}%" if insider is not None else "",
                accent=theme.TEAL,
            ),
            unsafe_allow_html=True,
        )
    # 詳しい一覧は、開いたときだけ見えるように折りたたむ
    with st.expander(f"格付け・目標株価の変更（直近{len(ratings)}件）"):
        if ratings.empty:
            st.write("データがありません。")
        else:
            st.dataframe(ratings, hide_index=True, width="stretch")
    with st.expander("役員の売買（直近）"):
        if ins.empty:
            st.write("データがありません。")
        else:
            st.dataframe(ins.head(30), hide_index=True, width="stretch")
            st.caption(
                "届出（Form 4）は取引から2営業日以内。「その他」は内容の記載がない届出です（株式報酬の権利確定や、納税のための差し引き分などが多いとみられます）。"
            )
    with st.expander(f"ニュース（{len(news)}件）"):
        if not news:
            st.write("ニュースを取得できませんでした。")
        for n in news:
            st.markdown(f"- {n['日時']}（日本時間）　[{n['見出し']}]({n['link']})　— {n['配信元']}")
