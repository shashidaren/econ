"""Offline unit and HTTP tests for Market Pulse (`/pulse` & `/api/pulse`).

All tests run with zero network calls using injected transports and temporary
caches.
"""

import http.client
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "dashboard"))

import app  # noqa: E402
import config  # noqa: E402
import demo  # noqa: E402
import pulse  # noqa: E402
import render  # noqa: E402
import sources  # noqa: E402

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


def _rss_doc(items_xml: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0"><channel><title>Feed</title>'
        + items_xml +
        "</channel></rss>"
    )


def _fake_getter(routes: dict):
    calls = []

    def getter(url, timeout=None, connect_timeout=None, **kwargs):
        calls.append(url)
        for needle, payload in routes.items():
            if needle in url:
                if isinstance(payload, Exception):
                    raise payload
                return payload
        raise RuntimeError(f"HTTP 500 unmapped test URL: {url}")

    getter.calls = calls
    return getter


class PulseNewsRssTests(unittest.TestCase):
    def setUp(self):
        sources.reset_breakers()

    def tearDown(self):
        sources.reset_breakers()

    def test_filters_window_undated_offtopic_and_deduplicates_across_topics(self):
        shared_story = (
            "<item>"
            "<title>Gold price climbs as Federal Reserve signals rate cut - Reuters</title>"
            "<link>https://www.reuters.com/markets/gold-fed-1</link>"
            "<pubDate>Fri, 04 Dec 2026 09:00:00 GMT</pubDate>"
            "<source>Reuters</source>"
            "</item>"
        )
        metals_only = (
            "<item>"
            "<title>Central bank gold bullion reserves rise again in November - Bloomberg</title>"
            "<link>https://www.bloomberg.com/news/gold-reserves</link>"
            "<pubDate>Thu, 03 Dec 2026 18:00:00 GMT</pubDate>"
            "<source>Bloomberg</source>"
            "</item>"
        )
        rates_only = (
            "<item>"
            "<title>Treasury 10-year bond yields ease after Federal Reserve minutes - FT</title>"
            "<link>https://www.ft.com/content/treasury-yields</link>"
            "<pubDate>Fri, 04 Dec 2026 08:45:00 GMT</pubDate>"
            "<source>FT</source>"
            "</item>"
        )
        undated = (
            "<item>"
            "<title>Silver bullion outlook without publication timestamp</title>"
            "<link>https://example.com/undated</link>"
            "</item>"
        )
        stale_old = (
            "<item>"
            "<title>Gold price update from two months ago</title>"
            "<link>https://example.com/old</link>"
            "<pubDate>Thu, 01 Oct 2026 10:00:00 GMT</pubDate>"
            "</item>"
        )
        off_topic = (
            "<item>"
            "<title>Local football club signs new striker for winter season</title>"
            "<link>https://example.com/sports</link>"
            "<pubDate>Fri, 04 Dec 2026 10:00:00 GMT</pubDate>"
            "</item>"
        )
        unsafe_scheme = (
            "<item>"
            "<title>US CPI inflation cools slightly in latest consumer report</title>"
            "<link>javascript:alert(1)</link>"
            "<pubDate>Fri, 04 Dec 2026 08:30:00 GMT</pubDate>"
            "</item>"
        )
        geo_item = (
            "<item>"
            "<title>Crude oil prices jump after new tariff and shipping warnings</title>"
            "<link>https://example.com/oil-tariffs</link>"
            "<pubDate>Fri, 04 Dec 2026 07:45:00 GMT</pubDate>"
            "</item>"
        )
        stocks_item = (
            "<item>"
            "<title>S&amp;P 500 and semiconductor shares rally after upbeat earnings</title>"
            "<link>https://example.com/sp500-chips</link>"
            "<pubDate>Fri, 04 Dec 2026 06:15:00 GMT</pubDate>"
            "</item>"
        )

        xml_body = _rss_doc(
            shared_story + metals_only + rates_only + undated + stale_old
            + off_topic + unsafe_scheme + geo_item + stocks_item
        )
        getter = _fake_getter({"news.google.com": xml_body})
        res = pulse.fetch_pulse_news(days=7, per_topic=4, now=NOW, getter=getter)

        self.assertEqual(res["status"], "ok")
        all_titles = [
            it["title"]
            for topic in res["topics"]
            for it in topic["items"]
        ]
        # Shared Gold + Fed story must appear once globally, not duplicated across topics.
        self.assertEqual(
            all_titles.count("Gold price climbs as Federal Reserve signals rate cut"),
            1,
        )
        self.assertNotIn("Silver bullion outlook without publication timestamp", all_titles)
        self.assertNotIn("Gold price update from two months ago", all_titles)
        self.assertNotIn("Local football club signs new striker for winter season", all_titles)

        # Unsafe javascript: scheme is stripped to None.
        inf_topic = next(t for t in res["topics"] if t["id"] == "inflation_economy")
        cpi_entry = next(i for i in inf_topic["items"] if "CPI inflation" in i["title"])
        self.assertIsNone(cpi_entry["link"])

    def test_google_failure_falls_back_to_bing_with_isolated_breakers(self):
        bing_xml = _rss_doc(
            "<item>"
            "<title>Gold and silver bullion steady ahead of Federal Reserve Treasury yields test</title>"
            "<link>https://www.bing.com/news/story1</link>"
            "<pubDate>Fri, 04 Dec 2026 09:00:00 GMT</pubDate>"
            "</item>"
        )
        getter = _fake_getter({
            "news.google.com": RuntimeError("curl: (22) HTTP 429"),
            "bing.com": bing_xml,
        })
        res = pulse.fetch_pulse_news(days=7, per_topic=2, now=NOW, getter=getter)
        self.assertIn(res["status"], ("ok", "partial"))
        self.assertIn("Bing News RSS", res["coverage"]["providers"])
        # Pulse news breaker cools independently without tripping stock-tab `google_news`.
        self.assertFalse(sources.provider_available("pulse_news:google"))
        self.assertTrue(sources.provider_available("google_news"))

    def test_headline_channel_classifier_assigns_expected_macro_channels(self):
        easing = pulse.classify_headline_channel(
            "Treasury yields fall as traders bet on Fed rate cut", "rates_fed"
        )
        self.assertEqual(easing["tone"], "ok")
        self.assertIn("Easing", easing["label"])

        tight = pulse.classify_headline_channel(
            "Bond yields surge on hawkish higher for longer remarks", "rates_fed"
        )
        self.assertEqual(tight["tone"], "caution")

        geo = pulse.classify_headline_channel(
            "Investors seek safe haven as tariff conflict escalates", "geopolitics_energy"
        )
        self.assertIn("Geopolitical", geo["label"])

        slowdown = pulse.classify_headline_channel(
            "Weak jobs report sparks US recession chatter", "inflation_economy"
        )
        self.assertEqual(slowdown["tone"], "risk")

        fallback = pulse.classify_headline_channel(
            "Weekly precious market calendar overview", "metals"
        )
        self.assertEqual(fallback["tone"], "muted")


class PulseMacroAndRatiosTests(unittest.TestCase):
    def _sample_sections(self, *, real_yield=-0.4, cpi_val=3.8, breakeven=2.9,
                         curve=-0.25, idx_up=1, idx_down=5, gold_close=4200.0,
                         silver_close=50.0, spx_close=5600.0, myr_rate=4.40,
                         myr_date="2026-12-03", usd_crosses_up=1):
        indices = []
        for i in range(idx_up):
            indices.append({
                "name": "S&P 500" if i == 0 else f"IndexUp{i}",
                "close": spx_close if i == 0 else 1000.0,
                "chg": 12.0,
                "chg_pct": 0.8,
                "spark": [spx_close * 0.95, spx_close * 0.98, spx_close],
                "date": "2026-12-03",
                "source": "FRED",
            })
        for j in range(idx_down):
            indices.append({
                "name": "S&P 500" if (idx_up == 0 and j == 0) else f"IndexDown{j}",
                "close": spx_close if (idx_up == 0 and j == 0) else 900.0,
                "chg": -15.0,
                "chg_pct": -1.2,
                "spark": [spx_close * 1.04, spx_close * 1.01, spx_close],
                "date": "2026-12-03",
                "source": "FRED",
            })

        fx = []
        for k in range(4):
            up = k < usd_crosses_up
            is_myr = k == 0
            fx.append({
                "name": "Malaysian Ringgit (MYR)" if is_myr else f"Pair{k} (P{k})",
                "close": myr_rate if is_myr else 1.1,
                "chg": 0.01 if up else -0.01,
                "chg_pct": 0.25 if up else -0.25,
                "spark": [4.35, 4.38, myr_rate],
                "date": myr_date,
                "source": "ECB",
                "stale": False,
            })

        return {
            "indices": indices,
            "commodities": [
                {
                    "name": "Gold",
                    "close": gold_close,
                    "chg": 35.0,
                    "chg_pct": 0.84,
                    "spark": [4000.0, 4100.0, gold_close],
                    "date": "2026-12-03",
                    "source": "CoinGecko",
                    "stale": False,
                },
                {
                    "name": "Silver",
                    "close": silver_close,
                    "chg": 0.4,
                    "chg_pct": 0.8,
                    "spark": [52.0, 51.0, silver_close],
                    "date": "2026-12-03",
                    "source": "CoinGecko",
                    "stale": False,
                },
                {
                    "name": "Brent Crude",
                    "close": 85.0,
                    "chg": 1.8,
                    "chg_pct": 2.16,
                    "spark": [81.0, 83.0, 85.0],
                    "date": "2026-12-03",
                    "source": "FRED",
                },
                {
                    "name": "Copper",
                    "close": 4.2,
                    "chg": -0.05,
                    "chg_pct": -1.18,
                    "spark": [4.3, 4.25, 4.2],
                    "date": "2026-12-03",
                    "source": "FRED",
                },
            ],
            "fx": fx,
            "cpi": [
                {"code": "IND", "name": "India", "year": "2025", "value": 4.9},
                {"code": "USA", "name": "United States", "year": "2025", "value": cpi_val},
            ],
            "gdp": [
                {"code": "USA", "name": "United States", "year": "2025", "value": 1.8},
                {"code": "DEU", "name": "Germany", "year": "2025", "value": -0.3},
            ],
            "policy_series": {"DFF": [("2026-12-03", 4.25)]},
            "curve": [("2026-12-03", curve)],
            "breakeven": [("2026-12-03", breakeven)],
            "real_yield": [("2026-12-03", real_yield)],
            "drawdowns": {
                "items": [
                    {
                        "symbol": "xauusd",
                        "close_drawdown_pct": -4.55,
                        "close_peak": 4400.0,
                        "close_peak_date": "2026-01-28",
                    }
                ]
            },
        }

    def test_risk_off_stagflation_favours_metals_and_flags_stock_headwinds(self):
        sections = self._sample_sections()
        out = pulse.build_pulse(sections, demo=False, now=NOW)

        self.assertEqual(out["backdrops"]["metals"]["posture"], "Supportive Backdrop")
        self.assertEqual(out["backdrops"]["metals"]["tone"], "ok")
        self.assertEqual(out["backdrops"]["stocks"]["posture"], "Headwind-Heavy")
        self.assertEqual(out["backdrops"]["stocks"]["tone"], "risk")

        spot = out["metals_spot"]
        # Gold/Silver ratio: 4200 / 50 = 84.0x (>80x caution band)
        self.assertAlmostEqual(spot["gold_silver_ratio"]["value"], 84.0, places=2)
        self.assertEqual(spot["gold_silver_ratio"]["tone"], "caution")
        self.assertEqual(len(spot["gold_silver_ratio"]["series"]), 3)

        # S&P / Gold ratio: 5600 / 4200 = 1.333 oz
        self.assertAlmostEqual(spot["spx_gold_ratio"]["value"], 1.333, places=3)

        # Indicative MYR/gram conversion: 4200 * 4.40 / 31.1034768 = 594.15
        expected_gold_rm = round(4200.0 * 4.40 / pulse.GRAMS_PER_TROY_OUNCE, 2)
        expected_silver_rm = round(50.0 * 4.40 / pulse.GRAMS_PER_TROY_OUNCE, 2)
        self.assertEqual(spot["gold"]["rm_per_gram"], expected_gold_rm)
        self.assertEqual(spot["silver"]["rm_per_gram"], expected_silver_rm)
        self.assertEqual(spot["silver"]["rm_per_100g"], round(expected_silver_rm * 100, 2))

    def test_demo_and_stale_fx_suppress_myr_conversion(self):
        sections = self._sample_sections()
        demo_out = pulse.build_pulse(sections, demo=True, now=NOW)
        self.assertIsNone(demo_out["metals_spot"]["gold"]["rm_per_gram"])
        self.assertIsNone(demo_out["metals_spot"]["silver"]["rm_per_gram"])

        stale_fx = self._sample_sections(myr_date="2026-11-15")
        stale_out = pulse.build_pulse(stale_fx, demo=False, now=NOW)
        self.assertIsNone(stale_out["metals_spot"]["gold"]["rm_per_gram"])

    def test_goldilocks_expansion_supports_stocks(self):
        sections = self._sample_sections(
            real_yield=0.8, cpi_val=2.2, breakeven=2.1, curve=0.65,
            idx_up=5, idx_down=1, gold_close=3900.0, silver_close=60.0,
            usd_crosses_up=1,
        )
        # Calm oil move
        sections["commodities"][2]["chg_pct"] = 0.2
        out = pulse.build_pulse(sections, demo=False, now=NOW)
        self.assertEqual(out["backdrops"]["stocks"]["posture"], "Supportive Backdrop")
        self.assertEqual(out["backdrops"]["stocks"]["tone"], "ok")
        # 3900 / 60 = 65.0x (middle 55-80 band)
        self.assertAlmostEqual(out["metals_spot"]["gold_silver_ratio"]["value"], 65.0)
        self.assertEqual(out["metals_spot"]["gold_silver_ratio"]["tone"], "ok")

    def test_empty_inputs_report_awaiting_data_without_crashing(self):
        out = pulse.build_pulse({}, demo=False, now=NOW)
        self.assertEqual(out["backdrops"]["metals"]["posture"], "Awaiting data")
        self.assertEqual(out["backdrops"]["stocks"]["posture"], "Awaiting data")
        self.assertIsNone(out["metals_spot"]["gold"]["usd_oz"])
        self.assertEqual(len(out["drivers"]), 6)


class PulseAppAndRenderingTests(unittest.TestCase):
    def setUp(self):
        self.old_cache = dict(app.CACHE)
        app.CACHE.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.cache_path = str(Path(self.tmp.name) / "cache.json")
        self.patcher = mock.patch.multiple(
            config,
            DEMO=True,
            CACHE_FILE=self.cache_path,
            PULSE_ENABLED=True,
            PULSE_NEWS_ENABLED=True,
        )
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        app.CACHE.clear()
        app.CACHE.update(self.old_cache)
        self.tmp.cleanup()

    def test_transient_news_outage_serves_recent_cache_without_board_error(self):
        reg_map = {k: (fn, ttl) for k, fn, ttl in app.REGISTRY}
        fn, ttl = reg_map["pulse_news"]

        good_payload = {
            "status": "ok",
            "message": "Loaded 5 headlines.",
            "topics": [],
            "highlights": [{"title": "Gold steady", "published_utc": "2026-12-04T10:00+00:00"}],
            "errors": {},
            "news_providers": ["pulse_news:google"],
            "coverage": {"topics": 5, "with_headlines": 1, "headlines": 1, "providers": ["Google News RSS"]},
        }
        app.CACHE["pulse_news"] = {
            "data": good_payload,
            "at": time.time() - 300,
            "ttl": ttl,
            "err": None,
        }
        with mock.patch.object(app.backend, "fetch_pulse_news",
                               side_effect=RuntimeError("DNS temporary failure")):
            app.fetch_into_cache("pulse_news", fn, ttl)

        entry = app.cache_get("pulse_news")
        self.assertIsNone(entry.get("err"))
        self.assertEqual(entry["data"]["status"], "cached")
        self.assertTrue(entry["data"]["served_from_cache"])

    def test_renders_escaped_untrusted_rss_and_board_strip(self):
        view = pulse.build_pulse({}, demo=False, now=NOW)
        view["news"] = {
            "status": "ok",
            "message": "Loaded <script>evil()</script>",
            "refresh_interval_seconds": 1800,
            "highlights": [{
                "title": "Gold jumps <img src=x onerror=alert(1)>",
                "link": "https://example.com/safe?a=1&b=2",
                "publisher": "Feed <b>Pub</b>",
                "published_utc": "2026-12-04T11:00+00:00",
                "topic_title": "Metals",
                "channel": {
                    "label": "Easing",
                    "tone": "ok",
                    "stocks_tag": "Stocks: ok",
                    "metals_tag": "Metals: tailwind",
                    "why": "Lower yields help.",
                },
            }],
            "topics": [{
                "id": "metals",
                "title": "Gold & Silver",
                "kicker": "Bullion",
                "guide": "Plain guide.",
                "provider": "Google News RSS",
                "items": [{
                    "title": "Unsafe link test <script>bad()</script>",
                    "link": "javascript:alert(1)",
                    "publisher": "Pub",
                    "published_utc": "2026-12-04T11:00+00:00",
                    "channel": {"label": "Watch", "tone": "muted"},
                }],
                "error": None,
            }],
            "limitations": "RSS context only.",
        }
        html_page = render.build_pulse_page(view, demo=False, generated_at=NOW)
        self.assertNotIn("<script>evil()", html_page)
        self.assertNotIn("<img src=x", html_page)
        self.assertNotIn("javascript:alert", html_page)
        self.assertIn("&lt;script&gt;evil()", html_page)
        self.assertIn('rel="noopener noreferrer"', html_page)
        self.assertIn('class="on" href="/pulse"', html_page)
        self.assertIn("/pulse?refresh=1", html_page)

        strip = render.pulse_strip_html(view, now=NOW)
        self.assertIn('href="/pulse"', strip)
        self.assertNotIn("<img src=x", strip)

    def test_disabled_pulse_and_doctor_probe_and_http_endpoints(self):
        # Doctor probe checks all 4 expected labels and resets pulse_news breakers.
        sources.note_provider_failure("pulse_news:google", "429", rate_limited=True)
        labels = []
        sources._doctor_pulse_news(
            lambda checks, width=26: labels.extend(lbl for lbl, _ in checks)
        )
        self.assertEqual(len(labels), 4)
        self.assertTrue(sources.provider_available("pulse_news:google"))

        # Demo snippets are prefixed DEMO and carry no external links.
        demo_news = demo.fetch_pulse_news(days=7, per_topic=3, now=NOW)
        self.assertTrue(demo_news["demo"])
        self.assertEqual(demo_news["status"], "ok")
        for topic in demo_news["topics"]:
            for item in topic["items"]:
                self.assertTrue(item["title"].startswith("DEMO:"))
                self.assertIsNone(item["link"])

        # Live HTTP check in DEMO backend mode.
        with mock.patch.object(app, "backend", demo):
            app.warm_all(force=True)
            server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                host, port = server.server_address
                conn = http.client.HTTPConnection(host, port, timeout=10)
                conn.request("GET", "/pulse")
                resp = conn.getresponse()
                body = resp.read().decode("utf-8")
                self.assertEqual(resp.status, 200)
                self.assertIn("Market Pulse", body)
                self.assertIn("DEMO:", body)
                conn.close()

                conn = http.client.HTTPConnection(host, port, timeout=10)
                conn.request("GET", "/api/pulse")
                resp = conn.getresponse()
                payload = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(resp.status, 200)
                self.assertEqual(payload["status"], "ok")
                self.assertIn("metals", payload["backdrops"])
                self.assertEqual(len(payload["cheatsheet"]), 7)
                conn.close()

                conn = http.client.HTTPConnection(host, port, timeout=10)
                conn.request("GET", "/pulse?refresh=1")
                resp = conn.getresponse()
                resp.read()
                self.assertEqual(resp.status, 303)
                self.assertEqual(resp.getheader("Location"), "/pulse")
                conn.close()

                conn = http.client.HTTPConnection(host, port, timeout=10)
                conn.request("GET", "/api/status")
                resp = conn.getresponse()
                st = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(resp.status, 200)
                self.assertIn("pulse", st)
                self.assertEqual(st["pulse"]["news_status"], "ok")
                conn.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join()


if __name__ == "__main__":
    unittest.main()
