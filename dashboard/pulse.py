"""Market Pulse — macro drivers & world news for Stocks and Precious Metals.

Answers two questions for a non-specialist at a single glance:
1. **What are the big economic forces doing right now** to Stocks vs. Gold &
   Silver (real interest rates, inflation & oil, yield curve & growth, global
   risk appetite, US dollar + Malaysian Ringgit lens, and relative-value ratios
   like Gold/Silver and S&P 500/Gold)?
2. **What is happening in the world this week** (central banks, inflation/jobs,
   geopolitics/tariffs/oil, bullion markets, and stock earnings/AI), and how do
   those channels *usually* push or pull prices?

Design rules
------------
* **Macro & ratio reads do zero network I/O.** `build_pulse()` derives every
  number from the `summary()` dict already in cache, so missing upstreams
  degrade individual cards cleanly rather than breaking the page.
* **Key-less, LXC-proven RSS cascade.** `fetch_pulse_news()` reuses `news.py`'s
  RSS/Atom parser across Google News RSS -> Bing News RSS -> Yahoo Finance RSS
  under isolated `pulse_news:*` circuit breakers (30-min default TTL, <=5 small
  requests per refresh).
* **Strict recency & honesty.** Undated headlines are dropped. Per-headline
  channel notes describe textbook macroeconomic transmission ("Usual channel"),
  never verified article sentiment, price targets, or investment advice.
"""

from __future__ import annotations

import math
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import news
import sources

GRAMS_PER_TROY_OUNCE = 31.1034768
DEFAULT_WINDOW_DAYS = 7
DEFAULT_PER_TOPIC = 4
FETCH_TIMEOUT = 8
CONNECT_TIMEOUT = 4

PROVIDERS = (
    ("pulse_news:google", "Google News RSS"),
    ("pulse_news:bing", "Bing News RSS"),
    ("pulse_news:yahoo", "Yahoo Finance RSS"),
)

# Curated macro & asset-class news streams. Queries target broad market-moving
# themes proven to work with Google News and Bing News RSS search.
TOPICS = (
    {
        "id": "metals",
        "title": "Gold, Silver & Bullion",
        "kicker": "Precious metals",
        "query": '("gold price" OR "silver price" OR bullion OR "central bank gold")',
        "yahoo_symbol": "GC=F",
        "keywords": (
            "gold", "silver", "bullion", "precious metal", "precious metals",
            "xau", "ounce", "central bank", "reserves", "comex", "lbma",
            "safe haven", "safe-haven", "mint", "platinum", "jewelry", "jewellery",
        ),
        "guide": (
            "Gold responds mainly to inflation-adjusted bond yields, central-bank "
            "reserve buying, and safe-haven flows. Silver shares that monetary "
            "role plus heavy industrial demand from solar panels and electronics."
        ),
    },
    {
        "id": "rates_fed",
        "title": "Central Banks, Rates & Bond Yields",
        "kicker": "Monetary policy",
        "query": '("Federal Reserve" OR "interest rates" OR "Treasury yields" OR "rate cut")',
        "yahoo_symbol": "^TNX",
        "keywords": (
            "fed", "federal reserve", "powell", "fomc", "ecb", "central bank",
            "central banks", "interest rate", "interest rates", "rate cut",
            "rate cuts", "rate hike", "rate hikes", "yield", "yields",
            "treasury", "treasuries", "bond", "bonds", "monetary", "basis points",
            "hawkish", "dovish", "opr", "bank negara",
        ),
        "guide": (
            "Interest rates act like financial gravity. Falling rates and bond "
            "yields reduce the opportunity cost of holding non-yielding gold and "
            "cheapen borrowing for companies; 'higher-for-longer' rates weigh on both."
        ),
    },
    {
        "id": "inflation_economy",
        "title": "Inflation, Jobs & Growth Watch",
        "kicker": "Economic data",
        "query": '("US inflation" OR "CPI report" OR "jobs report" OR "GDP growth" OR recession)',
        "yahoo_symbol": "TIP",
        "keywords": (
            "inflation", "cpi", "pce", "consumer price", "consumer prices",
            "jobs", "payrolls", "unemployment", "labor", "labour", "gdp",
            "recession", "economy", "economic", "slowdown", "stagflation",
            "retail sales", "manufacturing", "pmi", "soft landing",
        ),
        "guide": (
            "Stocks prefer 'Goldilocks' — steady job/GDP growth with cool ~2% "
            "inflation. Hot inflation plus weak growth ('stagflation') squeezes "
            "stock margins while historically lifting demand for gold."
        ),
    },
    {
        "id": "geopolitics_energy",
        "title": "Geopolitics, Tariffs & Oil Shocks",
        "kicker": "World risk & energy",
        "query": '(geopolitics OR tariffs OR sanctions OR "Middle East" OR "crude oil" OR OPEC) markets',
        "yahoo_symbol": "CL=F",
        "keywords": (
            "geopolit", "tariff", "tariffs", "trade war", "sanction", "sanctions",
            "conflict", "war", "ceasefire", "middle east", "red sea", "oil",
            "crude", "brent", "wti", "opec", "energy", "shipping", "supply chain",
            "safe haven", "safe-haven", "strait", "export", "import",
        ),
        "guide": (
            "Wars, shipping bottlenecks, sudden tariffs, and oil spikes raise "
            "uncertainty and fuel costs — typically sparking 'flight-to-safety' "
            "buying in gold and the US dollar while pressuring broad equities."
        ),
    },
    {
        "id": "stocks_tech",
        "title": "Stock Market, Earnings & AI / Chips",
        "kicker": "Equities & tech cycle",
        "query": '("S&P 500" OR Nasdaq OR "Wall Street" OR "corporate earnings" OR semiconductors)',
        "yahoo_symbol": "^GSPC",
        "keywords": (
            "s&p", "nasdaq", "dow", "wall street", "stocks", "stock market",
            "equities", "shares", "earnings", "revenue", "guidance", "profit",
            "semiconductor", "semiconductors", "chip", "chips", "ai", "tech",
            "rally", "selloff", "sell-off", "bull", "bear", "valuation",
        ),
        "guide": (
            "Corporate profit growth and AI/semiconductor investment drive US "
            "indices, feed directly into Malaysia's electronics export sector, "
            "and support industrial silver and copper demand."
        ),
    },
)

DISCLAIMER = (
    "Educational macro summary and unverified third-party RSS headlines — not a "
    "forecast, sentiment oracle, or investment advice. Market reactions depend on "
    "what was already priced in; prices often move opposite to textbook rules."
)

LIMITATIONS = (
    "Headlines come from key-less public RSS feeds (Google News -> Bing News -> "
    "Yahoo Finance), filtered to dated items inside the configured window that "
    "match each topic's keywords. Per-headline channel badges are simple keyword "
    "tags showing the textbook economic mechanism, not AI article verification."
)

# Evergreen layman reference matrix rendered at the bottom of the Pulse tab.
CHEATSHEET = (
    {
        "event": "Central bank cuts rates / bond yields fall",
        "stocks": ("ok", "Usually supportive"),
        "gold": ("ok", "Usually strong tailwind"),
        "silver": ("ok", "Usually supportive"),
        "why": (
            "Cheaper borrowing boosts company profits and valuations, while lower "
            "bond yields erase the 'lost interest' penalty of holding gold & silver."
        ),
    },
    {
        "event": "Rates stay 'higher for longer' / real yields rise",
        "stocks": ("caution", "Pressures high-P/E stocks"),
        "gold": ("risk", "Classic headwind"),
        "silver": ("risk", "Headwind"),
        "why": (
            "When safe government bonds pay a high yield *above* inflation, cash "
            "and bonds compete hard against non-yielding metals and pricey tech shares."
        ),
    },
    {
        "event": "Hot inflation or crude oil spike",
        "stocks": ("risk", "Squeezes margins (helps Energy)"),
        "gold": ("ok", "Purchasing-power hedge"),
        "silver": ("caution", "Mixed (hedge vs slowdown)"),
        "why": (
            "Higher fuel and input costs pinch consumers and airlines, while "
            "investors buy gold to protect purchasing power — unless central banks "
            "respond with aggressive rate hikes."
        ),
    },
    {
        "event": "War, geopolitical flare-up, or sudden tariffs",
        "stocks": ("risk", "Risk-off selloff"),
        "gold": ("ok", "Safe-haven bid"),
        "silver": ("caution", "Mixed (haven vs trade hit)"),
        "why": (
            "Uncertainty makes traders trim risky shares and park capital in gold "
            "and US Treasuries. Silver gets safe-haven interest, but trade tariffs "
            "can weigh on its industrial side."
        ),
    },
    {
        "event": "Strong GDP, upbeat earnings & AI / chip boom",
        "stocks": ("ok", "Risk-on rally"),
        "gold": ("caution", "Can pause / consolidate"),
        "silver": ("ok", "Industrial demand boost"),
        "why": (
            "Growing profits lift equities and boost Malaysia's semiconductor "
            "supply chain; silver benefits from electronics and solar manufacturing."
        ),
    },
    {
        "event": "Recession scare or banking / credit stress",
        "stocks": ("risk", "Earnings & credit risk"),
        "gold": ("ok", "Safe haven + rate-cut hopes"),
        "silver": ("caution", "Lags gold early on"),
        "why": (
            "Falling profits hurt stocks, whereas gold typically benefits from "
            "central-bank rate cuts and safety demand; industrial metals often "
            "dip first before recovering on stimulus."
        ),
    },
    {
        "event": "US Dollar strengthens sharply (higher USD/MYR)",
        "stocks": ("caution", "Trims US foreign revenue"),
        "gold": ("caution", "USD headwind / MYR cushion"),
        "silver": ("caution", "USD headwind / MYR cushion"),
        "why": (
            "A stronger USD makes dollar-priced metals costlier for global buyers, "
            "pressing USD/oz prices — but for Malaysians, a higher USD/MYR lifts "
            "or cushions the local RM/gram value of bullion and US shares."
        ),
    },
)


# ---------------------------------------------------------------------------
# Feed URLs & headline channel classifier
# ---------------------------------------------------------------------------

def google_topic_url(query: str, days: int = DEFAULT_WINDOW_DAYS) -> str:
    q = f"{query} when:{days}d"
    return (
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(q)
        + "&hl=en-US&gl=US&ceid=US:en"
    )


def bing_topic_url(query: str, days: int = DEFAULT_WINDOW_DAYS) -> str:
    return (
        "https://www.bing.com/news/search?q="
        + urllib.parse.quote(query)
        + "&format=RSS&setlang=en-US&cc=US"
    )


def yahoo_topic_url(symbol: str, days: int = DEFAULT_WINDOW_DAYS) -> str:
    return (
        "https://feeds.finance.yahoo.com/rss/2.0/headline?s="
        + urllib.parse.quote(symbol)
        + "&region=US&lang=en-US"
    )


def _normalize(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9&+%]+", " ", (text or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def is_topic_relevant(title: str, keywords: tuple[str, ...]) -> bool:
    hay = " " + _normalize(title) + " "
    for kw in keywords or ():
        norm_kw = _normalize(kw)
        if not norm_kw:
            continue
        if len(norm_kw) <= 3:
            if f" {norm_kw} " in hay:
                return True
        elif norm_kw in hay:
            return True
    return False


# Ordered keyword rules mapping a headline to an educational macro channel.
# Worded strictly as textbook mechanics ("Usual channel"), never a forecast.
_CHANNEL_RULES = (
    (
        ("rate cut", "rate cuts", "cuts rates", "lower rates", "dovish",
         "yields fall", "yields drop", "yields slip", "easing"),
        {
            "label": "Easing / lower yields",
            "tone": "ok",
            "stocks_tag": "Stocks: supportive",
            "metals_tag": "Metals: tailwind",
            "why": "Lower rate/yield expectations ease borrowing costs and reduce competition against non-yielding gold.",
        },
    ),
    (
        ("rate hike", "rate hikes", "hikes rates", "hawkish", "higher for longer",
         "yields rise", "yields climb", "yields surge", "yields jump"),
        {
            "label": "Tighter rates / higher yields",
            "tone": "caution",
            "stocks_tag": "Stocks: valuation pressure",
            "metals_tag": "Metals: yield headwind",
            "why": "Rising bond yields compete harder against zero-yield bullion and compress growth-stock multiples.",
        },
    ),
    (
        ("tariff", "tariffs", "trade war", "sanction", "sanctions", "war",
         "conflict", "missile", "strike", "middle east", "red sea", "geopolit",
         "safe haven", "safe-haven"),
        {
            "label": "Geopolitical / trade risk",
            "tone": "caution",
            "stocks_tag": "Stocks: caution / volatility",
            "metals_tag": "Gold: safe-haven bid",
            "why": "Policy and conflict shocks typically nudge capital toward safe-haven gold while raising equity volatility.",
        },
    ),
    (
        ("central bank", "central banks", "reserve", "reserves", "bullion",
         "gold demand", "etf inflow", "record high", "gold rises", "gold climbs",
         "gold surges", "silver surges", "silver climbs"),
        {
            "label": "Bullion & reserve flow",
            "tone": "ok",
            "stocks_tag": "Stocks: neutral",
            "metals_tag": "Metals: direct demand",
            "why": "Physical, ETF, and central-bank reserve purchases absorb bullion supply independently of daily stock swings.",
        },
    ),
    (
        ("crude", "brent", "wti", "opec", "oil prices", "oil surges", "oil jumps",
         "energy prices"),
        {
            "label": "Energy & inflation pulse",
            "tone": "caution",
            "stocks_tag": "Stocks: cost watch",
            "metals_tag": "Metals: inflation hedge",
            "why": "Energy swings feed headline inflation — supporting inflation hedges while testing transport and consumer margins.",
        },
    ),
    (
        ("cpi", "pce", "inflation", "stagflation", "consumer prices"),
        {
            "label": "Inflation print",
            "tone": "caution",
            "stocks_tag": "Stocks: rate-path sensitive",
            "metals_tag": "Metals: real-rate sensitive",
            "why": "Cooler inflation opens the door to rate cuts (helping both); hotter prints risk keeping policy tight.",
        },
    ),
    (
        ("recession", "slowdown", "layoffs", "jobless", "unemployment rises",
         "weak jobs", "contraction"),
        {
            "label": "Growth slowdown watch",
            "tone": "risk",
            "stocks_tag": "Stocks: earnings risk",
            "metals_tag": "Gold: haven · Silver: industrial lag",
            "why": "Growth scares pressure corporate earnings expectations while often boosting safe-haven gold and rate-cut odds.",
        },
    ),
    (
        ("earnings", "beats estimates", "guidance", "semiconductor", "semiconductors",
         "chips", "ai ", "rally", "record close"),
        {
            "label": "Earnings & tech cycle",
            "tone": "ok",
            "stocks_tag": "Stocks: growth driver",
            "metals_tag": "Silver: industrial link",
            "why": "Upbeat corporate profits and chip/AI capex lift equity appetite and electronics/solar silver usage.",
        },
    ),
)

_TOPIC_FALLBACK_CHANNEL = {
    "metals": {
        "label": "Precious metals market",
        "tone": "muted",
        "stocks_tag": "Stocks: macro context",
        "metals_tag": "Metals: direct watch",
        "why": "Watch real bond yields, USD direction, and physical/central-bank flows alongside spot bullion moves.",
    },
    "rates_fed": {
        "label": "Central-bank & yield watch",
        "tone": "muted",
        "stocks_tag": "Stocks: discount-rate driver",
        "metals_tag": "Metals: opportunity-cost driver",
        "why": "Policy rate expectations steer bond yields, affecting both stock valuations and non-yielding bullion.",
    },
    "inflation_economy": {
        "label": "Macro data release",
        "tone": "muted",
        "stocks_tag": "Stocks: growth/margin read",
        "metals_tag": "Metals: inflation/rate read",
        "why": "Markets weigh growth and inflation prints mainly by how they shift the central bank's next move.",
    },
    "geopolitics_energy": {
        "label": "Global risk & supply",
        "tone": "muted",
        "stocks_tag": "Stocks: headline risk",
        "metals_tag": "Gold: haven barometer",
        "why": "Trade, shipping, and geopolitical headlines mainly act through oil costs, tariffs, and safe-haven positioning.",
    },
    "stocks_tech": {
        "label": "Equity & sector pulse",
        "tone": "muted",
        "stocks_tag": "Stocks: risk appetite",
        "metals_tag": "Silver: industrial demand",
        "why": "Broad equity momentum sets global risk appetite and influences industrial demand for silver and copper.",
    },
}


def classify_headline_channel(title: str, topic_id: str = "metals") -> dict:
    """Attach a transparent, rule-based macro transmission note to a headline."""
    hay = " " + _normalize(title) + " "
    for needles, info in _CHANNEL_RULES:
        if any(n in hay for n in needles):
            return dict(info)
    return dict(_TOPIC_FALLBACK_CHANNEL.get(topic_id, _TOPIC_FALLBACK_CHANNEL["metals"]))


def select_topic_items(raw_items, topic: dict, *, days: int, limit: int,
                       now: datetime) -> list[dict]:
    """Filter parsed RSS entries to dated, recent, relevant, unique items."""
    since = now - timedelta(days=days)
    future_slack = now + timedelta(days=1)
    keywords = tuple(topic.get("keywords") or ())
    topic_id = str(topic.get("id") or "metals")
    seen = set()
    kept = []
    for item in raw_items or []:
        title = news.clean_title(item.get("title"), item.get("publisher"))
        if len(title) < 15:
            continue
        published = item.get("published")
        if not isinstance(published, datetime):
            continue
        if published < since or published > future_slack:
            continue
        if keywords and not is_topic_relevant(title, keywords):
            continue
        key = _normalize(title)
        if not key or key in seen:
            continue
        seen.add(key)
        link = item.get("link")
        safe_link = (
            link if isinstance(link, str) and link.startswith(("http://", "https://"))
            else None
        )
        kept.append({
            "title": title,
            "link": safe_link,
            "publisher": (item.get("publisher") or "News feed")[:80],
            "published_utc": published.isoformat(timespec="minutes"),
            "topic_id": topic_id,
            "topic_title": topic.get("title") or topic_id,
            "channel": classify_headline_channel(title, topic_id),
            "_published": published,
            "_norm_key": key,
        })
    kept.sort(key=lambda entry: entry["_published"], reverse=True)
    return kept[:max(1, limit * 2)]


def _fetch_one_topic(topic: dict, *, days: int, per_topic: int,
                     now: datetime, getter) -> dict:
    topic_id = str(topic["id"])
    query = str(topic["query"])
    y_sym = str(topic.get("yahoo_symbol") or "GC=F")
    candidates = (
        ("pulse_news:google", "Google News RSS", lambda: google_topic_url(query, days)),
        ("pulse_news:bing", "Bing News RSS", lambda: bing_topic_url(query, days)),
        ("pulse_news:yahoo", "Yahoo Finance RSS", lambda: yahoo_topic_url(y_sym, days)),
    )
    errors = []
    for breaker, label, build_url in candidates:
        if not sources.provider_available(breaker):
            errors.append(f"{label}: cooling down after repeated failures")
            continue
        try:
            body = getter(build_url(), timeout=FETCH_TIMEOUT,
                          connect_timeout=CONNECT_TIMEOUT)
        except Exception as exc:  # noqa: BLE001 — try next feed in cascade
            unreachable, limited = sources._classify(exc)
            sources.note_provider_failure(
                breaker, exc, unreachable=unreachable, rate_limited=limited
            )
            errors.append(f"{label}: {str(exc)[:140]}")
            continue
        raw = news.parse_feed(body)
        if not raw:
            sources.note_provider_failure(breaker, "empty or unparseable feed")
            errors.append(f"{label}: empty or unparseable feed")
            continue
        sources.note_provider_ok(breaker)
        selected = select_topic_items(
            raw, topic, days=days, limit=per_topic, now=now
        )
        if selected:
            return {
                "id": topic_id,
                "items": selected,
                "provider": label,
                "breaker": breaker,
                "errors": errors or None,
            }
        errors.append(
            f"{label}: {len(raw)} item(s), none inside {days}d matching topic keywords"
        )
    return {
        "id": topic_id,
        "items": [],
        "provider": None,
        "breaker": None,
        "errors": errors,
    }


def fetch_pulse_news(*, days: int = DEFAULT_WINDOW_DAYS,
                     per_topic: int = DEFAULT_PER_TOPIC,
                     now: datetime | None = None,
                     getter=None) -> dict:
    """Fetch recent macro, precious-metals, and stock-market RSS snippets."""
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(timezone.utc)
    getter = getter or sources._get
    try:
        days = max(1, min(int(days), 30))
    except (TypeError, ValueError):
        days = DEFAULT_WINDOW_DAYS
    try:
        per_topic = max(1, min(int(per_topic), 6))
    except (TypeError, ValueError):
        per_topic = DEFAULT_PER_TOPIC

    workers = max(1, min(3, len(TOPICS)))
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="pulse-news") as pool:
        results = list(pool.map(
            lambda t: _fetch_one_topic(
                t, days=days, per_topic=per_topic, now=moment, getter=getter
            ),
            TOPICS,
        ))

    by_id = {r["id"]: r for r in results}
    global_seen = set()
    topics_out = []
    all_highlights = []
    errors = {}
    providers = []
    breakers_used = []

    for meta in TOPICS:
        tid = meta["id"]
        res = by_id.get(tid) or {"items": [], "provider": None, "errors": []}
        deduped = []
        for entry in res.get("items") or []:
            norm_key = entry.get("_norm_key") or _normalize(entry.get("title") or "")
            if norm_key in global_seen:
                continue
            global_seen.add(norm_key)
            clean_entry = {
                k: v for k, v in entry.items()
                if not k.startswith("_")
            }
            clean_entry["_published"] = entry["_published"]
            deduped.append(clean_entry)
            if len(deduped) >= per_topic:
                break

        for item in deduped:
            all_highlights.append(dict(item))
            item.pop("_published", None)

        provider = res.get("provider")
        breaker = res.get("breaker")
        if deduped and provider and provider not in providers:
            providers.append(provider)
        if breaker and breaker not in breakers_used:
            breakers_used.append(breaker)
        if res.get("errors"):
            errors[tid] = "; ".join(res["errors"])

        topics_out.append({
            "id": tid,
            "title": meta["title"],
            "kicker": meta["kicker"],
            "guide": meta["guide"],
            "provider": provider if deduped else None,
            "items": deduped,
            "error": errors.get(tid),
        })

    all_highlights.sort(key=lambda item: item["_published"], reverse=True)
    highlights = []
    for item in all_highlights[:5]:
        item.pop("_published", None)
        highlights.append(item)

    with_items = sum(1 for t in topics_out if t["items"])
    total_headlines = sum(len(t["items"]) for t in topics_out)

    if with_items == len(TOPICS):
        status = "ok"
        message = (
            f"Loaded {total_headlines} recent headline(s) across all "
            f"{len(TOPICS)} macro & market streams ({days}-day window)."
        )
    elif with_items > 0:
        status = "partial"
        message = (
            f"Loaded {total_headlines} recent headline(s) across {with_items} of "
            f"{len(TOPICS)} streams; {len(TOPICS) - with_items} had no recent match "
            "or a feed error."
        )
    else:
        status = "unavailable"
        first_err = next(iter(errors.values()), "")
        message = (
            "Macro & market news feeds returned no usable headlines"
            + (f": {first_err.split(';')[0]}" if first_err else ".")
        )

    return {
        "status": status,
        "message": message,
        "window_days": days,
        "per_topic_limit": per_topic,
        "fetched_at_utc": moment.isoformat(timespec="minutes"),
        "topics": topics_out,
        "highlights": highlights,
        "errors": errors,
        "news_providers": breakers_used,
        "coverage": {
            "topics": len(TOPICS),
            "with_headlines": with_items,
            "headlines": total_headlines,
            "providers": providers,
        },
        "limitations": LIMITATIONS,
    }


# ---------------------------------------------------------------------------
# Pure macro & precious-metals view model (zero I/O)
# ---------------------------------------------------------------------------

def _finite(val) -> float | None:
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _latest_hist(hist) -> tuple[str | None, float | None]:
    for stamp, val in reversed(hist or []):
        num = _finite(val)
        if num is not None:
            return (str(stamp)[:10], num)
    return (None, None)


def _quotes(items) -> list[dict]:
    return [
        q for q in (items or [])
        if isinstance(q, dict) and _finite(q.get("close")) is not None
    ]


def _by_name(quotes, *needles) -> dict | None:
    for q in quotes:
        name = (q.get("name") or "").lower()
        if any(n in name for n in needles):
            return q
    return None


def _us_row(rows) -> dict | None:
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        code = str(r.get("code") or "").upper()
        name = str(r.get("name") or "").lower()
        if code in ("US", "USA") or "united states" in name:
            return r
    return None


def _fresh_myr_rate(fx_quotes, *, demo: bool, now: datetime) -> dict:
    """Return a validated USD/MYR conversion reference, or unavailable reason."""
    ref = {
        "available": False,
        "rate": None,
        "date": None,
        "source": "ECB reference via Frankfurter",
        "reason": None,
    }
    if demo:
        ref["reason"] = "MYR conversion is suppressed in DEMO mode (synthetic FX)."
        return ref
    myr_q = next(
        (q for q in (fx_quotes or [])
         if isinstance(q, dict) and str(q.get("name") or "").endswith("(MYR)")),
        None,
    )
    if not myr_q:
        ref["reason"] = "USD/MYR reference quote not loaded."
        return ref
    rate = _finite(myr_q.get("close"))
    raw_date = str(myr_q.get("date") or "")[:10]
    if rate is None or rate <= 0:
        ref["reason"] = "USD/MYR rate is invalid."
        return ref
    if myr_q.get("stale"):
        ref["reason"] = "USD/MYR quote is marked stale."
        return ref
    try:
        age_days = (now.date() - date.fromisoformat(raw_date)).days
    except ValueError:
        ref["reason"] = "USD/MYR quote date is unparseable."
        return ref
    if age_days < 0 or age_days > 5:
        ref["reason"] = f"USD/MYR reference date is {age_days} days old."
        return ref
    ref["available"] = True
    ref["rate"] = rate
    ref["date"] = raw_date
    return ref


def _ratio_series(num_spark, den_spark) -> list[float]:
    """Element-wise ratio over the trailing overlap of two sparkline lists."""
    a = [_finite(v) for v in (num_spark or [])]
    b = [_finite(v) for v in (den_spark or [])]
    a = [v for v in a if v is not None]
    b = [v for v in b if v is not None]
    n = min(len(a), len(b))
    if n < 2:
        return []
    out = []
    for av, bv in zip(a[-n:], b[-n:]):
        if bv > 0:
            out.append(round(av / bv, 4))
    return out


def _metal_myr_ok(quote: dict | None, myr_ref: dict, now: datetime) -> bool:
    if not quote or not myr_ref.get("available") or quote.get("stale"):
        return False
    raw_date = str(quote.get("date") or "")[:10]
    try:
        age = (now.date() - date.fromisoformat(raw_date)).days
    except ValueError:
        return False
    return 0 <= age <= 10


def _build_metals_spot(indices, commodities, drawdowns, myr_ref, *, now: datetime) -> dict:
    gold = _by_name(commodities, "gold")
    silver = _by_name(commodities, "silver")
    spx = _by_name(indices, "s&p 500", "s&p")

    dd_gold = None
    for item in ((drawdowns or {}).get("items") or []):
        if isinstance(item, dict) and item.get("symbol") == "xauusd":
            dd_gold = item
            break

    gold_usd = _finite((gold or {}).get("close"))
    silver_usd = _finite((silver or {}).get("close"))
    spx_pts = _finite((spx or {}).get("close"))
    fx_rate = _finite(myr_ref.get("rate"))

    gold_rm_g = (
        round(gold_usd * fx_rate / GRAMS_PER_TROY_OUNCE, 2)
        if gold_usd and fx_rate and _metal_myr_ok(gold, myr_ref, now)
        else None
    )
    silver_rm_g = (
        round(silver_usd * fx_rate / GRAMS_PER_TROY_OUNCE, 2)
        if silver_usd and fx_rate and _metal_myr_ok(silver, myr_ref, now)
        else None
    )
    silver_rm_100g = round(silver_rm_g * 100.0, 2) if silver_rm_g is not None else None

    # Gold / Silver ratio
    gs_ratio = (
        round(gold_usd / silver_usd, 2)
        if gold_usd and silver_usd and silver_usd > 0 else None
    )
    gs_series = _ratio_series(
        (gold or {}).get("spark"), (silver or {}).get("spark")
    )
    gs_chg_pct = None
    if len(gs_series) >= 2 and gs_series[0] > 0:
        gs_chg_pct = round((gs_series[-1] / gs_series[0] - 1.0) * 100.0, 2)

    if gs_ratio is None:
        gs_tone, gs_read = "muted", "Need both Gold and Silver quotes to compute the Gold/Silver ratio."
    elif gs_ratio > 80.0:
        gs_tone = "caution"
        gs_read = (
            f"1 oz of gold buys {gs_ratio:.1f} oz of silver (>80x historical high band). "
            "Safe-haven/central-bank gold demand is outpacing industrial silver — "
            "historically silver looks inexpensive vs gold, though industrial slowdowns can keep it wide."
        )
    elif gs_ratio < 55.0:
        gs_tone = "ok"
        gs_read = (
            f"1 oz of gold buys {gs_ratio:.1f} oz of silver (<55x). Silver has "
            "outperformed strongly, typical of broad industrial and commodity upswings."
        )
    else:
        gs_tone = "ok"
        gs_read = (
            f"1 oz of gold buys {gs_ratio:.1f} oz of silver — inside the 55x–80x "
            "middle historical band where neither metal is severely stretched vs the other."
        )

    # S&P 500 priced in Gold (ounces of gold per S&P 500 unit)
    spx_gold = (
        round(spx_pts / gold_usd, 3)
        if spx_pts and gold_usd and gold_usd > 0 else None
    )
    spx_gold_series = _ratio_series(
        (spx or {}).get("spark"), (gold or {}).get("spark")
    )
    spx_gold_window_pct = None
    if len(spx_gold_series) >= 2 and spx_gold_series[0] > 0:
        spx_gold_window_pct = round(
            (spx_gold_series[-1] / spx_gold_series[0] - 1.0) * 100.0, 2
        )

    if spx_gold is None:
        sg_tone, sg_read = "muted", "Need both S&P 500 and Gold quotes to price stocks in gold."
    elif spx_gold_window_pct is not None and spx_gold_window_pct > 2.0:
        sg_tone = "ok"
        sg_read = (
            f"The S&P 500 costs {spx_gold:.2f} oz of gold ({spx_gold_window_pct:+.1f}% "
            "over the recent sparkline window) — US stocks have been beating gold."
        )
    elif spx_gold_window_pct is not None and spx_gold_window_pct < -2.0:
        sg_tone = "caution"
        sg_read = (
            f"The S&P 500 costs {spx_gold:.2f} oz of gold ({spx_gold_window_pct:+.1f}% "
            "over the recent sparkline window) — gold has been outpacing US stocks."
        )
    else:
        sg_tone = "ok"
        sg_read = (
            f"The S&P 500 costs {spx_gold:.2f} oz of gold — stocks and bullion "
            "have moved at a comparable pace over the recent window."
        )

    return {
        "gold": {
            "available": gold_usd is not None,
            "usd_oz": gold_usd,
            "chg": _finite((gold or {}).get("chg")),
            "chg_pct": _finite((gold or {}).get("chg_pct")),
            "date": (gold or {}).get("date"),
            "source": (gold or {}).get("source"),
            "stale": bool((gold or {}).get("stale")),
            "spark": (gold or {}).get("spark") or [],
            "rm_per_gram": gold_rm_g,
            "close_drawdown_pct": _finite((dd_gold or {}).get("close_drawdown_pct")),
            "close_peak": _finite((dd_gold or {}).get("close_peak")),
            "close_peak_date": (dd_gold or {}).get("close_peak_date"),
        },
        "silver": {
            "available": silver_usd is not None,
            "usd_oz": silver_usd,
            "chg": _finite((silver or {}).get("chg")),
            "chg_pct": _finite((silver or {}).get("chg_pct")),
            "date": (silver or {}).get("date"),
            "source": (silver or {}).get("source"),
            "stale": bool((silver or {}).get("stale")),
            "spark": (silver or {}).get("spark") or [],
            "rm_per_gram": silver_rm_g,
            "rm_per_100g": silver_rm_100g,
        },
        "gold_silver_ratio": {
            "value": gs_ratio,
            "window_chg_pct": gs_chg_pct,
            "series": gs_series,
            "tone": gs_tone,
            "read": gs_read,
        },
        "spx_gold_ratio": {
            "value": spx_gold,
            "window_chg_pct": spx_gold_window_pct,
            "series": spx_gold_series,
            "tone": sg_tone,
            "read": sg_read,
        },
        "myr_reference": myr_ref,
        "myr_note": (
            "Indicative spot conversion (USD/troy oz × USD/MYR ÷ 31.1035 g); "
            "excludes bullion dealer spreads, minting premiums, SST, and jewellery workmanship."
            if myr_ref.get("available")
            else (myr_ref.get("reason") or "Fresh USD/MYR reference unavailable.")
        ),
    }


def _scorecard_from_signals(asset_id: str, title: str, subtitle: str,
                            signals: list[dict]) -> dict:
    tw = sum(1 for s in signals if s["bias"] == "tailwind")
    mx = sum(1 for s in signals if s["bias"] == "mixed")
    hw = sum(1 for s in signals if s["bias"] == "headwind")
    ms = sum(1 for s in signals if s["bias"] == "missing")
    avail = len(signals) - ms
    expected = len(signals)

    if avail < 3:
        posture = "Awaiting data"
        tone = "muted"
        summary_text = (
            f"Only {avail} of {expected} live macro signals are loaded right now — "
            "not enough coverage to summarize the backdrop."
        )
    elif tw >= hw + 2:
        posture = "Supportive Backdrop"
        tone = "ok"
        summary_text = (
            f"{tw} tailwind(s) vs {hw} headwind(s) ({mx} neutral/mixed) across "
            f"{avail} loaded macro channels. Favourable macro wind, not a price guarantee."
        )
    elif hw >= tw + 2:
        posture = "Headwind-Heavy"
        tone = "risk"
        summary_text = (
            f"{hw} headwind(s) vs {tw} tailwind(s) ({mx} neutral/mixed) across "
            f"{avail} loaded macro channels. Macro gravity is pushing against rallies."
        )
    else:
        posture = "Mixed / Tug-of-War"
        tone = "caution"
        summary_text = (
            f"{tw} tailwind(s), {mx} mixed, and {hw} headwind(s) across {avail} "
            "loaded macro channels — opposing forces are pulling at the same time."
        )

    return {
        "id": asset_id,
        "title": title,
        "subtitle": subtitle,
        "posture": posture,
        "tone": tone,
        "summary": summary_text,
        "counts": {
            "tailwind": tw,
            "mixed": mx,
            "headwind": hw,
            "missing": ms,
            "available": avail,
            "expected": expected,
        },
        "signals": signals,
    }


def build_pulse(sections: dict | None, *, demo: bool = False,
                now: datetime | None = None) -> dict:
    """Build the complete Market Pulse view model from cached board data."""
    sections = sections or {}
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(timezone.utc)

    indices = _quotes(sections.get("indices"))
    commodities = _quotes(sections.get("commodities"))
    fx = _quotes(sections.get("fx"))
    cpi_rows = sections.get("cpi") or []
    gdp_rows = [r for r in (sections.get("gdp") or [])
                if isinstance(r, dict) and _finite(r.get("value")) is not None]
    policy = sections.get("policy_series") or {}

    curve_date, curve = _latest_hist(sections.get("curve"))
    be_date, be = _latest_hist(sections.get("breakeven"))
    real_date, real_tips = _latest_hist(sections.get("real_yield"))
    fed_date, fed = _latest_hist(policy.get("DFF"))
    ecb_date, ecb = _latest_hist(policy.get("ECBDFR"))

    myr_ref = _fresh_myr_rate(sections.get("fx"), demo=demo, now=moment)
    metals_spot = _build_metals_spot(
        indices, commodities, sections.get("drawdowns"), myr_ref, now=moment
    )

    gold = _by_name(commodities, "gold")
    silver = _by_name(commodities, "silver")
    copper = _by_name(commodities, "copper")
    oil = _by_name(commodities, "brent", "wti", "crude")
    us_cpi = _us_row(cpi_rows)
    us_cpi_val = _finite((us_cpi or {}).get("value"))

    drivers = []
    metals_signals = []
    stocks_signals = []

    # 1. Real Interest Rates
    real_val = real_tips if real_tips is not None else (
        (fed - be) if (fed is not None and be is not None) else None
    )
    real_src = (
        f"10Y TIPS DFII10 ({real_date})" if real_tips is not None
        else (f"Fed funds − 10Y breakeven proxy ({fed_date or be_date})"
              if real_val is not None else "awaiting FRED")
    )
    if real_val is None:
        m_real = ("missing", "Real yield not loaded.")
        s_real = ("missing", "Real yield not loaded.")
        d_tone, d_read = "muted", "—"
        s_eff = "Awaiting 10Y real yield or Fed funds + breakeven series."
        m_eff = "Awaiting 10Y real yield (historically gold's #1 macro driver)."
    elif real_val < 0:
        m_real = ("tailwind", f"Negative real yield ({real_val:+.2f}%) — classic bullion tailwind.")
        s_real = ("mixed", f"Negative real yield ({real_val:+.2f}%) — easy rates, watch inflation.")
        d_tone, d_read = "ok", f"{real_val:+.2f}%"
        s_eff = "Easy inflation-adjusted rates support stock multiples unless inflation re-accelerates."
        m_eff = "Bonds pay less than inflation — holding zero-yield gold & silver carries no real interest penalty."
    elif real_val < 1.5:
        m_real = ("mixed", f"Modest positive real yield ({real_val:+.2f}%) — mild bond competition.")
        s_real = ("tailwind", f"Moderate real yield ({real_val:+.2f}%) — manageable discount rate.")
        d_tone, d_read = "ok", f"{real_val:+.2f}%"
        s_eff = "Borrowing and valuation discount rates sit in a workable range for profitable companies."
        m_eff = "Positive real yield is a mild headwind, though central-bank buying or a softer USD often offsets it."
    else:
        m_real = ("headwind", f"High real yield ({real_val:+.2f}%) — strong bond competition.")
        s_real = ("headwind", f"Restrictive real yield ({real_val:+.2f}%) — weighs on high-P/E valuations.")
        d_tone, d_read = "caution", f"{real_val:+.2f}%"
        s_eff = "High inflation-adjusted bond yields pull capital toward safe fixed income and compress pricey tech/growth multiples."
        m_eff = "Safe Treasury bonds pay a solid return *above* inflation, creating textbook competition against zero-yield bullion."

    metals_signals.append({"label": "Real interest rates", "bias": m_real[0], "detail": m_real[1]})
    stocks_signals.append({"label": "Real interest rates", "bias": s_real[0], "detail": s_real[1]})
    drivers.append({
        "id": "real_rates",
        "kicker": "Force 1 · Opportunity cost",
        "title": "Real Interest Rates (After Inflation)",
        "reading": d_read,
        "meta": real_src,
        "tone": d_tone,
        "what_it_is": (
            "What government bonds pay after subtracting expected inflation. "
            "Because gold and silver pay 0% interest, this is the single most "
            "watched yardstick for precious metals and growth-stock valuations."
        ),
        "stocks_effect": s_eff,
        "metals_effect": m_eff,
    })

    # 2. Inflation & Crude Oil Pulse
    oil_chg = _finite((oil or {}).get("chg_pct"))
    oil_name = ((oil or {}).get("name") or "Crude oil").split("—")[0].strip()
    if us_cpi_val is None and be is None:
        m_inf = ("missing", "Inflation & breakeven not loaded.")
        s_inf = ("missing", "Inflation & breakeven not loaded.")
        inf_tone, inf_read = "muted", "—"
        inf_meta = "awaiting CPI / breakeven"
        s_inf_eff = "Awaiting US CPI and 10Y breakeven inflation series."
        m_inf_eff = "Awaiting US CPI and 10Y breakeven inflation series."
    else:
        anchor = be if be is not None else us_cpi_val
        oil_hot = oil_chg is not None and oil_chg >= 1.5
        hot = (us_cpi_val is not None and us_cpi_val >= 3.5) or (be is not None and be >= 2.8)
        warm = (us_cpi_val is not None and us_cpi_val >= 2.8) or (be is not None and be >= 2.4) or oil_hot
        bits = []
        if be is not None:
            bits.append(f"10Y breakeven {be:.2f}%")
        if us_cpi_val is not None:
            bits.append(f"US CPI {us_cpi_val:+.1f}% ({(us_cpi or {}).get('year') or '?'})")
        if oil_chg is not None:
            bits.append(f"{oil_name} {oil_chg:+.1f}%")
        inf_meta = " · ".join(bits)
        inf_read = f"{anchor:.2f}%" if be is not None else f"{us_cpi_val:+.1f}%"

        if hot:
            m_inf = ("tailwind", f"Elevated inflation ({inf_meta}) stokes hedge demand.")
            s_inf = ("headwind", f"Hot inflation ({inf_meta}) squeezes costs & rate-cut hopes.")
            inf_tone = "caution"
            s_inf_eff = "Sticky price pressure pinches consumer wallets, raises input costs, and makes rate cuts harder."
            m_inf_eff = "Investors often turn to gold & silver to defend purchasing power when inflation stays stubbornly above 2%."
        elif warm:
            m_inf = ("tailwind", f"Firm inflation/energy ({inf_meta}) keeps hedge interest alive.")
            s_inf = ("mixed", f"Warm inflation/oil ({inf_meta}) — manageable unless energy spikes further.")
            inf_tone = "caution"
            s_inf_eff = "Manageable for companies with pricing power, though rising oil/transport costs bear watching."
            m_inf_eff = "Steady store-of-value support for bullion without forcing panic central-bank rate hikes."
        else:
            m_inf = ("mixed", f"Anchored ~2% inflation ({inf_meta}) — calm price backdrop.")
            s_inf = ("tailwind", f"Goldilocks ~2% inflation ({inf_meta}) supports margins & Fed flexibility.")
            inf_tone = "ok"
            s_inf_eff = "Near-target inflation gives central banks room to cut if growth cools — ideal for equities."
            m_inf_eff = "Less urgent inflation-hedge panic, but low inflation also lets central banks lower interest rates."

    metals_signals.append({"label": "Inflation & energy", "bias": m_inf[0], "detail": m_inf[1]})
    stocks_signals.append({"label": "Inflation & energy", "bias": s_inf[0], "detail": s_inf[1]})
    drivers.append({
        "id": "inflation_oil",
        "kicker": "Force 2 · Purchasing power & fuel",
        "title": "Inflation Expectations & Energy Costs",
        "reading": inf_read,
        "meta": inf_meta,
        "tone": inf_tone,
        "what_it_is": (
            "How fast everyday prices and crude oil are rising. Mild ~2% inflation "
            "helps companies grow steadily; sudden oil or inflation spikes act like "
            "a tax on shoppers and businesses."
        ),
        "stocks_effect": s_inf_eff,
        "metals_effect": m_inf_eff,
    })

    # 3. Yield Curve & Economic Growth Cycle
    neg_gdp = [r for r in gdp_rows if float(r["value"]) < 0]
    if curve is None and not gdp_rows:
        m_cyc = ("missing", "Yield curve & GDP not loaded.")
        s_cyc = ("missing", "Yield curve & GDP not loaded.")
        cyc_tone, cyc_read, cyc_meta = "muted", "—", "awaiting T10Y2Y / World Bank"
        s_cyc_eff = "Awaiting US 10Y–2Y spread and World Bank GDP data."
        m_cyc_eff = "Awaiting US 10Y–2Y spread and World Bank GDP data."
    else:
        meta_bits = []
        if curve is not None:
            meta_bits.append(f"10Y–2Y {curve:+.2f}% ({curve_date})")
        if gdp_rows:
            meta_bits.append(f"{len(neg_gdp)}/{len(gdp_rows)} economies contracting")
        cyc_meta = " · ".join(meta_bits)
        cyc_read = f"{curve:+.2f}%" if curve is not None else f"{len(neg_gdp)} contracting"

        inverted = curve is not None and curve < 0
        slow_world = len(neg_gdp) >= 2
        flat_curve = curve is not None and 0 <= curve < 0.30

        if inverted or slow_world:
            m_cyc = ("tailwind", f"Late-cycle / slowdown signal ({cyc_meta}) backs safe-haven gold.")
            s_cyc = ("headwind", f"Inverted curve or contracting GDP ({cyc_meta}) warns of slower earnings.")
            cyc_tone = "risk"
            s_cyc_eff = "An inverted curve or shrinking major economies historically precedes tighter credit and tougher earnings."
            m_cyc_eff = "Slowdown warnings tend to boost safe-haven gold and expectations for future rate cuts (industrial silver may lag gold)."
        elif flat_curve:
            m_cyc = ("mixed", f"Flat yield curve ({cyc_meta}) — balanced cycle read.")
            s_cyc = ("mixed", f"Flat yield curve ({cyc_meta}) — growth positive but cushion is thin.")
            cyc_tone = "caution"
            s_cyc_eff = "Expansion is intact, though a flat curve leaves less margin for negative economic surprises."
            m_cyc_eff = "Neutral for gold; steady industrial activity continues to support silver fabrication demand."
        else:
            m_cyc = ("mixed", f"Positive curve & expanding GDP ({cyc_meta}) support industrial silver.")
            s_cyc = ("tailwind", f"Positive curve & expanding GDP ({cyc_meta}) favour corporate profits.")
            cyc_tone = "ok"
            s_cyc_eff = "Normal upward-sloping bond curve alongside positive global growth is constructive for stocks."
            m_cyc_eff = "Lower immediate recession fear for gold, while economic expansion helps industrial silver demand."

    metals_signals.append({"label": "Yield curve & growth", "bias": m_cyc[0], "detail": m_cyc[1]})
    stocks_signals.append({"label": "Yield curve & growth", "bias": s_cyc[0], "detail": s_cyc[1]})
    drivers.append({
        "id": "cycle_curve",
        "kicker": "Force 3 · Recession barometer",
        "title": "Yield Curve & Global Growth Cycle",
        "reading": cyc_read,
        "meta": cyc_meta,
        "tone": cyc_tone,
        "what_it_is": (
            "Normally 10-year bonds pay more than 2-year bonds. When that flips "
            "negative ('inverts'), bond traders expect a slowdown and eventual "
            "central-bank rate cuts."
        ),
        "stocks_effect": s_cyc_eff,
        "metals_effect": m_cyc_eff,
    })

    # 4. Global Risk Appetite: Equity Breadth + Copper vs Gold
    up_idx = sum(1 for q in indices if (_finite(q.get("chg")) or 0) > 0)
    down_idx = sum(1 for q in indices if (_finite(q.get("chg")) or 0) < 0)
    pop_idx = len(indices)
    cu_chg = _finite((copper or {}).get("chg_pct"))
    au_chg = _finite((gold or {}).get("chg_pct"))

    if not pop_idx:
        m_risk = ("missing", "World index quotes not loaded.")
        s_risk = ("missing", "World index quotes not loaded.")
        r_tone, r_read, r_meta = "muted", "—", "awaiting index quotes"
        s_risk_eff = "Awaiting global equity index quotes."
        m_risk_eff = "Awaiting global equity and commodity quotes."
    else:
        breadth = up_idx / pop_idx
        extra_bits = [f"{up_idx} up / {down_idx} down"]
        if cu_chg is not None:
            extra_bits.append(f"Copper {cu_chg:+.1f}%")
        if au_chg is not None:
            extra_bits.append(f"Gold {au_chg:+.1f}%")
        r_meta = " · ".join(extra_bits)
        r_read = f"{up_idx}/{pop_idx} indices up"

        if breadth >= 0.6:
            r_tone = "ok"
            s_risk = ("tailwind", f"Risk-on breadth ({up_idx}/{pop_idx} global indices advancing).")
            m_risk = (
                "mixed",
                f"Risk-on tape ({up_idx}/{pop_idx} indices up) — fast money favours stocks, industrial tone aids silver.",
            )
            s_risk_eff = "Most major US, European, and Asian stock markets are advancing together — healthy risk appetite."
            m_risk_eff = "Calm 'risk-on' sessions reduce urgent safe-haven buying in gold, while industrial optimism helps silver & copper."
        elif breadth < 0.4:
            r_tone = "risk"
            s_risk = ("headwind", f"Risk-off breadth (only {up_idx}/{pop_idx} global indices up).")
            m_risk = ("tailwind", f"Risk-off equities ({down_idx}/{pop_idx} down) typically spur safe-haven gold interest.")
            s_risk_eff = "Broad selling across world indices signals defensive positioning — avoid chasing stretched setups."
            m_risk_eff = "Equity pullbacks and fear spikes are the classic environment where gold acts as portfolio insurance."
        else:
            r_tone = "caution"
            s_risk = ("mixed", f"Split global tape ({up_idx}/{pop_idx} indices up).")
            m_risk = ("mixed", f"Split global tape ({up_idx}/{pop_idx} indices up) — selective positioning.")
            s_risk_eff = "Regional markets are diverging rather than moving in one global risk-on or risk-off wave."
            m_risk_eff = "Neither panic haven buying nor a euphoric equity rotation away from bullion."

    metals_signals.append({"label": "Global risk mood", "bias": m_risk[0], "detail": m_risk[1]})
    stocks_signals.append({"label": "Global risk mood", "bias": s_risk[0], "detail": s_risk[1]})
    drivers.append({
        "id": "risk_appetite",
        "kicker": "Force 4 · Greed vs. safety",
        "title": "Global Risk Appetite & 'Dr. Copper vs. Gold'",
        "reading": r_read,
        "meta": r_meta,
        "tone": r_tone,
        "what_it_is": (
            "Measures whether global investors are buying growth assets (world "
            "stocks + industrial copper) or hiding in defensive shelters (gold "
            "and government bonds)."
        ),
        "stocks_effect": s_risk_eff,
        "metals_effect": m_risk_eff,
    })

    # 5. US Dollar & Malaysian Ringgit Lens
    if not fx:
        m_fx = ("missing", "FX crosses not loaded.")
        s_fx = ("missing", "FX crosses not loaded.")
        fx_tone, fx_read, fx_meta = "muted", "—", "awaiting ECB FX"
        s_fx_eff = "Awaiting ECB foreign-exchange reference rates."
        m_fx_eff = "Awaiting ECB foreign-exchange reference rates."
    else:
        usd_up = sum(1 for q in fx if (_finite(q.get("chg")) or 0) > 0)
        share_up = usd_up / len(fx)
        myr_q = next((q for q in fx if str(q.get("name") or "").endswith("(MYR)")), None)
        myr_val = _finite((myr_q or {}).get("close"))
        myr_pct = _finite((myr_q or {}).get("chg_pct"))
        myr_bit = (
            f"USD/MYR {myr_val:.4f}" + (f" ({myr_pct:+.2f}%)" if myr_pct is not None else "")
            if myr_val is not None else "USD/MYR unavailable"
        )
        fx_meta = f"{usd_up}/{len(fx)} USD crosses rising · {myr_bit}"

        if share_up > 0.62:
            fx_tone = "caution"
            fx_read = "USD firmer"
            m_fx = ("headwind", f"Firmer USD ({usd_up}/{len(fx)} crosses up) pressures USD/oz metals (MYR cushions local price).")
            s_fx = ("mixed", f"Firmer USD ({usd_up}/{len(fx)} crosses up) trims US overseas earnings; lifts RM value of US shares.")
            s_fx_eff = "A rising dollar tightens global liquidity and trims US multinationals' foreign sales, but raises the RM value of US holdings."
            m_fx_eff = "Global USD bullion faces a currency headwind — yet if USD/MYR rises too, your local RM/gram gold & silver price is cushioned!"
        elif share_up < 0.38:
            fx_tone = "ok"
            fx_read = "USD softer"
            m_fx = ("tailwind", f"Softer USD ({usd_up}/{len(fx)} crosses up) makes dollar-priced metals cheaper globally.")
            s_fx = ("tailwind", f"Softer USD ({usd_up}/{len(fx)} crosses up) eases global financial conditions.")
            s_fx_eff = "A gentler US dollar boosts US multinationals' international profits and eases pressure on emerging markets like Malaysia."
            m_fx_eff = "Cheaper dollars let European and Asian buyers bid up USD/oz gold and silver more easily (though a stronger Ringgit trims some RM upside)."
        else:
            fx_tone = "ok"
            fx_read = "USD mixed"
            m_fx = ("mixed", f"Balanced USD ({usd_up}/{len(fx)} crosses up · {myr_bit}).")
            s_fx = ("tailwind", f"Calm FX backdrop ({usd_up}/{len(fx)} crosses up · {myr_bit}).")
            s_fx_eff = "Steady currency markets let stocks trade on earnings and rates rather than FX shocks."
            m_fx_eff = "No strong dollar headwind or tailwind; bullion trades mainly on bond yields and physical demand."

    metals_signals.append({"label": "US dollar & MYR lens", "bias": m_fx[0], "detail": m_fx[1]})
    stocks_signals.append({"label": "US dollar & MYR lens", "bias": s_fx[0], "detail": s_fx[1]})
    drivers.append({
        "id": "usd_myr",
        "kicker": "Force 5 · Currency translation",
        "title": "US Dollar Strength & Malaysian Ringgit Shield",
        "reading": fx_read,
        "meta": fx_meta,
        "tone": fx_tone,
        "what_it_is": (
            "Gold, silver, and US shares are priced globally in US dollars. "
            "Currency moves explain why USD spot prices and Malaysian Ringgit "
            "(RM) prices do not always move identically."
        ),
        "stocks_effect": s_fx_eff,
        "metals_effect": m_fx_eff,
    })

    # 6. Precious Metals Relative Value & Peak Distance
    gs_val = metals_spot["gold_silver_ratio"]["value"]
    gold_dd = metals_spot["gold"]["close_drawdown_pct"]
    if gs_val is None and gold_dd is None:
        rv_tone, rv_read, rv_meta = "muted", "—", "awaiting Gold / Silver quotes"
        s_rv_eff = "Awaiting cross-asset metal ratios."
        m_rv_eff = "Awaiting Gold and Silver quotes."
    else:
        rv_read = f"{gs_val:.1f}x Au/Ag" if gs_val is not None else f"{gold_dd:+.1f}% vs peak"
        rv_bits = []
        if gs_val is not None:
            rv_bits.append(f"Gold/Silver {gs_val:.1f}x")
        if gold_dd is not None:
            rv_bits.append(f"Gold {gold_dd:+.2f}% vs closing high")
        if metals_spot["spx_gold_ratio"]["value"] is not None:
            rv_bits.append(f"S&P/Gold {metals_spot['spx_gold_ratio']['value']:.2f} oz")
        rv_meta = " · ".join(rv_bits)
        rv_tone = "caution" if (gs_val is not None and gs_val > 80) else "ok"
        s_rv_eff = metals_spot["spx_gold_ratio"]["read"]
        m_rv_eff = metals_spot["gold_silver_ratio"]["read"]

    drivers.append({
        "id": "relative_value",
        "kicker": "Force 6 · Cross-asset yardsticks",
        "title": "Gold/Silver Ratio & Stocks Priced in Gold",
        "reading": rv_read,
        "meta": rv_meta,
        "tone": rv_tone,
        "what_it_is": (
            "Comparing assets to each other strips out paper-currency noise: "
            "how many ounces of silver equal one ounce of gold, and how many "
            "ounces of gold buy the S&P 500."
        ),
        "stocks_effect": s_rv_eff,
        "metals_effect": m_rv_eff,
    })

    metals_backdrop = _scorecard_from_signals(
        "metals",
        "Precious Metals Backdrop",
        "Gold & Silver · live macro balance",
        metals_signals,
    )
    stocks_backdrop = _scorecard_from_signals(
        "stocks",
        "Stock Market Backdrop",
        "US & Global Equities · live macro balance",
        stocks_signals,
    )

    raw_news = sections.get("pulse_news")
    if not isinstance(raw_news, dict):
        news_block = {
            "status": "waiting",
            "message": "Waiting for the background world & market news refresh.",
            "window_days": DEFAULT_WINDOW_DAYS,
            "topics": [
                {"id": t["id"], "title": t["title"], "kicker": t["kicker"],
                 "guide": t["guide"], "provider": None, "items": [], "error": None}
                for t in TOPICS
            ],
            "highlights": [],
            "errors": {},
            "coverage": {"topics": len(TOPICS), "with_headlines": 0,
                         "headlines": 0, "providers": []},
            "limitations": LIMITATIONS,
        }
    else:
        news_block = raw_news

    return {
        "status": "ok",
        "generated_at_utc": moment.isoformat(timespec="seconds"),
        "demo": bool(demo),
        "backdrops": {
            "metals": metals_backdrop,
            "stocks": stocks_backdrop,
        },
        "metals_spot": metals_spot,
        "drivers": drivers,
        "news": news_block,
        "cheatsheet": list(CHEATSHEET),
        "disclaimer": DISCLAIMER,
    }
