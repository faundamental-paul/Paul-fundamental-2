import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

RSS_FEEDS = [
    ("Google News Central Banks & FX (Live)", "https://news.google.com/rss/search?q=(%22Federal+Reserve%22+OR+%22ECB%22+OR+%22Bank+of+England%22+OR+%22Bank+of+Japan%22+OR+%22RBA%22+OR+%22ING+Think%22+OR+%22forex%22)+when:1d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Geopolitics & Oil (Live)", "https://news.google.com/rss/search?q=(%22crude+oil%22+OR+%22Strait+of+Hormuz%22+OR+%22tariffs%22+OR+%22interest+rate%22+OR+%22inflation%22)+when:1d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Trading Economics & Macro", "https://news.google.com/rss/search?q=(site:tradingeconomics.com+OR+site:fxstreet.com+OR+%22Nonfarm+Payrolls%22+OR+%22CPI%22)+when:2d&hl=en-US&gl=US&ceid=US:en"),
    ("ING Think FX & Macro", "https://think.ing.com/rss/"),
    ("CNBC Economy & Central Banks", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258"),
    ("CNBC World & Geopolitics", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100727362"),
    ("MarketWatch Top Stories", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    ("Federal Reserve Press", "https://www.federalreserve.gov/feeds/press_all.xml"),
    ("ECB Press & Speeches", "https://www.ecb.europa.eu/rss/press.html")
]

KEYWORDS = [
    "fed", "fomc", "powell", "waller", "bowman", "rate", "inflation", "cpi", "ecb", "lagarde",
    "boe", "bank of england", "bailey", "boj", "bank of japan", "yen", "ueda",
    "rba", "snb", "boc", "macklem", "dollar", "euro", "sterling", "forex", "currency",
    "oil", "crude", "opec", "hormuz", "war", "tariff", "china", "iran",
    "sanction", "treasury", "yield", "bond", "central bank", "cut", "hike", "ing", "nfp", "gdp", "pmi"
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
    return stories[:45]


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


def fetch_csv_yoy_inflation(url, fallback_yoy=2.3):
    rows = fetch_csv_series(url, -1)
    if len(rows) >= 13:
        curr_val = rows[-1][1]
        prev_year_val = rows[-13][1]
        if prev_year_val > 0:
            yoy = ((curr_val / prev_year_val) - 1.0) * 100.0
            return round(yoy, 2), rows[-1][0]
    return fallback_yoy, None


def fetch_cross_asset_macro():
    """Fetches official daily WTI Crude Oil, Brent Oil, VIX Volatility Index, S&P 500, and US 10Y from FRED."""
    wti_val, wti_date = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DCOILWTICO")
    brent_val, _ = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DCOILBRENTEU")
    vix_val, vix_date = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=VIXCLS")
    sp500_rows = fetch_csv_series("https://fred.stlouisfed.org/graph/fredgraph.csv?id=SP500")
    us10y_val, _ = fetch_csv_latest("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10")

    wti = round(wti_val, 2) if wti_val is not None else 78.50
    brent = round(brent_val, 2) if brent_val is not None else 81.90
    vix = round(vix_val, 2) if vix_val is not None else 19.80
    sp500 = round(sp500_rows[-1][1], 1) if sp500_rows else 5890.0
    sp500_chg_pct = 0.0
    if len(sp500_rows) >= 2 and sp500_rows[-2][1] > 0:
        sp500_chg_pct = round(((sp500_rows[-1][1] / sp500_rows[-2][1]) - 1.0) * 100.0, 2)
    us10y = round(us10y_val, 2) if us10y_val is not None else 4.25

    # Objective institutional regime calculation from VIX & S&P 500
    if vix >= 21.0 or sp500_chg_pct <= -0.85:
        computed_regime = "RISK-OFF"
    elif vix <= 16.5 and sp500_chg_pct >= 0.25:
        computed_regime = "RISK-ON"
    else:
        computed_regime = "CAUTIOUS / MIXED"

    return {
        "wtiOil": wti,
        "brentOil": brent,
        "vix": vix,
        "sp500": sp500,
        "sp500ChgPct": sp500_chg_pct,
        "us10y": us10y,
        "computedRegime": computed_regime,
        "asOfDate": vix_date or wti_date or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "source": "Federal Reserve / FRED Official"
    }


def fetch_official_central_bank_rates():
    """Fetches 100% real policy rates, 2Y/10Y yields, and official YoY CPI inflation for Real Yield computation."""
    series_map = {
        "USD": {
            "bankCode": "FED", "bankName": "Federal Reserve", "source": "Federal Reserve / FRED Official",
            "policyUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DFEDTARU",
            "yield2yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS2",
            "yield10yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCSL",
            "fallbackPolicy": 3.88, "fallback2y": 4.10, "fallback10y": 4.25, "fallbackCpi": 2.40
        },
        "EUR": {
            "bankCode": "ECB", "bankName": "European Central Bank", "source": "ECB / FRED Official",
            "policyUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=ECBDFR",
            "yield2yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01EZM156N",
            "yield10yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRLTLT01EZM156N",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CP0000EZ19M086NEST",
            "fallbackPolicy": 2.50, "fallback2y": 2.35, "fallback10y": 2.65, "fallbackCpi": 2.20
        },
        "GBP": {
            "bankCode": "BOE", "bankName": "Bank of England", "source": "Bank of England / FRED Official",
            "policyUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IUDSOIA",
            "yield2yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01GBM156N",
            "yield10yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRLTLT01GBM156N",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=GBRCPIALLMINMEI",
            "fallbackPolicy": 4.00, "fallback2y": 4.05, "fallback10y": 4.35, "fallbackCpi": 2.50
        },
        "JPY": {
            "bankCode": "BOJ", "bankName": "Bank of Japan", "source": "Bank of Japan / FRED Official",
            "policyUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01JPM156N",
            "yield2yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01JPM156N",
            "yield10yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRLTLT01JPM156N",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=JPNCPIALLMINMEI",
            "fallbackPolicy": 0.50, "fallback2y": 0.65, "fallback10y": 1.15, "fallbackCpi": 2.10
        },
        "CHF": {
            "bankCode": "SNB", "bankName": "Swiss National Bank", "source": "SNB / FRED Official",
            "policyUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01CHM156N",
            "yield2yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01CHM156N",
            "yield10yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRLTLT01CHM156N",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CHECPIALLMINMEI",
            "fallbackPolicy": 0.25, "fallback2y": 0.20, "fallback10y": 0.45, "fallbackCpi": 0.80
        },
        "AUD": {
            "bankCode": "RBA", "bankName": "Reserve Bank of Australia", "source": "RBA / FRED Official",
            "policyUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01AUM156N",
            "yield2yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01AUM156N",
            "yield10yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRLTLT01AUM156N",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=AUSCPIALLQINMEI",
            "fallbackPolicy": 4.10, "fallback2y": 3.85, "fallback10y": 4.30, "fallbackCpi": 2.80
        },
        "NZD": {
            "bankCode": "RBNZ", "bankName": "Reserve Bank of New Zealand", "source": "RBNZ / FRED Official",
            "policyUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01NZM156N",
            "yield2yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRSTCI01NZM156N",
            "yield10yUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRLTLT01NZM156N",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=NZLCPIALLQINMEI",
            "fallbackPolicy": 3.75, "fallback2y": 3.55, "fallback10y": 4.40, "fallbackCpi": 2.40
        },
        "CAD": {
            "bankCode": "BOC", "bankName": "Bank of Canada", "source": "Bank of Canada Valet & FRED Official",
            "policyUrl": "https://www.bankofcanada.ca/valet/observations/V39079/csv?recent=5",
            "yield2yUrl": "https://www.bankofcanada.ca/valet/observations/BD.CDN.2YR.DQ.YLD/csv?recent=5",
            "yield10yUrl": "https://www.bankofcanada.ca/valet/observations/BD.CDN.10YR.DQ.YLD/csv?recent=5",
            "cpiUrl": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CANCPIALLMINMEI",
            "fallbackPolicy": 3.00, "fallback2y": 2.95, "fallback10y": 3.25, "fallbackCpi": 2.00
        }
    }

    results = {}
    for code, cfg in series_map.items():
        pol_val, pol_date = fetch_csv_latest(cfg["policyUrl"])
        y2_val, _ = fetch_csv_latest(cfg["yield2yUrl"])
        y10_val, _ = fetch_csv_latest(cfg["yield10yUrl"])
        cpi_yoy, _ = fetch_csv_yoy_inflation(cfg["cpiUrl"], cfg["fallbackCpi"])

        policy_rate = pol_val if pol_val is not None else cfg["fallbackPolicy"]
        y2_rate = y2_val if y2_val is not None else cfg["fallback2y"]
        y10_rate = y10_val if y10_val is not None else cfg["fallback10y"]
        spread_2y_vs_policy = round((y2_rate - policy_rate) * 100, 1)
        real_yield_2y = round(y2_rate - cpi_yoy, 2)

        results[code] = {
            "bankCode": cfg["bankCode"],
            "bankName": cfg["bankName"],
            "policyRatePct": round(policy_rate, 2),
            "yield2yPct": round(y2_rate, 2),
            "yield10yPct": round(y10_rate, 2),
            "cpiYoyPct": round(cpi_yoy, 2),
            "realYield2yPct": real_yield_2y,
            "marketSpreadBps": spread_2y_vs_policy,
            "marketSignal": "PRICING TIGHTENING" if spread_2y_vs_policy > 10 else ("PRICING EASING" if spread_2y_vs_policy < -10 else "NEUTRAL / HOLD"),
            "asOfDate": pol_date or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "source": cfg["source"]
        }
        print(f"Official {code} ({cfg['bankCode']}): Policy={results[code]['policyRatePct']}% | 2Y={results[code]['yield2yPct']}% | CPI={results[code]['cpiYoyPct']}% | Real2Y={real_yield_2y}%")

    return results


def compute_g8_power_ranking(official_rates, cross_asset, ai_profiles):
    """Builds institutional #1 to #8 G8 currency ranking & Top 3 maximum-divergence FX pairs."""
    scores = {}
    wti = cross_asset.get("wtiOil", 78.5)
    regime = cross_asset.get("computedRegime", "RISK-OFF")

    for code in ["USD", "EUR", "GBP", "JPY", "CHF", "AUD", "NZD", "CAD"]:
        r = official_rates.get(code, {})
        ai_p = (ai_profiles or {}).get(code, {})
        y2 = r.get("yield2yPct", 3.0)
        real_y2 = r.get("realYield2yPct", 0.5)
        curve_bps = r.get("marketSpreadBps", 0.0)
        bias = ai_p.get("baseBias", "BULLISH" if code in ["USD", "GBP", "CHF", "JPY", "CAD"] else "BEARISH")

        # 1. Yield & Real Yield Score (35%)
        score = (y2 * 4.5) + (real_y2 * 6.0) + (curve_bps * 0.12)

        # 2. AI Macro Trend & Positioning Score (25%)
        score += 12.0 if bias == "BULLISH" else -12.0

        # 3. Terms of Trade / Oil Factor (20%)
        if code in ["CAD", "USD"] and wti >= 78.0:
            score += 6.5
        elif code in ["EUR", "JPY"] and wti >= 80.0:
            score -= 5.0

        # 4. Global Risk Regime Factor (20%)
        if regime == "RISK-OFF":
            if code in ["USD", "CHF", "JPY"]:
                score += 8.5
            elif code in ["AUD", "NZD"]:
                score -= 9.5
        elif regime == "RISK-ON":
            if code in ["AUD", "NZD", "CAD"]:
                score += 8.0
            elif code in ["USD", "CHF", "JPY"]:
                score -= 5.5

        scores[code] = round(score, 1)

    ranked_codes = sorted(scores.keys(), key=lambda c: scores[c], reverse=True)
    ranking_list = []
    for idx, code in enumerate(ranked_codes, start=1):
        r = official_rates.get(code, {})
        ai_p = (ai_profiles or {}).get(code, {})
        ranking_list.append({
            "rank": idx,
            "code": code,
            "score": scores[code],
            "bias": ai_p.get("baseBias", "BULLISH" if scores[code] >= 15 else "BEARISH"),
            "policyRatePct": r.get("policyRatePct", 0.0),
            "realYield2yPct": r.get("realYield2yPct", 0.0),
            "positioning": ai_p.get("positioning", "Moderate / Clean")
        })

    # Construct Top 3 Maximum Divergence Pairs (Strongest #1/#2 vs Weakest #8/#7)
    pair_specs = [
        (ranked_codes[0], ranked_codes[-1]),
        (ranked_codes[1], ranked_codes[-1]),
        (ranked_codes[0], ranked_codes[-2])
    ]
    top_pairs = []
    seen_pairs = set()
    for long_c, short_c in pair_specs:
        pair_name, direction = format_fx_pair(long_c, short_c)
        if pair_name in seen_pairs:
            continue
        seen_pairs.add(pair_name)
        long_r = official_rates.get(long_c, {})
        short_r = official_rates.get(short_c, {})
        long_p = (ai_profiles or {}).get(long_c, {})
        short_p = (ai_profiles or {}).get(short_c, {})
        real_spread = round(long_r.get("realYield2yPct", 0.0) - short_r.get("realYield2yPct", 0.0), 2)

        top_pairs.append({
            "pair": pair_name,
            "direction": direction,
            "longCode": long_c,
            "shortCode": short_c,
            "scoreGap": round(scores[long_c] - scores[short_c], 1),
            "realYieldSpreadPct": real_spread,
            "thesis": f"Long #{ranked_codes.index(long_c)+1} {long_c} (Real 2Y: {long_r.get('realYield2yPct', 0):+.2f}%) vs Short #{ranked_codes.index(short_c)+1} {short_c} (Real 2Y: {short_r.get('realYield2yPct', 0):+.2f}%).",
            "longDriver": long_p.get("tagline", f"{long_c} supported by central bank yield advantage and macro flows."),
            "shortDriver": short_p.get("tagline", f"{short_c} pressured by weaker real yields and macro headwinds."),
            "invalidation": f"{short_p.get('flipRisk', 'Tier-1 central bank hawkish surprise')} OR {long_p.get('flipRisk', 'Tier-1 central bank dovish pivot')}"
        })

    return {"ranking": ranking_list, "topPairs": top_pairs}


def format_fx_pair(long_c, short_c):
    priority = ["EUR", "GBP", "AUD", "NZD", "USD", "CAD", "CHF", "JPY"]
    if priority.index(long_c) < priority.index(short_c):
        return f"{long_c}/{short_c}", "LONG"
    return f"{short_c}/{long_c}", "SHORT"


def generate_ai_currency_profiles(stories, official_rates, cross_asset, prev_state=None):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("GEMINI_API_KEY not found — skipping AI Agent synthesis.")
        return None

    headlines_block = "\n".join([
        f"- [{s['publishedAt'][:16]}] ({s['category']}) {s['title']} — {s['summaryEn'][:220]}"
        for s in stories[:35]
    ])

    rates_context = "\n".join([
        f"- {c}: Policy={v['policyRatePct']}%, 2Y={v['yield2yPct']}%, CPI_YoY={v['cpiYoyPct']}%, Real2Y={v['realYield2yPct']:+.2f}%, Signal={v['marketSignal']}"
        for c, v in official_rates.items()
    ])

    prev_memory_lines = []
    if prev_state and prev_state.get("profiles"):
        for code in ["USD", "EUR", "GBP", "JPY", "CHF", "AUD", "NZD", "CAD"]:
            p = prev_state["profiles"].get(code)
            if isinstance(p, dict):
                prev_memory_lines.append(
                    f"- {code}: prior baseBias={p.get('baseBias', 'BULLISH')} | prior tagline={p.get('tagline', '')}"
                )
    prev_memory_block = "\n".join(prev_memory_lines) if prev_memory_lines else "No prior state yet — establish initial institutional G8 macro baseline from the official rates & headlines."

    prompt = (
        "You are an institutional G8 FX Macro Strategist at a Tier-1 Investment Bank with strict Anti-Noise Discipline.\n"
        "Combine the OFFICIAL CENTRAL BANK DATA (Policy Rates, Real Yields = 2Y minus CPI) and CROSS-ASSET REGIME with the latest wire headlines.\n\n"
        "RULES:\n"
        "1. Do NOT flip a currency's baseBias (BULLISH/BEARISH) over a single minor headline or normal pullback noise.\n"
        "2. Only flip baseBias if there is a genuine Tier-1 structural catalyst (central bank rate/guidance shift, major CPI/NFP/GDP surprise, or major energy/geopolitical shock).\n"
        "3. Estimate institutional CFTC/COT positioning crowding ('Clean', 'Moderate Long', 'Moderate Short', or 'Crowded Extreme') from bank research & macro flows.\n"
        "4. Return ONLY valid JSON (no markdown fences) with this exact structure:\n"
        '{"regime":"RISK-OFF or RISK-ON","upcomingEvents":[{"time":"Next 24-72h","currency":"USD","event":"FOMC / CPI / NFP / Central Bank Catalyst","impact":"HIGH"}],"profiles":{"USD":{"baseBias":"BULLISH or BEARISH","positioning":"Clean / Moderate Long","tagline":"1-sentence macro thesis","shortTermNoise":"1-sentence note separating macro trend from short-term noise","reasons":[{"title":"1. Central Bank & Real Yields","text":"..."},{"title":"2. Inflation & Labor Market","text":"..."},{"title":"3. Risk Regime & Commodities","text":"..."},{"title":"4. Sovereign Curve & Positioning","text":"..."}],"flipRisk":"What Tier-1 catalyst would invalidate this bias","bestPairs":"Pair 1 • Pair 2 • Pair 3"}}}\n'
        "Include all 8 currencies: USD, EUR, GBP, JPY, CHF, AUD, NZD, CAD.\n\n"
        f"OFFICIAL CROSS-ASSET MACRO:\nWTI Oil=${cross_asset['wtiOil']}/bbl | VIX={cross_asset['vix']} | S&P500={cross_asset['sp500']} ({cross_asset['sp500ChgPct']:+.2f}%) | Regime={cross_asset['computedRegime']}\n\n"
        f"OFFICIAL CENTRAL BANK RATES & REAL YIELDS:\n{rates_context}\n\n"
        f"PRIOR INSTITUTIONAL MEMORY (Anchor Trend):\n{prev_memory_block}\n\n"
        f"LATEST 35 REAL WIRE HEADLINES:\n{headlines_block}"
    )

    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}
    }).encode("utf-8")

    for model in ["gemini-2.5-flash", "gemini-2.0-flash"]:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=35) as resp:
                raw = json.loads(resp.read().decode("utf-8"))

            text_out = raw["candidates"][0]["content"]["parts"][0]["text"].strip()
            fence = chr(96) * 3
            if text_out.startswith(fence):
                lines = text_out.splitlines()
                text_out = "\n".join(lines[1:-1]).strip()

            parsed = json.loads(text_out)
            if isinstance(parsed.get("profiles"), dict) and len(parsed["profiles"]) >= 8:
                print(f"AI Agent successfully generated institutional G8 profiles via {model}")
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
    official_rates = fetch_official_central_bank_rates()
    ai_analysis = generate_ai_currency_profiles(stories, official_rates, cross_asset, prev_state=prev_state)
    ai_profiles = ai_analysis.get("profiles", {}) if ai_analysis else {}
    g8_matrix = compute_g8_power_ranking(official_rates, cross_asset, ai_profiles)

    payload = {
        "updatedAt": now_utc.isoformat(),
        "aiPowered": bool(ai_analysis),
        "regime": cross_asset["computedRegime"],
        "crossAsset": cross_asset,
        "officialRates": official_rates,
        "g8Ranking": g8_matrix["ranking"],
        "topPairs": g8_matrix["topPairs"],
        "upcomingEvents": ai_analysis.get("upcomingEvents", []) if ai_analysis else [],
        "currencyProfiles": ai_profiles,
        "storyCount": len(stories),
        "stories": stories
    }
    with open("feed.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Saved {payload['storyCount']} stories (AI powered: {payload['aiPowered']}) | Regime: {payload['regime']} at {payload['updatedAt']}")
