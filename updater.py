import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

RSS_FEEDS = [
    ("Trading Economics Macro Wire", "https://tradingeconomics.com/rss/news.aspx"),
    ("Google News Central Banks & FX (Live)", "https://news.google.com/rss/search?q=(%22Federal+Reserve%22+OR+%22ECB%22+OR+%22Bank+of+England%22+OR+%22Bank+of+Japan%22+OR+%22RBA%22+OR+%22ING+Think%22+OR+%22forex%22)+when:1d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Geopolitics & Oil (Live)", "https://news.google.com/rss/search?q=(%22crude+oil%22+OR+%22Strait+of+Hormuz%22+OR+%22tariffs%22+OR+%22interest+rate%22+OR+%22inflation%22)+when:1d&hl=en-US&gl=US&ceid=US:en"),
    ("FXStreet Live News", "https://www.fxstreet.com/rss/news"),
    ("ING Think FX & Macro", "https://think.ing.com/rss/"),
    ("CNBC Economy & Central Banks", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258"),
    ("CNBC World & Geopolitics", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100727362"),
    ("Yahoo Finance Forex & Macro", "https://finance.yahoo.com/news/rssindex"),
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
    return stories[:40]

def generate_ai_currency_profiles(stories):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("No GEMINI_API_KEY set; skipping AI synthesis.")
        return None

    headlines_text = "\n".join([
        f"- [{s['publishedAt'][:16]}] ({', '.join(s['sources'])}): {s['title']} | {s['summaryEn'][:260]}"
        for s in stories[:30]
    ])

    prompt = f"""You are a senior G8 institutional FX macro strategist (like ING Research / Bloomberg Economics).
Analyze the latest live G8 wire headlines below and produce an updated fundamental assessment in ENGLISH for all 8 currencies: USD, EUR, GBP, JPY, CHF, AUD, NZD, CAD.

LATEST WIRE HEADLINES:
{headlines_text}

Return ONLY valid JSON (no markdown fences) matching this exact schema:
{{
  "regime": "RISK-OFF" or "RISK-ON",
  "profiles": {{
    "USD": {{
      "baseBias": "BULLISH" or "BEARISH",
      "tagline": "1-sentence executive summary of why USD is currently bullish or bearish",
      "reasons": [
        {{"title": "1. Central Bank & Interest Rates (Driver #1)", "text": "2 concise sentences on Fed rate path, OIS pricing, governor speeches, and 2Y yields."}},
        {{"title": "2. Labor Market, Inflation & Growth", "text": "2 concise sentences on employment, wages, CPI/PCE, and GDP/PMI."}},
        {{"title": "3. Risk Regime, Commodities & Geopolitics", "text": "2 concise sentences on Risk-On/Risk-Off flows, oil/commodities, tariffs, or political risks."}},
        {{"title": "4. Divergence & Institutional Positioning", "text": "2 concise sentences on relative strength vs other G8 peers and CFTC positioning."}}
      ],
      "flipRisk": "1-2 sentences on what exact data or event would flip this currency's bias.",
      "bestPairs": "Top 3 cleanest FX pairs (e.g., AUD/USD Short • EUR/USD Short • NZD/USD Short)"
    }}
  }}
}}
Include all 8 keys inside "profiles": USD, EUR, GBP, JPY, CHF, AUD, NZD, CAD."""

    try:
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
        body = json.dumps({
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.25,
                "responseMimeType": "application/json"
            }
        }).encode("utf-8")

        req = urllib.request.Request(
            endpoint,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=35) as resp:
            raw = json.loads(resp.read().decode("utf-8"))

        text_out = raw["candidates"][0]["content"]["parts"][0]["text"].strip()
        text_out = re.sub(r"^
```json\s*|\s*```$", "", text_out).strip()
        parsed = json.loads(text_out)
        if isinstance(parsed.get("profiles"), dict) and len(parsed["profiles"]) >= 8:
            print("AI Agent successfully synthesized updated G8 currency profiles!")
            return parsed
    except Exception as exc:
        print(f"AI Agent synthesis warning: {exc}")

    return None

if __name__ == "__main__":
    now_utc = datetime.now(timezone.utc)
    stories = fetch_all_stories()
    ai_analysis = generate_ai_currency_profiles(stories)

    payload = {
        "updatedAt": now_utc.isoformat(),
        "aiPowered": bool(ai_analysis),
        "regime": ai_analysis.get("regime", "RISK-OFF") if ai_analysis else "RISK-OFF",
        "currencyProfiles": ai_analysis.get("profiles", {}) if ai_analysis else {},
        "storyCount": len(stories),
        "stories": stories
    }
    with open("feed.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Saved {payload['storyCount']} stories (AI powered: {payload['aiPowered']}) at {payload['updatedAt']}")
