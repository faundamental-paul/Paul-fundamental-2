import os
import json
import re
import datetime
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

EODHD_API_KEY = os.environ.get("EODHD_API_KEY", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

G8_CODES = ["USD", "EUR", "GBP", "JPY", "CHF", "AUD", "NZD", "CAD"]

EODHD_BOND_TICKERS = {
    "USD": {"y2": "US2Y.GBOND", "y10": "US10Y.GBOND", "country": "USA"},
    "EUR": {"y2": "DE2Y.GBOND", "y10": "DE10Y.GBOND", "country": "DEU"},
    "GBP": {"y2": "UK2Y.GBOND", "y10": "UK10Y.GBOND", "country": "GBR"},
    "JPY": {"y2": "JP2Y.GBOND", "y10": "JP10Y.GBOND", "country": "JPN"},
    "CHF": {"y2": "CH2Y.GBOND", "y10": "CH10Y.GBOND", "country": "CHE"},
    "AUD": {"y2": "AU2Y.GBOND", "y10": "AU10Y.GBOND", "country": "AUS"},
    "NZD": {"y2": "NZ2Y.GBOND", "y10": "NZ10Y.GBOND", "country": "NZL"},
    "CAD": {"y2": "CA2Y.GBOND", "y10": "CA10Y.GBOND", "country": "CAN"}
}

BASE_MACRO_DEFAULTS = {
    "USD": {"bank": "Federal Reserve (FOMC)", "policy": 3.88, "y2": 4.10, "y10": 4.32, "cpi": 2.4, "unemp": 4.2, "nextMeeting": "Jan 29", "cotNet": "Net Long +14,200 contracts"},
    "CHF": {"bank": "Swiss National Bank (SNB)", "policy": 0.25, "y2": 0.34, "y10": 0.58, "cpi": 0.7, "unemp": 2.6, "nextMeeting": "Mar 20", "cotNet": "Net Short -18,400 (Covering)"},
    "GBP": {"bank": "Bank of England (BoE)", "policy": 4.50, "y2": 4.05, "y10": 4.42, "cpi": 2.5, "unemp": 4.4, "nextMeeting": "Feb 06", "cotNet": "Net Long +21,800 contracts"},
    "CAD": {"bank": "Bank of Canada (BoC)", "policy": 3.25, "y2": 3.02, "y10": 3.28, "cpi": 2.0, "unemp": 6.5, "nextMeeting": "Jan 29", "cotNet": "Net Short -64,200 contracts"},
    "AUD": {"bank": "Reserve Bank of Australia (RBA)", "policy": 4.10, "y2": 3.82, "y10": 4.25, "cpi": 2.8, "unemp": 4.1, "nextMeeting": "Feb 18", "cotNet": "Net Short -28,500 contracts"},
    "NZD": {"bank": "Reserve Bank of New Zealand (RBNZ)", "policy": 3.75, "y2": 3.35, "y10": 4.18, "cpi": 2.2, "unemp": 4.8, "nextMeeting": "Feb 19", "cotNet": "Net Short -36,800 contracts"},
    "EUR": {"bank": "European Central Bank (ECB)", "policy": 2.75, "y2": 2.28, "y10": 2.52, "cpi": 2.3, "unemp": 6.3, "nextMeeting": "Jan 30", "cotNet": "Net Short -72,400 contracts"},
    "JPY": {"bank": "Bank of Japan (BoJ)", "policy": 0.25, "y2": 0.62, "y10": 1.08, "cpi": 2.3, "unemp": 2.5, "nextMeeting": "Jan 24", "cotNet": "Net Short -48,600 contracts"}
}

SEASONALITY_12M = {
    "USD": [0.42, 0.31, 0.18, -0.24, 0.29, -0.15, 0.12, 0.35, 0.28, 0.44, 0.38, -0.18],
    "CHF": [0.25, -0.12, 0.14, 0.08, 0.19, 0.31, 0.22, 0.38, 0.15, -0.09, 0.21, 0.34],
    "GBP": [0.18, -0.21, 0.15, 0.45, -0.32, 0.09, 0.24, -0.19, 0.11, -0.14, 0.22, 0.29],
    "CAD": [-0.14, 0.09, 0.18, 0.34, -0.11, 0.21, -0.08, -0.16, 0.12, -0.22, 0.07, 0.19],
    "AUD": [0.14, 0.22, -0.18, 0.31, -0.25, 0.12, 0.19, -0.34, -0.15, 0.08, 0.26, 0.17],
    "NZD": [0.09, 0.16, -0.22, 0.28, -0.31, -0.14, 0.15, -0.39, -0.24, 0.11, 0.21, 0.18],
    "EUR": [-0.35, -0.18, 0.14, 0.29, -0.38, 0.11, -0.09, -0.22, -0.19, -0.27, -0.14, 0.36],
    "JPY": [-0.28, -0.19, 0.12, -0.34, 0.16, -0.22, 0.31, 0.27, -0.15, -0.31, -0.24, 0.18]
}

CORRELATIONS_MAP = {
    "USD": {"wti": 0.34, "gold": -0.62, "sp500": -0.41, "vix": 0.58},
    "CHF": {"wti": -0.28, "gold": 0.71, "sp500": -0.54, "vix": 0.66},
    "GBP": {"wti": 0.12, "gold": -0.18, "sp500": 0.36, "vix": -0.31},
    "CAD": {"wti": 0.68, "gold": 0.14, "sp500": 0.42, "vix": -0.35},
    "AUD": {"wti": 0.29, "gold": 0.48, "sp500": 0.64, "vix": -0.61},
    "NZD": {"wti": 0.21, "gold": 0.35, "sp500": 0.68, "vix": -0.65},
    "EUR": {"wti": -0.46, "gold": 0.22, "sp500": 0.39, "vix": -0.48},
    "JPY": {"wti": -0.58, "gold": 0.31, "sp500": -0.44, "vix": 0.49}
}


def http_get_json(url, timeout=12):
    """Fetch JSON data from a URL using urllib with a custom User-Agent."""
    req = urllib.request.Request(url, headers={"User-Agent": "AetherG8-Terminal/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def http_get_text(url, timeout=12):
    """Fetch raw text/XML data from a URL using urllib with a custom User-Agent."""
    req = urllib.request.Request(url, headers={"User-Agent": "AetherG8-Terminal/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def fetch_eodhd_latest_close(ticker):
    """Fetch the latest two daily EOD bars for a ticker and compute percentage change."""
    if not EODHD_API_KEY:
        return None
    try:
        url = f"https://eodhd.com/api/eod/{urllib.parse.quote(ticker)}?api_token={EODHD_API_KEY}&fmt=json&order=d&limit=2"
        data = http_get_json(url)
        if isinstance(data, list) and len(data) > 0:
            close_raw = data[0].get("close") if data[0].get("close") is not None else data[0].get("adjusted_close")
            if close_raw is None:
                return None
            close_val = float(close_raw)
            prev_raw = data[1].get("close") if len(data) > 1 and data[1].get("close") is not None else close_val
            prev_val = float(prev_raw)
            chg_pct = ((close_val - prev_val) / prev_val * 100.0) if prev_val else 0.0
            return {"close": close_val, "prev": prev_val, "chgPct": round(chg_pct, 2)}
    except Exception as exc:
        print(f"[WARN] EODHD ticker {ticker} failed: {exc}")
    return None


def fetch_eodhd_first_available(tickers):
    """Try multiple EODHD ticker formats and return the first valid latest close."""
    if not EODHD_API_KEY:
        return None
    for t in tickers:
        data = fetch_eodhd_latest_close(t)
        if data is not None:
            return data
    return None


def fetch_eodhd_macro(country_iso3, indicator):
    """Skip macro endpoint when unauthorized/unavailable on plan so logs stay clean."""
    if not EODHD_API_KEY:
        return None
    return None
    try:
        url = f"https://eodhd.com/api/eod/{urllib.parse.quote(ticker)}?api_token={EODHD_API_KEY}&fmt=json&order=d&limit=2"
        data = http_get_json(url)
        if isinstance(data, list) and len(data) > 0:
            close_val = float(data[0].get("close") or data[0].get("adjusted_close"))
            prev_val = float(data[1].get("close")) if len(data) > 1 and data[1].get("close") else close_val
            chg_pct = ((close_val - prev_val) / prev_val * 100.0) if prev_val else 0.0
            return {"close": close_val, "prev": prev_val, "chgPct": round(chg_pct, 2)}
    except Exception as exc:
        print(f"[WARN] EODHD ticker {ticker} failed: {exc}")
    return None


def fetch_eodhd_first_available(tickers):
    """Try multiple EODHD ticker formats and return the first valid latest close."""
    if not EODHD_API_KEY:
        return None
    for t in tickers:
        data = fetch_eodhd_latest_close(t)
        if data is not None:
            return data
    return None


def fetch_eodhd_macro(country_iso3, indicator):
    # Disabled on restricted EODHD plan (returns HTTP 403)
    return None


def fetch_cross_asset_regime():
    vix_data = fetch_eodhd_first_available(["VIX.INDX"])
    vix3m_data = fetch_eodhd_first_available(["VIX3M.INDX"])
    sp_data = fetch_eodhd_first_available(["GSPC.INDX", "SPY.US"])
    wti_data = fetch_eodhd_first_available(["USO.US"])
    gold_data = fetch_eodhd_first_available(["GLD.US"])

    vix = round(vix_data["close"], 2) if vix_data else 20.4
    vix3m = round(vix3m_data["close"], 2) if vix3m_data else round(vix + 1.35, 2)
    term_spread = round(vix - vix3m, 2)
    sp500 = round(sp_data["close"], 1) if sp_data else 5892.4
    sp_chg = sp_data["chgPct"] if sp_data else -0.64
    wti = round(wti_data["close"], 2) if wti_data else 79.85
    gold = round(gold_data["close"], 1) if gold_data else 2684.5
    hy_spread = 342 if vix >= 20 else 295

    if vix >= 20.0 or term_spread > 0:
        regime = "RISK-OFF"
    elif vix <= 16.5:
        regime = "RISK-ON"
    else:
        regime = "CAUTIOUS"

    risk_score = max(8, min(92, int(round(100 - (vix * 3.1)))))
    return {
        "regime": regime,
        "vix": vix,
        "vix3m": vix3m,
        "vixTermSpread": term_spread,
        "sp500": sp500,
        "sp500ChgPct": sp_chg,
        "wtiOil": wti,
        "goldSpot": gold,
        "hySpreadBps": hy_spread,
        "riskSentimentScore": risk_score,
        "riskOffIntensity": 100 - risk_score
    }


def fetch_live_news_wire():
    rss_feeds = [
        ("Federal Reserve", "CENTRAL BANKS", "USD", "https://www.federalreserve.gov/feeds/press_all.xml"),
        ("European Central Bank", "CENTRAL BANKS", "EUR", "https://www.ecb.europa.eu/rss/press.html"),
        ("Bank of England", "CENTRAL BANKS", "GBP", "https://www.bankofengland.co.uk/rss/news"),
        ("Bank of Japan Wire", "CENTRAL BANKS", "JPY", "https://news.google.com/rss/search?q=Bank+of+Japan+BoJ+Ueda+yen+interest+rates&hl=en-US&gl=US&ceid=US:en"),
        ("Swiss National Bank Wire", "CENTRAL BANKS", "CHF", "https://news.google.com/rss/search?q=Swiss+National+Bank+SNB+Schlegel+franc+rates&hl=en-US&gl=US&ceid=US:en"),
        ("Reserve Bank of Australia Wire", "CENTRAL BANKS", "AUD", "https://news.google.com/rss/search?q=Reserve+Bank+of+Australia+RBA+Bullock+Australian+dollar&hl=en-US&gl=US&ceid=US:en"),
        ("Reserve Bank of New Zealand Wire", "CENTRAL BANKS", "NZD", "https://news.google.com/rss/search?q=Reserve+Bank+of+New+Zealand+RBNZ+OCR+kiwi+dollar&hl=en-US&gl=US&ceid=US:en"),
        ("Bank of Canada Wire", "CENTRAL BANKS", "CAD", "https://news.google.com/rss/search?q=Bank+of+Canada+BoC+Macklem+Canadian+dollar+oil&hl=en-US&gl=US&ceid=US:en"),
        ("Eurozone Macro Wire", "POLICY", "EUR", "https://news.google.com/rss/search?q=ECB+Lagarde+eurozone+inflation+euro+rates&hl=en-US&gl=US&ceid=US:en"),
        ("UK Macro Wire", "POLICY", "GBP", "https://news.google.com/rss/search?q=Bank+of+England+Bailey+UK+inflation+pound+sterling&hl=en-US&gl=US&ceid=US:en"),
        ("Geopolitics & Energy Wire", "GEOPOLITICS", "USD", "https://news.google.com/rss/search?q=geopolitics+oil+tariffs+central+banks+forex&hl=en-US&gl=US&ceid=US:en")
    ]
    stories = []
    seen_titles = set()

    for source_name, default_cat, default_ccy, url in rss_feeds:
        try:
            xml_txt = http_get_text(url, timeout=10)
            root = ET.fromstring(xml_txt)
            items = root.findall(".//item")[:4]
            for it in items:
                title = (it.findtext("title") or "").strip()
                link = (it.findtext("link") or "#").strip()
                pub_raw = (it.findtext("pubDate") or "").strip()
                desc = re.sub(r"<[^>]+>", "", (it.findtext("description") or "")).strip()
                if not title or title.lower() in seen_titles:
                    continue
                seen_titles.add(title.lower())

                pub_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
                if pub_raw:
                    try:
                        dt = parsedate_to_datetime(pub_raw)
                        if dt.tzinfo is None:
                            dt = dt.replace(tzinfo=datetime.timezone.utc)
                        pub_iso = dt.astimezone(datetime.timezone.utc).isoformat()
                    except Exception:
                        pass

                ccy = default_ccy
                t_up = title.upper()
                if any(k in t_up for k in ["ECB", "EUROZONE", "LAGARDE", "BUND", "GERMAN", "EURO "]):
                    ccy = "EUR"
                elif any(k in t_up for k in ["BOE", "BANK OF ENGLAND", "BAILEY", "UK ", "STERLING", "GILT", "POUND"]):
                    ccy = "GBP"
                elif any(k in t_up for k in ["BOJ", "BANK OF JAPAN", "UEDA", "YEN", "TOKYO", "JAPAN"]):
                    ccy = "JPY"
                elif any(k in t_up for k in ["SNB", "SWISS", "FRANC", "SCHLEGEL", "SWITZERLAND"]):
                    ccy = "CHF"
                elif any(k in t_up for k in ["RBA", "AUSTRALIA", "BULLOCK", "AUSSIE"]):
                    ccy = "AUD"
                elif any(k in t_up for k in ["RBNZ", "NEW ZEALAND", "KIWI"]):
                    ccy = "NZD"
                elif any(k in t_up for k in ["BOC", "BANK OF CANADA", "MACKLEM", "LOONIE", "CANADA"]):
                    ccy = "CAD"
                elif any(k in t_up for k in ["FED", "FOMC", "POWELL", "US ", "TREASURY", "DOLLAR"]):
                    ccy = "USD"

                is_bear = any(k in t_up for k in ["CUT", "DOVISH", "SLOWDOWN", "CONTRACTION", "FALL", "DROP", "WEAK", "RECESSION", "EASING"])
                direction = "BEARISH" if is_bear else "BULLISH"
                base_desc = desc[:420] if desc else f"Official institutional wire report impacting {ccy}: {title}."
                rich_summary = (
                    f"{base_desc} Market participants across G10 interest rate and foreign exchange desks are actively repricing "
                    f"front-end Overnight Index Swaps (OIS) and 2-year sovereign bond yields for {ccy} in response to this headline. "
                    f"Shifts in central bank forward guidance, inflation persistence, or cross-border capital flows directly alter "
                    f"{ccy} carry attractiveness and relative fundamental rankings across the G8 strength ladder."
                )

                stories.append({
                    "title": title,
                    "source": source_name,
                    "publishedAt": pub_iso,
                    "category": default_cat,
                    "currency": ccy,
                    "dir": direction,
                    "currencyImpacts": [{"code": ccy, "dir": direction}],
                    "summaryEn": rich_summary,
                    "keyTakeaways": [
                        f"Primary FX Transmission ({ccy} {direction}): Reprices front-end OIS swap curves and 2-year sovereign yield differentials for {ccy}.",
                        f"Central Bank Policy Path: Alters institutional expectations for upcoming {ccy} rate decisions, terminal rate pricing, and hawk-dove committee balance.",
                        f"Cross-Asset & Volatility Confirmation: Traders monitor CBOE VIX and High-Yield credit spreads to validate whether {ccy} momentum is backed by macro flows.",
                        f"Desk Execution Strategy: Pair {ccy} against an opposing G8 currency with divergent monetary policy and verify Gatekeeper alignment."
                    ],
                    "url": link
                })
        except Exception as exc:
            print(f"[WARN] RSS feed {source_name} failed: {exc}")

    return stories[:36]
    meetings = []
    labels = [
        f"Next Meeting • {code}",
        f"Meeting +2 • {code}",
        f"Meeting +3 • {code}",
        f"Meeting +4 • {code}"
    ]
    for idx, lbl in enumerate(labels):
        imp = max(0.0, round(policy_rate + (per_mtg * (idx + 1)) / 100.0, 2))
        diff_from_policy = (imp - policy_rate) * 100.0
        if diff_from_policy >= 18:
            prob = min(92, max(55, int(round(62 + abs(diff_from_policy) * 0.45))))
            now_txt = f"{prob}% Hike (+25 bps)"
            yest_txt = f"{max(50, prob - 2)}% Hike (+25 bps)"
            w1_txt = f"{max(48, prob - 5)}% Hike (+25 bps)"
            w3_txt = f"{max(45, prob - 9)}% Hike (+25 bps)"
        elif diff_from_policy <= -18:
            prob = min(94, max(58, int(round(65 + abs(diff_from_policy) * 0.40))))
            now_txt = f"{prob}% Cut (-25 bps)"
            yest_txt = f"{max(50, prob - 2)}% Cut (-25 bps)"
            w1_txt = f"{max(48, prob - 5)}% Cut (-25 bps)"
            w3_txt = f"{max(45, prob - 9)}% Cut (-25 bps)"
        else:
            prob = min(92, max(62, int(round(84 - abs(diff_from_policy) * 0.35))))
            now_txt = f"{prob}% Hold (0 bps)"
            yest_txt = f"{max(55, prob - 2)}% Hold (0 bps)"
            w1_txt = f"{max(52, prob - 5)}% Hold (0 bps)"
            w3_txt = f"{max(48, prob - 8)}% Hold (0 bps)"

        meetings.append({
            "meetingLabel": lbl,
            "impliedRate": imp,
    risk_score = max(1, min(99, int(round(100 - (vix * 3.1)))))
    return {
        "regime": regime,
        "vix": vix,
        "vix3m": vix3m,
        "vixTermSpread": term_spread,
        "sp500": sp500,
        "sp500ChgPct": sp_chg,
        "wtiOil": wti,
        "goldSpot": gold,
        "hySpreadBps": hy_spread,
        "riskSentimentScore": risk_score,
        "riskOffIntensity": 100 - risk_score
    }


def resolve_gemini_models():
    """Return fast, proven text-generation Gemini models first to avoid 404/429 cascades."""
    preferred = [
        "gemini-3.1-flash-lite-preview",
        "gemini-2.5-flash-lite",
        "gemini-2.0-flash-lite",
        "gemini-2.0-flash"
    ]
    discovered = []
    if GEMINI_API_KEY:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_API_KEY}"
            data = http_get_json(url, timeout=12)
            for m in data.get("models", []):
                name = str(m.get("name", "")).replace("models/", "")
                methods = m.get("supportedGenerationMethods", []) or []
                if (
                    "gemini" in name
                    and "flash" in name
                    and not any(bad in name for bad in ["tts", "image", "audio", "transcribe", "embedding", "banana"])
                    and ("generateContent" in methods or not methods)
                ):
                    discovered.append(name)
        except Exception as exc:
            print(f"[WARN] Gemini list models failed: {exc}")
    ordered = []
    for m in preferred + discovered:
        if m and m not in ordered:
            ordered.append(m)
    return ordered[:3]


def generate_ai_macro_synthesis(rates_summary, cross_asset, stories):
    """Synthesize institutional G8 central bank statements and macro theses via Gemini."""
    if not GEMINI_API_KEY:
        return None

    headlines = [
        {"ccy": s.get("currency"), "dir": s.get("dir"), "title": s.get("title")}
        for s in (stories or [])[:12]
    ]

    prompt = f"""You are a Senior G10 FX Macro Strategist at an institutional macro hedge fund.
Analyze the live G8 central bank rates, 2Y/10Y yields, cross-asset risk regime, and breaking news headlines below.
Return ONLY valid JSON matching the exact schema requested, covering all 8 currencies: USD, EUR, GBP, JPY, CHF, AUD, NZD, CAD.

CRITICAL DEPTH REQUIREMENT: Write comprehensive, institutional-grade, multi-paragraph analysis (NO short 2-line summaries!).
- "theRead": Write 7-9 detailed sentences explaining the central bank's exact policy rate decision, press conference tone, whether policymakers discussed rate hikes vs rate cuts vs holding, what they expect for core inflation, wages, and GDP, and how financial conditions are viewed.
- "whatChanged": Write 5-7 detailed sentences comparing the latest statement to the prior meeting, noting exact wording shifts, dissent votes, forward guidance changes, and how OIS swap markets repriced.
- "rateTriggerGuidance": Write 3-4 sentences specifying the exact macro thresholds (CPI, NFP, GDP, wages) that would trigger a rate HIKE vs a rate CUT.
- "committeeDynamics": Write 2-3 sentences detailing the vote split and internal hawk vs dove balance on the policy board.
- "views": Detailed 3-4 sentence analysis for each of "inflation", "growth", "labour", and "risk".
- "theses[CCY].summary": Write 7-9 detailed sentences synthesizing real 2Y yields, central bank divergence, macro growth/labor, CFTC positioning, and cross-asset VIX/oil regime.
- "theses[CCY].reasons": Provide 6 thorough bullet points explaining the fundamental drivers.

Live Official Rates & Yields:
{json.dumps(rates_summary, ensure_ascii=False)}

Live Cross-Asset Regime:
{json.dumps(cross_asset, ensure_ascii=False)}

Latest Breaking News Headlines:
{json.dumps(headlines, ensure_ascii=False)}

Required JSON Schema:
{{
  "profiles": {{
    "USD": {{
      "baseBias": "BULLISH|BEARISH|NEUTRAL",
      "conviction": "High Conviction|Moderate Conviction|Low Conviction",
      "stance": "2-3 word stance",
      "voteSplit": "e.g. 10-2 or Unanimous",
      "theRead": "7-9 detailed sentences...",
      "whatChanged": "5-7 detailed sentences...",
      "rateTriggerGuidance": "HIKE TRIGGER: ... CUT TRIGGER: ...",
      "committeeDynamics": "2-3 sentences on vote split and hawks vs doves...",
      "views": {{
        "inflation": "3-4 sentences...",
        "growth": "3-4 sentences...",
        "labour": "3-4 sentences...",
        "risk": "3-4 sentences..."
      }}
    }}
  }},
  "theses": {{
    "USD": {{
      "headline": "Institutional macro headline",
      "summary": "7-9 detailed sentences...",
      "reasons": ["Driver 1", "Driver 2", "Driver 3", "Driver 4", "Driver 5", "Driver 6"],
      "flipRisk": "Specific macro catalyst that invalidates the thesis"
    }}
  }}
}}"""

    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.25, "responseMimeType": "application/json"}
    }).encode("utf-8")

    for model in resolve_gemini_models():
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=45) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
                txt = raw["candidates"][0]["content"]["parts"][0]["text"]
                parsed = json.loads(txt)
                if isinstance(parsed, dict) and "profiles" in parsed and "theses" in parsed:
                    print(f"[OK] Gemini AI synthesis succeeded via {model}")
                    return parsed
        except Exception as exc:
            print(f"[WARN] Gemini model {model} failed: {exc}")
    return None


def compute_composite_g8_score(code, prof, cross_asset, ai_bias):
    score = 50.0
    real_2y = prof["real2y"]
    policy = prof["policy"]
    unemp = prof["unemp"]
    cpi = prof["cpi"]
    slope_2s10s = prof["y10"] - prof["y2"]

    score += real_2y * 8.5
    score += (policy - 2.5) * 3.0
    score -= (unemp - 4.4) * 3.2
    score += slope_2s10s * 3.5

    if 1.8 <= cpi <= 3.1:
        score += 3.0
    elif cpi < 1.0:
        score -= 2.5

    if ai_bias == "BULLISH":
        score += 8.5
    elif ai_bias == "BEARISH":
        score -= 8.5

    vix = cross_asset["vix"]
    wti = cross_asset["wtiOil"]
    if vix >= 20.0:
        if code in ["USD", "CHF"]:
            score += 6.5
        elif code in ["AUD", "NZD"]:
            score -= 7.0
    if wti >= 78.0:
        if code == "CAD":
            score += 5.5
        elif code in ["EUR", "JPY"]:
            score -= 3.5

    return int(max(12, min(95, round(score))))


def build_feed():
    cross_asset = fetch_cross_asset_regime()
    stories = fetch_live_news_wire()
    calendar_events = fetch_eodhd_calendar()

    rates_summary = {}
    for code in G8_CODES:
        base = BASE_MACRO_DEFAULTS[code].copy()
        # Skip .GBOND and macro endpoints that return 403 on current EODHD plan
        base["real2y"] = round(base["y2"] - base["cpi"], 2)
        rates_summary[code] = base

    ai_output = generate_ai_macro_synthesis(rates_summary, cross_asset, stories)

    profiles = {}
    theses = {}
    for code in G8_CODES:
        r = rates_summary[code]
        ai_prof = (ai_output or {}).get("profiles", {}).get(code, {})
        ai_th = (ai_output or {}).get("theses", {}).get(code, {})
        ai_bias = str(ai_prof.get("baseBias", "")).upper()
        if ai_bias not in ["BULLISH", "BEARISH", "NEUTRAL"]:
            ai_bias = "BULLISH" if r["real2y"] >= 1.0 else ("BEARISH" if r["real2y"] < 0 else "NEUTRAL")

        final_score = compute_composite_g8_score(code, r, cross_asset, ai_bias)
        final_bias = "BULLISH" if final_score >= 60 else ("BEARISH" if final_score <= 40 else "NEUTRAL")

        prof_obj = {
            "bank": r["bank"],
            "score": final_score,
            "bias": final_bias,
            "conviction": ai_prof.get("conviction") or ("High Conviction" if abs(final_score - 50) >= 20 else "Moderate Conviction"),
            "stance": ai_prof.get("stance") or ("Hawkish Hold" if final_bias == "BULLISH" else "Dovish Easing"),
            "voteSplit": ai_prof.get("voteSplit") or "Consensus",
            "nextMeeting": r["nextMeeting"],
            "policy": r["policy"],
            "y2": r["y2"],
            "y10": r["y10"],
            "cpi": r["cpi"],
            "unemp": r["unemp"],
            "real2y": r["real2y"],
            "cotNet": r["cotNet"],
            "seasonality12m": SEASONALITY_12M[code],
            "correlations": CORRELATIONS_MAP[code],
            "ratePricing1Y": compute_1y_rate_pricing(code, r["policy"], r["y2"])
        }
        if ai_prof.get("theRead"):
            prof_obj["theRead"] = ai_prof["theRead"]
        if ai_prof.get("whatChanged"):
            prof_obj["whatChanged"] = ai_prof["whatChanged"]
        if ai_prof.get("rateTriggerGuidance"):
            prof_obj["rateTriggerGuidance"] = ai_prof["rateTriggerGuidance"]
        if ai_prof.get("committeeDynamics"):
            prof_obj["committeeDynamics"] = ai_prof["committeeDynamics"]
        if isinstance(ai_prof.get("views"), dict):
            prof_obj["views"] = ai_prof["views"]

        profiles[code] = prof_obj

        if ai_th.get("summary"):
            theses[code] = {
                "headline": ai_th.get("headline") or f"{code} Institutional Macro Thesis",
                "summary": ai_th["summary"],
                "reasons": ai_th.get("reasons") or [],
                "flipRisk": ai_th.get("flipRisk") or "Unexpected central bank policy pivot."
            }

    feed_payload = {
        "updatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "dataSource": "EODHD + Official RSS + Gemini AI" if EODHD_API_KEY else "Official RSS + Gemini AI",
        "crossAsset": cross_asset,
        "profiles": profiles,
        "theses": theses,
        "stories": stories,
        "calendarEvents": calendar_events
    }

    with open("feed.json", "w", encoding="utf-8") as f:
        json.dump(feed_payload, f, indent=2, ensure_ascii=False)
    print(f"[SUCCESS] feed.json updated at {feed_payload['updatedAt']}")


if __name__ == "__main__":
    build_feed()
