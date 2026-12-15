"""アプリ全体の配色・フォントなど、デザイントークンの一元管理。

コンセプト: 証券会社のトレーディング端末を思わせる、紺(ネイビー)×真鍮(ゴールド)の
ターミナル調。価格・スコアなどの数値は常に等幅フォント(IBM Plex Mono)で揃える。

配色は 青=プラス・上昇/買い、赤=マイナス・下落/売り に統一している（2026-10-15 に、日本の慣習の赤=上昇から変更）。
ゴールドはブランドアクセントとして見出しや罫線にのみ用い、値動きの意味には使わない。
"""

from __future__ import annotations

import html as _html

# ── ニュートラル ───────────────────────────────────────────
BG = "#0B1220"  # 画面の背景（いちばん暗い）
SIDEBAR_BG = "#080D18"  # サイドバーの背景
SURFACE = "#131C2E"  # カード・グラフの背景
SURFACE_ELEVATED = "#1A2540"  # カードの上に重ねる面（少し明るい）
BORDER = "#26314A"  # 枠線・グラフの目盛り線
INK = "#E8ECF4"  # 本文の文字
MUTED = "#96A3BD"  # 補足の文字（説明・単位など）

# ── ブランドアクセント ─────────────────────────────────────
GOLD = "#C9A659"
GOLD_BRIGHT = "#E3CE96"

# ── セマンティック（青=プラス・上昇/買い、赤=マイナス・下落/売り） ──
# 値の増減に意味がある所だけに UP / DOWN を使う。画面のコードに色を直接書かず、必ずここから使う
UP = "#3E82FA"
DOWN = "#E4483F"
NEUTRAL = MUTED  # プラスでもマイナスでもない（0・中立）
TEAL = "#5FA8A0"  # 値動きの意味がない印（配当の印・グラフの系列など）。赤・青と混同させないための色
TEAL_LIGHT = "#9FCFC9"

# ── フォント ───────────────────────────────────────────────
FONT_SANS = "'IBM Plex Sans', 'Hiragino Sans', 'Yu Gothic', sans-serif"
FONT_MONO = "'IBM Plex Mono', 'SFMono-Regular', Consolas, monospace"

# st.line_chart / st.bar_chart 等ネイティブチャートの既定配色（config.tomlと対応）
CHART_CATEGORICAL = [TEAL, TEAL_LIGHT, GOLD, GOLD_BRIGHT, UP, DOWN]


def esc(value) -> str:
    """ユーザー入力等、信頼できない文字列をHTMLに埋め込む前にエスケープする。"""
    return _html.escape(str(value), quote=True)


def sentiment_color(score: float, neutral_band: float = 15.0) -> str:
    """テクニカル/総合スコア(-100〜100)を色にマッピングする（プラス=青、マイナス=赤）。"""
    if score is None:
        return NEUTRAL
    if score > neutral_band:
        return UP
    if score < -neutral_band:
        return DOWN
    return NEUTRAL


def sentiment_bg(color: str, alpha: float = 0.14) -> str:
    """バッジ等の淡い背景色をrgbaで返す。"""
    # "#RRGGBB" を 2 文字ずつ 16 進数として読み、(R, G, B) にする
    rgb = tuple(int(color.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
    return f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, {alpha})"


def diverging_cmap():
    """スコア(-100〜+100)をテーブル背景色にする発散配色（赤=マイナス・下落/売り→紺→青=プラス・上昇/買い）。"""
    from matplotlib.colors import LinearSegmentedColormap

    return LinearSegmentedColormap.from_list("jp_stock_diverging", [DOWN, SURFACE_ELEVATED, UP])


def apply_plotly_theme(fig, height: int | None = None):
    """Plotly Figureにこのアプリのダーク×ゴールドのテーマを適用する。"""
    fig.update_layout(
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        font=dict(family=FONT_SANS, color=INK, size=12),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=MUTED, size=11)),
        margin=dict(l=10, r=10, t=36, b=10),
    )
    if height:
        fig.update_layout(height=height)
    fig.update_xaxes(gridcolor=BORDER, zerolinecolor=BORDER, linecolor=BORDER)
    fig.update_yaxes(gridcolor=BORDER, zerolinecolor=BORDER, linecolor=BORDER)
    for annotation in fig.layout.annotations or []:
        annotation.font = dict(family=FONT_SANS, color=MUTED, size=12)
    return fig


def signal_badge_html(label: str, color: str, size: str = "1rem") -> str:
    """売買判定ラベルを色付きバッジ(pill)として描画するHTMLを返す。"""
    return (
        f'<span style="'
        f"display:inline-block; padding:0.22em 0.85em; border-radius:999px; "
        f"font-family:{FONT_SANS}; font-weight:600; font-size:{size}; "
        f"color:{color}; background:{sentiment_bg(color)}; "
        f'border:1px solid {sentiment_bg(color, 0.5)};">'
        f"{esc(label)}</span>"
    )


def metric_card_html(
    label: str,
    value: str,
    sub: str = "",
    accent: str | None = None,
    mono_value: bool = True,
) -> str:
    """st.metricの代わりに使う、罫線付きカード型メトリクスのHTMLを返す。"""
    accent = accent or BORDER
    value_font = FONT_MONO if mono_value else FONT_SANS
    sub_html = f'<div style="margin-top:.3rem; font-size:.8rem; color:{MUTED};">{esc(sub)}</div>' if sub else ""
    return (
        f'<div style="background:{SURFACE}; border:1px solid {BORDER}; '
        f"border-left:3px solid {accent}; border-radius:.375rem; "
        f'padding:.85rem 1rem;">'
        f'<div style="font-size:.75rem; letter-spacing:.04em; color:{MUTED}; '
        f'text-transform:uppercase;">{esc(label)}</div>'
        f'<div style="margin-top:.25rem; font-family:{value_font}; font-weight:600; '
        f'font-size:1.5rem; color:{INK}; font-variant-numeric:tabular-nums;">{esc(value)}</div>'
        f"{sub_html}"
        f"</div>"
    )


def section_divider_html() -> str:
    """見出し下に引くゴールドの罫線（このアプリのシグネチャ要素）。"""
    return (
        f'<div style="height:2px; width:100%; margin:.15rem 0 1rem 0; '
        f"background:linear-gradient(90deg, {GOLD} 0%, {sentiment_bg(GOLD, 0.15)} 70%, "
        f'transparent 100%);"></div>'
    )


def global_css() -> str:
    """アプリ全体に適用するグローバルCSS。main()の先頭でst.markdownに渡す。"""
    return f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500;600&display=swap');

html, body, [class*="css"] {{
    font-family: {FONT_SANS};
}}

/* ── ヘッダー / ヒーロー ─────────────────────────────── */
.app-hero {{
    display:flex; align-items:flex-end; justify-content:space-between;
    flex-wrap:wrap; gap:.75rem; margin-bottom:.4rem;
}}
.app-hero h1 {{
    font-family:{FONT_SANS}; font-weight:700; font-size:1.9rem; margin:0;
    color:{INK}; letter-spacing:-.01em;
}}
.app-hero .subtitle {{
    font-family:{FONT_MONO}; font-size:.82rem; color:{MUTED}; margin-top:.2rem;
    letter-spacing:.03em;
}}
.compliance-badge {{
    font-family:{FONT_MONO}; font-size:.7rem; letter-spacing:.05em;
    color:{MUTED}; border:1px solid {BORDER}; border-radius:.3rem;
    padding:.3rem .6rem; white-space:nowrap; text-transform:uppercase;
}}

/* ── 見出しにゴールドの罫線を添える（シグネチャ要素） ───── */
h2, h3 {{
    font-family:{FONT_SANS}; font-weight:600; color:{INK};
    border-bottom:2px solid {GOLD}; padding-bottom:.4rem;
}}
h4, h5 {{
    font-family:{FONT_SANS}; font-weight:600; color:{INK};
    border-bottom:1px solid {BORDER}; padding-bottom:.3rem;
}}

/* ── サイドバー ──────────────────────────────────────── */
[data-testid="stSidebar"] {{
    background:{SIDEBAR_BG};
    border-right:1px solid {BORDER};
}}
[data-testid="stSidebar"] h2 {{
    font-family:{FONT_MONO}; font-size:.78rem; letter-spacing:.12em;
    text-transform:uppercase; color:{GOLD}; border-bottom:1px solid {BORDER};
}}

/* ── st.metric（罫線カード化） ───────────────────────── */
[data-testid="stMetric"] {{
    background:{SURFACE}; border:1px solid {BORDER}; border-radius:.375rem;
    padding:.85rem 1rem;
}}
[data-testid="stMetricLabel"] {{
    font-size:.75rem; letter-spacing:.04em; text-transform:uppercase; color:{MUTED};
}}
[data-testid="stMetricValue"] {{
    font-family:{FONT_MONO}; font-variant-numeric:tabular-nums;
}}

/* ── タブ ────────────────────────────────────────────── */
.stTabs [data-baseweb="tab-list"] {{
    border-bottom:1px solid {BORDER};
    gap:1.5rem;
}}
.stTabs [data-baseweb="tab"] {{
    font-family:{FONT_SANS}; font-weight:500; color:{MUTED};
}}
.stTabs [aria-selected="true"] {{
    color:{INK} !important;
}}
.stTabs [data-baseweb="tab-highlight"] {{
    background-color:{GOLD} !important;
}}

/* ── ボタン ──────────────────────────────────────────── */
.stButton button[kind="primary"] {{
    background:{GOLD}; color:{BG}; border:1px solid {GOLD}; font-weight:600;
}}
.stButton button[kind="primary"]:hover {{
    background:{GOLD_BRIGHT}; border-color:{GOLD_BRIGHT}; color:{BG};
}}

/* ── 数値系プリミティブ ──────────────────────────────── */
.mono-num {{
    font-family:{FONT_MONO}; font-variant-numeric:tabular-nums;
}}

/* ── データフレーム内の数値も等幅に ──────────────────── */
[data-testid="stDataFrame"] * {{
    font-variant-numeric: tabular-nums;
}}

/* ── デプロイボタン等、ローカル個人利用では不要な要素を非表示 ─ */
[data-testid="stAppDeployButton"] {{
    display:none;
}}
</style>
"""
