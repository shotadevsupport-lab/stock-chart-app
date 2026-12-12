"""スクリーニング対象となる銘柄ユニバースの定義。

ここに列挙した銘柄はあくまでデフォルトの候補リスト。
アプリ画面からカンマ区切りで独自の銘柄コードを追加/上書きすることもできる。
"""

import csv
import functools
from pathlib import Path

_JP_PRIME_CSV = Path(__file__).resolve().parent.parent / "data" / "jp_prime_universe.csv"
_LOW_PRICE_CSV = Path(__file__).resolve().parent.parent / "data" / "low_price_universe.csv"

# 日本株（東証プライム主要銘柄・日経225構成銘柄を中心に抜粋）
# 銘柄を足す・入れ替えるときはここを直す（毎日の予測の記録とスクリーニングの対象になる）
JP_UNIVERSE: dict[str, str] = {
    "7203.T": "トヨタ自動車",
    "6758.T": "ソニーグループ",
    "9984.T": "ソフトバンクグループ",
    "6861.T": "キーエンス",
    "8306.T": "三菱UFJフィナンシャル・グループ",
    "6098.T": "リクルートホールディングス",
    "9432.T": "日本電信電話",
    "9433.T": "KDDI",
    "4063.T": "信越化学工業",
    "8035.T": "東京エレクトロン",
    "6501.T": "日立製作所",
    "6702.T": "富士通",
    "6503.T": "三菱電機",
    "7267.T": "本田技研工業",
    "7011.T": "三菱重工業",
    "8058.T": "三菱商事",
    "8031.T": "三井物産",
    "8001.T": "伊藤忠商事",
    "8002.T": "丸紅",
    "8053.T": "住友商事",
    "9983.T": "ファーストリテイリング",
    "4661.T": "オリエンタルランド",
    "4502.T": "武田薬品工業",
    "4568.T": "第一三共",
    "4519.T": "中外製薬",
    "6367.T": "ダイキン工業",
    "6902.T": "デンソー",
    "7741.T": "HOYA",
    "6981.T": "村田製作所",
    "6954.T": "ファナック",
    "6752.T": "パナソニックホールディングス",
    "5108.T": "ブリヂストン",
    "4543.T": "テルモ",
    "8316.T": "三井住友フィナンシャルグループ",
    "8411.T": "みずほフィナンシャルグループ",
    "8766.T": "東京海上ホールディングス",
    "8801.T": "三井不動産",
    "8802.T": "三菱地所",
    "9020.T": "東日本旅客鉄道",
    "9022.T": "東海旅客鉄道",
    "9021.T": "西日本旅客鉄道",
    "9201.T": "日本航空",
    "9202.T": "ANAホールディングス",
    "2914.T": "日本たばこ産業",
    "2802.T": "味の素",
    "3382.T": "セブン&アイ・ホールディングス",
    "8267.T": "イオン",
    "9843.T": "ニトリホールディングス",
    "4901.T": "富士フイルムホールディングス",
    "6273.T": "SMC",
    "7751.T": "キヤノン",
    "6971.T": "京セラ",
    "6178.T": "日本郵政",
    "9434.T": "ソフトバンク",
    "4755.T": "楽天グループ",
    "3659.T": "ネクソン",
    "6920.T": "レーザーテック",
    "8630.T": "SOMPOホールディングス",
    "5401.T": "日本製鉄",
    "4307.T": "野村総合研究所",
}

# 米国株（S&P500 / NASDAQ100 主要銘柄を中心に抜粋）
US_UNIVERSE: dict[str, str] = {
    "AAPL": "Apple",
    "MSFT": "Microsoft",
    "GOOGL": "Alphabet (Class A)",
    "AMZN": "Amazon.com",
    "NVDA": "NVIDIA",
    "META": "Meta Platforms",
    "TSLA": "Tesla",
    "AVGO": "Broadcom",
    "BRK-B": "Berkshire Hathaway",
    "JPM": "JPMorgan Chase",
    "V": "Visa",
    "MA": "Mastercard",
    "UNH": "UnitedHealth Group",
    "LLY": "Eli Lilly",
    "XOM": "Exxon Mobil",
    "COST": "Costco Wholesale",
    "HD": "Home Depot",
    "PG": "Procter & Gamble",
    "JNJ": "Johnson & Johnson",
    "NFLX": "Netflix",
    "ABBV": "AbbVie",
    "BAC": "Bank of America",
    "KO": "Coca-Cola",
    "PEP": "PepsiCo",
    "ADBE": "Adobe",
    "CRM": "Salesforce",
    "AMD": "Advanced Micro Devices",
    "ORCL": "Oracle",
    "TMO": "Thermo Fisher Scientific",
    "MCD": "McDonald's",
    "CSCO": "Cisco Systems",
    "ABT": "Abbott Laboratories",
    "WMT": "Walmart",
    "DIS": "Walt Disney",
    "INTC": "Intel",
    "QCOM": "Qualcomm",
    "TXN": "Texas Instruments",
    "IBM": "IBM",
    "PFE": "Pfizer",
    "NKE": "Nike",
    "INTU": "Intuit",
    "AMAT": "Applied Materials",
    "GE": "General Electric",
    "CAT": "Caterpillar",
    "UBER": "Uber Technologies",
    "PM": "Philip Morris International",
    "SPGI": "S&P Global",
    "NOW": "ServiceNow",
    "BA": "Boeing",
    "GS": "Goldman Sachs",
    "PYPL": "PayPal",
    "SBUX": "Starbucks",
    "BKNG": "Booking Holdings",
    "PLTR": "Palantir Technologies",
    "MU": "Micron Technology",
    "SHOP": "Shopify",
    "COIN": "Coinbase Global",
    "SNOW": "Snowflake",
    "ARM": "Arm Holdings",
    "SMCI": "Super Micro Computer",
    "NET": "Cloudflare",
}


def get_universe(market: str) -> dict[str, str]:
    """market: '日本株' / '米国株' / '両方' に応じた銘柄辞書を返す。"""
    if market == "日本株":
        return dict(JP_UNIVERSE)
    if market == "米国株":
        return dict(US_UNIVERSE)
    # 呼び出し側で書き換えても元のリストが変わらないように、写しを返す
    merged = dict(JP_UNIVERSE)
    merged.update(US_UNIVERSE)
    return merged


@functools.lru_cache(maxsize=1)
def get_jp_prime_universe() -> dict[str, str]:
    """東証プライム市場の全銘柄（コード→銘柄名）を返す。

    data/jp_prime_universe.csv（scripts/update_jp_prime_universe.py で生成）を読み込む。
    ファイルが存在しない場合は空の辞書を返す。
    """
    universe: dict[str, str] = {}
    if not _JP_PRIME_CSV.exists():
        return universe

    with _JP_PRIME_CSV.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            code = row["code"].strip()
            name = row["name"].strip()
            if code:
                universe[code] = name
    return universe


def screen_low_price_jp_universe(max_price: float = 1000.0) -> dict[str, str]:
    """東証プライム全銘柄（get_jp_prime_universe）の現在値を取得し、
    max_price円以下の銘柄だけを抽出して data/low_price_universe.csv に保存する。

    約1,600銘柄分の価格取得が発生するため数分かかる。結果はCSVにキャッシュされ、
    以降は get_low_price_jp_universe() で再取得なしに読み込める。
    """
    from .data_fetcher import fetch_history  # 循環importを避けるための遅延import

    prime = get_jp_prime_universe()
    result: dict[str, str] = {}
    for code, name in prime.items():
        df = fetch_history(code, period="5d")
        if df.empty:
            continue
        price = float(df["Close"].iloc[-1])
        if price <= max_price:
            result[code] = name

    _LOW_PRICE_CSV.parent.mkdir(parents=True, exist_ok=True)
    # Excel でも文字化けしないように、BOM つきの UTF-8 で書く
    with _LOW_PRICE_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["code", "name"])
        for code, name in result.items():
            writer.writerow([code, name])

    get_low_price_jp_universe.cache_clear()  # 書き直したので、読み込みのキャッシュを捨てて次回は読み直す
    return result


@functools.lru_cache(maxsize=1)
def get_low_price_jp_universe() -> dict[str, str]:
    """screen_low_price_jp_universe() が生成したキャッシュ（data/low_price_universe.csv）を読み込む。

    ファイルが存在しない場合は空の辞書を返す（先に screen_low_price_jp_universe() の実行が必要）。
    """
    universe: dict[str, str] = {}
    if not _LOW_PRICE_CSV.exists():
        return universe

    with _LOW_PRICE_CSV.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            code = row["code"].strip()
            name = row["name"].strip()
            if code:
                universe[code] = name
    return universe
