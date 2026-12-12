# 📈 株チャート予測アプリ（抜粋: 予測の記録と答え合わせ）

個人で作っている株価分析アプリ（Python / Streamlit、全体で約12,000行）から、中心の機能だけを抜き出したリポジトリです。

抜き出したのは、**毎日の予測を自動で記録し、期限が来たら実際の値動きと答え合わせをして、本当に当たっているのかを確かめ続ける**部分です。
画面、毎朝の自動実行、検証（バックテスト）のスクリプトなど、ほかの部分もお見せできます。必要でしたらお知らせください。

**本アプリは投資助言ではありません。** 表示される情報は過去データに基づく統計的な参考情報です。

## 読む順番（おすすめ）

| No. | ファイル | 見てほしいところ |
|---|---|---|
| 1 | [src/tracking.py](src/tracking.py) | 毎日の予測を記録し、期限が来たら答え合わせする仕組み。的中率を「毎回同じ答えを言った場合」（基準、`_baseline_rate`）や AUC（`_auc`）と比べ、見かけの的中率にだまされないようにしている |
| 2 | [src/price_level_tracking.py](src/price_level_tracking.py) | 買い目安・利益確定・損切りの答え合わせ。期限の日の終値だけでなく、記録した日から期限までの毎日の高値・安値をたどって判定する |
| 3 | [src/signals.py](src/signals.py) の `score_latest` | 検証の結果「上げ下げはほとんど当てられない」と分かったので、成績が同じでより単純な採点に切り替えた経緯（コメントに根拠と限界を書いている） |
| 4 | [src/ml_model.py](src/ml_model.py) | AI の学習で、未来のデータが混ざらないように、時間の順で学習用と検証用を分けている |
| 5 | [tests/](tests/) | 決まりごとをテストで確かめている。例: [tests/test_price_level_tracking.py](tests/test_price_level_tracking.py) の `test_same_day_touch_is_counted_as_stop_loss`（同じ日に利益確定と損切りの両方に届いたら、甘く見積もらずに損切りとみなす） |

## 取り組んだこと

| 課題 | どうしたか | 主なコード |
|---|---|---|
| 予測が本当に当たっているか分からない | 毎日の予測を CSV に記録し、期限（5営業日後）が来たら実際の値動きと答え合わせする仕組みを作った | [src/tracking.py](src/tracking.py) |
| 的中率だけでは良し悪しが分からない | 「毎回同じ答えを言った場合の的中率」（基準）と AUC を並べて出し、基準を上回っているかで判断するようにした | [src/tracking.py](src/tracking.py) の `_baseline_rate`・`_auc` |
| 売買の目安は「いつ届くか」で結果が変わる | 期限の日の終値1点ではなく、期間中の高値・安値の経路をたどる。同じ日に両方に届いたときは損切りとみなす | [src/price_level_tracking.py](src/price_level_tracking.py) |
| 検証の結果、上げ下げはほとんど当てられないと分かった | 結果を隠さず、テクニカルの採点を、成績が同じでより単純な形（直近5日の値動きの逆）に切り替えた | [src/signals.py](src/signals.py) |
| AI の精度が高く出すぎる（未来のデータで過去を当ててしまう） | 学習用と検証用のデータを、ランダムではなく時間の順で分けた | [src/ml_model.py](src/ml_model.py) |
| 実行の時刻や株式分割で結果が変わる | 確定した終値だけを使い、分割があれば株数を換算してから答え合わせする | [src/data_fetcher.py](src/data_fetcher.py) |

## 入っているファイル

| 場所 | 中身 |
|---|---|
| [src/tracking.py](src/tracking.py) | 上げ下げの予測の記録・答え合わせ・集計 |
| [src/price_level_tracking.py](src/price_level_tracking.py) | 買い目安・利益確定・損切りの記録・答え合わせ・集計 |
| [src/signals.py](src/signals.py) | テクニカルの採点と、売買の目安の計算 |
| [src/indicators.py](src/indicators.py) | テクニカル指標（移動平均、RSI、MACD など） |
| [src/ml_model.py](src/ml_model.py) | AI（勾配ブースティング）による上昇確率の予測 |
| [src/data_fetcher.py](src/data_fetcher.py) | 株価の取得（yfinance）、確定していない当日の足の除外、株式分割の換算 |
| [src/tickers.py](src/tickers.py) | 予測する銘柄の一覧 |
| [tests/](tests/) | テスト（pytest）。ネットワークにつながず、作った株価で動く |
| [pyproject.toml](pyproject.toml) | コーディング規約（ruff）と型の確認（mypy）の設定 |
| [.github/workflows/tests.yml](.github/workflows/tests.yml) | push するたびに、規約の確認・型の確認・テストを GitHub Actions で動かす |

入っていないもの: 画面（`app.py`、`ui/`）、毎朝の自動実行と検証のスクリプト（`scripts/`）、IPO の判定・スクリーニング・市場の状況などのほかの機能、データと予測の記録。

## テストの動かし方

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest                # テスト
ruff check .          # コーディング規約の確認
ruff format --check . # 書式の確認
mypy                  # 型の確認
```

## 使った技術

- Python 3.11、pandas、NumPy
- scikit-learn（勾配ブースティング、AUC）
- yfinance（株価の取得）
- pytest、pytest-cov、GitHub Actions（テストの自動実行とカバレッジ）
- ruff（PEP 8 に沿ったコーディング規約の確認と自動整形）、mypy（型の確認）
