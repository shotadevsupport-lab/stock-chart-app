# 📈 株チャート予測アプリ（抜粋: フロントエンド）

個人で作っている株価分析アプリ（Python、全体で約12,000行）から、画面（フロントエンド）のソースだけを抜き出したものです。

画面は、Python の Web アプリのフレームワークである [Streamlit](https://streamlit.io/) で書いています。HTML や JavaScript のファイルはありません。
見た目を整えるためのカードやバッジは、Python の中で HTML と CSS を組み立てています（[src/theme.py](src/theme.py)）。

**このブランチのファイルだけでは動きません。** 画面は、計算の部品（`src/` の株価の取得・指標・予測・答え合わせなど）を呼び出して、その結果を表示しています。
計算の部品のうち、予測の記録と答え合わせの部分は、このリポジトリの [main ブランチ](https://github.com/shotadevsupport-lab/stock-chart-app/tree/main) にあります。

**本アプリは投資助言ではありません。** 表示される情報は過去データに基づく統計的な参考情報です。

## 画面

| 個別銘柄の分析 | チャート（指標・売買の目安・値動きの予想の幅） |
|---|---|
| ![個別銘柄の分析](docs/images/single_ticker.png) | ![チャート](docs/images/chart.png) |
| **予測の答え合わせ（精度トラッキング）** | **IPO（新規上場）の判定** |
| ![精度トラッキング](docs/images/tracking.png) | ![IPO](docs/images/ipo.png) |

市場全体の状況（指数・為替・金利）の画面: [docs/images/market.png](docs/images/market.png)

## 読む順番（おすすめ）

| No. | ファイル | 見てほしいところ |
|---|---|---|
| 1 | [app.py](app.py) | 起動するファイル。サイドバーの設定と8つのタブを並べるだけにして、タブの中身はそれぞれのファイルに任せている |
| 2 | [ui/tracking_tab.py](ui/tracking_tab.py) | 予測の答え合わせの画面。的中率のカード（`_hit_rate_card`）に「毎回同じ答えを言った場合」の基準と AUC を添え、的中率だけで良し悪しを判断しないようにしている |
| 3 | [ui/chart.py](ui/chart.py) | Plotly のチャート（株価・出来高・RSI・MACD の4段）。決算と配当の印、売買の目安の線、予想の幅を重ねている |
| 4 | [src/theme.py](src/theme.py) | 色やフォントを1か所にまとめたもの（デザイントークン）。画面のコードには色の値を直接書かない |

## 入っているファイル

| ファイル | 中身 |
|---|---|
| [app.py](app.py) | 起動、サイドバー、8つのタブの並び |
| [ui/single_ticker_tab.py](ui/single_ticker_tab.py) | 「個別銘柄分析」タブ。チャート、採点、AI 予測、売買の目安 |
| [ui/chart.py](ui/chart.py) | ローソク足のチャート |
| [ui/stock_details.py](ui/stock_details.py) | チャートの下の欄（配当・決算、市場との比較、アナリスト、信用残、米国株の需給） |
| [ui/market_tab.py](ui/market_tab.py) | 「市場の状況」タブ（指数・金利・為替、市場の予定） |
| [ui/favorites_tab.py](ui/favorites_tab.py) | 「お気に入り」タブ（登録、メモ、採点の順位） |
| [ui/portfolio_tab.py](ui/portfolio_tab.py) | 「保有銘柄」タブ（損益、売却スコア、登録・編集・削除） |
| [ui/screening_tab.py](ui/screening_tab.py) | 「銘柄スクリーニング」タブ（多くの銘柄をまとめて採点し、順に並べる） |
| [ui/ipo_tab.py](ui/ipo_tab.py) | 「IPO（新規上場）」タブ（判定、申し込む価格、過去の検証結果） |
| [ui/tracking_tab.py](ui/tracking_tab.py) | 「精度トラッキング」タブ（的中率のカードと推移のグラフ） |
| [ui/help_tab.py](ui/help_tab.py) | 「使い方・免責事項」タブ |
| [ui/common.py](ui/common.py) | タブで共通に使う部品（数字の書式、色の向き、値動きの予想のカード） |
| [src/theme.py](src/theme.py) | 配色・フォント、カードやバッジの HTML、全体の CSS、チャートのテーマ |
| [.streamlit/config.toml](.streamlit/config.toml) | 画面全体のテーマ（Streamlit の設定） |
| [docs/images/](docs/images/) | 画面の写真 |

## 画面のコードで気をつけたこと

| 気をつけたこと | どうしたか | 例 |
|---|---|---|
| 画面と計算を混ぜない | 画面（`ui/`）は計算の部品を呼んで表示するだけにした。計算は画面に依存しないので、テストや毎朝の自動実行からも同じ部品を使える | [ui/screening_tab.py](ui/screening_tab.py) は `screener.run_screening` の結果を表示するだけ |
| 色の意味をそろえる | プラス（上昇・買い）は青、マイナス（下落・売り）は赤に統一し、色の値は `theme.py` のトークンにまとめた | [ui/common.py](ui/common.py) の `direction_color` |
| 入力された文字を安全に表示する | HTML に埋め込む前に、必ずエスケープする | [src/theme.py](src/theme.py) の `esc` |
| 操作のたびに重くならないようにする | Streamlit は操作のたびにスクリプト全体を実行し直すので、重い処理はキャッシュかボタンのあとに置き、結果は `st.session_state` に残す | [ui/screening_tab.py](ui/screening_tab.py)、[app.py](app.py) のコメント |

## 使った技術

- Python 3.11
- Streamlit（画面）、Plotly（チャート）、pandas（表）
