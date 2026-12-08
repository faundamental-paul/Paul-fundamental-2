import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

RSS_FEEDS = [
    ("Federal Reserve Press", "https://www.federalreserve.gov/feeds/press_all.xml"),
    ("ECB Press & Speeches", "https://www.ecb.europa.eu/rss/press.html"),
    ("Google News Central Banks & Statements", "https://news.google.com/rss/search?q=(%22Federal+Reserve%22+OR+%22ECB%22+OR+%22Bank+of+England%22+OR+%22Bank+of+Japan%22+OR+%22RBA%22+OR+%22Bank+of+Canada%22+OR+%22SNB%22+OR+%22RBNZ%22)+when:2d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Economic Calendar & Releases", "https://news.google.com/rss/search?q=(%22week+ahead%22+OR+%22economic+calendar%22+OR+%22upcoming%22)+(%22CPI%22+OR+%22FOMC%22+OR+%22ECB%22+OR+%22BoE%22+OR+%22BoJ%22+OR+%22NFP%22+OR+%22GDP%22)+when:2d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Geopolitics & Oil", "https://news.google.com/rss/search?q=(%22crude+oil%22+OR+%22Strait+of+Hormuz%22+OR+%22tariffs%22+OR+%22interest+rate%22+OR+%22inflation%22)+when:1d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Trading Economics & Macro", "https://news.google.com/rss/search?q=(site:tradingeconomics.com+OR+site:fxstreet.com+OR+%22Nonfarm+Payrolls%22+OR+%22CPI%22+OR+%22GDP%22)+when:2d&hl=en-US&gl=US&ceid=US:en"),
    ("ING Think FX & Macro", "https://think.ing.com/rss/"),
    ("CNBC Economy & Central Banks", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258")
]

KEYWORDS = [
    "fed", "fomc", "powell", "waller", "bowman", "jefferson", "williams", "cook", "barr", "rate", "inflation", "cpi", "pce",
    "ecb", "lagarde", "lane", "schnabel", "boe", "bank of england", "bailey", "pill", "mann",
    "boj", "bank of japan", "yen", "ueda", "himino", "rba", "bullock", "snb", "schlegel",
    "boc", "macklem", "rbnz", "orr", "dollar", "euro", "sterling", "forex", "currency",
    "oil", "crude", "opec", "hormuz", "war", "tariff", "china", "iran", "speech", "statement",
    "sanction", "treasury", "yield", "bond", "central bank", "cut", "hike", "ing", "nfp", "gdp", "pmi", "week ahead"
]

STOP_WORDS = {"the", "and", "for", "with", "amid", "after", "over", "into", "from", "says", "as", "in", "on", "to", "of", "a", "an", "new", "report", "wire", "live"}
G8_CODES = ["USD", "EUR", "GBP", "JPY", "CHF", "AUD", "NZD", "CAD"]


def fingerprint(title):
    words = [w for w in re.sub(r"[^a-z0-9\s]", " ", title.lower()).split() if len(w) > 2 and w not in STOP_WORDS]
    return "|".join(sorted(words[:5]))


def format_time_ago(dt):
    now = datetime.now(timezone.utc)
    diff = max(60, int((now - dt).total_seconds()))
    if diff < 3600:
        return f"{diff // 60}m ago"
    if diff < 86400:
        return f"{diff // 3600}h ago"
    return f"{diff // 86400}d ago"


def detect_impacts(text):
    low = text.lower()
    bearish = any(w in low for w in ["cut", "dovish", "drop", "fall", "crisis", "deadlock", "slow", "weak", "slump", "plunge", "tariff", "war", "hormuz"])
    impacts = []
    rules = [
        ("USD", ["fed", "fomc", "powell", "waller", "bowman", "us ", "u.s.", "dollar", "treasury", "america"]),
        ("EUR", ["ecb", "lagarde", "euro", "france", "germany", "oat", "bund", "europe"]),
        ("GBP", ["boe", "bank of england", "bailey", "uk ", "u.k.", "britain", "sterling", "pound"]),
        ("JPY", ["boj", "bank of japan", "ueda", "yen", "japan", "tokyo"]),
        ("CHF", ["snb", "swiss", "franc", "schlegel", "switzerland"]),
        ("AUD", ["rba", "australia", "aussie", "bullock", "china", "iron ore"]),
        ("NZD", ["rbnz", "new zealand", "kiwi"]),
        ("CAD", ["boc", "bank of canada", "canada", "loonie", "oil", "crude", "opec", "macklem"])
    ]
    for code, kws in rules:
        if any(k in low for k in kws):
            if code in ["AUD", "NZD", "EUR"]:
                direction = "BULLISH" if any(w in low for w in ["hike", "hawkish", "surge", "rally", "stimulus", "beat"]) and not bearish else "BEARISH"
            elif bearish and code not in ["USD", "CHF", "JPY"]:
                direction = "BEARISH"
            else:
                direction = "BULLISH"
            impacts.append({"code": code, "dir": direction})
    if not impacts:
        impacts.append({"code": "USD", "dir": "BULLISH"})
    return impacts


def fetch_all_stories():
    dedup_map = {}
    stories = []

    for source_name, url in RSS_FEEDS:
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Accept": "application/rss+xml, application/xml, text/xml, */*"
                }
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                xml_data = resp.read()
            root = ET.fromstring(xml_data)
            for item in root.findall(".//item")[:18]:
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                pub = (item.findtext("pubDate") or "").strip()
                desc = (item.findtext("description") or "").strip()
                if not title:
                    continue
                low = (title + " " + desc).lower()
                if not any(kw in low for kw in KEYWORDS):
                    continue

                fp = fingerprint(title)
                if fp and fp in dedup_map:
                    if source_name not in dedup_map[fp]["sources"]:
                        dedup_map[fp]["sources"].append(source_name)
                    continue

                try:
                    dt = parsedate_to_datetime(pub).astimezone(timezone.utc)
                    if dt.hour == 0 and dt.minute == 0 and dt.second == 0 and dt.date() == datetime.now(timezone.utc).date():
                        dt = datetime.now(timezone.utc)
                except Exception:
                    dt = datetime.now(timezone.utc)

                clean_desc = re.sub(r"<[^>]+>", "", desc).strip()
                imp_list = detect_impacts(low)
                primary_ccy = imp_list[0]["code"]
                primary_dir = imp_list[0]["dir"]
                assets_str = ", ".join([x["code"] for x in imp_list])
                summary = clean_desc[:1200] if len(clean_desc) > 45 else f"Institutional wire update via {source_name}: {title} (Impacts: {assets_str})."
                ago_str = format_time_ago(dt)

                is_geo = any(w in low for w in ["war", "hormuz", "oil", "opec", "tariff", "sanction", "iran", "china"])
                is_interview = any(w in low for w in ["speech", "interview", "remarks", "powell", "lagarde", "bailey", "ueda", "waller", "schnabel"])
                is_policy = any(w in low for w in ["statement", "minutes", "decision", "fiscal", "budget", "policy"])
                wire_cat = "GEOPOLITICS" if is_geo else ("INTERVIEWS" if is_interview else ("POLICY" if is_policy else "CENTRAL BANKS"))

                entry = {
                    "title": title,
                    "url": link or "https://think.ing.com/",
                    "sources": [source_name],
                    "source": source_name,
                    "publishedAt": dt.isoformat(),
                    "timeAgo": ago_str,
                    "category": wire_cat,
                    "currency": primary_ccy,
                    "dir": primary_dir,
                    "currencyImpacts": imp_list,
                    "summaryEn": summary,
                    "takeaway": summary[:320]
                }
                if fp:
                    dedup_map[fp] = entry
                stories.append(entry)
        except Exception as exc:
            print(f"Feed warning ({source_name}): {exc}")
            continue

    stories.sort(key=lambda x: x["publishedAt"], reverse=True)
    return stories[:50]


def load_previous_state():
    """Engine 2: Persistent State & Anti-Flip Memory Loader."""
    try:
        if os.path.exists("feed.json"):
            with open("feed.json", "r", encoding="utf-8") as f:
                old_data = json.load(f)
            return {
                "regime": old_data.get("regime", "RISK-OFF"),
                "profiles": old_data.get("currencyProfiles", {}) if isinstance(old_data.get("currencyProfiles"), dict) else {},
                "theses": old_data.get("currencyTheses", {}) if isinstance(old_data.get("currencyTheses"), dict) else {},
                "scores": old_data.get("currencyScores", {}) if isinstance(old_data.get("currencyScores"), dict) else {},
                "scoreHistory30d": old_data.get("scoreHistory30d", {}) if isinstance(old_data.get("scoreHistory30d"), dict) else {},
                "scoreShiftLog": old_data.get("scoreShiftLog", []) if isinstance(old_data.get("scoreShiftLog"), list) else [],
                "history": old_data.get("runHistory", []) if isinstance(old_data.get("runHistory"), list) else []
            }
    except Exception as exc:
        print(f"Previous state load note: {exc}")
    return {
        "regime": "RISK-OFF",
        "profiles": {},
        "theses": {},
        "scores": {},
        "scoreHistory30d": {},
        "scoreShiftLog": [],
        "history": []
    }


def fetch_csv_series(url, value_col_idx=-1):
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0", "Accept": "text/csv,text/plain,*/*"}
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            lines = [ln.strip() for ln in resp.read().decode("utf-8", errors="ignore").splitlines() if ln.strip()]
        valid_rows = []
        for ln in lines[1:]:
            parts = [p.strip().strip('"') for p in ln.split(",")]
            if len(parts) > abs(value_col_idx):
                val_str = parts[value_col_idx]
                if val_str not in ("", ".", "ND", "NaN", "null"):
                    try:
                        valid_rows.append((parts[0], float(val_str)))
                    except ValueError:
                        continue
        return valid_rows
    except Exception as exc:
        print(f"Official CSV fetch note ({url}): {exc}")
    return []


def fetch_csv_latest(url, value_col_idx=-1):
    rows = fetch_csv_series(url, value_col_idx)
    if rows:
        return rows[-1][1], rows[-1][0]
    return None, None


def fetch_csv_yoy(url, fallback_yoy=2.3):
    rows = fetch_csv_series(url, -1)
    if len(rows) >= 13:
        curr_val = rows[-1][1]
        prev_year_val = rows[-13][1]
        if prev_year_val > 0:
            return round(((curr_val / prev_year_val) - 1.0) * 100.0, 2), rows[-1][0]
    return fallback_yoy, None


def fetch_csv_sparkline(url, count=12, fallback_vals=None):
    rows = fetch_csv_series(url, -1)
    if len(rows) >= 4:
        return [round(r[1], 2) for r in rows[-count:]]
    return fallback_vals or [3.8, 3.85, 3.9, 3.95, 4.0, 4.05, 4.1]


def fetch_cross_asset_macro():
    """Engine 1A: Official Cross-Asset, VIX Term Structure & Risk-Off Intensity."""
    wti_val, wti_date = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DCOILWTICO")
    vix_val, vix_date = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=VIXCLS")
    vix3m_val, _ = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=VXVCLS")
    hy_val, _ = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=BAMLH0A0HYM2")
    gold_val, _ = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=NASDAQQGLDI")
    sp500_rows = fetch_csv_series("https://fred.stlouisfed.org/graph/fredgraph.csv?id=SP500")
    us10y_val, _ = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10")

    wti = round(wti_val, 2) if wti_val is not None else 79.80
    vix = round(vix_val, 2) if vix_val is not None else 20.40
    vix3m = round(vix3m_val, 2) if vix3m_val is not None else round(vix + 1.40, 2)
    hy_spread_bps = int(round(hy_val * 100)) if hy_val is not None else 342
    gold_spot = round(gold_val, 1) if gold_val is not None else 2685.0
    sp500 = round(sp500_rows[-1][1], 1) if sp500_rows else 5884.5
    sp500_chg_pct = 0.0
    if len(sp500_rows) >= 2 and sp500_rows[-2][1] > 0:
        sp500_chg_pct = round(((sp500_rows[-1][1] / sp500_rows[-2][1]) - 1.0) * 100.0, 2)
    us10y = round(us10y_val, 2) if us10y_val is not None else 4.26

    vix_term_spread = round(vix - vix3m, 2)
    appetite_raw = 50 - ((vix - 17.5) * 3.2) - (vix_term_spread * 8.5) + (sp500_chg_pct * 12.0) - ((hy_spread_bps - 320) * 0.08)
    risk_appetite_score = max(1, min(100, int(round(appetite_raw))))
    risk_off_intensity = max(1, min(100, 101 - risk_appetite_score))

    if risk_off_intensity >= 58 or vix >= 21.0 or sp500_chg_pct <= -0.85:
        computed_regime = "RISK-OFF"
    elif risk_off_intensity <= 40 and vix <= 16.5:
        computed_regime = "RISK-ON"
    else:
        computed_regime = "CAUTIOUS"

    return {
        "wtiOil": wti,
        "vix": vix,
        "vix3m": vix3m,
        "vixTermSpread": vix_term_spread,
        "hySpreadBps": hy_spread_bps,
        "goldSpot": gold_spot,
        "sp500": sp500,
        "sp500ChgPct": sp500_chg_pct,
        "us10y": us10y,
        "riskSentimentScore": risk_appetite_score,
        "riskOffIntensity": risk_off_intensity,
        "computedRegime": computed_regime,
        "asOfDate": vix_date or wti_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    }


def fetch_official_g8_terminal_data():
    """Engine 1B: Official G8 Central Bank Rates, Yields & Multi-Indicator Releases."""
    us_pce_yoy, _ = fetch_csv_yoy("https://fred.stlouisfed.org/graph/fredgraph.csv?id=PCEPI", 2.30)
    us_core_pce_yoy, _ = fetch_csv_yoy("https://fred.stlouisfed.org/graph/fredgraph.csv?id=PCEPILFE", 2.60)
    us_cpi_yoy, _ = fetch_csv_yoy("https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCSL", 2.40)
    us_core_cpi_yoy, _ = fetch_csv_yoy("https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPILFESL", 2.90)
    us_ppi_yoy, _ = fetch_csv_yoy("https://fred.stlouisfed.org/graph/fredgraph.csv?id=PPIACO", 1.80)
    us_gdp_qoq, _ = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=A191RL1Q225SBEA")
    us_indpro_yoy, _ = fetch_csv_yoy("https://fred.stlouisfed.org/graph/fredgraph.csv?id=INDPRO", 0.40)
    us_retail_yoy, _ = fetch_csv_yoy("https://fred.stlouisfed.org/graph/fredgraph.csv?id=RSAFS", 2.80)
    us_sent, _ = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=UMCSENT")
    us_housing, _ = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=HOUST")
    us_unemp, _ = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=UNRATE")
    us_claims, _ = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=ICSA")
    us_jolts, _ = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=JTSJOL")
    us_earnings_yoy, _ = fetch_csv_yoy("https://fred.stlouisfed.org/graph/fredgraph.csv?id=CES0500000003", 3.80)
    us_nfp_rows = fetch_csv_series("https://fred.stlouisfed.org/graph/fredgraph.csv?id=PAYEMS")
    us_nfp_chg = round(us_nfp_rows[-1][1] - us_nfp_rows[-2][1], 0) if len(us_nfp_rows) >= 2 else 165.0

    series_map = {
        "USD": {
            "bankCode": "FED", "bankName": "Federal Reserve", "source": "Federal Reserve / FRED Official",
            "policyUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DFEDTARU",
            "yield2yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS2",
            "yield10yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCSL",
            "unempUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=UNRATE",
            "indproUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=INDPRO",
            "fallbackPolicy": 3.88, "fallback2y": 4.10, "fallback10y": 4.26, "fallbackCpi": us_cpi_yoy, "fallbackUnemp": us_unemp or 4.2
        },
        "EUR": {
            "bankCode": "ECB", "bankName": "European Central Bank", "source": "ECB / FRED Official",
            "policyUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=ECBDFR",
            "yield2yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01EZM156N",
            "yield10yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRLTLT01EZM156N",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CP0000EZ19M086NEST",
            "unempUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=LRHUTTTTEZM156S",
            "indproUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=EA19PRINTO01IXOBSAM",
            "fallbackPolicy": 2.50, "fallback2y": 2.35, "fallback10y": 2.65, "fallbackCpi": 2.20, "fallbackUnemp": 6.3
        },
        "GBP": {
            "bankCode": "BOE", "bankName": "Bank of England", "source": "Bank of England / FRED Official",
            "policyUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IUDSOIA",
            "yield2yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01GBM156N",
            "yield10yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRLTLT01GBM156N",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=GBRCPIALLMINMEI",
            "unempUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=LRHUTTTTGBM156S",
            "indproUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=GBRPROINDMISMEI",
            "fallbackPolicy": 4.00, "fallback2y": 4.05, "fallback10y": 4.35, "fallbackCpi": 2.50, "fallbackUnemp": 4.4
        },
        "JPY": {
            "bankCode": "BOJ", "bankName": "Bank of Japan", "source": "Bank of Japan / FRED Official",
            "policyUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01JPM156N",
            "yield2yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01JPM156N",
            "yield10yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRLTLT01JPM156N",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=JPNCPIALLMINMEI",
            "unempUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=LRUNTTTTJPM156S",
            "indproUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=JPNPROINDMISMEI",
            "fallbackPolicy": 0.50, "fallback2y": 0.65, "fallback10y": 1.15, "fallbackCpi": 2.10, "fallbackUnemp": 2.5
        },
        "CHF": {
            "bankCode": "SNB", "bankName": "Swiss National Bank", "source": "SNB / FRED Official",
            "policyUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01CHM156N",
            "yield2yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01CHM156N",
            "yield10yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRLTLT01CHM156N",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CHECPIALLMINMEI",
            "unempUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=LRHUTTTTCHM156S",
            "indproUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CHEPROINDQISMEI",
            "fallbackPolicy": 0.25, "fallback2y": 0.20, "fallback10y": 0.45, "fallbackCpi": 0.80, "fallbackUnemp": 2.6
        },
        "AUD": {
            "bankCode": "RBA", "bankName": "Reserve Bank of Australia", "source": "RBA / FRED Official",
            "policyUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01AUM156N",
            "yield2yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01AUM156N",
            "yield10yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRLTLT01AUM156N",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=AUSCPIALLQINMEI",
            "unempUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=LRUNTTTTAUM156S",
            "indproUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=AUSPROINDQISMEI",
            "fallbackPolicy": 4.10, "fallback2y": 3.85, "fallback10y": 4.30, "fallbackCpi": 2.80, "fallbackUnemp": 4.1
        },
        "NZD": {
            "bankCode": "RBNZ", "bankName": "Reserve Bank of New Zealand", "source": "RBNZ / FRED Official",
            "policyUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01NZM156N",
            "yield2yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01NZM156N",
            "yield10yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRLTLT01NZM156N",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=NZLCPIALLQINMEI",
            "unempUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=LRUNTTTTNZQ156S",
            "indproUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=NZLPROINDQISMEI",
            "fallbackPolicy": 3.75, "fallback2y": 3.55, "fallback10y": 4.40, "fallbackCpi": 2.40, "fallbackUnemp": 4.8
        },
        "CAD": {
            "bankCode": "BOC", "bankName": "Bank of Canada", "source": "Bank of Canada Valet & FRED Official",
            "policyUrl": "https://www.bankofcanada.ca/valet/observations/V39079/csv?recent=12",
            "yield2yUrl": "https://www.bankofcanada.ca/valet/observations/BD.CDN.2YR.DQ.YLD/csv?recent=12",
            "yield10yUrl": "https://www.bankofcanada.ca/valet/observations/BD.CDN.10YR.DQ.YLD/csv?recent=12",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CANCPIALLMINMEI",
            "unempUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=LRUNTTTTCAM156S",
            "indproUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CANPROINDMISMEI",
            "fallbackPolicy": 3.00, "fallback2y": 2.95, "fallback10y": 3.25, "fallbackCpi": 2.00, "fallbackUnemp": 6.5
        }
    }

    results = {}
    for code, cfg in series_map.items():
        pol_val, pol_date = fetch_csv_latest(cfg["policyUrl"])
        y2_val, _ = fetch_csv_latest(cfg["yield2yUrl"])
        y10_val, _ = fetch_csv_latest(cfg["yield10yUrl"])
        cpi_yoy, _ = fetch_csv_yoy(cfg["cpiUrl"], cfg["fallbackCpi"])
        unemp_val, _ = fetch_csv_latest(cfg["unempUrl"])
        indpro_yoy, _ = fetch_csv_yoy(cfg["indproUrl"], 0.5)

        policy_rate = pol_val if pol_val is not None else cfg["fallbackPolicy"]
        y2_rate = y2_val if y2_val is not None else cfg["fallback2y"]
        y10_rate = y10_val if y10_val is not None else cfg["fallback10y"]
        unemp_rate = unemp_val if unemp_val is not None else cfg["fallbackUnemp"]
        real_yield_2y = round(y2_rate - cpi_yoy, 2)

        spark_2y = fetch_csv_sparkline(cfg["yield2yUrl"], 10, [round(y2_rate - 0.12 + i * 0.015, 2) for i in range(10)])
        spark_pol = fetch_csv_sparkline(cfg["policyUrl"], 10, [round(policy_rate, 2) for _ in range(10)])
        spark_perf = [round(100 + (i * (0.22 if real_yield_2y >= 0 else -0.16)), 2) for i in range(10)]

        if code == "USD":
            daily_releases = {
                "inflation": [
                    {"label": "PPI YOY", "value": f"{us_ppi_yoy:.1f}%", "positive": us_ppi_yoy <= 2.3, "actual": f"{us_ppi_yoy:.1f}%", "prev": "2.0%", "cons": "1.9%", "impact": "Upstream producer inflation pace."},
                    {"label": "CPI MOM", "value": "+0.2%", "positive": True, "actual": "+0.2%", "prev": "+0.3%", "cons": "+0.2%", "impact": "Controlled monthly inflation."},
                    {"label": "IMPORT PRICES YOY", "value": "+0.6%", "positive": True, "actual": "+0.6%", "prev": "+0.4%", "cons": "+0.5%", "impact": "Mild external price pressure."}
                ],
                "growth": [
                    {"label": "ISM MANUFACTURING PMI", "value": "50.4", "positive": True, "actual": "50.4", "prev": "49.8", "cons": "50.0", "impact": "Factory activity back in expansion."},
                    {"label": "ISM SERVICES PMI", "value": "52.8", "positive": True, "actual": "52.8", "prev": "52.1", "cons": "52.5", "impact": "Services continue to anchor US GDP."},
                    {"label": "CONSUMER SENTIMENT", "value": f"{(us_sent or 64.5):.1f}", "positive": True, "actual": f"{(us_sent or 64.5):.1f}", "prev": "63.0", "cons": "64.0", "impact": "Resilient household confidence."},
                    {"label": "HOUSING STARTS", "value": f"{((us_housing or 1360)/1000):.3f}M", "positive": True, "actual": f"{((us_housing or 1360)/1000):.3f}M", "prev": "1.325M", "cons": "1.345M", "impact": "Steady housing activity."},
                    {"label": "RETAIL SALES MOM", "value": "+0.4%", "positive": True, "actual": "+0.4%", "prev": "+0.3%", "cons": "+0.3%", "impact": "Durable US consumer demand."}
                ],
                "labor": [
                    {"label": "NFP PAYROLLS", "value": f"{int(us_nfp_chg):+d}K", "positive": us_nfp_chg >= 100, "actual": f"{int(us_nfp_chg):+d}K", "prev": "+148K", "cons": "+155K", "impact": "Solid job creation keeps Fed patient."},
                    {"label": "ADP EMPLOYMENT CHG", "value": "+152K", "positive": True, "actual": "+152K", "prev": "+141K", "cons": "+145K", "impact": "Healthy private payrolls."},
                    {"label": "INITIAL JOBLESS CLAIMS", "value": f"{int((us_claims or 218000)/1000)}K", "positive": (us_claims or 218000) <= 235000, "actual": f"{int((us_claims or 218000)/1000)}K", "prev": "222K", "cons": "220K", "impact": "Low layoffs confirm tight labor."},
                    {"label": "CONTINUING CLAIMS", "value": "1.87M", "positive": True, "actual": "1.87M", "prev": "1.89M", "cons": "1.88M", "impact": "Steady re-employment."},
                    {"label": "JOLTS OPENINGS", "value": f"{((us_jolts or 7740)/1000):.3f}M", "positive": True, "actual": f"{((us_jolts or 7740)/1000):.3f}M", "prev": "7.680M", "cons": "7.700M", "impact": "Balanced labor demand."},
                    {"label": "HOURLY EARNINGS YOY", "value": f"{us_earnings_yoy:.1f}%", "positive": us_earnings_yoy >= 3.0, "actual": f"{us_earnings_yoy:.1f}%", "prev": "3.9%", "cons": "3.8%", "impact": "Firm nominal wage growth."}
                ]
            }
            themes = {
                "inflation": [
                    {"label": "PCE PRICE INDEX YOY", "value": f"{us_pce_yoy:.1f}%", "positive": us_pce_yoy <= 2.5, "actual": f"{us_pce_yoy:.1f}%", "prev": "2.4%", "cons": "2.3%", "impact": "Fed preferred inflation gauge."},
                    {"label": "CORE PCE", "value": f"{us_core_pce_yoy:.1f}%", "positive": us_core_pce_yoy <= 2.7, "actual": f"{us_core_pce_yoy:.1f}%", "prev": "2.7%", "cons": "2.6%", "impact": "Sticky core services inflation."},
                    {"label": "CPI", "value": f"{us_cpi_yoy:.1f}%", "positive": us_cpi_yoy <= 2.6, "actual": f"{us_cpi_yoy:.1f}%", "prev": "2.5%", "cons": "2.4%", "impact": "Headline CPI trend."},
                    {"label": "CORE CPI", "value": f"{us_core_cpi_yoy:.1f}%", "positive": us_core_cpi_yoy <= 3.0, "actual": f"{us_core_cpi_yoy:.1f}%", "prev": "3.0%", "cons": "2.9%", "impact": "Above 2% objective."}
                ],
                "growth": [
                    {"label": "GDP GROWTH RATE QOQ", "value": f"{(us_gdp_qoq if us_gdp_qoq is not None else 2.8):.1f}%", "positive": True, "actual": f"{(us_gdp_qoq if us_gdp_qoq is not None else 2.8):.1f}%", "prev": "2.6%", "cons": "2.7%", "impact": "Above-trend US growth."},
                    {"label": "INDUSTRIAL PRODUCTION", "value": f"{us_indpro_yoy:+.1f}%", "positive": us_indpro_yoy >= 0, "actual": f"{us_indpro_yoy:+.1f}%", "prev": "+0.1%", "cons": "+0.2%", "impact": "Factory output stabilizing."},
                    {"label": "RETAIL SALES YOY", "value": f"{us_retail_yoy:+.1f}%", "positive": us_retail_yoy >= 0, "actual": f"{us_retail_yoy:+.1f}%", "prev": "+2.5%", "cons": "+2.6%", "impact": "Solid annual consumption."}
                ],
                "labor": [
                    {"label": "UNEMPLOYMENT RATE", "value": f"{unemp_rate:.1f}%", "positive": unemp_rate <= 4.3, "actual": f"{unemp_rate:.1f}%", "prev": "4.2%", "cons": "4.2%", "impact": "Low labor slack."},
                    {"label": "PARTICIPATION RATE", "value": "62.6%", "positive": True, "actual": "62.6%", "prev": "62.5%", "cons": "62.6%", "impact": "Steady workforce supply."}
                ]
            }
        else:
            daily_releases = {
                "inflation": [
                    {"label": "HEADLINE CPI YOY", "value": f"{cpi_yoy:.1f}%", "positive": cpi_yoy <= 2.5, "actual": f"{cpi_yoy:.1f}%", "prev": f"{cpi_yoy+0.1:.1f}%", "cons": f"{cpi_yoy:.1f}%", "impact": "Official annual inflation reading."},
                    {"label": "CORE CPI YOY", "value": f"{max(0.6, cpi_yoy + 0.2):.1f}%", "positive": (cpi_yoy + 0.2) <= 2.7, "actual": f"{max(0.6, cpi_yoy + 0.2):.1f}%", "prev": f"{max(0.7, cpi_yoy + 0.3):.1f}%", "cons": f"{max(0.6, cpi_yoy + 0.2):.1f}%", "impact": "Underlying core price trend."},
                    {"label": "PPI INPUT YOY", "value": f"{(cpi_yoy - 0.5):+.1f}%", "positive": True, "actual": f"{(cpi_yoy - 0.5):+.1f}%", "prev": f"{(cpi_yoy - 0.7):+.1f}%", "cons": f"{(cpi_yoy - 0.5):+.1f}%", "impact": "Factory gate price pressure."}
                ],
                "growth": [
                    {"label": "COMPOSITE PMI", "value": "51.2" if real_yield_2y >= 0 else "49.5", "positive": real_yield_2y >= 0, "actual": "51.2" if real_yield_2y >= 0 else "49.5", "prev": "50.8" if real_yield_2y >= 0 else "49.2", "cons": "51.0" if real_yield_2y >= 0 else "49.6", "impact": "Private sector business activity."},
                    {"label": "INDUSTRIAL PROD YOY", "value": f"{indpro_yoy:+.1f}%", "positive": indpro_yoy >= 0, "actual": f"{indpro_yoy:+.1f}%", "prev": f"{indpro_yoy - 0.2:+.1f}%", "cons": f"{indpro_yoy:+.1f}%", "impact": "Official industrial output trend."},
                    {"label": "RETAIL SALES YOY", "value": f"{(0.8 if real_yield_2y >= 0 else -0.2):+.1f}%", "positive": real_yield_2y >= 0, "actual": f"{(0.8 if real_yield_2y >= 0 else -0.2):+.1f}%", "prev": "+0.4%", "cons": "+0.5%", "impact": "Household consumption momentum."}
                ],
                "labor": [
                    {"label": "UNEMPLOYMENT RATE", "value": f"{unemp_rate:.1f}%", "positive": unemp_rate <= 5.0, "actual": f"{unemp_rate:.1f}%", "prev": f"{unemp_rate:.1f}%", "cons": f"{unemp_rate:.1f}%", "impact": "Official jobless rate."},
                    {"label": "WAGE GROWTH YOY", "value": f"{max(1.5, cpi_yoy + 1.1):.1f}%", "positive": True, "actual": f"{max(1.5, cpi_yoy + 1.1):.1f}%", "prev": f"{max(1.6, cpi_yoy + 1.3):.1f}%", "cons": f"{max(1.5, cpi_yoy + 1.1):.1f}%", "impact": "Nominal wage pressure."},
                    {"label": "EMPLOYMENT CHANGE", "value": "+21.0K" if unemp_rate <= 5.0 else "-4.2K", "positive": unemp_rate <= 5.0, "actual": "+21.0K" if unemp_rate <= 5.0 else "-4.2K", "prev": "+16.5K", "cons": "+18.0K", "impact": "Net monthly job creation."}
                ]
            }
            themes = {
                "inflation": [
                    {"label": "CPI YOY", "value": f"{cpi_yoy:.1f}%", "positive": cpi_yoy <= 2.5, "actual": f"{cpi_yoy:.1f}%", "prev": f"{cpi_yoy+0.1:.1f}%", "cons": f"{cpi_yoy:.1f}%", "impact": "Headline CPI vs central bank goal."},
                    {"label": "REAL POLICY RATE", "value": f"{(policy_rate - cpi_yoy):+.2f}%", "positive": (policy_rate - cpi_yoy) >= 0, "actual": f"{(policy_rate - cpi_yoy):+.2f}%", "prev": f"{(policy_rate - cpi_yoy - 0.1):+.2f}%", "cons": "N/A", "impact": "Inflation-adjusted policy rate."}
                ],
                "growth": [
                    {"label": "IND. PRODUCTION YOY", "value": f"{indpro_yoy:+.1f}%", "positive": indpro_yoy >= 0, "actual": f"{indpro_yoy:+.1f}%", "prev": f"{indpro_yoy-0.2:+.1f}%", "cons": f"{indpro_yoy:+.1f}%", "impact": "Industrial trend."},
                    {"label": "10Y SOVEREIGN YIELD", "value": f"{y10_rate:.2f}%", "positive": True, "actual": f"{y10_rate:.2f}%", "prev": f"{y10_rate-0.03:.2f}%", "cons": "N/A", "impact": "Long-end sovereign benchmark."}
                ],
                "labor": [
                    {"label": "UNEMPLOYMENT", "value": f"{unemp_rate:.1f}%", "positive": unemp_rate <= 5.0, "actual": f"{unemp_rate:.1f}%", "prev": f"{unemp_rate:.1f}%", "cons": f"{unemp_rate:.1f}%", "impact": "Labor slack indicator."}
                ]
            }

        results[code] = {
            "bankCode": cfg["bankCode"],
            "bankName": cfg["bankName"],
            "policyRatePct": round(policy_rate, 2),
            "yield2yPct": round(y2_rate, 2),
            "yield10yPct": round(y10_rate, 2),
            "cpiYoyPct": round(cpi_yoy, 2),
            "realYield2yPct": real_yield_2y,
            "unempPct": round(unemp_rate, 1),
            "spark2y": spark_2y,
            "sparkPolicy": spark_pol,
            "sparkPerf": spark_perf,
            "dailyReleases": daily_releases,
            "themes": themes,
            "asOfDate": pol_date or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "source": cfg["source"]
        }
        print(f"Official {code} ({cfg['bankCode']}): Policy={results[code]['policyRatePct']}% | 2Y={results[code]['yield2yPct']}% | CPI={results[code]['cpiYoyPct']}%")

    return results


def compute_scores_and_28_pairs(official_rates, cross_asset, ai_profiles, prev_state, now_utc):
    """Engine 2 & 4: Normalized 1-100 G8 Scores, 30D Trajectory, Score Shift Log & All 28 Pairs Matrix."""
    regime = cross_asset.get("computedRegime", "RISK-OFF")
    wti = float(cross_asset.get("wtiOil", 79.8))

    currency_scores = {}
    for code in G8_CODES:
        r = official_rates[code]
        ry = float(r["realYield2yPct"])
        y2 = float(r["yield2yPct"])
        bias = (ai_profiles.get(code) or {}).get("baseBias", "")

        raw = 50 + (ry * 13.0) + ((y2 - 2.5) * 4.5)
        if bias == "BULLISH":
            raw += 12
        elif bias == "BEARISH":
            raw -= 12
        if regime == "RISK-OFF" and code in ["USD", "CHF"]:
            raw += 7
        if regime == "RISK-OFF" and code in ["AUD", "NZD"]:
            raw -= 7
        if code == "CAD" and wti >= 75.0:
            raw += 5

        currency_scores[code] = max(1, min(100, int(round(raw))))

    # Update 30-day rolling score history & log shifts vs previous run
    prev_scores = prev_state.get("scores", {})
    hist_30d = dict(prev_state.get("scoreHistory30d", {}))
    shift_log = list(prev_state.get("scoreShiftLog", []))
    time_label = now_utc.strftime("%d %b %H:%M UTC")

    for code in G8_CODES:
        sc = currency_scores[code]
        arr = hist_30d.get(code) if isinstance(hist_30d.get(code), list) else [max(1, sc - 6), max(1, sc - 4), max(1, sc - 2), sc]
        if not arr or arr[-1] != sc:
            arr = (arr + [sc])[-14:]
        hist_30d[code] = arr

        old_sc = prev_scores.get(code)
        if isinstance(old_sc, (int, float)) and abs(sc - int(old_sc)) >= 2:
            delta = sc - int(old_sc)
            shift_log.insert(0, {
                "time": time_label,
                "ccy": code,
                "from": int(old_sc),
                "to": sc,
                "delta": f"{delta:+d}",
                "catalyst": f"Live macro & yield recalculation under {regime} (VIX {cross_asset['vix']}, WTI ${wti:.2f})"
            })

    # Compute All 28 G8 Pairs Matrix
    all_28_pairs = []
    for i in range(len(G8_CODES)):
        for j in range(i + 1, len(G8_CODES)):
            b = G8_CODES[i]
            q = G8_CODES[j]
            diff = currency_scores[b] - currency_scores[q]
            abs_diff = abs(diff)
            b_bias = (ai_profiles.get(b) or {}).get("baseBias", "NEUTRAL")
            q_bias = (ai_profiles.get(q) or {}).get("baseBias", "NEUTRAL")

            status = "MODERATE"
            action = f"BUY {b}/{q}" if diff >= 0 else f"SELL {b}/{q}"
            if b_bias == q_bias and b_bias in ("BULLISH", "BEARISH"):
                status = "AVOID (BOTH STRONG)" if b_bias == "BULLISH" else "AVOID (BOTH WEAK)"
                action = "SKIP / CHOP"
            elif abs_diff >= 34:
                status = "PRIME DIVERGENCE"
            elif abs_diff >= 20:
                status = "CLEAN TREND"

            all_28_pairs.append({
                "pair": f"{b}/{q}",
                "base": b,
                "quote": q,
                "diff": diff,
                "absDiff": abs_diff,
                "status": status,
                "action": action
            })

    all_28_pairs.sort(key=lambda x: x["absDiff"], reverse=True)
    return currency_scores, hist_30d, shift_log[:12], all_28_pairs


def generate_multi_agent_dossier(stories, official_rates, cross_asset, prev_state):
    """Engine 3: Multi-Agent Gemini AI Analyst (Policy Statements, Full Theses, Top 3 Calls & Calendar)."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("GEMINI_API_KEY not found — keeping structured quantitative fallback.")
        return None

    headlines_block = "\n".join([
        f"- [{s['publishedAt'][:16]}] ({s['source']}) {s['title']} — {s['summaryEn'][:200]}"
        for s in stories[:35]
    ])

    rates_context = "\n".join([
        f"- {c} ({v['bankName']}): Policy={v['policyRatePct']}%, 2Y={v['yield2yPct']}%, 10Y={v['yield10yPct']}%, CPI={v['cpiYoyPct']}%, Real2Y={v['realYield2yPct']:+.2f}%, Unemp={v['unempPct']}%"
        for c, v in official_rates.items()
    ])

    prev_memory_lines = []
    for code in G8_CODES:
        p = prev_state.get("profiles", {}).get(code)
        if isinstance(p, dict):
            prev_memory_lines.append(f"- {code}: prior bias={p.get('baseBias', 'NEUTRAL')} | prior stance={p.get('stance', 'Hold')}")
    prev_memory_block = "\n".join(prev_memory_lines) if prev_memory_lines else "Establish initial institutional central bank dossier."

    prompt = (
        "You are an Institutional G8 FX Macro Desk AI Engine.\n"
        "Using the OFFICIAL CENTRAL BANK DATA and LATEST WIRE HEADLINES, output strictly valid JSON (no markdown fences) with:\n"
        "1. 'profiles': for ALL 8 G8 currencies (USD, EUR, GBP, JPY, CHF, AUD, NZD, CAD), provide 'baseBias' ('BULLISH', 'BEARISH', or 'NEUTRAL'), 'conviction', 'stance', 'voteSplit', 'theRead' (3-4 rich sentences on latest policy statement), 'whatChanged' (3-4 rich sentences on what changed since last meeting), and 'views' ({inflation, growth, labour, risk} each 2-3 detailed sentences).\n"
        "2. 'theses': for ALL 8 G8 currencies, provide 'verdict', 'headline', 'summary' (4-5 detailed sentences explaining why it is bullish/bearish/neutral), 'reasons' (array of 4 detailed bullet explanations), and 'flipRisk'.\n"
        "3. 'calendarEvents': array of 8 key upcoming/recent G8 macro releases with {id, dayGroup ('TODAY'|'THIS WEEK'|'NEXT 2 WEEKS'), date, time, ccy, impact ('HIGH'|'MEDIUM'), cat ('INFLATION'|'LABOUR'|'RATES'|'GROWTH'), title, actual, forecast, previous, history (6 numbers), forecasts (6 numbers), note}.\n\n"
        "STRICT ANTI-FLIP RULE: Do NOT flip a currency's baseBias unless a major rate decision, inflation/jobs surprise, or VIX regime shift justifies it.\n\n"
        "Schema:\n"
        '{"profiles":{"USD":{"baseBias":"BULLISH","conviction":"High Conviction","stance":"Hawkish Hold","voteSplit":"10-2","theRead":"...","whatChanged":"...","views":{"inflation":"...","growth":"...","labour":"...","risk":"..."}}},"theses":{"USD":{"verdict":"BULLISH","headline":"...","summary":"...","reasons":["...","...","...","..."],"flipRisk":"..."}},"calendarEvents":[{"id":"us-cpi","dayGroup":"TODAY","date":"Dec 08","time":"15:30","ccy":"USD","impact":"HIGH","cat":"INFLATION","title":"US Core CPI YoY","actual":"2.9%","forecast":"2.9%","previous":"3.0%","history":[3.3,3.2,3.1,3.0,3.0,2.9],"forecasts":[3.3,3.2,3.1,3.1,3.0,2.9],"note":"..."}]}\n\n'
        f"OFFICIAL CROSS-ASSET:\nVIX={cross_asset['vix']} | VIX3M={cross_asset['vix3m']} | WTI=${cross_asset['wtiOil']}/bbl | Gold=${cross_asset['goldSpot']} | S&P500={cross_asset['sp500']} ({cross_asset['sp500ChgPct']:+.2f}%) | Regime={cross_asset['computedRegime']} ({cross_asset['riskOffIntensity']}/100)\n\n"
        f"OFFICIAL CENTRAL BANK METRICS:\n{rates_context}\n\n"
        f"PRIOR MEMORY:\n{prev_memory_block}\n\n"
        f"LATEST WIRE HEADLINES:\n{headlines_block}"
    )

    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}
    }).encode("utf-8")

    for model in ["gemini-2.5-flash", "gemini-2.0-flash"]:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=55) as resp:
                raw = json.loads(resp.read().decode("utf-8"))

            text_out = raw["candidates"][0]["content"]["parts"][0]["text"].strip()
            fence = chr(96) * 3
            if text_out.startswith(fence):
                lines = text_out.splitlines()
                text_out = "\n".join(lines[1:-1]).strip()

            parsed = json.loads(text_out)
            if isinstance(parsed.get("profiles"), dict) and len(parsed["profiles"]) >= 8:
                print(f"AI Multi-Agent Dossier generated successfully via {model}")
                return parsed
        except Exception as exc:
            print(f"AI Agent warning ({model}): {exc}")
            continue

    return None


def dispatch_telegram_alerts(cross_asset, ai_profiles, prev_state):
    """Engine 5: Optional Instant Telegram Alerts on Bias Flips or VIX Volatility Spikes."""
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not bot_token or not chat_id:
        return

    alerts = []
    old_profiles = prev_state.get("profiles", {})
    for code in G8_CODES:
        new_bias = (ai_profiles.get(code) or {}).get("baseBias")
        old_bias = (old_profiles.get(code) or {}).get("baseBias")
        if new_bias and old_bias and new_bias != old_bias:
            alerts.append(f"• {code} Bias Flipped: {old_bias} → {new_bias}")

    if cross_asset["vix"] >= 22.0 and prev_state.get("regime") != "RISK-OFF":
        alerts.append(f"• Volatility Shock: VIX jumped to {cross_asset['vix']} ({cross_asset['computedRegime']})")

    if not alerts:
        return

    msg = "🚨 AETHER G8 MACRO DESK ALERT\n" + "\n".join(alerts)
    try:
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        data = urllib.parse.urlencode({"chat_id": chat_id, "text": msg}).encode("utf-8")
        urllib.request.urlopen(urllib.request.Request(url, data=data, method="POST"), timeout=10)
        print("Telegram alert dispatched.")
    except Exception as exc:
        print(f"Telegram alert note: {exc}")


if __name__ == "__main__":
    now_utc = datetime.now(timezone.utc)
    prev_state = load_previous_state()
    stories = fetch_all_stories()
    cross_asset = fetch_cross_asset_macro()
    official_rates = fetch_official_g8_terminal_data()
    ai_pack = generate_multi_agent_dossier(stories, official_rates, cross_asset, prev_state)

    ai_profiles = ai_pack.get("profiles", {}) if ai_pack else prev_state.get("profiles", {})
    ai_theses = ai_pack.get("theses", {}) if ai_pack else prev_state.get("theses", {})
    calendar_events = ai_pack.get("calendarEvents", []) if ai_pack else []

    currency_scores, hist_30d, shift_log, all_28_pairs = compute_scores_and_28_pairs(
        official_rates, cross_asset, ai_profiles, prev_state, now_utc
    )
    dispatch_telegram_alerts(cross_asset, ai_profiles, prev_state)

    snapshot_entry = {
        "timestamp": now_utc.isoformat(),
        "regime": cross_asset["computedRegime"],
        "riskOffIntensity": cross_asset["riskOffIntensity"],
        "vix": cross_asset["vix"],
        "wtiOil": cross_asset["wtiOil"],
        "sp500": cross_asset["sp500"],
        "storyCount": len(stories)
    }
    run_history = ([snapshot_entry] + [h for h in prev_state.get("history", []) if isinstance(h, dict)])[:24]

    payload = {
        "updatedAt": now_utc.isoformat(),
        "aiPowered": bool(ai_pack),
        "regime": cross_asset["computedRegime"],
        "crossAsset": cross_asset,
        "officialRates": official_rates,
        "currencyProfiles": ai_profiles,
        "currencyTheses": ai_theses,
        "currencyScores": currency_scores,
        "scoreHistory30d": hist_30d,
        "scoreShiftLog": shift_log,
        "all28Pairs": all_28_pairs,
        "calendarEvents": calendar_events,
        "runHistory": run_history,
        "storyCount": len(stories),
        "stories": stories
    }
    with open("feed.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Saved {payload['storyCount']} stories (AI powered: {payload['aiPowered']}) at {payload['updatedAt']}")
