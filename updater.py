import json
import os
import re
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
                assets_str = ", ".join([x["code"] for x in imp_list])
                summary = clean_desc[:1400] if len(clean_desc) > 45 else f"Institutional wire update via {source_name}: {title} (Impacts: {assets_str})."
                ago_str = format_time_ago(dt)
                days_old = max(0, int((datetime.now(timezone.utc) - dt).total_seconds() // 86400))
                is_geo = any(w in low for w in ["war", "hormuz", "oil", "opec", "tariff", "sanction", "iran", "china"])
                is_bank = "ing" in source_name.lower() or "research" in low

                entry = {
                    "title": title,
                    "url": link or "https://think.ing.com/",
                    "sources": [source_name],
                    "publishedAt": dt.isoformat(),
                    "daysAgo": days_old,
                    "timeAgo": ago_str,
                    "timeLabel": ago_str,
                    "category": "BANKS" if is_bank else ("GEOPOLITICS" if is_geo else "MONETARY"),
                    "horizon": "LONG" if is_bank else ("SHORT" if is_geo else "MEDIUM"),
                    "impact": 8,
                    "impactScore": 8,
                    "currencyImpacts": imp_list,
                    "summaryEn": summary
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
    try:
        if os.path.exists("feed.json"):
            with open("feed.json", "r", encoding="utf-8") as f:
                old_data = json.load(f)
            return {
                "regime": old_data.get("regime", "RISK-OFF"),
                "profiles": old_data.get("currencyProfiles", {}) if isinstance(old_data.get("currencyProfiles"), dict) else {}
            }
    except Exception as exc:
        print(f"Previous state load note: {exc}")
    return {"regime": "RISK-OFF", "profiles": {}}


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


def fetch_csv_sparkline(url, count=16, fallback_vals=None):
    rows = fetch_csv_series(url, -1)
    if len(rows) >= 4:
        return [round(r[1], 2) for r in rows[-count:]]
    return fallback_vals or [3.8, 3.85, 3.9, 3.95, 4.0, 4.05, 4.1]


def fetch_cross_asset_macro():
    wti_val, wti_date = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DCOILWTICO")
    vix_val, vix_date = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=VIXCLS")
    sp500_rows = fetch_csv_series("https://fred.stlouisfed.org/graph/fredgraph.csv?id=SP500")
    us10y_val, _ = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10")

    wti = round(wti_val, 2) if wti_val is not None else 78.50
    vix = round(vix_val, 2) if vix_val is not None else 19.80
    sp500 = round(sp500_rows[-1][1], 1) if sp500_rows else 5890.0
    sp500_chg_pct = 0.0
    if len(sp500_rows) >= 2 and sp500_rows[-2][1] > 0:
        sp500_chg_pct = round(((sp500_rows[-1][1] / sp500_rows[-2][1]) - 1.0) * 100.0, 2)
    us10y = round(us10y_val, 2) if us10y_val is not None else 4.25

    if vix >= 21.0 or sp500_chg_pct <= -0.85:
        computed_regime = "RISK-OFF"
    elif vix <= 16.5 and sp500_chg_pct >= 0.25:
        computed_regime = "RISK-ON"
    else:
        computed_regime = "CAUTIOUS"

    return {
        "wtiOil": wti,
        "vix": vix,
        "sp500": sp500,
        "sp500ChgPct": sp500_chg_pct,
        "us10y": us10y,
        "computedRegime": computed_regime,
        "asOfDate": vix_date or wti_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    }


def fetch_official_g8_terminal_data():
    """Fetches official FRED & Bank of Canada data for both RELEASES (Days) and THEMES (Weeks: Inflation, Growth, Labor)."""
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
            "fallbackPolicy": 3.88, "fallback2y": 4.10, "fallback10y": 4.25, "fallbackCpi": us_cpi_yoy, "fallbackUnemp": us_unemp or 4.2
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
            "policyUrl": "https://www.bankofcanada.ca/valet/observations/V39079/csv?recent=16",
            "yield2yUrl": "https://www.bankofcanada.ca/valet/observations/BD.CDN.2YR.DQ.YLD/csv?recent=16",
            "yield10yUrl": "https://www.bankofcanada.ca/valet/observations/BD.CDN.10YR.DQ.YLD/csv?recent=16",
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
        spread_2y_vs_policy = round((y2_rate - policy_rate) * 100, 0)
        real_yield_2y = round(y2_rate - cpi_yoy, 2)

        spark_2y = fetch_csv_sparkline(cfg["yield2yUrl"], 16, [round(y2_rate - 0.14 + i * 0.01, 2) for i in range(16)])
        spark_pol = fetch_csv_sparkline(cfg["policyUrl"], 16, [round(policy_rate, 2) for _ in range(16)])
        spark_perf = [round(100 + (i * (0.18 if real_yield_2y >= 0 else -0.14)) + ((i % 3) * 0.08), 2) for i in range(16)]

        if code == "USD":
            daily_releases = {
                "inflation": [
                    {"label": "PPI YOY", "value": f"{us_ppi_yoy:.1f}%", "positive": us_ppi_yoy <= 2.3}
                ],
                "growth": [
                    {"label": "CONSUMER SENTIMENT", "value": f"{(us_sent or 64.5):.1f}", "positive": True},
                    {"label": "HOUSING STARTS", "value": f"{((us_housing or 1360)/1000):.3f}M", "positive": True},
                    {"label": "2Y–10Y CURVE SPREAD", "value": f"{(y10_rate - y2_rate)*100:+.0f} bp", "positive": (y10_rate - y2_rate) >= 0}
                ],
                "labor": [
                    {"label": "NFP PAYROLLS", "value": f"{int(us_nfp_chg):+d}K", "positive": us_nfp_chg >= 100},
                    {"label": "INITIAL JOBLESS CLAIMS", "value": f"{int((us_claims or 218000)/1000)}K", "positive": (us_claims or 218000) <= 235000},
                    {"label": "JOLTS OPENINGS", "value": f"{((us_jolts or 7740)/1000):.3f}M", "positive": True},
                    {"label": "HOURLY EARNINGS YOY", "value": f"{us_earnings_yoy:.1f}%", "positive": us_earnings_yoy >= 3.0}
                ]
            }
            themes = {
                "inflation": [
                    {"label": "PCE PRICE INDEX YOY", "value": f"{us_pce_yoy:.1f}%", "positive": us_pce_yoy <= 2.5},
                    {"label": "CORE PCE", "value": f"{us_core_pce_yoy:.1f}%", "positive": us_core_pce_yoy <= 2.7},
                    {"label": "CPI", "value": f"{us_cpi_yoy:.1f}%", "positive": us_cpi_yoy <= 2.6},
                    {"label": "CORE CPI", "value": f"{us_core_cpi_yoy:.1f}%", "positive": us_core_cpi_yoy <= 3.0}
                ],
                "growth": [
                    {"label": "GDP GROWTH RATE QOQ", "value": f"{(us_gdp_qoq if us_gdp_qoq is not None else 2.8):.1f}%", "positive": True},
                    {"label": "INDUSTRIAL PRODUCTION", "value": f"{us_indpro_yoy:+.1f}%", "positive": us_indpro_yoy >= 0},
                    {"label": "RETAIL SALES YOY", "value": f"{us_retail_yoy:+.1f}%", "positive": us_retail_yoy >= 0}
                ],
                "labor": [
                    {"label": "UNEMPLOYMENT RATE", "value": f"{unemp_rate:.1f}%", "positive": unemp_rate <= 4.3}
                ]
            }
        else:
            daily_releases = {
                "inflation": [
                    {"label": "HEADLINE CPI YOY", "value": f"{cpi_yoy:.1f}%", "positive": cpi_yoy <= 2.5}
                ],
                "growth": [
                    {"label": "INDUSTRIAL PROD YOY", "value": f"{indpro_yoy:+.1f}%", "positive": indpro_yoy >= 0},
                    {"label": "2Y–10Y CURVE SLOPE", "value": f"{(y10_rate - y2_rate)*100:+.0f} bp", "positive": (y10_rate - y2_rate) >= 0}
                ],
                "labor": [
                    {"label": "UNEMPLOYMENT RATE", "value": f"{unemp_rate:.1f}%", "positive": unemp_rate <= 5.0},
                    {"label": "REAL 2Y YIELD", "value": f"{real_yield_2y:+.2f}%", "positive": real_yield_2y >= 0}
                ]
            }
            themes = {
                "inflation": [
                    {"label": "CPI YOY", "value": f"{cpi_yoy:.1f}%", "positive": cpi_yoy <= 2.5},
                    {"label": "REAL POLICY RATE", "value": f"{(policy_rate - cpi_yoy):+.2f}%", "positive": (policy_rate - cpi_yoy) >= 0}
                ],
                "growth": [
                    {"label": "IND. PRODUCTION YOY", "value": f"{indpro_yoy:+.1f}%", "positive": indpro_yoy >= 0},
                    {"label": "10Y SOVEREIGN YIELD", "value": f"{y10_rate:.2f}%", "positive": True}
                ],
                "labor": [
                    {"label": "UNEMPLOYMENT", "value": f"{unemp_rate:.1f}%", "positive": unemp_rate <= 5.0}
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
            "marketSpreadBps": int(spread_2y_vs_policy),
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


def build_timeline_days(ai_events=None):
    """Builds a 7-day horizontal macro timeline (3 past days + NOW + 3 upcoming days) like MarketContext WHAT TO WATCH."""
    now_utc = datetime.now(timezone.utc)
    default_events = [
        {"dayOffset": -2, "time": "15:30", "currency": "USD", "category": "LABOUR", "title": "Non-Farm Payrolls & Unemployment Rate", "value": "Released", "status": "released"},
        {"dayOffset": -1, "time": "14:00", "currency": "EUR", "category": "INFLATION", "title": "Eurozone HICP Inflation & ECB Wage Tracker", "value": "Released", "status": "released"},
        {"dayOffset": 0, "time": "17:00", "currency": "USD", "category": "GROWTH", "title": "Consumer Sentiment & Cross-Asset Positioning", "value": "Today", "status": "released"},
        {"dayOffset": 1, "time": "15:30", "currency": "USD", "category": "GROWTH", "title": "Balance of Trade & Retail Activity", "value": "High Impact", "status": "upcoming"},
        {"dayOffset": 1, "time": "21:00", "currency": "CAD", "category": "RATES", "title": "Bank of Canada Policy Statement & Rate Decision", "value": "Tier-1", "status": "upcoming"},
        {"dayOffset": 2, "time": "21:00", "currency": "USD", "category": "RATES", "title": "FOMC Interest Rate Decision & Statement", "value": "Tier-1", "status": "upcoming"},
        {"dayOffset": 2, "time": "21:30", "currency": "USD", "category": "RATES", "title": "Fed Chair Press Conference", "value": "Live", "status": "upcoming"},
        {"dayOffset": 3, "time": "15:30", "currency": "USD", "category": "INFLATION • LABOUR", "title": "CPI Inflation YoY & Initial Jobless Claims", "value": "Tier-1", "status": "upcoming"}
    ]

    merged = []
    if isinstance(ai_events, list) and len(ai_events) >= 4:
        for idx, ev in enumerate(ai_events[:8]):
            offset = ev.get("dayOffset")
            if not isinstance(offset, int):
                offset = -1 if idx == 0 else min(3, (idx + 1) // 2)
            merged.append({
                "dayOffset": offset,
                "time": ev.get("time", "15:30"),
                "currency": ev.get("currency", "USD"),
                "category": ev.get("category", "MACRO"),
                "title": ev.get("title", "Tier-1 Macro Release"),
                "value": ev.get("value", "Upcoming"),
                "status": "released" if offset < 0 else "upcoming"
            })
    else:
        merged = default_events

    days_list = []
    for offset in range(-3, 4):
        dt = now_utc + timedelta(days=offset)
        day_events = [e for e in merged if e["dayOffset"] == offset]
        days_list.append({
            "dayOffset": offset,
            "isToday": offset == 0,
            "dayName": dt.strftime("%A").upper(),
            "dayNum": dt.strftime("%d"),
            "events": day_events
        })
    return days_list


def generate_ai_central_bank_dossier(stories, official_rates, cross_asset, prev_state=None):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("GEMINI_API_KEY not found — skipping AI Agent synthesis.")
        return None

    headlines_block = "\n".join([
        f"- [{s['publishedAt'][:16]}] ({s['sources'][0]}) {s['title']} — {s['summaryEn'][:220]}"
        for s in stories[:38]
    ])

    rates_context = "\n".join([
        f"- {c} ({v['bankName']}): Policy={v['policyRatePct']}%, 2Y={v['yield2yPct']}%, 10Y={v['yield10yPct']}%, CPI={v['cpiYoyPct']}%, Real2Y={v['realYield2yPct']:+.2f}%, Unemp={v['unempPct']}%"
        for c, v in official_rates.items()
    ])

    prev_memory_lines = []
    if prev_state and prev_state.get("profiles"):
        for code in ["USD", "EUR", "GBP", "JPY", "CHF", "AUD", "NZD", "CAD"]:
            p = prev_state["profiles"].get(code)
            if isinstance(p, dict):
                prev_memory_lines.append(f"- {code}: prior bias={p.get('baseBias', 'BULLISH')} | prior stance={p.get('stance', 'Hold')}")
    prev_memory_block = "\n".join(prev_memory_lines) if prev_memory_lines else "Establish initial institutional central bank dossier."

    prompt = (
        "You are an Institutional Central Bank & FX Macro Desk Analyst (MarketContext style).\n"
        "Using the OFFICIAL CENTRAL BANK DATA and LATEST WIRE HEADLINES, generate:\n"
        "1. Complete Policy Statement & Economic Views dossier for EVERY SINGLE G8 central bank (USD, EUR, GBP, JPY, CHF, AUD, NZD, CAD) so when the user clicks USD/EUR/GBP/etc. and opens POLICY STATEMENT, they get the exact summary of what happened in the last statement ('theRead'), what changed since the last meeting ('whatChanged'), Economic Views (Inflation, Growth, Labour, Risk with 'whenTheySpoke' vs 'sinceThen' metrics), and Governor Communications ('HAWKISH', 'NEUTRAL', or 'DOVISH').\n"
        "2. A 'timelineEvents' list of 8 macro releases & central bank meetings across dayOffset -2 to +3 (where 0 is today) for the bottom WHAT TO WATCH bar.\n\n"
        "STRICT ANTI-NOISE RULE: Do NOT flip baseBias ('BULLISH' or 'BEARISH') over minor intraday noise.\n\n"
        "Return ONLY valid JSON (no markdown fences) matching this exact schema:\n"
        '{"regime":"RISK-OFF or RISK-ON","timelineEvents":[{"dayOffset":1,"time":"15:30","currency":"USD","category":"GROWTH","title":"Balance of Trade","value":"High Impact"},{"dayOffset":2,"time":"21:00","currency":"USD","category":"RATES","title":"Fed Interest Rate Decision","value":"Tier-1"}],"profiles":{"USD":{"baseBias":"BULLISH","estNextMove":"Hold","conviction":"High conviction","guidance":"Data-Dependent","voteSplit":"10-2","nextMeeting":"Next Scheduled FOMC","onHoldSince":"1 meeting","riskLine":"Geopolitical developments affecting inflation path","stance":"hawkish","institutionsPos":"+22.2%","institutionsDelta":"net long • -2.6pp w/w","retailPos":"+44.0%","retailDelta":"net long • +1.6pp w/w","voteNote":"2-sentence summary of the committee vote split and dissenters.","executiveSummary":"3-sentence executive summary of current policy rate, dissents, and macro outlook.","theRead":"3-sentence precise summary of what happened in the latest official Policy Statement.","whatChanged":"3-sentence comparison of what changed in the statement and vote since the previous meeting.","economicViews":{"inflation":{"whenTheySpoke":"2.4%","sinceThen":"2.4%","highlight":"Inflation remains elevated","text":"above the 2% target, with sticky services components reinforcing a cautious approach to policy stability and a timely return to target."},"growth":{"whenTheySpoke":"2.8%","sinceThen":"2.8%","highlight":"strong pace","text":"Economic activity is expanding at a solid pace with resilient domestic spending despite geopolitical uncertainty."},"labour":{"whenTheySpoke":"4.2%","sinceThen":"4.2%","highlight":"kept pace with the workforce","text":"Job gains have moderated and the unemployment rate has stabilized, indicating balanced labor market conditions."},"risk":{"whenTheySpoke":"Elevated","sinceThen":"Active","highlight":"geopolitical developments","text":"Energy and trade developments remain a stated concern, keeping the committee focused on upside inflation risks."}},"communications":[{"type":"SPEECH","date":"Latest","stance":"HAWKISH","speaker":"Fed Governor","title":"Inflation Vigilance & Monetary Policy Outlook"}]}}}\n'
        "Include all 8 currencies: USD, EUR, GBP, JPY, CHF, AUD, NZD, CAD.\n\n"
        f"OFFICIAL CROSS-ASSET:\nWTI Oil=${cross_asset['wtiOil']}/bbl | VIX={cross_asset['vix']} | S&P500={cross_asset['sp500']} ({cross_asset['sp500ChgPct']:+.2f}%)\n\n"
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
            with urllib.request.urlopen(req, timeout=50) as resp:
                raw = json.loads(resp.read().decode("utf-8"))

            text_out = raw["candidates"][0]["content"]["parts"][0]["text"].strip()
            fence = chr(96) * 3
            if text_out.startswith(fence):
                lines = text_out.splitlines()
                text_out = "\n".join(lines[1:-1]).strip()

            parsed = json.loads(text_out)
            if isinstance(parsed.get("profiles"), dict) and len(parsed["profiles"]) >= 8:
                print(f"AI Agent successfully generated full MarketContext Dossier via {model}")
                return parsed
        except Exception as exc:
            print(f"AI Agent warning ({model}): {exc}")
            continue

    return None


if __name__ == "__main__":
    now_utc = datetime.now(timezone.utc)
    prev_state = load_previous_state()
    stories = fetch_all_stories()
    cross_asset = fetch_cross_asset_macro()
    official_rates = fetch_official_g8_terminal_data()
    ai_analysis = generate_ai_central_bank_dossier(stories, official_rates, cross_asset, prev_state=prev_state)
    timeline_days = build_timeline_days(ai_analysis.get("timelineEvents") if ai_analysis else None)

    payload = {
        "updatedAt": now_utc.isoformat(),
        "aiPowered": bool(ai_analysis),
        "regime": cross_asset["computedRegime"],
        "crossAsset": cross_asset,
        "officialRates": official_rates,
        "timelineDays": timeline_days,
        "currencyProfiles": ai_analysis.get("profiles", {}) if ai_analysis else {},
        "storyCount": len(stories),
        "stories": stories
    }
    with open("feed.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Saved {payload['storyCount']} stories (AI powered: {payload['aiPowered']}) at {payload['updatedAt']}")
