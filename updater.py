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
    ("Google News Geopolitics & Oil", "https://news.google.com/rss/search?q=(%22crude+oil%22+OR+%22Strait+of+Hormuz%22+OR+%22tariffs%22+OR+%22interest+rate%22+OR+%22inflation%22+OR+%22geopolitical%22)+when:1d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Economic Releases & Calendar", "https://news.google.com/rss/search?q=(site:tradingeconomics.com+OR+site:fxstreet.com+OR+%22Nonfarm+Payrolls%22+OR+%22CPI%22+OR+%22GDP%22+OR+%22PCE%22)+when:2d&hl=en-US&gl=US&ceid=US:en"),
    ("ING Think FX & Macro", "https://think.ing.com/rss/"),
    ("CNBC Economy & Central Banks", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258"),
    ("MarketWatch Top Stories", "https://feeds.content.dowjones.io/public/rss/mw_topstories")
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
                is_geo = any(w in low for w in ["war", "hormuz", "oil", "opec", "tariff", "sanction", "iran", "china", "geopolitical"])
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
                    "impact": 9 if is_geo else 8,
                    "impactScore": 9 if is_geo else 8,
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


def fetch_yoy_with_history(url, fallback_yoy=2.3, points=24):
    """Computes YoY % change and returns the last `points` monthly/quarterly YoY observations with dates."""
    rows = fetch_csv_series(url, -1)
    if len(rows) >= 14:
        yoy_series = []
        for i in range(12, len(rows)):
            prev_val = rows[i - 12][1]
            curr_val = rows[i][1]
            if prev_val > 0:
                yoy_val = round(((curr_val / prev_val) - 1.0) * 100.0, 2)
                yoy_series.append({"date": rows[i][0], "val": yoy_val})
        if yoy_series:
            recent = yoy_series[-points:]
            curr = recent[-1]["val"]
            prev = recent[-2]["val"] if len(recent) >= 2 else curr
            return curr, prev, recent[-1]["date"], recent
    fallback_hist = [{"date": f"M-{points-i}", "val": round(fallback_yoy + ((i % 4) - 1.5) * 0.1, 2)} for i in range(points)]
    return fallback_yoy, fallback_yoy, datetime.now(timezone.utc).strftime("%Y-%m-%d"), fallback_hist


def fetch_level_with_history(url, fallback_val=4.0, points=24):
    """Fetches raw level series with previous value and last `points` historical observations."""
    rows = fetch_csv_series(url, -1)
    if len(rows) >= 2:
        recent = [{"date": r[0], "val": round(r[1], 2)} for r in rows[-points:]]
        return recent[-1]["val"], recent[-2]["val"], recent[-1]["date"], recent
    fallback_hist = [{"date": f"P-{points-i}", "val": round(fallback_val, 2)} for i in range(points)]
    return fallback_val, fallback_val, datetime.now(timezone.utc).strftime("%Y-%m-%d"), fallback_hist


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


def make_indicator(ind_id, label, category, unit, actual, previous, as_of, history, positive_rule, typical_impact, description):
    val_str = f"{actual:+.1f}{unit}" if unit in ("K", " bp") else f"{actual:.2f}{unit}" if unit == "%" and abs(actual) < 10 else f"{actual:.1f}{unit}"
    prev_str = f"{previous:+.1f}{unit}" if unit in ("K", " bp") else f"{previous:.2f}{unit}" if unit == "%" and abs(previous) < 10 else f"{previous:.1f}{unit}"
    return {
        "id": ind_id,
        "label": label,
        "category": category,
        "value": val_str,
        "previous": prev_str,
        "asOfDate": as_of,
        "positive": positive_rule,
        "typicalImpact": typical_impact,
        "description": description,
        "history": history
    }


def fetch_official_g8_terminal_data():
    """Fetches official FRED & Bank of Canada indicators with full historical series for drill-down charts."""
    # US Official FRED Series (Inflation, Growth, Labor)
    pce_cur, pce_prv, pce_dt, pce_hist = fetch_yoy_with_history("https://fred.stlouisfed.org/graph/fredgraph.csv?id=PCEPI", 2.30)
    cpce_cur, cpce_prv, cpce_dt, cpce_hist = fetch_yoy_with_history("https://fred.stlouisfed.org/graph/fredgraph.csv?id=PCEPILFE", 2.60)
    cpi_cur, cpi_prv, cpi_dt, cpi_hist = fetch_yoy_with_history("https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCSL", 2.40)
    ccpi_cur, ccpi_prv, ccpi_dt, ccpi_hist = fetch_yoy_with_history("https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPILFESL", 2.90)
    ppi_cur, ppi_prv, ppi_dt, ppi_hist = fetch_yoy_with_history("https://fred.stlouisfed.org/graph/fredgraph.csv?id=PPIACO", 1.80)

    gdp_cur, gdp_prv, gdp_dt, gdp_hist = fetch_level_with_history("https://fred.stlouisfed.org/graph/fredgraph.csv?id=A191RL1Q225SBEA", 2.80)
    ind_cur, ind_prv, ind_dt, ind_hist = fetch_yoy_with_history("https://fred.stlouisfed.org/graph/fredgraph.csv?id=INDPRO", 0.40)
    ret_cur, ret_prv, ret_dt, ret_hist = fetch_yoy_with_history("https://fred.stlouisfed.org/graph/fredgraph.csv?id=RSAFS", 2.80)
    sent_cur, sent_prv, sent_dt, sent_hist = fetch_level_with_history("https://fred.stlouisfed.org/graph/fredgraph.csv?id=UMCSENT", 64.5)
    hous_cur, hous_prv, hous_dt, hous_hist = fetch_level_with_history("https://fred.stlouisfed.org/graph/fredgraph.csv?id=HOUST", 1360.0)

    unemp_cur, unemp_prv, unemp_dt, unemp_hist = fetch_level_with_history("https://fred.stlouisfed.org/graph/fredgraph.csv?id=UNRATE", 4.2)
    clm_cur, clm_prv, clm_dt, clm_hist = fetch_level_with_history("https://fred.stlouisfed.org/graph/fredgraph.csv?id=ICSA", 218000)
    jolts_cur, jolts_prv, jolts_dt, jolts_hist = fetch_level_with_history("https://fred.stlouisfed.org/graph/fredgraph.csv?id=JTSJOL", 7740)
    earn_cur, earn_prv, earn_dt, earn_hist = fetch_yoy_with_history("https://fred.stlouisfed.org/graph/fredgraph.csv?id=CES0500000003", 3.80)

    payems_rows = fetch_csv_series("https://fred.stlouisfed.org/graph/fredgraph.csv?id=PAYEMS")
    nfp_hist = []
    if len(payems_rows) >= 3:
        for i in range(max(1, len(payems_rows) - 24), len(payems_rows)):
            nfp_hist.append({"date": payems_rows[i][0], "val": round(payems_rows[i][1] - payems_rows[i - 1][1], 0)})
    if not nfp_hist:
        nfp_hist = [{"date": f"M-{24-i}", "val": 165 + ((i % 5) - 2) * 20} for i in range(24)]
    nfp_cur = nfp_hist[-1]["val"]
    nfp_prv = nfp_hist[-2]["val"] if len(nfp_hist) >= 2 else nfp_cur
    nfp_dt = nfp_hist[-1]["date"]

    series_map = {
        "USD": {
            "bankCode": "FED", "bankName": "Federal Reserve", "source": "Federal Reserve / FRED Official",
            "policyUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DFEDTARU",
            "yield2yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS2",
            "yield10yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCSL",
            "unempUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=UNRATE",
            "indproUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=INDPRO",
            "fallbackPolicy": 3.88, "fallback2y": 4.10, "fallback10y": 4.25, "fallbackCpi": cpi_cur, "fallbackUnemp": unemp_cur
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
            "policyUrl": "https://www.bankofcanada.ca/valet/observations/V39079/csv?recent=24",
            "yield2yUrl": "https://www.bankofcanada.ca/valet/observations/BD.CDN.2YR.DQ.YLD/csv?recent=24",
            "yield10yUrl": "https://www.bankofcanada.ca/valet/observations/BD.CDN.10YR.DQ.YLD/csv?recent=24",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CANCPIALLMINMEI",
            "unempUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=LRUNTTTTCAM156S",
            "indproUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CANPROINDMISMEI",
            "fallbackPolicy": 3.00, "fallback2y": 2.95, "fallback10y": 3.25, "fallbackCpi": 2.00, "fallbackUnemp": 6.5
        }
    }

    results = {}
    for code, cfg in series_map.items():
        policy_rate, _, pol_date, pol_hist_objs = fetch_level_with_history(cfg["policyUrl"], cfg["fallbackPolicy"], 24)
        y2_rate, _, _, y2_hist_objs = fetch_level_with_history(cfg["yield2yUrl"], cfg["fallback2y"], 24)
        y10_rate, _, _, _ = fetch_level_with_history(cfg["yield10yUrl"], cfg["fallback10y"], 24)
        c_cpi_cur, c_cpi_prv, c_cpi_dt, c_cpi_hist = fetch_yoy_with_history(cfg["cpiUrl"], cfg["fallbackCpi"], 24)
        c_un_cur, c_un_prv, c_un_dt, c_un_hist = fetch_level_with_history(cfg["unempUrl"], cfg["fallbackUnemp"], 24)
        c_ind_cur, c_ind_prv, c_ind_dt, c_ind_hist = fetch_yoy_with_history(cfg["indproUrl"], 0.5, 24)

        spread_2y_vs_policy = round((y2_rate - policy_rate) * 100, 0)
        real_yield_2y = round(y2_rate - c_cpi_cur, 2)
        spark_2y = [x["val"] for x in y2_hist_objs[-16:]]
        spark_pol = [x["val"] for x in pol_hist_objs[-16:]]
        spark_perf = [round(100 + (i * (0.18 if real_yield_2y >= 0 else -0.14)) + ((i % 3) * 0.08), 2) for i in range(16)]

        if code == "USD":
            daily_releases = {
                "inflation": [
                    make_indicator("usd-ppi", "PPI YOY", "INFLATION", "%", ppi_cur, ppi_prv, ppi_dt, ppi_hist, ppi_cur <= 2.3,
                                   "A higher Producer Price Index reading signals pipeline inflation pressure and tends to be bullish for USD.",
                                   "The Producer Price Index (PPI) measures average changes in selling prices received by domestic producers for their output.")
                ],
                "growth": [
                    make_indicator("usd-sent", "CONSUMER SENTIMENT", "GROWTH", "", sent_cur, sent_prv, sent_dt, sent_hist, sent_cur >= sent_prv,
                                   "A higher reading points to stronger household spending expectations and is generally bullish for USD.",
                                   "The University of Michigan Consumer Sentiment Index surveys US household confidence in personal finances and business conditions."),
                    make_indicator("usd-hous", "HOUSING STARTS", "GROWTH", "K", hous_cur, hous_prv, hous_dt, hous_hist, hous_cur >= hous_prv,
                                   "Rising residential construction signals domestic economic resilience and supports USD.",
                                   "Housing Starts measures the annualized number of new residential construction projects begun during the reporting month."),
                    make_indicator("usd-curve", "2Y–10Y CURVE SPREAD", "GROWTH", " bp", round((y10_rate - y2_rate) * 100, 0), 0, pol_date, y2_hist_objs, (y10_rate - y2_rate) >= 0,
                                   "Yield curve slope reflects bond market expectations for medium-term growth and Fed policy.",
                                   "The spread between 10-Year and 2-Year US Treasury yields.")
                ],
                "labor": [
                    make_indicator("usd-nfp", "NFP PAYROLLS", "LABOUR", "K", nfp_cur, nfp_prv, nfp_dt, nfp_hist, nfp_cur >= 100,
                                   "Strong Non-Farm Payrolls growth reduces the urgency for Fed rate cuts and is bullish for USD.",
                                   "Non-Farm Payrolls measures the monthly change in employment across US businesses excluding farms and government."),
                    make_indicator("usd-claims", "INITIAL JOBLESS CLAIMS", "LABOUR", "K", round(clm_cur / 1000, 0), round(clm_prv / 1000, 0), clm_dt, [{"date": x["date"], "val": round(x["val"] / 1000, 0)} for x in clm_hist], clm_cur <= 235000,
                                   "Low weekly jobless claims confirm tight labor conditions and support higher-for-longer rates.",
                                   "Initial Jobless Claims tracks the number of individuals filing for state unemployment insurance for the first time."),
                    make_indicator("usd-jolts", "JOLTS OPENINGS", "LABOUR", "K", jolts_cur, jolts_prv, jolts_dt, jolts_hist, jolts_cur >= 7000,
                                   "Elevated job openings point to persistent labor demand and wage pressure.",
                                   "The Job Openings and Labor Turnover Survey (JOLTS) measures unfilled job positions across the US economy."),
                    make_indicator("usd-earn", "HOURLY EARNINGS YOY", "LABOUR", "%", earn_cur, earn_prv, earn_dt, earn_hist, earn_cur >= 3.0,
                                   "Firm wage growth feeds into core services inflation, keeping the Federal Reserve vigilant.",
                                   "Average Hourly Earnings YoY tracks annual wage inflation for private nonfarm employees.")
                ]
            }
            themes = {
                "inflation": [
                    make_indicator("usd-pce", "PCE PRICE INDEX YOY", "INFLATION", "%", pce_cur, pce_prv, pce_dt, pce_hist, pce_cur <= 2.5,
                                   "Headline PCE is the Federal Reserve's official 2% inflation benchmark; readings above 2.5% keep policy restrictive.",
                                   "The Personal Consumption Expenditures (PCE) Price Index measures price changes in goods and services consumed by US households."),
                    make_indicator("usd-cpce", "CORE PCE YOY", "INFLATION", "%", cpce_cur, cpce_prv, cpce_dt, cpce_hist, cpce_cur <= 2.6,
                                   "Core PCE (excluding food and energy) is the single most important inflation gauge for FOMC rate decisions.",
                                   "Core PCE tracks underlying domestic inflation trends excluding volatile food and energy prices."),
                    make_indicator("usd-cpi", "CPI YOY", "INFLATION", "%", cpi_cur, cpi_prv, cpi_dt, cpi_hist, cpi_cur <= 2.6,
                                   "A higher CPI print increases market pricing for hawkish Fed policy and tends to lift USD.",
                                   "The Consumer Price Index (CPI) measures the change in prices paid by urban consumers for a basket of goods and services."),
                    make_indicator("usd-ccpi", "CORE CPI YOY", "INFLATION", "%", ccpi_cur, ccpi_prv, ccpi_dt, ccpi_hist, ccpi_cur <= 3.0,
                                   "Sticky Core CPI above 2.8% limits the Fed's room to ease monetary policy.",
                                   "Core CPI excludes food and energy components to capture persistent shelter and services inflation.")
                ],
                "growth": [
                    make_indicator("usd-gdp", "GDP GROWTH RATE QOQ", "GROWTH", "%", gdp_cur, gdp_prv, gdp_dt, gdp_hist, gdp_cur >= 2.0,
                                   "A higher GDP Growth Rate QoQ Final reading points to stronger economic momentum and tends to be bullish for USD.",
                                   "Gross Domestic Product (GDP) Growth Rate QoQ Final measures the annualized quarterly change in the inflation-adjusted value of all goods and services produced in the US."),
                    make_indicator("usd-ind", "INDUSTRIAL PRODUCTION", "GROWTH", "%", ind_cur, ind_prv, ind_dt, ind_hist, ind_cur >= 0,
                                   "Expanding factory and utility output supports broader US growth resilience.",
                                   "Industrial Production measures the real output of US manufacturing, mining, and electric and gas utilities."),
                    make_indicator("usd-ret", "RETAIL SALES YOY", "GROWTH", "%", ret_cur, ret_prv, ret_dt, ret_hist, ret_cur >= 0,
                                   "Strong retail spending confirms consumer resilience, which drives roughly 70% of US GDP.",
                                   "Advance Monthly Retail Sales tracks consumer demand across major US retail and food service stores.")
                ],
                "labor": [
                    make_indicator("usd-unemp", "UNEMPLOYMENT RATE", "LABOUR", "%", unemp_cur, unemp_prv, unemp_dt, unemp_hist, unemp_cur <= 4.3,
                                   "A stable or lower unemployment rate gives the Fed confidence to focus on inflation control.",
                                   "The US Unemployment Rate represents the percentage of the total labor force that is jobless and actively seeking employment.")
                ]
            }
        else:
            daily_releases = {
                "inflation": [
                    make_indicator(f"{code.lower()}-cpi-d", "HEADLINE CPI YOY", "INFLATION", "%", c_cpi_cur, c_cpi_prv, c_cpi_dt, c_cpi_hist, c_cpi_cur <= 2.5,
                                   f"Higher {code} inflation pressures {cfg['bankName']} to maintain tighter rates, supporting {code}.",
                                   f"Official Consumer Price Index (CPI) year-over-year inflation rate for {code}.")
                ],
                "growth": [
                    make_indicator(f"{code.lower()}-ind-d", "INDUSTRIAL PROD YOY", "GROWTH", "%", c_ind_cur, c_ind_prv, c_ind_dt, c_ind_hist, c_ind_cur >= 0,
                                   f"Positive industrial output supports domestic growth and {code} yield differentials.",
                                   f"Official Industrial Production year-over-year growth series for {code}."),
                    make_indicator(f"{code.lower()}-curve", "2Y–10Y CURVE SLOPE", "GROWTH", " bp", round((y10_rate - y2_rate) * 100, 0), 0, pol_date, y2_hist_objs, (y10_rate - y2_rate) >= 0,
                                   "Sovereign yield curve slope indicates medium-term growth and rate expectations.",
                                   f"Spread between 10-Year and 2-Year sovereign yields for {code}.")
                ],
                "labor": [
                    make_indicator(f"{code.lower()}-unemp-d", "UNEMPLOYMENT RATE", "LABOUR", "%", c_un_cur, c_un_prv, c_un_dt, c_un_hist, c_un_cur <= 5.0,
                                   f"A tight labor market limits {cfg['bankName']} rate-cut flexibility.",
                                   f"Official standardized unemployment rate for {code}.")
                ]
            }
            themes = {
                "inflation": [
                    make_indicator(f"{code.lower()}-cpi", "CPI YOY", "INFLATION", "%", c_cpi_cur, c_cpi_prv, c_cpi_dt, c_cpi_hist, c_cpi_cur <= 2.5,
                                   f"Inflation relative to the {cfg['bankName']} target shapes market pricing for upcoming policy meetings.",
                                   f"Headline Consumer Price Index year-over-year percentage change for {code}."),
                    make_indicator(f"{code.lower()}-real", "REAL 2Y YIELD", "INFLATION", "%", real_yield_2y, real_yield_2y, pol_date, y2_hist_objs, real_yield_2y >= 0,
                                   "Positive real yields (2Y nominal yield minus CPI) attract institutional FX carry inflows.",
                                   f"Inflation-adjusted 2-year sovereign yield (2Y Yield minus Headline CPI YoY) for {code}.")
                ],
                "growth": [
                    make_indicator(f"{code.lower()}-ind", "IND. PRODUCTION YOY", "GROWTH", "%", c_ind_cur, c_ind_prv, c_ind_dt, c_ind_hist, c_ind_cur >= 0,
                                   f"Industrial activity gauge for {code} tracking manufacturing momentum.",
                                   f"Official Industrial Production index year-over-year change for {code}."),
                    make_indicator(f"{code.lower()}-10y", "10Y SOVEREIGN YIELD", "GROWTH", "%", y10_rate, y10_rate, pol_date, y2_hist_objs, True,
                                   "Long-end sovereign bond yield reflecting growth and inflation expectations.",
                                   f"Official 10-year government bond benchmark yield for {code}.")
                ],
                "labor": [
                    make_indicator(f"{code.lower()}-unemp", "UNEMPLOYMENT", "LABOUR", "%", c_un_cur, c_un_prv, c_un_dt, c_un_hist, c_un_cur <= 5.0,
                                   f"Labor market slack indicator monitored closely by {cfg['bankName']}.",
                                   f"Official harmonized unemployment rate for {code}.")
                ]
            }

        results[code] = {
            "bankCode": cfg["bankCode"],
            "bankName": cfg["bankName"],
            "policyRatePct": round(policy_rate, 2),
            "yield2yPct": round(y2_rate, 2),
            "yield10yPct": round(y10_rate, 2),
            "cpiYoyPct": round(c_cpi_cur, 2),
            "realYield2yPct": real_yield_2y,
            "unempPct": round(c_un_cur, 1),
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
        "1. Complete Policy Statement, Geopolitical & Macro Key Takeaways, and Economic Views dossier for EVERY SINGLE G8 currency (USD, EUR, GBP, JPY, CHF, AUD, NZD, CAD).\n"
        "2. Each currency MUST include BOTH:\n"
        "   - The Central Bank Policy Statement summary ('theRead', 'whatChanged', 'economicViews', 'communications')\n"
        "   - The 4 Institutional Key Takeaways ('keyTakeaways': Central Bank & Rates, Inflation & Labor, Geopolitics & Commodities, Yields & Positioning) plus 'shortTermNoise', 'flipRisk', and 'bestPairs'.\n"
        "3. A 'timelineEvents' list of 8 macro releases & central bank meetings across dayOffset -2 to +3 (where 0 is today) for the bottom WHAT TO WATCH bar.\n\n"
        "STRICT ANTI-NOISE RULE: Do NOT flip baseBias ('BULLISH' or 'BEARISH') over minor intraday noise.\n\n"
        "Return ONLY valid JSON (no markdown fences) matching this exact schema:\n"
        '{"regime":"RISK-OFF or RISK-ON","timelineEvents":[{"dayOffset":1,"time":"15:30","currency":"USD","category":"GROWTH","title":"Balance of Trade","value":"High Impact"},{"dayOffset":2,"time":"21:00","currency":"USD","category":"RATES","title":"Fed Interest Rate Decision","value":"Tier-1"}],"profiles":{"USD":{"baseBias":"BULLISH","tagline":"1-sentence macro & geopolitical thesis","shortTermNoise":"1-sentence anti-noise filter separating structural trend from intraday pullback","flipRisk":"What Tier-1 catalyst would invalidate this bias","bestPairs":"EUR/USD Short • AUD/USD Short • USD/JPY Long","keyTakeaways":[{"title":"1. Central Bank & Policy Path","text":"..."},{"title":"2. Inflation, Growth & Labor","text":"..."},{"title":"3. Geopolitics, Oil & Risk Regime","text":"..."},{"title":"4. Sovereign Yields & Positioning","text":"..."}],"estNextMove":"Hold","conviction":"High conviction","guidance":"Data-Dependent","voteSplit":"10-2","nextMeeting":"Next Scheduled FOMC","onHoldSince":"1 meeting","riskLine":"Geopolitical developments affecting inflation path","stance":"hawkish","institutionsPos":"+22.2%","institutionsDelta":"net long • -2.6pp w/w","retailPos":"+44.0%","retailDelta":"net long • +1.6pp w/w","voteNote":"2-sentence summary of the committee vote split and dissenters.","executiveSummary":"3-sentence executive summary of current policy rate, dissents, and macro outlook.","theRead":"3-sentence precise summary of what happened in the latest official Policy Statement.","whatChanged":"3-sentence comparison of what changed in the statement and vote since the previous meeting.","economicViews":{"inflation":{"whenTheySpoke":"2.4%","sinceThen":"2.4%","highlight":"Inflation remains elevated","text":"above the 2% target, reinforcing a cautious approach to policy stability."},"growth":{"whenTheySpoke":"2.8%","sinceThen":"2.8%","highlight":"strong pace","text":"Economic activity is expanding at a solid pace with resilient domestic spending."},"labour":{"whenTheySpoke":"4.2%","sinceThen":"4.2%","highlight":"balanced labor market","text":"Job gains have moderated and unemployment remains low."},"risk":{"whenTheySpoke":"Elevated","sinceThen":"Active","highlight":"geopolitical developments","text":"Energy and trade developments remain a stated concern for inflation."}},"communications":[{"type":"SPEECH","date":"Latest","stance":"HAWKISH","speaker":"Fed Governor","title":"Inflation Vigilance & Monetary Policy Outlook"}]}}}\n'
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
            with urllib.request.urlopen(req, timeout=55) as resp:
                raw = json.loads(resp.read().decode("utf-8"))

            text_out = raw["candidates"][0]["content"]["parts"][0]["text"].strip()
            fence = chr(96) * 3
            if text_out.startswith(fence):
                lines = text_out.splitlines()
                text_out = "\n".join(lines[1:-1]).strip()

            parsed = json.loads(text_out)
            if isinstance(parsed.get("profiles"), dict) and len(parsed["profiles"]) >= 8:
                print(f"AI Agent successfully generated full MarketContext + Key Takeaways Dossier via {model}")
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
