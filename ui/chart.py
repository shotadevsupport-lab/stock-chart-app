"""ローソク足と指標のチャート（株価・出来高・RSI・MACD の4段）を作る。"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from src import events as corp_events
from src import theme
from src.signals import TradeLevels


def _add_corporate_event_marks(
    fig: go.Figure,
    df_ind: pd.DataFrame,
    earnings: pd.DataFrame,
    dividends: pd.DataFrame,
    upcoming: corp_events.UpcomingEvents | None,
) -> None:
    """決算発表の反応日と権利落ち日をチャートに印で示し、次回の予定を縦線で示す。

    色は値動きの意味を持たないゴールド（決算）とティール（配当）を使う（青=プラス・赤=マイナスと混同させない）。
    """
    # 株価の日時はタイムゾーンつき（米国株）とタイムゾーンなし（日本株）がある。
    # 決算・配当の日付は日付だけなので、比べるときはタイムゾーンを外して「日」にそろえる。
    tz = df_ind.index.tz
    days = df_ind.index.tz_localize(None).normalize() if tz is not None else df_ind.index.normalize()

    def to_axis(d) -> pd.Timestamp:
        """日付を、チャートの横軸と同じタイムゾーンにそろえる。"""
        ts = pd.Timestamp(d)
        return ts.tz_localize(tz) if tz is not None else ts

    def in_range(d) -> bool:
        """日付がチャートに表示している期間の中にあるか。"""
        return d is not None and days[0] <= pd.Timestamp(d) <= days[-1]

    # 決算の印（ひし形）: 株価が反応した日の、高値の4%上に置く（ローソク足に重ならないように）
    if not earnings.empty:
        e = earnings[earnings["反応日"].map(in_range)]
        if not e.empty:
            # 日付から高値を引く表。休場日などで見つからないときは、最後の日の高値を使う
            hi = pd.Series(df_ind["High"].to_numpy(), index=days)
            fig.add_trace(
                go.Scatter(
                    x=[to_axis(d) for d in e["反応日"]],
                    y=[hi.get(pd.Timestamp(d), hi.iloc[-1]) * 1.04 for d in e["反応日"]],
                    mode="markers",
                    name="決算",
                    marker=dict(symbol="diamond", size=10, color=theme.GOLD, line=dict(color=theme.BG, width=1)),
                    # マウスを重ねたときの説明。サプライズや値動きが取れなかった決算は、発表日だけを出す
                    text=[
                        f"決算発表 {a}<br>サプライズ {sp:+.1f}%<br>決算での値動き {r:+.2f}%（{w}）"
                        if pd.notna(sp) and pd.notna(r)
                        else f"決算発表 {a}"
                        for a, sp, r, w in zip(
                            e["発表日"], e["サプライズ%"], e["決算での値動き%"], e["値動きを見た期間"], strict=True
                        )
                    ],
                    hovertemplate="%{text}<extra></extra>",
                ),
                row=1,
                col=1,
            )

    # 配当の印（丸）: 権利落ち日の、安値の4%下に置く（決算の印は上、配当の印は下に分ける）
    if not dividends.empty:
        d = dividends[dividends["権利落ち日"].map(in_range)]
        if not d.empty:
            lo = pd.Series(df_ind["Low"].to_numpy(), index=days)
            fig.add_trace(
                go.Scatter(
                    x=[to_axis(x) for x in d["権利落ち日"]],
                    y=[lo.get(pd.Timestamp(x), lo.iloc[-1]) * 0.96 for x in d["権利落ち日"]],
                    mode="markers",
                    name="権利落ち日",
                    marker=dict(symbol="circle", size=9, color=theme.TEAL, line=dict(color=theme.BG, width=1)),
                    text=[
                        f"権利落ち日 {x}（権利付最終日 {lw}）<br>1株配当 {amt:g}"
                        for x, lw, amt in zip(d["権利落ち日"], d["権利付最終日"], d["1株配当"], strict=True)
                    ],
                    hovertemplate="%{text}<extra></extra>",
                ),
                row=1,
                col=1,
            )

    # これからの予定（次回決算・権利付最終日）は、まだ株価がない日なので、印ではなく縦の点線で示す
    if upcoming is not None:
        # 2つの予定日が近いと文字が重なるので、決算は線の上端、権利付最終日は下端に文字を置く
        for when, label, color, position in [
            (upcoming.next_earnings, "次回決算", theme.GOLD, "top left"),
            (upcoming.next_last_with_right, "権利付最終日", theme.TEAL, "bottom left"),
        ]:
            if when is None:
                continue
            fig.add_vline(
                x=to_axis(pd.Timestamp(when).normalize()),
                line=dict(color=color, dash="dot", width=1.2),
                annotation_text=f"{label} {pd.Timestamp(when):%m/%d}",
                annotation_position=position,
                row=1,
                col=1,
            )


def render_chart(
    df_ind: pd.DataFrame,
    events: pd.DataFrame,
    title: str,
    levels: TradeLevels | None = None,
    earnings: pd.DataFrame | None = None,
    dividends: pd.DataFrame | None = None,
    upcoming: corp_events.UpcomingEvents | None = None,
    move=None,
) -> go.Figure:
    """ローソク足と各指標のチャート（Plotly）を作る。

    上から「株価（移動平均・ボリンジャーバンド・売買シグナル・決算/配当の印）」「出来高」「RSI」「MACD」の段に分ける。
    levels を渡すと買い目安・利益確定・損切りの水平線を、move を渡すと今後5営業日の値動きの幅の帯を描く。
    """
    fig = make_subplots(
        rows=4,
        cols=1,
        shared_xaxes=True,
        row_heights=[0.5, 0.15, 0.17, 0.18],
        # 段と段の間をあけ、段の名前をその間に置く（詰めると、どこまでが1つのグラフか分かりにくい）
        vertical_spacing=0.06,
        subplot_titles=(f"株価　{title}", "出来高", "RSI（14日）", "MACD"),
    )

    # ---- 1段目: 株価 ----
    # ローソク足。上げた日は青、下げた日は赤（色の決まりは theme.py）
    fig.add_trace(
        go.Candlestick(
            x=df_ind.index,
            open=df_ind["Open"],
            high=df_ind["High"],
            low=df_ind["Low"],
            close=df_ind["Close"],
            name="株価",
            increasing_line_color=theme.UP,
            decreasing_line_color=theme.DOWN,
        ),
        row=1,
        col=1,
    )
    # 移動平均（5日・25日・75日）。上げ下げの意味はないので、青・赤以外の色で、短いものほど太く目立たせる
    for col, color, width in [
        ("SMA5", theme.GOLD, 1.4),
        ("SMA25", theme.TEAL, 1.2),
        ("SMA75", theme.MUTED, 1),
    ]:
        fig.add_trace(
            go.Scatter(x=df_ind.index, y=df_ind[col], name=col, line=dict(color=color, width=width)),
            row=1,
            col=1,
        )
    # ボリンジャーバンド（±2σ）。上限を先に描き、下限の fill="tonexty" で「直前の線（上限）まで」を塗る。
    # 描く順番を入れ替えると、塗る範囲がずれるので注意
    fig.add_trace(
        go.Scatter(
            x=df_ind.index,
            y=df_ind["BB_Upper"],
            name="BB上限",
            line=dict(color=theme.BORDER, width=1),
        ),
        row=1,
        col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=df_ind.index,
            y=df_ind["BB_Lower"],
            name="BB下限",
            line=dict(color=theme.BORDER, width=1),
            fill="tonexty",
            fillcolor=theme.sentiment_bg(theme.MUTED, 0.06),
        ),
        row=1,
        col=1,
    )

    # 売買の目安の水平線（signals.suggest_trade_levels で計算したもの）。
    # 買い=プラス方向なので青、売り=マイナス方向なので赤、損切りは灰色の点線
    # 文字は、価格の並び（損切り < 買い目安 < 売り目安）に合わせて、損切りだけ線の下、ほかは線の上に置く
    # （買い目安と損切りは価格が近いことが多く、両方を線の下に置くと文字どうしが重なる）。
    # 文字には背景の箱をつけ、ローソク足の上に重なっても読めるようにする（文字の色は theme.apply_plotly_theme がそろえる）
    if levels is not None:
        label_bg = theme.sentiment_bg(theme.BG, 0.85)
        for price, name, color, dash, position in [
            (levels.sell_price, "売り目安", theme.DOWN, "dash", "top left"),
            (levels.buy_price, "買い目安", theme.UP, "dash", "top left"),
            (levels.stop_loss_price, "損切り", theme.MUTED, "dot", "bottom left"),
        ]:
            fig.add_hline(
                y=price,
                line=dict(color=color, dash=dash, width=1.2),
                annotation_text=f"{name} {price:,.1f}",
                annotation_position=position,
                annotation_bgcolor=label_bg,
                row=1,
                col=1,
            )

    # 売買シグナル（ゴールデンクロスなど。signals.detect_signal_events で検出したもの）。
    # 買いは▲をその日の終値の1.5%下、売りは▼を1.5%上に置き、ローソク足と重なりにくくする
    if not events.empty:
        buys = events[events["Type"] == "BUY"]
        sells = events[events["Type"] == "SELL"]
        if not buys.empty:
            fig.add_trace(
                go.Scatter(
                    x=buys.index,
                    y=buys["Price"] * 0.985,
                    mode="markers",
                    name="買いシグナル",
                    marker=dict(symbol="triangle-up", size=11, color=theme.UP),
                    text=buys["Reason"],
                    hovertemplate="%{text}<br>%{x}<extra></extra>",
                ),
                row=1,
                col=1,
            )
        if not sells.empty:
            fig.add_trace(
                go.Scatter(
                    x=sells.index,
                    y=sells["Price"] * 1.015,
                    mode="markers",
                    name="売りシグナル",
                    marker=dict(symbol="triangle-down", size=11, color=theme.DOWN),
                    text=sells["Reason"],
                    hovertemplate="%{text}<br>%{x}<extra></extra>",
                ),
                row=1,
                col=1,
            )

    if move is not None:
        # 今後5営業日の予想の幅（上下どちらにも）。上下の意味がないのでゴールドで示す
        x0 = df_ind.index[-1]
        x1 = x0 + pd.Timedelta(days=7)  # 5営業日 ≒ 土日を含めた7日
        fig.add_shape(
            type="rect",
            x0=x0,
            x1=x1,
            y0=move.low_price,
            y1=move.high_price,
            fillcolor=theme.sentiment_bg(theme.GOLD, 0.16),
            line=dict(color=theme.GOLD, width=1, dash="dot"),
            row=1,
            col=1,
        )
        fig.add_annotation(
            x=x1,
            y=move.high_price,
            text=f"5営業日の予想の幅 ±{move.expected_pct:.1f}%",
            showarrow=False,
            xanchor="right",
            yanchor="bottom",
            font=dict(color=theme.GOLD, size=11),
            bgcolor=theme.sentiment_bg(theme.BG, 0.85),  # ローソク足に重なっても読めるように背景をつける
            row=1,
            col=1,
        )

    _add_corporate_event_marks(
        fig,
        df_ind,
        earnings if earnings is not None else pd.DataFrame(),
        dividends if dividends is not None else pd.DataFrame(),
        upcoming,
    )

    # ---- 2段目: 出来高 ----
    # 棒の色はその日のローソク足と同じ（終値が始値以上なら青、下なら赤）
    vol_colors = [theme.UP if c >= o else theme.DOWN for o, c in zip(df_ind["Open"], df_ind["Close"], strict=True)]
    fig.add_trace(
        go.Bar(
            x=df_ind.index,
            y=df_ind["Volume"],
            name="出来高",
            marker_color=vol_colors,
            marker_opacity=0.75,
            showlegend=False,
        ),
        row=2,
        col=1,
    )

    # ---- 3段目: RSI ----
    # 70以上は「買われすぎ」（売りの目安なので赤）、30以下は「売られすぎ」（買いの目安なので青）の線
    fig.add_trace(
        go.Scatter(x=df_ind.index, y=df_ind["RSI14"], name="RSI14", line=dict(color=theme.GOLD)),
        row=3,
        col=1,
    )
    fig.add_hline(y=70, line=dict(color=theme.sentiment_bg(theme.DOWN, 0.6), dash="dot"), row=3, col=1)
    fig.add_hline(y=30, line=dict(color=theme.sentiment_bg(theme.UP, 0.6), dash="dot"), row=3, col=1)

    # ---- 4段目: MACD ----
    # MACD 線とシグナル線、その差（ヒストグラム）。差がプラスなら青、マイナスなら赤
    fig.add_trace(
        go.Scatter(x=df_ind.index, y=df_ind["MACD"], name="MACD", line=dict(color=theme.GOLD)),
        row=4,
        col=1,
    )
    fig.add_trace(
        go.Scatter(x=df_ind.index, y=df_ind["Signal"], name="Signal", line=dict(color=theme.TEAL)),
        row=4,
        col=1,
    )
    hist_colors = [theme.UP if v >= 0 else theme.DOWN for v in df_ind["Hist"].fillna(0)]
    fig.add_trace(
        go.Bar(
            x=df_ind.index,
            y=df_ind["Hist"],
            name="Hist",
            marker_color=hist_colors,
            marker_opacity=0.75,
            showlegend=False,
        ),
        row=4,
        col=1,
    )

    # ローソク足の下に自動で出る範囲スライダーは、下の段と重なるので消す。凡例はグラフの上に横に並べる
    fig.update_layout(
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    theme.apply_plotly_theme(fig, height=960)
    _separate_panels(fig)
    return fig


def _separate_panels(fig: go.Figure) -> None:
    """チャートの段（株価・出来高・RSI・MACD）を、それぞれ枠で囲んだ箱に見せる。

    グラフの中の背景を外側より暗くし、四辺に枠線を引く。段の名前は各段の左上に置く。
    """
    fig.update_layout(
        plot_bgcolor=theme.BG,
        # 上の余白は、凡例と右上の操作ボタンが重ならないように広めに取る
        margin=dict(l=10, r=10, t=90, b=10),
    )
    fig.update_xaxes(showline=True, mirror=True, linecolor=theme.BORDER, linewidth=1)
    fig.update_yaxes(showline=True, mirror=True, linecolor=theme.BORDER, linewidth=1)
    # make_subplots が作る段の名前（annotation）を、段の左上に左寄せで置き、目立つ色にする
    n_titles = 4
    for annotation in list(fig.layout.annotations or [])[:n_titles]:
        annotation.update(
            x=0,
            xanchor="left",
            yanchor="bottom",
            font=dict(family=theme.FONT_SANS, color=theme.INK, size=13),
        )
