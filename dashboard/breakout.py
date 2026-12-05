"""Gold breakout confirmation checklist: three rule gates, computed from cached data.

Pure calculations over series the dashboard already loads (gold daily closes,
FRED 10Y TIPS and broad USD index, the Pulse metals backdrop). No network I/O.

Rules
  A  Macro gate        composite score >= +35
  B  Rate / FX tailwind 10Y TIPS 20-session slope < 0  OR  USD downtrend
                        (broad USD index 20-session slope < 0; DXY proxy)
  C  Technical trigger  3 consecutive daily closes >= consolidation ceiling * 1.015

Not a forecast, trade signal, or order recommendation.
"""
from datetime import date, datetime, timezone
import math

TITLE = "Breakout Confirmation Checklist"
RULE_A_MIN_SCORE = 35.0
SLOPE_WINDOW = 20            # sessions for the 20-session slope (Rule B)
CONFIRM_CLOSES = 3           # consecutive closes needed (Rule C)
CEILING_LOOKBACK = 20        # sessions that define the consolidation range
BREAK_BUFFER_PCT = 1.5       # close must sit this far above the ceiling
MIN_COMPOSITE_SIGNALS = 3    # fewer loaded macro channels than this = no score

DISCLAIMER = (
    "Rule-based checklist computed from cached public data. It is not a forecast, "
    "trade signal, or order recommendation. The composite is a dashboard proxy from "
    "the Pulse metals signals; the USD leg uses a broad trade-weighted index as a "
    "stand-in for DXY, which is not on FRED."
)


def _finite(val) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError, OverflowError):
        return None
    return f if math.isfinite(f) else None


def clean_series(rows) -> list[tuple[str, float]]:
    """Return sorted `(YYYY-MM-DD, value)` pairs, dropping blanks and bad dates."""
    by_day: dict[str, float] = {}
    for row in rows or []:
        try:
            day = str(row[0])[:10]
            date.fromisoformat(day)
        except (TypeError, ValueError, IndexError):
            continue
        value = _finite(row[1]) if len(row) > 1 else None
        if value is not None:
            by_day[day] = value
    return sorted(by_day.items())


def slope_per_session(values) -> float | None:
    """Ordinary least-squares slope of `values` against session index."""
    n = len(values)
    if n < 2:
        return None
    mean_x = (n - 1) / 2.0
    mean_y = sum(values) / n
    den = sum((i - mean_x) ** 2 for i in range(n))
    num = sum((i - mean_x) * (y - mean_y) for i, y in enumerate(values))
    return num / den


def _window_slope(series) -> dict:
    window = series[-SLOPE_WINDOW:]
    if len(window) < SLOPE_WINDOW:
        return {"slope": None, "as_of": None, "last": None, "points": len(window)}
    values = [v for _d, v in window]
    return {
        "slope": slope_per_session(values),
        "as_of": window[-1][0],
        "last": values[-1],
        "points": len(window),
    }


def composite_from_backdrop(backdrop) -> dict:
    """Net macro score on -100..+100: (tailwinds - headwinds) / loaded channels x 100."""
    counts = (backdrop or {}).get("counts") if isinstance(backdrop, dict) else None
    counts = counts if isinstance(counts, dict) else {}

    def _n(key):
        try:
            return int(counts.get(key) or 0)
        except (TypeError, ValueError):
            return 0

    tw, hw, mx = _n("tailwind"), _n("headwind"), _n("mixed")
    avail = _n("available")
    score = None
    if avail >= MIN_COMPOSITE_SIGNALS:
        score = round((tw - hw) / avail * 100.0, 2)
    return {
        "score": score,
        "tailwind": tw,
        "headwind": hw,
        "mixed": mx,
        "available": avail,
        "expected": _n("expected"),
        "method": "(tailwinds − headwinds) ÷ loaded macro channels × 100",
    }


def rule_a(composite: dict) -> dict:
    score = composite.get("score")
    if score is None:
        status = "unavailable"
        detail = "Not enough macro channels loaded to score the backdrop."
    elif score >= RULE_A_MIN_SCORE:
        status = "pass"
        detail = f"Composite {score:+.2f} is at or above +{RULE_A_MIN_SCORE:.0f}."
    else:
        status = "fail"
        gap = RULE_A_MIN_SCORE - score
        detail = (f"Composite {score:+.2f} needs a +{gap:.2f}-point swing "
                  f"to reach +{RULE_A_MIN_SCORE:.0f}.")
    return {
        "id": "A",
        "title": "Macro Gate",
        "requirement": f"Composite score ≥ +{RULE_A_MIN_SCORE:.0f}",
        "status": status,
        "value": score,
        "detail": detail,
    }


def rule_b(tips_series, usd_series) -> dict:
    tips = _window_slope(tips_series)
    usd = _window_slope(usd_series)
    tips_ok = None if tips["slope"] is None else tips["slope"] < 0
    usd_ok = None if usd["slope"] is None else usd["slope"] < 0
    if tips_ok or usd_ok:
        status = "pass"
    elif tips_ok is not None and usd_ok is not None:
        status = "fail"
    else:
        # Not enough history on a leg that could still pass: cannot call it failed.
        status = "unavailable"

    def _leg_text(label, leg, ok, unit):
        if leg["slope"] is None:
            return f"{label}: not enough history ({leg['points']}/{SLOPE_WINDOW} sessions)."
        word = "falling" if ok else "not falling"
        return f"{label}: {leg['slope']:+.4f}{unit}/session, {word}."

    detail = " ".join([
        _leg_text("10Y TIPS 20D slope", tips, tips_ok, " pp"),
        _leg_text("USD (DXY proxy) 20D slope", usd, usd_ok, " pts"),
    ])
    return {
        "id": "B",
        "title": "Rate / FX Tailwind",
        "requirement": "10Y TIPS 20D slope < 0 OR USD downtrend",
        "status": status,
        "value": {
            "tips_real_yield": tips["last"],
            "tips_slope_20d": tips["slope"],
            "tips_as_of": tips["as_of"],
            "tips_falling": tips_ok,
            "usd_index": usd["last"],
            "usd_slope_20d": usd["slope"],
            "usd_as_of": usd["as_of"],
            "usd_downtrend": usd_ok,
        },
        "detail": detail,
    }


def consolidation(closes) -> dict | None:
    """Ceiling and floor from the range before the most recent confirmation closes."""
    need = CEILING_LOOKBACK + CONFIRM_CLOSES
    if len(closes) < need:
        return None
    window = closes[-need:-CONFIRM_CLOSES]
    ceiling_day, ceiling = max(window, key=lambda item: item[1])
    floor_day, floor = min(window, key=lambda item: item[1])
    return {
        "ceiling": ceiling,
        "ceiling_date": ceiling_day,
        "floor": floor,
        "floor_date": floor_day,
        "trigger": ceiling * (1.0 + BREAK_BUFFER_PCT / 100.0),
    }


def rule_c(closes) -> dict:
    zone = consolidation(closes)
    if zone is None:
        return {
            "id": "C",
            "title": "Technical Trigger",
            "requirement": (f"{CONFIRM_CLOSES} daily closes ≥ consolidation ceiling "
                            f"+{BREAK_BUFFER_PCT:.1f}%"),
            "status": "unavailable",
            "value": None,
            "detail": (f"Need {CEILING_LOOKBACK + CONFIRM_CLOSES} daily closes; "
                       f"have {len(closes)}."),
        }
    trigger = zone["trigger"]
    last = [v for _d, v in closes[-CONFIRM_CLOSES:]]
    streak = 0
    for _d, v in reversed(closes):
        if v >= trigger:
            streak += 1
        else:
            break
    passed = streak >= CONFIRM_CLOSES
    closes_txt = ", ".join(f"{v:,.2f}" for v in last)
    return {
        "id": "C",
        "title": "Technical Trigger",
        "requirement": (f"{CONFIRM_CLOSES} daily closes ≥ consolidation ceiling "
                        f"+{BREAK_BUFFER_PCT:.1f}%"),
        "status": "pass" if passed else "fail",
        "value": {
            "last_closes": last,
            "streak_above_trigger": min(streak, CONFIRM_CLOSES),
            "trigger": round(trigger, 2),
        },
        "detail": (f"Last {CONFIRM_CLOSES} closes: {closes_txt}. "
                   f"{min(streak, CONFIRM_CLOSES)} of {CONFIRM_CLOSES} at or above the "
                   f"${trigger:,.2f} trigger."),
    }


def _pct(level, spot) -> float | None:
    if level is None or not spot:
        return None
    return round((level / spot - 1.0) * 100.0, 2)


def _positioning(rules: list[dict], spot, zone) -> dict:
    by_id = {r["id"]: r for r in rules}
    passed = sum(1 for r in rules if r["status"] == "pass")
    fmt = (lambda v: f"${v:,.0f}") if zone else (lambda v: "n/a")
    if passed == len(rules):
        return {
            "tone": "ok",
            "bias": "Breakout confirmed",
            "text": ("All three rules pass. The checklist supports a confirmed breakout; "
                     "size positions within your own risk plan."),
        }
    if by_id["A"]["status"] != "pass" or by_id["B"]["status"] != "pass":
        floor = fmt(zone["floor"]) if zone else "the range floor"
        return {
            "tone": "risk" if by_id["A"]["status"] == "fail" else "caution",
            "bias": "Avoid chasing momentum",
            "text": ("Rule A or Rule B is not met, so do not chase a breakout. Consider "
                     f"staggered accumulation only into pullbacks toward {floor}, and "
                     "hold dry powder until Rules A and B both turn green."),
        }
    trig = fmt(zone["trigger"]) if zone else "the trigger"
    return {
        "tone": "caution",
        "bias": "Wait for the trigger",
        "text": (f"Rules A and B pass. Wait for three consecutive closes at or above "
                 f"{trig} before treating the breakout as confirmed."),
    }


def build_breakout(*, real_yield, usd_index, gold_closes, metals_backdrop,
                   now: datetime | None = None, demo: bool = False) -> dict:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(timezone.utc)

    tips_series = clean_series(real_yield)
    usd_series = clean_series(usd_index)
    closes = clean_series(gold_closes)

    composite = composite_from_backdrop(metals_backdrop)
    rules = [rule_a(composite), rule_b(tips_series, usd_series), rule_c(closes)]
    passed = sum(1 for r in rules if r["status"] == "pass")

    spot = closes[-1][1] if closes else None
    spot_date = closes[-1][0] if closes else None
    zone = consolidation(closes)

    levels = []
    if zone:
        levels = [
            {"id": "ceiling", "label": "Immediate consolidation ceiling",
             "price": round(zone["ceiling"], 2), "pct_vs_spot": _pct(zone["ceiling"], spot),
             "note": f"Highest close {zone['ceiling_date']} in the range before the last "
                     f"{CONFIRM_CLOSES} sessions."},
            {"id": "trigger", "label": f"Confirmed breakout trigger (+{BREAK_BUFFER_PCT:.1f}%)",
             "price": round(zone["trigger"], 2), "pct_vs_spot": _pct(zone["trigger"], spot),
             "note": f"Needs {CONFIRM_CLOSES} consecutive daily closes at or above this level."},
            {"id": "floor", "label": "Range support / invalidation floor",
             "price": round(zone["floor"], 2), "pct_vs_spot": _pct(zone["floor"], spot),
             "note": f"Lowest close {zone['floor_date']} in the same range."},
        ]

    return {
        "status": "ok" if closes else "waiting",
        "title": TITLE,
        "generated_at_utc": moment.isoformat(timespec="seconds"),
        "demo": bool(demo),
        "passed": passed,
        "total": len(rules),
        "headline": f"{passed} of {len(rules)} Rules Passed",
        "rules": rules,
        "composite": composite,
        "reference": {
            "gold_close": None if spot is None else round(spot, 2),
            "gold_date": spot_date,
            "tips_real_yield": rules[1]["value"]["tips_real_yield"],
            "tips_as_of": rules[1]["value"]["tips_as_of"],
            "usd_index": rules[1]["value"]["usd_index"],
            "usd_as_of": rules[1]["value"]["usd_as_of"],
        },
        "levels": levels,
        "positioning": _positioning(rules, spot, zone),
        "disclaimer": DISCLAIMER,
    }
