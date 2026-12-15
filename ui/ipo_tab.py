"""「IPO（新規上場）」タブ。これから上場する会社の判定と、過去の IPO の検証結果。"""

from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

from src import ipo, ipo_judge, theme
from ui.common import PROJECT_ROOT

# ---- IPO（新規上場） ----
IPO_HELP = (
    "判定は「吸収金額（公開価格×公募・売出・OAの株数。BBの前は仮条件の上限で計算）」「スタンダード市場かどうか」"
    "「浮動株の割合（売り出す株÷上場時の株）が4割を超えるか」の3つで出しています。"
    "吸収金額と市場区分は2022〜2024年のIPOで決め、2025年以降で確かめました（scripts/backtest_ipo.py）。"
    "浮動株の割合は、データを見る前に決めた10の候補から、まだ見ていなかった2017〜2021年のIPOで確かめて足しました（scripts/backtest_ipo_factors.py）。"
    "グロース市場の地合い・直近のIPOの初値・VCの売出は、2025年以降では向きがそろわなかったので参考の表示だけです。"
    "公募割れの割合と初値の目安は、当たった場合の値です（人気のIPOほど当たりにくい）。"
    "株価が取れないIPO（上場廃止など、2022年以降で16社）と、株価のデータが欠けている2社は検証に入っていません。"
    "名証だけに上場するIPOは株価が取れないので検証に入っておらず、判定は「（参考）」です。投資助言ではありません。"
)


def _verdict_color(verdict: str | None) -> str:
    """IPO の判定の色。"""
    # 申し込む=プラスの判断（青）、見送り=マイナスの判断（赤）、条件つき=中立。「（参考）」付きも同じ色
    v = str(verdict or "")
    if v.startswith(ipo_judge.VERDICT_APPLY):
        return theme.UP
    if v.startswith(ipo_judge.VERDICT_SKIP):
        return theme.DOWN
    return theme.NEUTRAL


def _verdict_css(v) -> str:
    """表の判定の列に色をつける CSS（判定の言葉でなければ色をつけない）。"""
    return f"color: {_verdict_color(v)};" if any(str(v).startswith(x) for x in ipo_judge.VERDICTS) else ""


def _verdict_label(verdict: str | None, validated: bool) -> str | None:
    """名証だけのIPOなど、過去の成績で確かめていない判定には「（参考）」を付ける。"""
    if verdict is None or (isinstance(verdict, float) and pd.isna(verdict)):
        return None
    return verdict if validated else f"{verdict}（参考）"


def _signed_color(v) -> str:
    """値の向きの色（プラス=青、マイナス=赤、0 や値なし=中立の色）。"""
    if v is None or pd.isna(v) or v == 0:
        return theme.NEUTRAL
    return theme.UP if v > 0 else theme.DOWN


def _signed_color_css(v) -> str:
    """表の数値に、プラス=青・マイナス=赤の色をつける CSS。"""
    if v is None or pd.isna(v) or v == 0:
        return ""
    return f"color: {_signed_color(v)};"


def _yen(v) -> str:
    """金額を「1,234円」の形にする。値がなければ「―」。"""
    return "―" if v is None or pd.isna(v) else f"{v:,.0f}円"


@st.cache_data(ttl=60 * 60, show_spinner=False)
def _ipo_growth_close() -> pd.Series:
    """IPO の判定に使う、グロース市場の指数の終値（1時間キャッシュする）。"""
    return ipo_judge.fetch_growth_close()


@st.cache_data(ttl=60 * 30, show_spinner=False)
def _ipo_table(mtime: float) -> pd.DataFrame:
    """保存してある IPO の一覧に、判断の材料と点数を足したもの（mtime はファイルが変わったら読み直すため）。"""
    raw = ipo.load_ipo_list()
    if raw.empty:
        return raw
    return ipo_judge.add_scores(ipo_judge.add_features(raw, _ipo_growth_close()))


@st.cache_data(ttl=60 * 60, show_spinner=False)
def _ipo_evidence(mtime: float, name: str) -> pd.DataFrame:
    """scripts/backtest_ipo.py が作った検証の結果（reports/ipo_validation_<name>.csv）。"""
    path = PROJECT_ROOT / "reports" / f"ipo_validation_{name}.csv"
    return pd.read_csv(path) if path.exists() else pd.DataFrame()


def _evidence_row(ev: pd.DataFrame, name: str, horizon: str = "120営業日後", col: str = "買い方") -> pd.Series | None:
    """検証の結果の表から、全期間・指定の買い方・指定の日の行を1つ取り出す。なければ None。"""
    if ev.empty:
        return None
    m = ev[(ev["期間"] == "全期間") & (ev[col] == name) & (ev["比べる日"] == horizon)]
    return m.iloc[0] if len(m) else None


def _render_ipo_detail(r: pd.Series, hist: pd.DataFrame, ev: pd.DataFrame, pairs: pd.DataFrame) -> None:
    """選んだ IPO の判定・申し込む価格・上場後の買値の目安。"""
    unit = int(r["unit"]) if pd.notna(r.get("unit")) else 100
    st.markdown(f"##### {theme.esc(r['name'])}（{r['code']}・{r['market']}）")
    stg = ipo_judge.stage(r)
    st.caption(
        f"段階: {stg} ／ 上場日 {r['listing_date']:%Y-%m-%d}"
        + (
            f" ／ BB期間 {r['bb_start']:%m/%d}〜{r['bb_end']:%m/%d}（予定）"
            if pd.notna(r.get("bb_start")) and pd.notna(r.get("bb_end"))
            else ""
        )
        + (f" ／ 主幹事 {r['lead_underwriter']}" if pd.notna(r.get("lead_underwriter")) else "")
        + (f" ／ {r['industry']}" if pd.notna(r.get("industry")) else "")
    )

    # 仮条件も公開価格もまだないときは、利用者が入れた想定発行価格で材料を計算し直して判定する
    row = r.copy()
    if pd.isna(row.get("kari_high")) and pd.isna(row.get("offer_price")):
        assumed = st.number_input(
            "想定発行価格（円）: 仮条件がまだ決まっていないので、分かれば入れてください（目論見書・ニュースに載ります）",
            min_value=0.0,
            value=0.0,
            step=10.0,
            key=f"ipo_assumed_{r['code']}",
        )
        if assumed > 0:
            one = pd.DataFrame([{**r.to_dict(), "assumed_price": assumed}])
            one = ipo_judge.add_features(one, _ipo_growth_close(), history=hist)
            row = one.iloc[0]
    # 点数（+2〜−4）と判定。validated=False は名証だけのIPOで、過去の成績で確かめていない
    res = ipo_judge.bb_score(row)
    if not res.validated:
        st.warning(
            "名証だけに上場するIPOです。名証だけの銘柄は株価が取れないため、名証のIPOでは判定を確かめていません。下の判定・初値の目安・買値の目安は、東証のIPOで確かめたルールをそのまま当てはめた参考です。上場後の株価も、このアプリでは表示できません。"
        )
    if res.score is None:
        st.info("仮条件（または想定発行価格）が分かると判定できます。")
        return
    # 同じ点数だった過去の IPO の成績（公募割れの割合、初値の上昇率の分布）。5社未満ならカードを出さない
    ref = ipo_judge.reference_stats(hist, res.score)
    price_bb = row["price_bb"]  # BB の時点で使う価格（公開価格 → 仮条件の上限 → 想定発行価格の順）

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown(
            theme.metric_card_html(
                "BBに申し込むか（判定）" if res.validated else "BBに申し込むか（参考）",
                _verdict_label(res.verdict, res.validated) or "―",  # 点数があれば判定も必ずある
                f"点数 {res.score:+d}（+2〜−4）",
                accent=_verdict_color(res.verdict),
                mono_value=False,
            ),
            unsafe_allow_html=True,
        )
    with c2:
        if ref.get("n", 0) >= 5:
            st.markdown(
                theme.metric_card_html(
                    "同じ点数だった過去のIPO",
                    f"公募割れ {ref['below']:.0%}",
                    f"{ref['n']}社（{ref['from']:%Y/%m}〜{ref['to']:%Y/%m}）、初値の上昇率の中央値 {ref['median']:+.0%}",
                    accent=theme.GOLD,
                ),
                unsafe_allow_html=True,
            )
    with c3:
        if ref.get("n", 0) >= 5:
            base = row["offer_price"] if pd.notna(row.get("offer_price")) else price_bb
            # 初値の目安は、過去の上昇率の25%点〜75%点を今回の価格に当てはめたもの
            gain = base * ref["median"] * unit
            st.markdown(
                theme.metric_card_html(
                    "初値の目安（過去の中央の半分）",
                    f"{base * (1 + ref['q25']):,.0f}〜{base * (1 + ref['q75']):,.0f}円",
                    f"中央値 {base * (1 + ref['median']):,.0f}円 → {unit}株で {gain:+,.0f}円",
                    accent=_signed_color(ref["median"]),
                ),
                unsafe_allow_html=True,
            )
    st.markdown("**点数の内訳**　" + "　".join(f"{theme.esc(t)} **{p:+d}**" for t, p in res.reasons))

    # いくらで申し込むか・買うか
    # 数値は scripts/backtest_ipo.py の検証結果（ev, pairs）から読む。画面の文に数値を直接書かず、検証をやり直せば文も変わる
    nt = ipo_judge.not_top_stats(hist)
    hold = _evidence_row(ev, "BBで当たって持ち続ける（公開価格で買う）")
    flip_vs_hold = _evidence_row(pairs, "BBで当たって初値で売る − 持ち続ける", col="比べた買い方")
    first = _evidence_row(ev, "初値で買う")
    hot = _evidence_row(ev, "初値で買う（初値の上昇率 100%以上）")
    wait_name = f"公開価格の{ipo_judge.BUY_LIMIT_RATIO:.1f}倍に指値（60営業日以内）"
    wait = _evidence_row(ev, wait_name)
    wait_vs_first = _evidence_row(
        pairs, f"公開価格の{ipo_judge.BUY_LIMIT_RATIO:.1f}倍に指値 − 初値で買う", col="比べた買い方"
    )
    # 段階（仮条件の決定後 / 公開価格の決定後）に合わせて、出す助言を選んで箇条書きにする
    lines = []
    if pd.notna(row.get("kari_high")) and pd.isna(row.get("offer_price")):
        lines.append(
            f"- **BBで出す価格**: **ストライクプライス（成行）**で申し込む。過去{nt['n']}社のうち{nt['share_top']:.0%}は公開価格が"
            f"仮条件の上限（{row['kari_high']:,.0f}円）以上で決まり、上限を上回ったのも{nt['n_above']}社ありました。"
            "上限より下の価格ではほぼ当たらず、上限の価格で申し込んでも、上回って決まると買えません。"
        )
    if pd.notna(row.get("offer_price")):
        if pd.notna(row.get("kari_high")) and row["offer_price"] < row["kari_high"]:
            lines.append(
                f"- ⚠ **公開価格 {row['offer_price']:,.0f}円は仮条件の上限を下回りました。** BBの人気が弱かった印で、"
                f"過去に上限を下回った{nt['n_not_top']}社のうち{nt['below_not_top']}社が公募割れでした（件数は少ない）。当たっても購入の辞退を考えてください。"
            )
        else:
            lines.append(
                f"- **公開価格 {row['offer_price']:,.0f}円**（仮条件の上限以上で決定）。上限以上で決まったIPOの公募割れは過去{nt['below_top']:.0%}でした。"
            )
    elif res.verdict == ipo_judge.VERDICT_CAUTION:
        lines.append(
            "- **条件つき**: 公開価格が仮条件の上限を下回って決まったら、当たっても購入を辞退するのが目安です。"
        )
    if flip_vs_hold is not None and hold is not None:
        lines.append(
            f"- **当たったら初値で売る**: 持ち続けて120営業日後に売るより、公開価格からの上昇率が平均 {flip_vs_hold['差の平均'] * 100:+.0f}ポイント"
            f"（中央値 {flip_vs_hold['差の中央値'] * 100:+.0f}ポイント）高くなりました。持ち続けた場合の中央値は {hold['中央値']:+.0%} です。"
        )
    base = row["offer_price"] if pd.notna(row.get("offer_price")) else price_bb
    limit = base * ipo_judge.BUY_LIMIT_RATIO  # 上場後の買値の上限（公開価格の BUY_LIMIT_RATIO 倍）
    if first is not None and wait is not None and wait_vs_first is not None:
        hot_txt = f"初値が公開価格の2倍以上だった銘柄は、平均 {hot['平均']:+.0%} でした。" if hot is not None else ""
        lines.append(
            f"- **上場後に買うなら、買値の目安は公開価格の{ipo_judge.BUY_LIMIT_RATIO:.1f}倍（{_yen(limit)}）以下**。"
            f"初値で買うと、120営業日後の中央値は {first['中央値']:+.0%}、上がったのは{first['プラスの割合']:.0%}でした。{hot_txt}"
            f"目安まで下がるのを待つ（届かなければ買わない）と、初値で必ず買うより平均 {wait_vs_first['差の平均'] * 100:+.1f}ポイント良く、"
            f"60営業日以内に届いたのは{wait['買えた割合']:.0%}でした。ただし、買えた場合でも中央値は {wait['中央値']:+.0%} で、"
            "儲けを見込める値段ではなく、高値づかみを避ける上限です。"
            "（公開価格の1.0倍まで待つのと比べると、全期間では差がなく、2024年までは1.2倍、2025年からは1.0倍のほうが良くて、向きがそろいませんでした）"
        )
    st.markdown("\n".join(lines))

    with st.expander("参考の材料（点数には入れていない）"):
        ref_rows = [
            (
                "グロース市場250（連動ETF）の直近20営業日",
                f"{row['growth_ret20']:+.1%}" if pd.notna(row.get("growth_ret20")) else "―",
            ),
            (
                f"直近{ipo_judge.RECENT_N}社の初値の上昇率の平均",
                f"{row['recent_ret']:+.0%}" if pd.notna(row.get("recent_ret")) else "―",
            ),
            (
                "売出株の放出元にVCファンド",
                "あり" if pd.notna(row.get("vc_seller")) and bool(row.get("vc_seller")) else "なし",
            ),
            ("売出の割合（売出÷(公募+売出)）", f"{row['sell_ratio']:.0%}" if pd.notna(row.get("sell_ratio")) else "―"),
            ("時価総額（BBの価格で計算）", f"{row['mcap_bb']:,.0f}億円" if pd.notna(row.get("mcap_bb")) else "―"),
            ("前後3日以内に上場する他のIPO", f"{int(row['same_week'])}社"),
            ("売出株の放出元", row.get("sellers") if pd.notna(row.get("sellers")) else "―"),
        ]
        st.dataframe(pd.DataFrame(ref_rows, columns=["材料", "値"]), hide_index=True, width="stretch")
        st.caption(
            "2022〜2024年では、VCの売出・グロース市場の下げ・直近のIPOの弱さのときに公募割れが多めでしたが、2025年以降では同じ向きになりませんでした。"
        )


def render_ipo_tab():
    """「IPO」タブ。これから上場する IPO の判定と、上場済みの IPO（直近1年）の値動きを表示する。"""
    st.subheader("IPO（新規上場）: ブックビルディングに申し込むか・いくらで買うか")
    st.caption(
        "JPXの「新規上場会社情報」（東証。仮条件・公開価格・株数）と名証の「新規上場会社一覧」（名証だけに上場するIPO）、"
        "各社の会社概要などのPDF、上場後の株価（Yahoo Finance）から判定します。上場日・BB期間は会社の予定で、変わることがあります。"
    )
    csv_path = ipo.IPO_LIST_CSV
    c1, c2 = st.columns([1, 3])
    with c1:
        if st.button("JPX・名証から最新の情報を取り込む", width="stretch"):
            with st.spinner("JPX・名証の一覧と会社概要、上場後の株価を取得しています（初回は数分かかります）..."):
                ipo.update_list(log=lambda *_: None)
                ipo.update_outcomes(log=lambda *_: None)
            st.cache_data.clear()  # 取り込んだ新しい一覧を読み直させる
    with c2:
        if csv_path.exists():
            st.caption(
                f"最終更新: {dt.datetime.fromtimestamp(csv_path.stat().st_mtime):%Y-%m-%d %H:%M}（毎朝の自動実行でも更新）"
            )
    if not csv_path.exists():
        st.info("まだIPOの情報がありません。「JPX・名証から最新の情報を取り込む」を押してください。")
        return
    # ファイルの更新時刻をキャッシュの鍵に入れて、一覧が更新されたら自動で読み直す
    mtime = csv_path.stat().st_mtime
    df = _ipo_table(mtime)
    ev = _ipo_evidence(mtime, "after_listing")
    pairs = _ipo_evidence(mtime, "after_listing_pairs")
    if df.empty:
        st.info("IPOの情報がありません。")
        return
    # hist = 初値がついた過去の IPO（「同じ点数だった過去の IPO」の比較に使う）
    hist = df[df["first_open"].notna() & df["offer_price"].notna()]
    today = pd.Timestamp.today().normalize()

    upcoming = df[df["listing_date"] > today].sort_values("listing_date")
    st.markdown("##### これから上場するIPO")
    if upcoming.empty:
        st.info("JPX・名証に載っている、これから上場するIPOはありません。")
    else:
        show = pd.DataFrame(
            {
                "上場日": upcoming["listing_date"].dt.strftime("%m/%d"),
                "コード": upcoming["code"],
                "会社名": upcoming["name"],
                "市場": upcoming["market"],
                "段階": [ipo_judge.stage(r, today) for _, r in upcoming.iterrows()],
                "仮条件": [
                    f"{lo:,.0f}〜{hi:,.0f}" if pd.notna(hi) else "―"
                    for lo, hi in zip(upcoming["kari_low"], upcoming["kari_high"], strict=True)
                ],
                "公開価格": upcoming["offer_price"],
                "吸収金額(億円)": upcoming["absorb_bb"],
                "点数": upcoming["score"],
                "判定": [
                    _verdict_label(v, ok) or "仮条件の決定待ち"
                    for v, ok in zip(upcoming["verdict"], upcoming["validated"], strict=True)
                ],
                "過去の公募割れ": [
                    ipo_judge.reference_stats(hist, s).get("below") if pd.notna(s) else None for s in upcoming["score"]
                ],
            }
        )
        st.dataframe(
            show.style.format(
                {"公開価格": "{:,.0f}", "吸収金額(億円)": "{:,.1f}", "点数": "{:+d}", "過去の公募割れ": "{:.0%}"},
                na_rep="―",
            ).map(_verdict_css, subset=["判定"]),
            hide_index=True,
            width="stretch",
        )
        st.caption(
            "過去の公募割れ = 同じ点数だった過去の東証のIPOのうち、初値が公開価格を下回った割合。"
            "仮条件が決まる前の吸収金額は、詳しく見る欄で想定発行価格を入れると計算します。"
            "「（参考）」は名証だけに上場するIPOで、東証のIPOで確かめたルールを当てはめただけの判定です。"
        )
        # 選択肢の文字列 → upcoming の行番号。選んだ IPO の詳しい判定を下に出す
        labels = {f"{r['listing_date']:%m/%d} {r['code']} {r['name']}": i for i, r in upcoming.iterrows()}
        pick = st.selectbox("詳しく見るIPO", list(labels.keys()))
        _render_ipo_detail(upcoming.loc[labels[pick]], hist, ev, pairs)
    st.caption(IPO_HELP)

    st.markdown("##### 上場済みのIPO（直近1年）")
    listed = df[
        (df["listing_date"] <= today) & (df["listing_date"] > today - pd.Timedelta(days=365)) & df["first_open"].notna()
    ]
    listed = listed.sort_values("listing_date", ascending=False)
    if listed.empty:
        st.info("直近1年に上場したIPOの株価がありません。")
    else:
        # last_close などは上場したときの株数の単位（公開価格と比べられる）。売買に使う金額は、
        # 上場後に分割した銘柄では今の株数の単位に直して出す（分割の倍率 split_factor で割る）
        factor = listed["split_factor"].fillna(1.0)
        tbl = pd.DataFrame(
            {
                "上場日": listed["listing_date"].dt.strftime("%Y-%m-%d"),
                "コード": listed["code"],
                "会社名": listed["name"],
                "市場": listed["market"],
                "判定（BB時点）": listed["verdict"],
                "公開価格": listed["offer_price"],
                "初値": listed["first_open"],
                "初値の上昇率": listed["first_open"] / listed["offer_price"] - 1,
                "上場後の分割": ["―" if f == 1 else f"1株→{f:g}株" for f in factor],
                "最新の終値": listed["last_close"] / factor,
                "終値の日": pd.to_datetime(listed["last_date"]).dt.strftime("%m/%d"),
                "公開価格との差": listed["last_close"] / listed["offer_price"] - 1,
                "初値との差": listed["last_close"] / listed["first_open"] - 1,
                "買値の目安": listed["offer_price"] * ipo_judge.BUY_LIMIT_RATIO / factor,
                "目安との差": listed["last_close"] / (listed["offer_price"] * ipo_judge.BUY_LIMIT_RATIO) - 1,
            }
        )
        # 割合の列は +12% の形にし、プラス=青・マイナス=赤で色をつける
        pct = ["初値の上昇率", "公開価格との差", "初値との差", "目安との差"]
        st.dataframe(
            tbl.style.format(
                {
                    "公開価格": "{:,.0f}",
                    "初値": "{:,.0f}",
                    "最新の終値": "{:,.0f}",
                    "買値の目安": "{:,.0f}",
                    **{c: "{:+.0%}" for c in pct},
                },
                na_rep="―",
            )
            .map(_signed_color_css, subset=pct)
            .map(_verdict_css, subset=["判定（BB時点）"]),
            hide_index=True,
            width="stretch",
            height=420,
        )
        st.caption(
            f"公開価格・初値は上場したときの値段、最新の終値・買値の目安は今の株価の単位です（上場後に分割した銘柄は、"
            f"公開価格の{ipo_judge.BUY_LIMIT_RATIO:.1f}倍を分割の倍率で割った値が買値の目安）。差（%）は分割の分を戻して比べています。"
            "「目安との差」がマイナスなら、目安より安い値段です。"
            "過去は、目安まで下がるのを待つほうが初値で必ず買うより平均で良かったものの、目安で買えてもその後さらに下がった銘柄が半分以上ありました。"
            "終値は毎朝の自動実行（またはボタンでの取り込み）の時点のものです。"
            "名証だけに上場したIPOは株価が取れないので、この表には入りません。"
        )

    with st.expander("手入力で判定する（一覧にないIPO、仮条件の前など）"):
        with st.form("ipo_manual"):
            m1, m2, m3 = st.columns(3)
            with m1:
                market = st.selectbox(
                    "市場区分", ["グロース", "スタンダード", "プライム", "名証（ネクスト・メイン・プレミア）"]
                )
                price = st.number_input("仮条件の上限か想定発行価格（円）", min_value=1.0, value=1000.0, step=10.0)
            with m2:
                new_k = st.number_input("公募（千株）", min_value=0.0, value=1000.0, step=10.0)
                sold_k = st.number_input("売出（千株、OAを除く）", min_value=0.0, value=500.0, step=10.0)
            with m3:
                oa_k = st.number_input("オーバーアロットメント（千株）", min_value=0.0, value=225.0, step=10.0)
                submitted = st.form_submit_button("判定する", type="primary")
        if submitted:
            # 吸収金額（億円）= 価格 ×（公募 + 売出 + OA）。入力は千株単位なので 1000 倍し、1e8 で割って億円にする
            absorb = price * (new_k + sold_k + oa_k) * 1000 / 1e8
            exchange = ipo.EXCHANGE_NSE if market.startswith("名証") else ipo.EXCHANGE_TSE
            res = ipo_judge.bb_score(pd.Series({"absorb_bb": absorb, "market": market, "exchange": exchange}))
            # 吸収金額は入力から必ず計算できるので、点数と判定は必ず出る
            assert res.score is not None and res.verdict is not None
            ref = ipo_judge.reference_stats(hist, res.score)
            if not res.validated:
                st.warning("名証のIPOでは判定を確かめていません。東証のIPOで確かめたルールを当てはめた参考です。")
            st.markdown(
                theme.signal_badge_html(_verdict_label(res.verdict, res.validated) or "", _verdict_color(res.verdict))
                + f"　点数 {res.score:+d}（吸収金額 約{absorb:,.1f}億円）",
                unsafe_allow_html=True,
            )
            if ref.get("n", 0) >= 5:
                st.write(
                    f"同じ点数だった過去のIPO {ref['n']}社: 公募割れ {ref['below']:.0%}、初値の上昇率 中央値 {ref['median']:+.0%}"
                    f"（初値の目安 {price * (1 + ref['q25']):,.0f}〜{price * (1 + ref['q75']):,.0f}円）"
                )

    with st.expander("過去の検証（2022年〜。前半で決めて後半で確かめた結果）"):
        path = PROJECT_ROOT / "reports" / "ipo_validation_verdicts.csv"
        if path.exists():
            v = pd.read_csv(path)
            # 期間と判定を、文字の順ではなく意味の順（前半→後半、申し込む→見送り）に並べるため Categorical にする
            v["期間"] = pd.Categorical(v["期間"], ["〜2024年", "2025年〜"])
            v["verdict"] = pd.Categorical(v["verdict"], ipo_judge.VERDICTS)
            v = v.sort_values(["期間", "verdict"]).rename(columns={"verdict": "判定"})
            st.dataframe(
                v.style.format(
                    {"公募割れの割合": "{:.0%}", "初値の上昇率の中央値": "{:+.0%}", "初値の上昇率の平均": "{:+.0%}"}
                ).map(_signed_color_css, subset=["初値の上昇率の中央値", "初値の上昇率の平均"]),
                hide_index=True,
                width="stretch",
            )
        if not ev.empty:
            e = ev[(ev["期間"] == "全期間") & (ev["比べる日"] == "120営業日後")]
            e = e[
                [
                    "買い方",
                    "持つ期間",
                    "買えた",
                    "買えた割合",
                    "平均",
                    "平均の90%の幅（下）",
                    "平均の90%の幅（上）",
                    "中央値",
                    "上下5%を除いた平均",
                    "プラスの割合",
                ]
            ]
            st.markdown("上場後の買い方ごとの、120営業日後までの値動き（2022年〜、買えた銘柄だけの値）")
            sc = ["平均", "平均の90%の幅（下）", "平均の90%の幅（上）", "中央値", "上下5%を除いた平均"]
            st.dataframe(
                e.style.format(
                    {**{c: "{:+.0%}" for c in sc}, "買えた割合": "{:.0%}", "プラスの割合": "{:.0%}"}, na_rep="―"
                ).map(_signed_color_css, subset=sc),
                hide_index=True,
                width="stretch",
            )
            if not pairs.empty:
                pe = pairs[
                    pairs["期間"].isin(["〜2024年", "2025年〜", "全期間"]) & (pairs["比べる日"] == "120営業日後")
                ]
                pe = pe[
                    ["期間", "比べた買い方", "件数", "差の平均", "差の90%の幅（下）", "差の90%の幅（上）", "差の中央値"]
                ]
                st.markdown(
                    "買い方どうしの比べ（120営業日後。指値で買えなかった銘柄は現金のまま0%として、全銘柄で比べる）"
                )
                dc = ["差の平均", "差の90%の幅（下）", "差の90%の幅（上）", "差の中央値"]
                st.dataframe(
                    pe.style.format({c: "{:+.1%}" for c in dc}, na_rep="―").map(_signed_color_css, subset=dc),
                    hide_index=True,
                    width="stretch",
                )
            st.caption(
                "買えた銘柄だけの平均は、少数の大きな値上がり（例: +484%）で大きく動くので、中央値と上下5%を除いた平均も見てください。"
                "平均の90%の幅は、同じ月に上場したIPOをまとめて復元抽出した幅（同じ時期のIPOは一緒に動くため）。"
                "指値は初値の日から60営業日の間に届いたら買えたとみなしています。"
                "詳しくは reports/ipo_validation_*.csv（scripts/backtest_ipo.py で作り直せます）。"
            )
