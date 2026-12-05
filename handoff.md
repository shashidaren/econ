# econ — Project Handoff

> **Convention:** this file is updated on *every* change session. Anyone (human or agent)
> should be able to resume work from this file alone. Newest entries go at the **top** of
> the Session Log (§9). Update §3 (Decisions), §6 (Status), §8 (Next steps) as things change.

---

## 1. Project goal

A **self-hosted, glanceable global macro dashboard** running on a Debian LXC container.
Target vibe: a simplified "world economy at a glance" wall-board — dark mode, big charts,
no day-trading noise. Core themes: global indices, commodities, currencies, inflation,
central-bank policy rates, and the US yield curve (recession indicator).

## 2. Environment

| Item | Value |
|---|---|
| Server | Debian LXC (Proxmox guest), hostname `econ` |
| Server IP | `192.168.0.149` (LAN only) |
| Access | root via SSH; web UI on LAN |
| Repo | `shashidaren/econ` (this repo) |
| Working branch | `arena/8204cf36-econ` (branched from `main` at `e677132`). Market Pulse (`/pulse`) — macro drivers, precious-metals ratios & world news snippets; D21 cron deploys `main` only. |
| Deploy model | server does `git fetch --all && git reset --hard origin/main && ./install.sh` — **now also automatic** (D21) |
| Unattended updates | **`/etc/cron.d/econ-update`** → `root /opt/econ/tools/auto_update.sh` every **30 min** (schedule set at install time via `ECON_UPDATE_SCHEDULE='0 * * * *' ./install.sh`), log `/var/log/econ-update.log`, lock `/var/lock/econ-update.lock`. Installed by `install.sh` on every run; removed by `uninstall.sh` or `rm -f /etc/cron.d/econ-update` |
| App dir on server | `/opt/econ` |
| Port | **8080** (override: `ECON_PORT=xxxx ./install.sh`) |
| Service | `systemd` unit `econ-dashboard.service` |
| Runtime deps | **python3 + curl** — app is stdlib-pure (no pip, no venv, no Docker) |
| Disk cache | `/var/tmp/econ-dashboard-cache.json` (existing app cache). Telegram dedupe/cooldown: `/var/lib/econ/telegram-state.json`, outside `PrivateTmp`, created via systemd `StateDirectory=econ` (0700); state file 0600. |

## 3. Decisions

| # | Decision | Choice | Rationale |
|---|---|---|---|
| D1 | Dashboard approach | **Custom dashboard app** (code in this repo) | Fully ours, glanceable wall-board, most repo-friendly |
| D2 | Install style | **Native** (apt python3 + curl + systemd) | Lightest footprint in LXC; zero pip/venv/Docker |
| D3 | Data sources | **No-key multi-source cascade** | Every panel has primary + independent fallback endpoints (Yahoo Finance → FRED → Stooq → CoinGecko for supported quotes; aluminum/nickel are FRED-only; Frankfurter `.app`/`.dev` for FX; World Bank for macro; FRED `cosd=` → NY Fed / ECB Data Portal / US Treasury CSV for rates & curve) |
| D4 | HTTP transport | **`curl -4` (HTTP/2, IPv4) + bounded IPv4-first `urllib` fallback only for TLS/HTTP-protocol errors** | TCP failures and completed HTTP status errors are not retried with a second client; fallback shares the remaining total timeout, avoiding Stooq's measured 21 s curl-plus-urllib penalty |
| D5 | Cache warming | **Fast macro first + 4-worker thread pool + disk persistence** | Prevents slow market-quote endpoints from blocking FX/World Bank/Rates on startup; restores last-good data on `systemctl restart` |
| D6 | Dead-upstream handling | **Per-provider circuit breakers** (30 min cooldown, 15 min after a 429) **+ parallel 3 s pre-flight probes** | A blocked host cost ~45 s *per card*; now the first probe trips the breaker and the other 14 symbols skip it in ~0 ms. Breaker state is printed in the board footer so an empty panel explains itself |
| D7 | Yahoo strategy | **Current pipeline: one batched `v7/finance/spark` request per cycle**, paced at 1.5 s with the `fc.yahoo.com` cookie; `--doctor` now probes v8 charts with that cookie before spark and resets Yahoo breakers between tests | The LXC measured spark HTTP 429 (0.30 s) but did not actually test v8; if the owner confirms v8 works, prefer chart+cookie and make spark optional (pending live evidence) |
| D8 | FRED as a quote source | **Freshness-gated** + one 404 widen to at most 5 years (5 s timeout) + process-local negative cache for confirmed dead IDs (24 h TTL) | Confirmed series replace dead WTI/silver/gold IDs; stale observations must never render as current prices, and dead IDs must not be paid for every refresh |
| D9 | Verification | **`tests/` (stdlib unittest, faked transport) + `tools/sim_lxc_network.py`** | The agent sandbox has no egress to these hosts, so the LXC's measured latencies are replayed against the real cascade code instead of guessed at |
| D10 | Monthly commodity series | **Use the IMF monthly WTI / Brent fallback, copper, wheat, aluminum, and nickel with a 120-day freshness limit; daily Brent remains primary** | The LXC measured the newest confirmed monthly observations at 99 days old; the former 55-day gate incorrectly marked them stale |
| D11 | Yahoo crumb authentication | **Fetch session crumb via `v1/test/getcrumb` using the session cookie and pass `&crumb={crumb}` to chart & spark endpoints** | Live LXC testing proved cookie alone still returns HTTP 429 across all endpoints; modern Yahoo query APIs require a crumb matching the session cookie to authorize requests |
| D12 | CNBC fallback for international indices | **Cascade across `Yahoo -> FRED -> CNBC -> Stooq -> CoinGecko` with 1-request batch caching for unmapped indices** | Euro Stoxx 50, DAX, FTSE 100, Shanghai Composite, and Hang Seng lack FRED coverage. When Yahoo fails, CNBC's key-less quote API provides live prices/changes in a single HTTP call; `--doctor` probes each independently |
| D13 | Post-merge live verdict (2026-10-08 01:13 UTC) | **Yahoo = IP-level HTTP 429 (crumb endpoint itself 429); CNBC = HTTP 500 on all 6 probes; board stays at 4/9 indices** | Both v0.5 hypotheses falsified live on `root@econ`. FRED + Treasury + CoinGecko + Frankfurter + World Bank carry 100% of populated cards. Owner to decide: trim `INDICES` to 4 verified cards vs keep 9 with "awaiting data" vs investigate CNBC 500 root cause / alternative key-less feeds |
| D14 | Investment briefing | **Derived on the server from data already on the board** (`dashboard/briefing.py`), rendered as a strip under the header and included in `/api/summary` as `briefing` | No new upstreams. Posture is Defensive / Cautious / Constructive / Awaiting data from curve, real-rate proxy (Fed funds − 10y breakeven), US CPI, GDP breadth, and populated index breadth. Explicitly not advice. Empty inputs become muted cards |
| D15 | Five missing indices | **Tencent then Sina, after CNBC, only for `^shc` `^hsi` `^ukx` `^dax` `^stx`** | 2026-10-08 probe: Tencent `sh000001` / `hkHSI` / `ukUKX` are live or previous close; Sina `b_DAX` / `b_SX5E` cover the two Tencent misses. Do not use Sina `int_dax`, `int_ftse` (stale 9284 vs 10458), or `int_fsx5e` (empty). Eastmoney was HTTP 502. GBK pages; parser keeps ASCII prices. Card source reads `tencent:…` or `sina:…` |
| D16 | Gold inflation read | **FRED `DFII10` 10y real yield chart plus a briefing card** | Owner invests mostly in gold. Breakeven is expected inflation; the real yield is the opportunity cost. Card uses DFII10, else funds − breakeven. ≥1.5 headwind, 0.5–1.5 caution, negative is the classic tailwind. Not a price forecast |
| D17 | Summary tab | **`/summary` page, same cache as `/`** | Second tab, not a new fetch. Posture, briefing lines, rates, and the loaded quotes/CPI/GDP in prose. Board tab links to it |
| D18 | Short-term stock watchlist | **`/stocks` + `/api/stocks`, every passer up to 7 U.S.-listed names under $50** (was 3; raised 2026-10-20) | Editable 32-symbol universe; $5 floor, $5M 20-session average dollar-volume floor, at least 61 sessions, daily close no more than 5 calendar days old, positive 20-session return and close above the 20-day average. Rank 5/20/60-session momentum with volatility/drawdown penalties. Low/Medium/High are backward-looking realized-risk buckets only. Provider cascade superseded by D24 (was Tencent K-line → batched Yahoo → Stooq); no fundamentals, news, earnings calendar, analyst targets, or intraday data. Not a buy signal. Display cap is `ECON_STOCK_MAX_RESULTS` (default 7, hard-clamped to 32); the full `eligible_count` is reported and printed on the page even when the list is capped |
| D19 | Moomoo Malaysia use | **Read-only, no broker integration; preserve the editable U.S. universe and existing limits** | Moomoo MY's official help center says fractional availability is limited to selected U.S. securities and its in-app eligibility list may change. This app cannot validate live per-symbol tradability. Show an optional fresh ECB/Frankfurter USD/MYR reference with source/date/fetch time and prominent non-executable/no-fees caveats; link the official fee schedule rather than calculating charges |
| D20 | Stocks-tab update cadence (verified 2026-10-20) | **Keep the 1 h screen TTL (daily-close data does not justify more); make the cadence visible on the page and in the API** | Owner asked whether the screen updates often enough. Measured in code: board cycle 300 s, `TTL["stocks"]` 3600 s, and a failed refresh is skipped until it is 1 h old; the inputs are *daily* bars that only change after the U.S. close (~04:00–05:00 MYT). So the list legitimately sits still between closes. Instead of hammering keyless providers 12× more often for no new information, `/stocks` now prints "Refresh cadence: providers re-checked at most every 60 min · next re-check in about N min · the underlying daily bars only change after the U.S. close, so this list is not intraday". `/api/stocks` and `/api/summary.stock_screen` expose `refresh_interval_seconds`, `checked_at_utc`, and `next_check_in_seconds`. Intraday movement would need a new keyless intraday source, which does not exist in this pipeline (owner call) |
| D21 | Unattended updates (2026-10-21) **ACTIVE on the LXC; safety gates added 2026-10-25 in this branch** | **cron → `tools/auto_update.sh`, tracking `origin/main` only; Python compile + offline unit-test gates, rollback to previous checkout on failure, then install/restart** | Cron is installed and tracks `main`; only a changed revision triggers deploy. The branch changes adding gates are not live until merged. `install.sh` import smoke test remains the final pre-restart gate. The updater restores the prior checkout if tests fail and attempts to reinstall it if installation fails. |
| D22 | Stock headlines (2026-10-21) | **Key-less RSS per displayed ticker: Google News → Bing News → Yahoo Finance headline feed; context only, never scored; at most 3 items inside 7 days** | The owner asked for recent news on the stocks the dashboard selects. No new key or login: all three are public RSS, parsed with `xml.etree.ElementTree` (RSS 2.0 + Atom, namespace-tolerant). One request per displayed ticker per hourly screen refresh (≤7 small requests/h). Filters are deliberately conservative because there is no relevance oracle: keep only items whose publication date is inside the window (undated items dropped, never shown as "recent"), whose title mentions the ticker as a word or a distinctive part of the company name, deduplicated by normalised title; publisher suffix stripped only when the feed states the publisher. A failure is a visible per-symbol sentence, never a silent empty card, and news can never fail or change the screen. `--doctor` §[9/9] (renumbered §[10/10] in Session 16) probes the three feeds. Toggle `ECON_STOCK_NEWS=0`, window `ECON_STOCK_NEWS_DAYS` (1–30), cap `ECON_STOCK_NEWS_PER_SYMBOL` (1–5) |
| D23 | Seven-day price movement (2026-10-21) | **Derived from the daily bars already fetched: `7 days` = last close at or before (latest bar − 7 calendar days) → latest close, plus a 12-session sparkline, 7-day high/low and a breadth strip over the displayed names** | The owner asked for price movement "within 7 days". No new upstream and no intraday claim: the window ends at the latest daily bar, so it normally spans five U.S. sessions and never includes days the pipeline does not have. Per-card `ret7_pct`, `week_start/end`, `week_high/low`, `recent_bars` and a screen-level `week` block ({average, up/down/flat, best, worst}) are in `/api/stocks` and `/api/summary.stock_screen`. Descriptive only — no forecast, no effect on filters or rank |
| D24 | Stock-history pipeline rebuild after the Tencent WAF outage (2026-10-21, Session 16) — **live-verified 2026-10-21 01:00 UTC (Session 17)** | **Cascade is now Sina US daily K → Nasdaq historical → Tencent K-line (best effort) → Yahoo spark batch → Stooq; per-host breakers; WAF bodies captured; last-good screen served badged during outages; Sina stays primary by design** | Live on the LXC both Tencent K-line hosts answered HTTP 501 (HTML bounce to `waf.tencent.com`) for every request shape at ~00:20 UTC 2026-10-21 — encoding and window size ruled out — while `curl -f` swallowed the body and one shared `tencent_kline` breaker killed the cascade; `/stocks` showed "0/32 tickers". Sina (`US_MinKService.getDailyK` JSONP) and Nasdaq (`api.nasdaq.com` historical, browser UA) are the providers verified working from the LXC, so they lead. Rules: (1) breaker per HOST — `sina:stock.finance.sina.com.cn` (bare `sina` stays the hq.sinajs.cn index-quote key, so the two Sina services cannot disable each other; family is still `sina` for diagnostics), `nasdaq:api.nasdaq.com`, `tencent_kline:<host>`; (2) the stock path drops `curl -f` (`capture_error_body` → `HttpStatusError`) and any `<!DOCTYPE`/`<html`/`waf.tencent.com` body is a HOST BLOCK: 30-min cooldown for that host only, "blocked by WAF" in per-ticker diagnostics; (3) ≤4 concurrent fetches, 0.3 s+jitter per-host pacing (`ECON_STOCK_PACE`), 128-request budget per refresh (`ECON_STOCK_REQUEST_BUDGET`) so 32 symbols can't trip a WAF again; (4) row contract `[(date, close, volume)]` unchanged, so `stocks.py` math is untouched; (5) while refreshes fail, `app.py` serves the persisted last-good screen past the 5-day freshness gate (`current_view(keep_stale=True)`, status `cached`, `served_from_cache`/`sources_blocked` in the API, `cached · sources blocked · data as of <date>` badge) — an outage degrades, never blanks; (6) `--doctor` §[9/10] probes Sina/Nasdaq/both Tencent hosts printing status + first 120 body bytes. Eastmoney is **not** used (empty replies); there is no quote-only fallback (`qt.gtimg.cn` has no US symbols). **Live verification 2026-10-21T01:00:34+00:00 — doctor [9/10] 5/5 PASSED, all providers agree on PFE close 30.11:** Sina daily K PFE: HTTP 200, 10734 rows, last 2026-10-20 = 30.11 (3.83 s; body starts with a `/*<script>location.href='//sina.com';</script>*/` prefix before `var s=(` — parser already tolerates it); Nasdaq historical PFE: HTTP 200, 162 rows, last 2026-10-20 = 30.11; BOTH Tencent hosts HTTP 200 with 131 rows (payload uses `day`, last 2026-10-20 = 30.11) — the 501 WAF block from ~00:20 UTC was **intermittent, not permanent**; Sina daily K also returned 130 rows in the cascade probe. No `sina`/`nasdaq`/`tencent_kline` breakers tripped. **Standing mitigation kept:** per-host breakers, polite pacing + request budget, WAF body capture with \"blocked by WAF\" diagnostics. Sina stays primary by design (returns full history per symbol — ~10.7k rows for PFE — vs Nasdaq 162; payload size/latency is a watch item only). Supersedes the provider order in D18 |
| D25 | Economy 101 tab (2026-10-24, Session 18) | **New `/economies` tab built only from providers already in the pipeline: World Bank annual series for US + MY (growth, inflation, unemployment, trade openness), the existing ECB/Frankfurter USD/MYR quote and the existing FRED `DFF` Fed funds series. Malaysia's OPR is a manual, clearly-labelled config value. Rule-based plain-language reads + inline SVG charts; no new upstream, no JS, no advice.** | The owner asked for a layman-friendly tab that summarizes the US and Malaysian economies with graphs and explains how they affect each other. Adding another key-less provider (IMF, BNM, DOSM) could not be verified from the agent sandbox and would add a new failure surface, so the tab reuses `api.worldbank.org` (already the macro panel's source; a bounded `date=` window gives 12 annual points per indicator) plus the USD/MYR and Fed-funds values already cached. `worldbank_history()` is a new parser next to `worldbank_indicator()` because the latter requests only `mrnev=1` (latest value) and cannot draw a chart. Thresholds are fixed and printed with every sentence (growth 0/2/4/7%, inflation 0/2/3/5%, unemployment 3.5/5.5/8%, trade 50/100% of GDP); a missing indicator says "awaiting data" instead of guessing. Per-indicator failure is recorded and does not blank the others; only a total miss raises so the disk cache keeps the last good series. `TTL["economy"]` = 24 h (annual data). BNM's OPR has no stable key-less endpoint, so `ECON_MY_OPR`/`ECON_MY_OPR_AS_OF` are manual values shown as "manual reference · as of <date>" with a bnm.gov.my link — never as a live print. Malaysia is also appended to `WB_COUNTRIES`, so the board's macro bars and the Summary tab now include it. |
| D26 | Delayed US stock quote overlay on `/stocks` (2026-10-29, Session 19) | **Overlay ~15-min-delayed keyless quotes onto the displayed picks (`TTL["stock_quotes"] = 300`, every 5 min) without re-screening or re-ranking intraday (`TTL["stocks"] = 3600` unchanged). Cascade: Sina `hq.sinajs.cn/list=gb_...` (1 batched call) → Nasdaq `/api/quote/{SYM}/info` → Tencent `qt.gtimg.cn/q=us...` → Yahoo `v8/finance/chart` meta, isolated under `stock_quote:*` circuit breakers.** | Owner confirmed ~15-minute delay is acceptable, chose **overlay only** (keep daily-close screen & rank stable; attach latest delayed USD price, intraday $/%, day range, extended-hours print when non-regular, U.S. session status, MYT timestamp, and indicative MYR conversion) and **every 5 minutes** refresh cadence. Sina (`hq.sinajs.cn`, `Referer: https://finance.sina.com.cn/`) and Nasdaq (`api.nasdaq.com`) are the two vendor families already proven reachable from the LXC IP (`192.168.0.149`), with Sina serving all ≤7 displayed picks in **one** HTTP call. Dedicated `stock_quote:sina`, `stock_quote:nasdaq`, and `stock_quote:tencent` breakers prevent quote hiccups from poisoning index (`sina`, `tencent`) or daily-history (`sina:...`, `nasdaq:...`) breakers. `warm_all()` orders `stock_screen` before `stock_quotes` on cold boot and hourly screen refreshes. Transient quote outages serve <1h cached quotes badged as cached (or fall back to settled daily closes) inside `CACHE["stock_quotes"]["data"]` without polluting the `/` macro board error list. Toggle with `ECON_STOCK_QUOTES=0` and `ECON_STOCK_QUOTE_TTL=300`; `--doctor` §[11/11] probes each quote host independently. |

| D27 | Telegram stock-movement notifications (2026-11-02, Session 20) | **Extend the existing +3% sharp-rise badge, opt-in, displayed picks only; fresh regular-session quotes; once per ticker per U.S. session.** | The existing alert was visual only. `alerts.py` now sends plain-text Telegram messages after background quote refresh, never on page requests. `ECON_STOCK_ALERT_THRESHOLD=3` is shared by badge and sender. Default off; owner supplies `ECON_TELEGRAM_BOT_TOKEN` and `ECON_TELEGRAM_CHAT_ID` in ignored `/opt/econ/.env`, then sets `ECON_TELEGRAM_ENABLED=1`. systemd now actually loads `.env` (the old documented file was not loaded), and install restricts it to 0600. Quote timestamp ≤30 min plus fresh fetch required; cached/outage/demo/undated/extended-session prints do not notify. Dedupe/cooldown persist in `/var/lib/econ/telegram-state.json`; token rotation does not replay to the same chat. Bounded 10 s HTTPS POSTs, no redirects, no raw token/error-body logging, 429 `retry_after`, no immediate ambiguous POST retry. Best-effort, not guaranteed/exactly-once delivery. `/api/status.telegram` is secret-free. Setup helper supports offline check, chat discovery and explicit test. No live Telegram request was possible from this sandbox; owner must verify on the LXC. Falls/7-day alerts are not included. |
| D28 | Offline test suite vs. deployment state (2026-11-02, Session 21) | **The offline suite must never read `/opt/econ/.env`; tests pass an explicit `--env-file`, and the README documents a read-only gate triage path.** | The auto-updater's gate runs `python3 -m unittest discover -s tests` inside the live checkout, where the ignored `.env` exists. `tests/test_telegram_alerts.SetupTests` invoked `tools/telegram_alert.py --check` with no `--env-file`, so it parsed the *production* settings: an enabled-but-incomplete credential pair (exit 1) or a syntax the loader rejects (`export KEY=…`, a trailing comment after a quoted value) failed the test, and `auto_update.sh` rolled a good revision back to `d4de6d8` without restarting the service. A `git archive 48151c17` copy has no `.env`, which is exactly why the same commit passed 202/202 there. `.env` is configuration, not code; the CLI keeps validating it (`--check` still exits 1 when enabled with bad credentials) and `DeploymentCheckoutTests` now reproduces the deployed layout (code + hostile `.env`) in a temp dir so the gate cannot regress |

| D29 | Pick tab — best-pick planner (2026-11-05, Session 22) | **`/pick` + `/api/pick` + `summary["pick"]`, derived entirely from the cached Stocks screen (no new provider, no new cache key). Ranks for buyability, then prints a buy zone, hard stop, two take-profits, a hold range and a Malaysian-time entry window.** | Owner asked for a tab that picks the best stock from the selection, says what price to buy at, the suitable time to buy **in Malaysian time**, and an estimated sell price after buying. Implemented as a pure function over data already fetched: `score = 0.35 trend + 0.25 buyable-now + 0.20 calm + 0.10 shallow drawdown + 0.10 liquidity`; trend and buyable-now are min-max normalised inside the list, while the three risk terms use fixed bounds (vol 90→30%, drawdown −30→−5%, dollar volume $3M→$300M) so an outlier cannot win by being the only extreme value; names above `ECON_PICK_MAX_VOL` (120%) get no plan and are counted. Level maths is a single printed rule: one-session σ = vol20 ÷ √252; plan width = 2σ floored at 2.5% and capped at 8%; buy zone = close − 0.6σ (never below SMA20); stop = reference − one width; TP1 = +1.4 widths, TP2 = +2.3 widths; do-not-chase and invalidation lines are explicit. Timing converts the next weekday U.S. session to MYT every render (21:30–04:00 summer, 22:30–05:00 EST; preferred first 90 min, avoid final 30) and states the clock state, date and countdown, because a U.S. listing cannot be bought on a Malaysian clock. Net percentages subtract an assumed `ECON_PICK_COST_PCT` 0.35% round trip (owner-editable, not a fee quote). Every candidate in the table gets the same numbers so the choice stays the owner's; the verdict sentence says "in zone" / "wait" / "void", and a "wait" headline names the next buyable name. No forecast, no expected return, no broker integration, no new upstream. |

Data-source rules: market data stays free/key-less; every source fails independently (panel shows
"awaiting data"/stale badge, board never breaks); polite fetch cadence via cache TTLs.
D27 exception: optional outbound Telegram delivery requires the owner's bot token,
kept only in server-local `.env`; it adds no market-data provider.

| D30 | Index drawdown tab | **`/drawdowns` and `/api/drawdowns`; latest daily value vs highest close in available history** | Yahoo max-history first; FRED up to 10 years for S&P 500, Nasdaq 100 and Dow; MSCI World USD price-return Yahoo only. History coverage is explicit, so no limited peak is falsely represented as a verified all-time or intraday record. Independent per-index hourly caches retain and flag stale readings. No ETF proxy. |
| D31 | Live drawdown reconciliation (dual highs + 5-min quote overlay + OHLC/MSCI cascade) | **Show live / ~15m index points against BOTH intraday high and daily closing high side-by-side; fix Yahoo `range=max` monthly coercion; add Sina/Nasdaq/Tencent OHLC + official MSCI `990100 USD STRD` + 5-min `drawdown_quotes`** | Fixes `/drawdowns` diverging from live figures on the LXC where Yahoo HTTP 429 forced US indices onto 1–2-day-lagging FRED closes and dropped MSCI World, and where `range=max&interval=1d` returned monthly (`1mo`) candles. Yahoo now uses `period1=0&period2=<now>&interval=1d` (rejecting non-`1d` granularity); US indices fall back across Sina `.INX`/`.NDX`/`.DJI` daily OHLC → Nasdaq `NDX` OHLC → Tencent `us.INX`/`us.NDX`/`us.DJI` raw K-line OHLC → FRED; MSCI World falls back to `app2.msci.com` `getLevelDataForGraph` (`990100`, `USD`, `STRD`, `baseValue=false`, daily closes since 1997 — never an ETF or total return). `drawdown_quotes` (`TTL=300`) overlays Sina `gb_$inx,gb_$ndx,gb_$dji` → Nasdaq → Tencent → Yahoo quotes every 5 min. |
| D32 | Gold drawdown peak correction (2026-11-22) | **Gold card searches the deepest available daily OHLC history (Yahoo `GC=F` → Stooq `xauusd` OHLC → CoinGecko PAX Gold closes), never the 90-day-capped quote cascade** | Owner reported the gold card's highest value as **4,672.31**, while gold's actual record is ~$5,590–5,602 on 2026-01-28. Root cause: `fetch_gold_drawdown` reused `stooq_history()` — a close-only cascade whose last-resort CoinGecko provider hard-capped `days` to 90. On the LXC Yahoo 429s and Stooq times out, so only ~3 months of closes were searched and the January 2026 record fell outside the window; the intraday-high column was also permanently blank because every gold source was close-only. Fix: new `sources.gold_drawdown_history()` (Yahoo `GC=F` full-history OHLC → Stooq `xauusd` OHLC → CoinGecko closes up to 365 days), `GOLD_HISTORY_DAYS` raised to 3650, a `gold-deep-ohlc` cache marker that forces an immediate refresh of pre-upgrade gold entries, and a `--doctor` §[12/12] gold cascade probe. Demo data now includes a deterministic January 2026 record run-up so offline previews show the corrected peak. |
| D33 | Market Pulse tab — Stocks & Precious Metals drivers + world news (2026-12-04) | **`/pulse` + `/api/pulse` + `summary["pulse"]` + `/` glance strip (`dashboard/pulse.py`). Pure macro/ratio synthesis from existing board caches + 5-stream RSS cascade (Google News → Bing News → Yahoo Finance RSS, 30-min TTL, isolated `pulse_news:*` breakers).** | Owner asked for a finance/world-economics review and a layman-friendly tab/layout showing news snippets and world happenings that influence stock and precious-metal prices at a glance. Built with zero new unproven third-party hosts: macro force scorecards (Precious Metals vs Stocks across real yields, inflation/oil, yield curve/GDP, equity breadth + Copper/Gold, USD + MYR shield) and cross-asset ratios (Gold/Silver ratio, S&P 500 priced in Gold, indicative Gold & Silver `RM/gram` + Silver `RM/100g`) derive strictly from cached board series with zero extra network I/O; world & bullion news reuses the LXC-verified Google News → Bing News RSS endpoints (`news.parse_feed`) across 5 curated topics (`metals`, `rates_fed`, `inflation_economy`, `geopolitics_energy`, `stocks_tech`), dropping undated items, cross-deduplicating across streams, attaching transparent keyword-based textbook transmission tags ("Usual channel", never AI sentiment or advice), and degrading to `<6h` cached snippets on transient RSS failures without polluting `/` board errors. `--doctor` gained §[13/13] (`_doctor_pulse_news`). |

## 4. Architecture

```
dashboard/
  app.py        HTTP server (ThreadingHTTPServer) + disk-backed cache + 4-worker refresher
                + pre-flight step: warm_providers() then prefetch_yahoo() before the fan-out
  config.py     panels/symbols/TTLs plus the 32-symbol US stock watchlist and filters
  sources.py    quote/rates cascades + transport/breakers + US stock-history cascade
                (Sina daily K -> Nasdaq historical -> Tencent K-line per host ->
                volume-aware Yahoo batch -> Stooq .us) with per-host breakers,
                WAF body capture, pacing + request budget for the stock screen;
                CLI diagnostics (`python3 sources.py` / `--doctor`, 10 sections)
  demo.py       same backend signatures with synthetic data (ECON_DEMO=1); stock bars
                are explicitly demo-only and must never be treated as live picks
  charts.py     server-side SVG: sparkline(), line_chart(), dual_line_chart()
                (two year-indexed series, gaps never interpolated)
  render.py     single-page HTML/CSS builder (dark theme, source & stale badges,
                investment-briefing strip under the header,
                footer "source issues" + "upstream health" lines, auto-refresh);
                Stocks tab renders the 7-day movement strip, per-card sparkline and
                linked headline list (http(s)-only hrefs, escaped text)
  briefing.py   posture + signal cards from the summary dict already in memory
                (curve, policy real-rate proxy, CPI, GDP, index breadth). No I/O
  economy.py    Economy 101 view model: per-country stats + rule-based layman
                reads (growth/inflation/unemployment/trade thresholds), US-vs-MY
                comparisons, ringgit/rate-gap/trade transmission cards,
                household explainers, glossary. No I/O — reads the summary dict
  pulse.py      Market Pulse view model + 5-stream macro/bullion RSS fetcher:
                Precious Metals vs Stock Market force scorecards, Gold/Silver &
                S&P/Gold ratios + indicative Gold & Silver RM/gram, 6 layman
                macro driver cards, Google -> Bing -> Yahoo RSS snippets under
                isolated `pulse_news:*` breakers, and 7-row layman cheat-sheet
  alerts.py     opt-in Telegram sharp-rise delivery from fresh displayed quotes;
                plain-text batching, per-chat/session dedupe, persistent cooldown,
                secret-safe errors; never changes screening/ranking or sends on page views
  news.py       recent headlines for the displayed tickers: Google News RSS ->
                Bing News RSS -> Yahoo Finance RSS, window/relevance/dedup filters,
                per-symbol errors, shared provider breakers. Context only — the
                screen never reads it back
  stocks.py     technical watchlist scoring, $5-$50/volume/freshness/trend filters,
                observed volatility/drawdown risk buckets, every-passer output capped
                at MAX_RESULTS=7 (ceiling 32); seven-day return/range/recent bars and
                a screen-level `week` breadth summary
  app.py        also stamps the stock screen with its refresh cadence
                (`_with_stock_refresh_meta`: interval, last check, next check)
tests/test_sources.py    51 stdlib unittests — cascade, breakers, FRED gate/cache, transport
                         (incl. error-body capture), Yahoo cookie+crumb, CNBC parsing &
                         caching, Treasury headers, stock-history doctor probes, rendering
tests/test_stock_screen.py 43 stdlib unittests — filters, rank cap (7/ceiling), freshness,
                           risk labels, refresh cadence, Sina/Nasdaq/Tencent/Yahoo parsers,
                           5-stage provider cascade, WAF detection + per-host breaker
                           isolation, pacing/budget, cached-screen degrade + badge
tests/test_stock_news.py  27 stdlib unittests — RSS/Atom parsing, window/relevance/dedup,
                          fallback cascade + breakers, unsafe links, 7-day metrics and
                          breadth, page rendering and escaping; no network
tests/test_briefing.py   4 stdlib unittests — defensive/constructive/empty posture + page strip
tests/test_economy.py    31 stdlib unittests — World Bank annual-series parser (multi-country,
                          sorting, nulls, bounded window, bad payloads), layman signal
                          thresholds, US-vs-MY view model (policy provenance, ringgit
                          direction, rate-gap wording, household numbers), page rendering +
                          escaping + awaiting-data state, dual_line_chart gaps/labels, and
                          the app-level per-indicator fetch (one failure ≠ blank tab)
tests/test_asia_quotes.py 2 stdlib unittests — Tencent/Sina parsers and cascade preference
tests/test_stock_quotes.py 10 stdlib unittests — U.S. session clock states, Sina/Nasdaq/Tencent
                           delayed-quote parsers & batch cascade, `stock_quote:*` breaker
                           isolation, overlay-only rank preservation, indicative MYR on
                           delayed quotes, cold-boot warm ordering, cached fallback, and demo mode
tests/test_auto_update.sh 17 bash assertions — offline, throwaway git repos: up-to-date
                           no-op, update applies + runs install.sh, dry run, wrong-branch
                           refusal, local edits discarded, lock contention (bash tests/test_auto_update.sh)
tools/telegram_alert.py  offline --check (default), explicit --discover-chats / --test;
                         reads ignored .env without shell execution; never prints the token
tests/test_telegram_alerts.py 29 offline tests — threshold/freshness/demo guards, batching,
                             restart/chat dedupe, partial delivery, cooldown, secret-safe
                             transport, setup CLI, background-only app integration
tools/sim_lxc_network.py replays the LXC's measured latencies against the real cascade
tools/warm_ab.py         times warm_all() for any checkout (A/B comparisons)
tools/auto_update.sh     unattended updater for cron (D21): fetch -> compare with
                         origin/main -> reset --hard -> install.sh, only on change;
                         flock-serialised, dry-run mode, refuses the wrong branch
systemd/econ-dashboard.service
install.sh      idempotent server bootstrap (apt python3 + curl → unit → enable → restart)
uninstall.sh
.env.example    optional overrides + Telegram setup; real .env is ignored and mode 0600
```

- `/` board · `/summary` macro summary · `/economies` Economy 101 (US vs Malaysia explainer) ·
  `/stocks` ranked watchlist (every passer, up to 7, with 7-day movement and recent headlines) ·
  `/api/summary` JSON (includes `stock_screen` and `economy`) · `/api/economies` explainer JSON ·
  `/api/stocks` screen JSON (`week`, `news`) · `/api/status` freshness probe · `/healthz` probe
- Stock screen cache TTL: 1 h (page shows the cadence and next check time); US daily bars are
  retrieved Sina → Nasdaq → Tencent (per host) → one batched Yahoo request → Stooq, at most
  four concurrent fetches, per-host pacing with jitter and a 128-request budget per refresh.
  It only returns current, sufficiently liquid names passing the configured price/trend
  filters; during a total source outage the persisted last-good screen is served with a
  `cached · sources blocked · data as of <date>` badge instead of blanking.
- Each refresh cycle: **pre-flight** (probe stooq hosts 3 s, one batched Yahoo spark request for
  stale Yahoo-mapped symbols) → 4-worker fan-out over fast macro sources first, then market quotes
- Disk cache (`/var/tmp/econ-dashboard-cache.json`) keeps last good data across `systemctl restart`
- Failed fetch keeps last good data and surfaces a ⚠ source-issue line in the footer
- Charts are inline SVG — **no CDN, works fully offline on LAN** once data is cached

## 5. Ops runbook (on the server)

**Deployment is now automatic (D21).** Once `install.sh` has been re-run on the LXC,
`/etc/cron.d/econ-update` runs `tools/auto_update.sh` every 30 min and deploys whatever is on
`origin/main` — no approval step per change. The second caveat still stands: the current Arena
follow-up branch is **not** on `main`, so nothing from it reaches the box until the PR is merged;
do not point the cron branch at a session branch during development.

```bash
# Automatic path (what cron does): fetch -> compare -> reset --hard -> install.sh, on change only
sudo /opt/econ/tools/auto_update.sh                          # run it now
ECON_UPDATE_DRY_RUN=1 sudo /opt/econ/tools/auto_update.sh    # report only, change nothing
tail -f /var/log/econ-update.log                             # update log (UTC timestamps)
sudo rm -f /etc/cron.d/econ-update                           # stop unattended updates again

# Manual deploy (still valid; overwrites local edits in /opt/econ)
cd /opt/econ
git fetch --all
git reset --hard origin/main
./install.sh

# Change the auto-update schedule (then re-run install.sh, or just edit the cron file)
sudo ECON_UPDATE_SCHEDULE='0 * * * *' /opt/econ/install.sh   # hourly instead of every 30 min

# Test upstream data sources directly from the LXC
python3 /opt/econ/dashboard/sources.py             # quick: one check per panel (incl. stock:PFE)
python3 /opt/econ/dashboard/sources.py --doctor    # exhaustive: every provider and mapped
                                                   # FRED series/fallback + breaker report;
                                                   # §[9/10] probes Sina/Nasdaq/both Tencent
                                                   # stock-history hosts (status + body head);
                                                   # §[10/10] probes the three headline feeds

# Offline tests (no network needed; faked transport)
cd /opt/econ && python3 -m unittest discover -s tests -v

# Telegram setup (D27): keep credentials only in /opt/econ/.env, never CLI args
cd /opt/econ && python3 tools/telegram_alert.py --check             # offline
sudo python3 tools/telegram_alert.py --discover-chats              # after messaging bot
sudo python3 tools/telegram_alert.py --test                        # explicit real send
# Then set ECON_TELEGRAM_ENABLED=1 in .env and restart the service
sudo systemctl restart econ-dashboard
curl -s localhost:8080/api/status | python3 -c 'import json,sys; print(json.load(sys.stdin)["telegram"])'

# Check API summary, stock screen (up to 7 passers) and its refresh cadence, and service logs
curl -s localhost:8080/api/stocks | python3 -c "import json,sys; s=json.load(sys.stdin); print(s['status'], '|', s['message']); print('data date', s['data_date'], '| source', s['source']); print('checked', s.get('checked_at_utc'), '| next check in', s.get('next_check_in_seconds'), 's | interval', s.get('refresh_interval_seconds'), 's'); w=s.get('week') or {}; print('7-day: avg', w.get('average_ret7_pct'), '| up/down', w.get('up'), w.get('down'), '| best', w.get('best'), '| worst', w.get('worst')); n=s.get('news') or {}; print('news:', n.get('status'), '|', n.get('message'), '|', (n.get('coverage') or {}).get('with_headlines'), 'of', (n.get('coverage') or {}).get('symbols'))"
curl -s localhost:8080/api/stocks | python3 -c "import json,sys; s=json.load(sys.stdin); [print(c['symbol'], 'ret7', round(c.get('ret7_pct') or 0,2), '|', len((s.get('news') or {}).get('items',{}).get(c['symbol'],[])), 'headlines') for c in s.get('candidates',[])]"
curl -s localhost:8080/api/summary | python3 -c "import json,sys; s=json.load(sys.stdin); print('indices:',sum(q is not None for q in s['indices']),'/',len(s['indices']),'| commodities:',sum(q is not None for q in s['commodities']),'/',len(s['commodities']),'| fx:',len(s['fx']),'/',8,'| cpi:',len(s['cpi']),'| gdp:',len(s['gdp']),'| curve pts:',len(s['curve'])); print('stock screen:',s['stock_screen']['status'],s['stock_screen']['source'],s['stock_screen']['data_date']); print('errors:',s['errors']); print('providers:',[(p['provider'],p['state'],p['retry_in']) for p in s['providers']])"

# Economy 101 tab: which annual series loaded for each country, and the policy provenance
curl -s localhost:8080/api/economies | python3 -c "import json,sys; e=json.load(sys.stdin); print('has data:',e['coverage']['has_data'],'| newest year:',e['coverage']['latest_year']); [print(c['code'],{k:(v['year'],v['value']) for k,v in c['latest'].items()},'| policy',c['policy']['value'],'manual' if c['policy']['manual'] else 'live') for c in e['countries']]; print('indicator coverage:',{k:(v['countries_with_data'],v['expected']) for k,v in e['coverage']['indicators'].items()}); print('errors:',e['coverage']['errors'])"
curl -s localhost:8080/api/stocks | python3 -m json.tool
journalctl -u econ-dashboard -n 30 --no-pager
```

Preview (no network needed): `ECON_DEMO=1 python3 dashboard/app.py` → sample data.

## 6. Current status

- [x] **Market Pulse tab (`/pulse`, `/api/pulse`, and `/` glance strip) implemented on `arena/8204cf36-econ` (D33, 2026-12-04) — ready to merge & auto-deploy via cron.** Connects live macro forces and relative-value ratios (Gold/Silver ratio, S&P 500 priced in Gold, indicative Gold & Silver `RM/gram`) with 5 curated world & bullion RSS streams (`Google News -> Bing News -> Yahoo Finance`, 30-min TTL, isolated `pulse_news:*` breakers), per-headline textbook transmission tags, and a 7-scenario layman cheat sheet. **297/297** Python tests (10 new in `tests/test_pulse.py`) and **22/22** updater shell assertions pass; `--doctor` gained §[13/13] (`_doctor_pulse_news`). Live RSS verification on the LXC remains owner-side after merge (`python3 /opt/econ/dashboard/sources.py --doctor` §[13/13]).
- [x] **Inflation-meter fallback fixed on `arena/37156a56-econ` (2026-11-28) — merged PR #30 (`e677132`).** The `/summary` meter no longer falls back to `cpi[0]` (the highest-inflation country, because the World Bank list is sorted by value); it uses the **US** row only, labels it `US CPI · <year>`, and explains that the breakeven did not load. The gauge prints the real number (8.0% stays 8.0%, not a clamped 5.0%) and its colour bands now match the caption (green <2, amber 2–3, red >3). Demo annual series are labelled from a fixed 2014 → 2025 range, fixing the one-year shift that put the US 8.0% spike in 2021. **287/287** offline tests pass (8 new in `tests/test_inflation_meter.py`).
- [ ] **Drawdowns live-reconciliation upgrade implemented on `arena/bcd63a4d-econ` (D31, 2026-11-21) — ready for merge & LXC verification.** Fixes `/drawdowns` mismatch against live market numbers: (1) replaced Yahoo `range=max&interval=1d` (which Yahoo silently coerces to `1mo` monthly bars) with `period1=0&period2=<now>&interval=1d` + strict `dataGranularity == "1d"` check; (2) added multi-source daily OHLC cascade (`Sina .INX/.NDX/.DJI` → `Nasdaq NDX` → `Tencent raw kline us.INX/us.NDX/us.DJI` → `FRED`) plus official MSCI `getLevelDataForGraph` (`990100 USD STRD`, closes since 1997) when Yahoo 429s on the LXC; (3) added 5-min `drawdown_quotes` live/~15m index quote overlay (`Sina gb_$inx,gb_$ndx,gb_$dji` → `Nasdaq` → `Tencent` → `Yahoo`, `ECON_DRAWDOWN_QUOTES=1`); (4) side-by-side **Intraday high** and **Closing high** peaks & drawdowns on `/drawdowns` and `/api/drawdowns`, immediate post-upgrade refresh of legacy close-only `cache.json` entries, breaker reset on `?refresh=1`, and `--doctor` §[12/12] (`_doctor_drawdowns`). **258/258** Python tests + **22/22** updater shell assertions pass.
- [x] **Index drawdown tab implemented** on `arena/62c27993-econ` (merged PR #24 & PR #25): four cards, per-index cache, Yahoo max-history and FRED fallback for US indices, `/api/drawdowns`, offline demo and tests.

- [ ] **Pick tab implemented on `arena/aaf28157-econ` (D29, Session 22) — not deployed, not live-verified.** `/pick` + `/api/pick` turn the cached Stocks screen into one ranked best pick with a buy zone, hard stop, two take-profits, a hold range and a Malaysian-time entry window. No new provider, no new cache key, no broker access; DEMO conversion to MYR stays disabled and cached/stale states are badged. **234/234** offline tests pass (30 new). Owner-side check after merge is listed in the Session 22 log.
- [ ] **Auto-updater test-gate failure diagnosed and fixed on `arena/a1242f8e-econ` (D28, Session 21) — not yet merged/deployed.** Cause: the offline suite read the ignored `/opt/econ/.env` through `tools/telegram_alert.py --check`, so a server-local credential/syntax state failed a unit test and `auto_update.sh` rolled back to `d4de6d82` (service never restarted). Fix: hermetic `--env-file` in the test + `DeploymentCheckoutTests` (deployed-layout copy with four `.env` variants). **204/204** unit tests, **22/22** updater assertions, compile clean. No production code, updater logic, threshold, freshness, dedupe, or rendering change. Owner-side confirmation of the original failure mode is in `/var/log/econ-update.log` (README triage section).
- [ ] **Telegram sharp-rise alerts implemented on `arena/a1242f8e-econ` (D27, Session 20) — not live-verified or configured with credentials.** Default off; same +3% rise trigger as the badge, displayed picks only, fresh regular-session quotes, once per ticker/session. New `dashboard/alerts.py`, `tools/telegram_alert.py`, 29 offline tests; **202/202** unit tests and **22/22** updater assertions pass. systemd unit verification passes. `.env` is now loaded by systemd and preserved outside tracked code; persistent dedupe lives in `/var/lib/econ`. **Owner action:** deploy via merge, create bot with BotFather, fill server `.env` privately, discover chat, send explicit test, enable and restart. See README §Telegram stock alerts. Sandbox cannot reach `api.telegram.org`; no claim of live delivery.
- [x] **Delayed US stock quote overlay is now in the starting `main` baseline (D26, PR #19 / `b10ad53`).** Live LXC verification is still owner-side, not independently confirmed this session. `/stocks` and `/api/stocks` now overlay ~15-minute-delayed keyless US quotes onto the displayed picks every 5 minutes (`TTL["stock_quotes"] = 300`, Sina `hq.sinajs.cn/list=gb_...` 1-request batch → Nasdaq `/api/quote/{SYM}/info` → Tencent `qt.gtimg.cn/q=us...` → Yahoo `v8/finance/chart` meta) while keeping the daily-close filter and rank order completely unchanged (`TTL["stocks"] = 3600`). Cards show the delayed USD price (`~15m delayed` pill), intraday `$`/`%` move vs previous close, day range, optional extended-hours print, U.S. session state, MYT timestamp + source, indicative MYR conversion, and an explicit `Screen close` anchor. `--doctor` gained §[11/11] (`_doctor_stock_quotes`), `/api/status` gained `stock_quotes`, and `ECON_STOCK_QUOTES=0` / `ECON_STOCK_QUOTE_TTL=300` configure the overlay. **Sandbox cannot reach Sina/Nasdaq/Tencent**, so after merge verify on `root@econ` with `python3 /opt/econ/dashboard/sources.py --doctor` §[11/11]. Tests: **173/173** stdlib unittests pass.
- [x] **Economy 101 tab merged to `main` via PR #17 (`929f79f`, D25, Session 18).** `/economies` page + `/api/economies` JSON explain the US and Malaysian economies in plain English: four annual World Bank indicators per country (growth, inflation, unemployment, trade openness) with one-sentence reads and threshold-based layman notes; two-line US-vs-MY SVG charts for growth and inflation over 12 years plus a trade-openness bar comparison; a USD/MYR chart; cards on the transmission channels (ringgit, Fed/OPR rate gap, imported inflation, energy & palm oil, chips/AI cycle, risk-off dollar flows); "if you live in Malaysia / the United States" household explainers; and a glossary. Fed funds is live (FRED `DFF`); **Malaysia's OPR is a manual config value** (`ECON_MY_OPR` / `ECON_MY_OPR_AS_OF`, currently 3.00% as of 2023-05-03) labelled "manual reference" with a bnm.gov.my link. Malaysia was also added to `WB_COUNTRIES`, so the board's macro bars and the Summary tab now list it. **Sandbox cannot reach `api.worldbank.org`, so the MY World Bank series has not been live-verified** — check `python3 /opt/econ/dashboard/sources.py --doctor` §[1/11] (probes `wb history growth (US/MY)` and `wb history trade (US/MY)`) on the LXC.
- [x] **Stocks tab FIXED, deployed and live-verified (D24 — PR #14, `59f6972`, Session 16).** Deployed 2026-10-21 01:00 UTC via `cd /opt/econ && git fetch --all && git reset --hard origin/main && ./install.sh` on `root@econ`; service restarted clean; `/etc/cron.d/econ-update` installed so **D21 is now ACTIVE** (future merges auto-deploy within ~30 min). **Doctor `2026-10-21T01:00:34+00:00` §[9/10] US stock history 5/5 PASSED, all providers agree on PFE close 30.11:** Sina daily K PFE: HTTP 200, 10734 rows, last 2026-10-20 = 30.11 (3.83 s; body starts with a `/*<script>location.href='//sina.com';</script>*/` prefix before `var s=(` which the parser tolerates); Nasdaq historical PFE: HTTP 200, 162 rows, last 2026-10-20 = 30.11; **BOTH Tencent K-line hosts HTTP 200 with 131 rows** (payload uses `day`, last 2026-10-20 = 30.11) — the 501 WAF block seen at ~00:20 UTC was **intermittent, not permanent** (burst-triggered); cascade probe: Sina daily K, 130 rows. No `sina`/`nasdaq`/`tencent_kline` breakers tripped. Sina returns full history per symbol (~10.7k rows for PFE) so payload size/latency is a watch item only. **`/api/stocks` live check still to confirm with the owner** — run `curl -s localhost:8080/api/stocks | python3 -c "import json,sys; s=json.load(sys.stdin); print(s['status'], '|', s['usable_history_count'], '/', s['universe_size'], '|', s['source'], '|', s.get('history_providers'), '| candidates:', len(s['candidates']))"` — expected `ok | 32 / 32 | Sina daily K | ['sina']` (or `['sina','nasdaq']` if Nasdaq also served) and `http://192.168.0.149:8080/stocks` should show cards + headlines + "32/32 tickers with usable history". **Sandbox has no egress to any market host** (Sina/Nasdaq/Tencent still die at TLS handshake here), so this LXC doctor output is the live evidence; headlines verified separately below.
- [x] **Tests (Session 17 baseline): 131/131** stdlib unittests passed then (freshness-status and limited-coverage briefing cases included); the current checkout passes **162/162** — see the D25 bullet above; `python3 -m py_compile dashboard/*.py tests/*.py` passes. The updater regression script passes **22/22** assertions, including rollback when the test gate fails. Demo smoke checks covered `/`, `/summary`, `/stocks`, `/api/summary`, `/api/stocks`, `/api/status`, and `/healthz` (all HTTP 200); demo values are synthetic, not live-provider evidence.
- [x] **Recent headlines + 7-day price movement added (Session 15), merged into `main` as `b6b9977` via PR #13 — live-verified Session 17.** `/stocks` now shows a 7-day movement strip (average, up/down/flat, strongest/weakest over the displayed names), a per-card 12-session sparkline, `1 day`/`7 days`/`20 sessions`/`60 sessions` stats, the 7-day high/low range, and up to three recent headlines per ticker. New `dashboard/news.py` (Google News RSS → Bing News RSS → Yahoo Finance RSS) with a 7-day window, ticker/company relevance, title dedup, per-symbol error strings, and shared circuit breakers; `--doctor` gained §[9/9] (now §[10/10] after Session 16 renumber). `stocks.py` computes `ret7_pct`/`week_start`/`week_end`/`week_high`/`week_low`/`recent_bars` and a screen-level `week` summary. Filters, ranking, risk buckets, universe, provider cascade for prices, and the 1 h screen TTL are unchanged. Headlines are context only: they are fetched **after** ranking and are never read by the screener. `ECON_STOCK_NEWS=0` disables them; `ECON_STOCK_NEWS_DAYS` (1–30) and `ECON_STOCK_NEWS_PER_SYMBOL` (1–5) tune them. **Live verification 2026-10-21T01:00:34+00:00 — doctor [10/10] Headlines 2/3 PASSED:** Google News RSS OK (35 items, newest 2026-10-20T17:53Z), Bing News RSS OK (11 items), Yahoo Finance RSS 429 (same IP-level Yahoo block as the stock cascade). Session 15's open question is closed: headlines work via Google (primary) → Bing (fallback); Yahoo is breaker-cooled and never blocks the screen.
- [x] **Tests:** **106/106** stdlib unittests pass in this checkout (79 before this session; 27 new
  in `tests/test_stock_news.py`), plus `py_compile`. Demo headlines are generated locally
  (`DEMO headline …`, no links) and are not evidence of real news.
- [x] **Unattended auto-update ACTIVE (D21) — cron installed 2026-10-21 01:00 UTC.** `tools/auto_update.sh` + `install.sh` writes `/etc/cron.d/econ-update` (default `*/30 * * * *`, log `/var/log/econ-update.log`) on every install. Owner ran `git fetch --all && git reset --hard origin/main && ./install.sh` at 01:00 UTC; the cron file now exists (`root /opt/econ/tools/auto_update.sh >> /var/log/econ-update.log 2>&1`, `644`), so **any merge to `main` auto-deploys within ~30 min**. Tracks `origin/main` only. `flock` serialised, branch guard, import smoke test gate. Remove with `rm -f /etc/cron.d/econ-update` if needed.
- [x] **Stocks display cap raised 3 → 7 (Session 13, `arena/83ffb2c7-econ`), deployed via PR #11 and live on `main` (`59f6972`).** `/stocks`, `/api/stocks`, and `/api/summary.stock_screen` now list **every** ticker that passes, ranked, up to `ECON_STOCK_MAX_RESULTS` (default 7, hard-clamped to 32). Filters, ranking, risk buckets, and the universe are unchanged; `eligible_count` is still reported in full and printed on the page when the list is capped. Nothing else about the screen changed.
- [x] **Update-frequency question answered (D20), deployed and live.** The screen re-checks providers at most every 60 min (`TTL["stocks"]`) on the 5-min board cycle, and a failed refresh is skipped until it is 1 h old; its inputs are *daily* bars, so the numbers only change after the U.S. close (~04:00–05:00 MYT). Kept the 1 h TTL and instead surfaced the cadence in the UI and the API (`refresh_interval_seconds`, `checked_at_utc`, `next_check_in_seconds`). Visible on `/stocks` as "Refresh cadence: providers re-checked at most every 60 min …" and in `/api/stocks`.
- [x] **Stocks baseline is merged in `cddd673` and owner-reported live on the LXC:** as of 2026-10-13, the page reports 32/32 tickers with usable history, latest daily bar 2026-10-12, Tencent K-line, seven screen-passers and at most three displayed. This is owner-provided status, not independently queried from this sandbox.
- [ ] **Earlier Stocks follow-ups on `arena/a5e9894b-econ` are not deployed:** explicit MYT/U.S. Eastern clocks, optional fresh-reference MYR equivalents, Moomoo Malaysia availability/fee links and limitations, minimum-history-based coverage, and clearer partial-provider diagnostics. No broker integration or order automation.
- [x] **Summary tab, Gold read, and recession meter are present in this checkout.**
- [x] **Tests (history):** merged Stocks baseline passed 63 tests; the follow-up passed 70; Session 15 reached 106/106; Session 17 reached 131/131; **Session 18's checkout passes 162/162** standard-library tests plus `py_compile`. Demo quote and headline data are synthetic and are not evidence of live picks or live news.
- [x] **Tencent/Sina index fallback (v0.7) deployed on `192.168.0.149` at `5fd45e6`.**
  Doctor `2026-10-08T02:09:21+00:00` §[8/8] **5/5 passed**: Shanghai `tencent:sh000001`
  3852.02 @ 2026-10-08, Hang Seng `tencent:hkHSI` 24069.56 @ 2026-10-08, FTSE
  `tencent:ukUKX` 10458.5 @ 2026-10-07, DAX `sina:b_DAX` 25104.36 @ 2026-10-07,
  Euro Stoxx `sina:b_SX5E` 6180.3 @ 2026-10-08. Yahoo still 429, CNBC still 500, Stooq
  still timeout; NY Fed and ECB fallbacks green again (8/8). Board should now be 9/9 indices.
- [x] **Investment briefing (v0.6) merged as PR #7 (`c2dc6b9`) and seen live** at
  `http://192.168.0.149:8080` on 2026-10-08 01:31 UTC — posture Cautious, curve 0.51%,
  Fed funds 3.88%, real-rate proxy 1.52%, markets 1/4 up with 5 index cards awaiting data.
- [x] **PR #5 (v0.5) merged to `main` (`e22471c`) and deployed on `192.168.0.149`** —
  confirmed by owner's `--doctor` output at `2026-10-08T01:13:43+00:00`
  (this run has the 7-section doctor with `crumb handshake` + §[6/7] CNBC probes, i.e. v0.5 code).
- [x] **Live post-merge measurements (2026-10-08T01:13:43+00:00) — both v0.5 hypotheses falsified:**
  * FX & macro: **4/4 passed** — stable. Frankfurter `.app` 1.08 s / `.dev` 0.33 s
    (-> 2026-10-07); World Bank CPI 0.15 s (-> 2.95), GDP 0.13 s (-> 2.16). Unchanged values.
  * Rates & curve: **6/8 passed** (was 8/8 at 00:52). FRED primaries all OK in 0.13–0.51 s
    (`DFF` 3.88 @ 2026-10-06, `ECBDFR` 2.5 @ 2026-10-07, `T10Y2Y` 0.51, `T10YIE` 2.36) and both
    Treasury fallbacks OK (10y-2y 1.77 s -> 0.51, breakeven 2.91 s -> 2.36). **New failures are
    fallback-only:** `nyfed EFFR` SSL connection timeout (5.01 s) and `ecb DFR` operation timeout
    (10.01 s) — board unaffected while FRED primaries answer, but re-probe to see if transient.
  * FRED quote series: **11/11 passed** (0.10–0.56 s) — identical to 00:52 run. Daily Brent
    125.44 (2d old), DJIA 51179.87 / SP500 7801.77 / NIKKEI225 70035.71 (1d old),
    NASDAQ100 31224.69 (2d old); monthly IMF set still 99d old, accepted by the 120-day gate.
  * Yahoo Finance: cookie set (1.23 s) but **`crumb handshake` itself returns HTTP 429**
    (0.23 s, `query2`) — proving an **IP-level rate limit**, not a missing-auth problem.
    All v8 charts (`^GSPC` 0.35 s, `^GDAXI` 1.64 s, `^HSI` 1.48 s) and spark batch (1.18 s)
    still 429. Breaker: `yahoo: cooling retry_in=879s`.
  * CNBC: **0/6 passed — all HTTP 500** (not the predicted 403): `.GDAXI` 2.58 s, `.FTSE` 0.15 s,
    `.HSI` 0.11 s, `.SSEC` 0.12 s, `.STOXX50E` 0.09 s, batch 1.18 s. Fast failures suggest the
    request reaches CNBC but the server errors — symbol format / params / endpoint drift suspect,
    not a timeout. Breaker: `cnbc: degraded retry_in=0s`.
  * Stooq still dead (3× 5.01 s connect timeouts). CoinGecko live: PAX Gold 4133.21 (+0.2% vs
    4123.7), Kinesis Silver 60.79 (+1.0% vs 60.2), both <0.5 s and dated 2026-10-08.
  * Board coverage on LXC (unchanged from PR #4): Commodities 8/8, FX 8/8, CPI 7/7, GDP 7/7,
    Rates & Curve 100% (via FRED + Treasury). **Indices still 4/9** — `^stx`, `^dax`, `^ukx`,
    `^shc`, `^hsi` remain unpopulated.
- [x] Session 6 (`arena/cda0bd47-econ`): **docs-only** — no code changes. Handoff updated with
  the post-merge verdict; D13 recorded; §7/§8 rewritten around the trim-vs-investigate decision.
- [x] This session (`arena/invest-briefing`): briefing strip + `/api/summary.briefing` + tests.
  Does not change the index-coverage decision in §8.
- [x] The old index-coverage decision no longer blocks work: the LXC later confirmed 9/9 indices via Tencent/Sina. The historical CNBC/Yahoo/Stooq failures remain relevant to source fallback expectations.

## 7. Known risks / watch-list

- **Telegram is best-effort delayed notification, not trading infrastructure (D27):** only displayed names are monitored; a stock outside the current screen can rise without alerting. Public quotes can be ~15 min late, checks default to 5 min, and only fresh regular-session prints qualify. One message per ticker/session means no repeated crossing alerts. Outages can miss a move; an ambiguous timeout or crash before state persistence can duplicate one. The bot token grants control of the bot: keep it in mode-0600 `.env`, never commit/paste it, revoke via BotFather if exposed. Telegram receives the selected chat ID and alert text. No live connectivity/delivery proof exists yet.
- **Stocks screen is not investment advice or a forecast:** it uses daily-price momentum and trailing liquidity/volatility/drawdown only. It does not screen valuation, earnings, balance-sheet strength, news, or upcoming catalysts. Price below $50 is not a valuation signal; user should verify quote/earnings/news before any trade.
- **Headlines are context, not a signal (new, D22):** the RSS feeds are third-party and unverified; titles can be syndicated, delayed, clickbait, or about a similarly named company. The relevance filter (ticker as a word, company name, or distinctive token) is a string heuristic, not a semantic one; Google's trailing " - Publisher" is stripped, but Bing/Yahoo titles can keep that suffix because those feeds do not expose the publisher. The screen never reads headlines back, so a wrong headline cannot change which tickers pass — but it can mislead a human. Always open the article before acting, and treat a missing headline list as "nothing found", not "nothing happened".
- **Headline feeds now live-verified (Session 17) — Yahoo RSS dead on this IP:** `news.google.com` and `www.bing.com` are unreachable from the agent sandbox (TLS handshake failure) so local tests use faked transports, but **live `root@econ` doctor [10/10] 2026-10-21T01:00:34+00:00 passed 2/3:** Google News RSS OK (35 items, newest 2026-10-20T17:53Z), Bing News RSS OK (11 items), **Yahoo Finance RSS 429** (same IP-level Yahoo block as the stock cascade). Cascade is Google → Bing → Yahoo; a blocked provider cools down for 30 min and is skipped, and a headline outage says so and cannot blank the screen. Keep Yahoo in `news._URL_BUILDERS` for now (breaker-cooled, ~0 ms cost when blocked) — owner decision whether to drop it or leave it for a future IP change; **do not change code in this docs-only session**. If all three were blocked, the page would say "Headlines unavailable" — do not paper over it with scraped/undocumented endpoints (see D15's history with CNBC 500s).
- **Seven-day movement is derived from daily bars, not intraday:** it compares the latest close with the last close at or before seven calendar days earlier (~5 U.S. sessions). A holiday, a missed session, or a stale-but-allowed quote shifts the window; the page prints the exact start/end dates so the reader can see it. It says nothing about the current bid/ask or today's move.
- **A longer list is a wider watchlist, not a stronger signal (new 2026-10-20):** the display cap moved 3 → 7, so every filter-passer is now visible. Ranking is *relative* to this 32-name universe and the filters were not loosened, so names at the bottom of the list clear the same gates by a smaller margin and need the same research. Rank #7 is not "seventh best in the market".
- **The stocks list is daily, not intraday (D20):** daily closes only appear after the U.S. close (~04:00–05:00 MYT) and the screen re-checks providers hourly, so an unchanged list during a U.S. session is expected, not a stuck feed. Never read these numbers as live quotes; check price, spread, and news in the broker before acting.
- **Moomoo per-symbol availability is not programmatically verified:** the official Malaysia guide says fractional trading is limited to selected U.S. securities and the in-app list can change. The static watchlist must remain editable; users need to confirm a ticker and any fractional eligibility in the app. Do not imply broker support or live orderability.
- **Stock-history WAF is intermittent, not permanent — pacing + per-host breakers + body capture are the standing mitigation; Sina stays primary by design:** at ~00:20 UTC 2026-10-21 both Tencent K-line hosts (`web.ifzq.gtimg.cn`, `proxy.finance.qq.com`) returned HTTP 501 with an HTML bounce to `waf.tencent.com` for every request shape; within hours (01:00 UTC doctor) **both hosts returned HTTP 200 with 131 rows** (payload `day`, last 2026-10-20 = 30.11) and agreed with Sina/Nasdaq. Treat Tencent as **burst-triggered / intermittent vendor WAF**, not a permanent block. Standing defence stays: per-host breakers (`sina:stock.finance.sina.com.cn` vs `tencent_kline:<host>` vs `nasdaq:api.nasdaq.com` — the two Sina services cannot disable each other), `capture_error_body` dropping `curl -f` on the stock path so 501 HTML is visible and causes a host-scoped 30-min cooldown with "blocked by WAF" diagnostics (symbol misses never trip a breaker), polite pacing (`ECON_STOCK_PACE` default 0.3 s + jitter per host, 4 workers per host) and a 128-request budget per refresh (`ECON_STOCK_REQUEST_BUDGET`). **Sina daily K stays primary by design** — it returns full history per symbol (**~10.7k rows for PFE**, 10734 rows in the 01:00 doctor; Nasdaq 162 rows) so payload size/latency is a watch item only, not a failure — but it is not trimmed to 130 rows because the pipeline needs the full series for 60-session metrics. Keep pacing polite; if Sina/Nasdaq start complaining, raise `ECON_STOCK_PACE=0.6`.
- **Yahoo = IP-level HTTP 429 (settled 01:13 UTC):** `crumb handshake` itself returns 429 in
  0.23 s, so the LXC's IP is rate-limited at Yahoo's edge — no cookie/crumb/pacing tweak on this
  IP will fix it. Yahoo stays in the cascade (breaker-cooled, ~0 ms cost) in case the limit lifts,
  but the board cannot depend on it. Re-probe after a long cooldown to confirm; otherwise the only
  Yahoo paths are a different egress IP or a proxy (owner call).
- **CNBC = HTTP 500 on all 6 probes (new, needs root-cause):** predicted failure was 403
  (datacenter block); actual is fast 500s (0.09–2.58 s), which means the request reaches CNBC but
  the server errors. Prime suspects, in order: (a) symbol format rejected (`.GDAXI`-style `symbolType=issue`
  params no longer accepted — try `GDAXI`, exchange-suffixed, or single-symbol requests);
  (b) endpoint/param drift (`quote-html-webservice/quote.htm?...&requestMethod=quick` changed);
  (c) missing headers/cookies CNBC now requires; (d) IP-based abuse response surfaced as 500.
  The 500 response *body* is not logged today — capturing it is step 1 (§8).
- **International-index failure is historical:** the 2026-10-08 01:13 snapshot was 4/9; the later 02:09 Tencent/Sina LXC doctor passed 5/5 missing-index probes and restored expected 9/9 coverage. Recheck only if current cards regress.
- **ECB DFR fallback now HTTP 500 (was 10 s timeout at 01:13 UTC in Session 6) — fallback-only, FRED `ECBDFR` primary fine [2/10]:** `nyfed EFFR` previously SSL timeout 5.01 s (after passing at 00:52); `ecb DFR` now HTTP 500 from ECB Data Portal (not a timeout). FRED primaries (`DFF` 3.88%, `ECBDFR` 2.5%, `T10Y2Y` 0.51, `T10YIE` 2.36) + Treasury CSV fallbacks still cover the board (6/8 → 7/8 now, only ECB portal failing), so no user impact — but rates redundancy is reduced if persistent. Could be transient congestion, IPv4/TLS path, LXC upstream flakiness, or ECB portal incident. Re-probe first; doctor [2/10] at 01:00 UTC shows FRED ECBDFR primary fine.
- **IMF monthly commodity set now 112 days old vs the 120-day freshness gate [3/10] — watch item:** doctor at 01:00 UTC: FRED quotes 11/11 still passed but the IMF monthly Brent/WTI/copper/wheat/aluminum/nickel observations are 112 d old (was 99 d in Session 6, 120 d is the gate from D10). Board still populates because the gate is 120 d, but if the series stalls another 8 days it will flip to stale. No code change now; watch the next doctor run. If it does go stale, the correct fix is to keep the gate (or widen slightly) rather than fabricate daily interpolation — same rationale as D10.
- **Sina daily K payload size — watch item only:** Sina returns **full adjusted history per symbol (~10.7k rows for PFE**, 10734 rows at 01:00 UTC, body ~seconds 3.83 s) while Nasdaq returns 162 rows and Tencent 131. The pipeline needs the full series for 50/60-session metrics, so no trimming now. Watch for latency/memory growth with 32 symbols; the `ECON_STOCK_REQUEST_BUDGET` (128) and per-host pacing will shed load before adding provider-side limits. Do not switch primary to Nasdaq just to save bytes — Sina's depth is the feature.
- **Stooq verified dead from the deployed LXC:** 3× 5.01 s connect timeouts. Breakers + parallel
  3 s pre-flight keep it at ~0 ms during regular warming.
- **Solid core (do not touch):** FRED 11/11 quotes + 4/4 policy/curve primaries, Treasury 10y-2y +
  breakeven, Frankfurter `.app`/`.dev`, World Bank CPI/GDP, CoinGecko gold/silver — all green with
  sub-second to ~3 s latencies and fresh dates.
- **Unattended auto-deploy is a real trust boundary (new, D21):** from the moment the cron entry exists, **anything merged or pushed to GitHub `main` runs as root on the LXC within ~30 min**, including `apt-get` and a service restart. Guard it accordingly: keep the repo private or restrict write access, enable 2FA, and review PRs — `main` is now a production deploy path, not a staging area. Mitigations in place: branch guard (refuses to run unless the checkout is on `main`), `flock`, restart only on a real commit change, and `install.sh`'s import smoke test as a last gate. Reversible any time with `rm -f /etc/cron.d/econ-update`.
- **Auto-deploy safety improved in the current branch; not live until merged:** `tools/auto_update.sh` now runs `py_compile` and the full offline unittest suite before install, resets to the previous revision when a gate fails, and rolls back/reinstalls the previous revision if install fails. The shell updater regression suite covers the test-failure rollback path. Cron still applies only `main` commits, and this change must merge before protecting the live LXC.
- **Hand edits inside `/opt/econ` are now destroyed automatically:** each run does `git reset --hard origin/main`, so any local patch or ad-hoc experiment on the server is wiped within 30 min. Edit in git and push, or stop the cron job while experimenting.
- **Economy 101 is annual history, not today's economy (D25):** the tab's World Bank figures are annual, revised, and usually 6–18 months behind — the year printed next to every number is the point. It is a teaching view of two economies, not a nowcast; do not read the newest point as the current quarter. Growth/inflation/unemployment thresholds are fixed editorial bands (not country-specific models), and the US-vs-MY comparisons stay neutral about which outcome is "better".
- **Malaysia's OPR is a manual value (D25):** `ECON_MY_OPR` (default 3.00%) and `ECON_MY_OPR_AS_OF` (2023-05-03) live in `config.py` because BNM has no stable key-less endpoint that this sandbox could verify. It is rendered as "manual reference · as of <date>" with a bnm.gov.my link and must never be presented as live. **Update both values whenever BNM moves the OPR**, then restart the service (env overrides work too). The Fed funds rate on the same card is live (`DFF`), so a stale OPR also makes the "rate gap" card stale.
- **Economy 101's qualitative claims are unattributed prose:** statements such as "Malaysia is a net exporter of oil, gas and palm oil", "the US is a net energy importer overall" and "the US is a major buyer of Malaysian electronics" are broad, stable facts about trade structure, not figures from this pipeline. They are deliberately unquantified (no invented shares); if the owner wants numbers, add them from a specific World Bank indicator with its year, not from memory.
- - **Sandbox has no egress to data hosts:** only GitHub/PyPI are reachable from this environment.
  Confirmed again this session (Session 16): `stock.finance.sina.com.cn`, `api.nasdaq.com` and
  `web.ifzq.gtimg.cn` — like `news.google.com`, `feeds.finance.yahoo.com`, `proxy.finance.qq.com`
  and `qt.gtimg.cn` before them — fail at the TLS handshake with `SSL_ERROR_SYSCALL` from the
  sandbox. All local tests use faked transports; **live provider behavior must be verified on
  `root@econ`** (`--doctor` §[9/10] for the stock cascade).

## 8. Next steps (current branch `arena/8204cf36-econ`; merges to `main` auto-deploy via cron — D21 ACTIVE)

0. **Live-verify `/pulse` and `--doctor` §[13/13] on the LXC after merge.** Once cron deploys `origin/main` (~30 min), open `http://192.168.0.149:8080/pulse` (and check the new glance strip on `/`), or run `python3 /opt/econ/dashboard/sources.py --doctor` (§[13/13]) and `curl -s localhost:8080/api/status | python3 -c 'import json,sys; print(json.load(sys.stdin)["pulse"])'`. Google News RSS and Bing News RSS were previously verified HTTP 200 on the LXC (§[10/13]); confirm all 5 topic streams populate with fresh headlines and indicative Gold/Silver `RM/gram` appears when ECB `USD/MYR` is fresh.

0. **Live-verify `/drawdowns` and `/api/drawdowns` on the LXC after deployment.** The sandbox cannot reach Yahoo/FRED; Yahoo historically returned 429 there. Verify source, observation dates, history start and stale state per index. MSCI World has no FRED fallback and may be unavailable; do not substitute an ETF. FRED peaks are limited-history highs, not verified all-time records.

0. **Live-verify the Pick tab after merge (needs the server):** open `http://192.168.0.149:8080/pick` and check (a) the hero symbol also appears on `/stocks`, (b) the entry window matches the current U.S. clock — 22:30–00:00 MYT in U.S. winter, 21:30–23:00 MYT in summer, (c) RM levels appear only when `/stocks` has a fresh USD/MYR reference, (d) `curl -s localhost:8080/api/status | python3 -c "import json,sys; print(json.load(sys.stdin)['pick'])"` reports the same pick and window. Tune only if the plan looks wrong: `ECON_PICK_MIN_STOP_PCT` (2.5), `ECON_PICK_MAX_STOP_PCT` (8), `ECON_PICK_COST_PCT` (0.35), then `systemctl restart econ-dashboard`.

0. **Confirm the original gate failure mode, then let the next cron run deploy (new, owner action):** the failing test name is in `/var/log/econ-update.log` (`sudo grep -nE '^(FAIL|ERROR):' /var/log/econ-update.log | tail -20`) and `sudo python3 /opt/econ/tools/telegram_alert.py --check` reports credential *format* only. Do **not** hand-edit or reset `/opt/econ` while diagnosing; reproduce in a throwaway copy per README §"If the auto-updater reports test gate failed". After this branch merges, the next run applies it and the gate no longer depends on `.env`; then continue the Telegram setup from the README (`--discover-chats` → `--test` → enable → restart).

> **Completed this session (Session 20):** opt-in Telegram delivery for the existing sharp-rise badge (D27), shared threshold, strict freshness, persistent dedupe/cooldown, secret-safe setup CLI/status, actual systemd `.env` loading, docs and 29 new offline tests. No credentials committed; no live Telegram send claimed.

0. **Configure and live-verify Telegram (new, owner action):** after deployment follow README §Telegram stock alerts. Keep token/chat only in `/opt/econ/.env`; run `sudo python3 /opt/econ/tools/telegram_alert.py --discover-chats`, then `--test`, then enable with `ECON_TELEGRAM_ENABLED=1` and restart. Verify `/api/status.telegram` contains no credentials and reports a successful attempt after a real qualifying move. Confirm LXC HTTPS egress to `api.telegram.org`. Do not point cron at the feature branch.

0. **Live-verify delayed US stock quotes on the LXC after merge (new, needs the server):** run `python3 /opt/econ/dashboard/sources.py --doctor` on `root@econ` and check §[11/11] (`sina US quote PFE`, `nasdaq quote PFE`, `tencent US quote PFE`, `quote cascade PFE`), then inspect `http://192.168.0.149:8080/stocks` and `curl -s localhost:8080/api/status | python3 -m json.tool` to confirm `stock_quotes.status == "ok"` and ~15m-delayed prices appear above `Screen close`.

1. **Live-verify the Economy 101 World Bank series on the LXC (needs the server):** the sandbox cannot reach `api.worldbank.org`, so all 31 new tests use faked JSON. After merge, run `python3 /opt/econ/dashboard/sources.py --doctor` and confirm §[1/10] shows `wb history growth (US/MY)` and `wb history trade (US/MY)` with a recent MY year, then open `http://192.168.0.149:8080/economies` and check the four stat tiles per country, both two-line charts and the USD/MYR chart. If Malaysia's series is missing, the tab says so per indicator (`coverage.indicators.*.error` in `/api/economies`) — fix the code, do not substitute numbers.
2. **Set/refresh Malaysia's OPR when BNM moves (new, no code):** `ECON_MY_OPR` + `ECON_MY_OPR_AS_OF` in `config.py` (or env), then `systemctl restart econ-dashboard`. The page marks the value "manual reference · as of <date>"; leaving it stale is visible but still wrong.
3. **Headline-quality review — inspect the first real headline list (Session 15 → live-verified Session 17):** open `http://192.168.0.149:8080/stocks` and check the 7-day strip + linked headlines. If Google/Bing return off-topic items, tighten `news.is_relevant` (the stoplist / distinctive-token rule) rather than adding another source. If Yahoo headline RSS stays 429 on this IP, it can be dropped from `news._URL_BUILDERS` without touching the screen — owner decision; it is currently breaker-cooled and harmless. No code change in this docs-only session.
4. **Env tuning (no code, restart required):** `ECON_STOCK_PACE=0.6` slows the per-host stock sweep if Sina/Nasdaq start complaining (default 0.3 s + jitter); `ECON_STOCK_REQUEST_BUDGET` caps requests per refresh (default 128). `ECON_STOCK_NEWS=0` disables headlines; `ECON_STOCK_NEWS_DAYS=14` widens the window (default 7); `ECON_STOCK_NEWS_PER_SYMBOL=2` shortens each card (default 3). Apply with `systemctl restart econ-dashboard`. See also Sina payload size watch item in §7 (full history ~10.7k rows for PFE — keep pacing polite).
5. **IMF monthly gate watch:** FRED monthly commodity set (IMF Brent/WTI/copper/wheat/aluminum/nickel) is now **112 days old vs the 120-day freshness gate** (D10) at 01:00 UTC [3/10] — was 99 d in Session 6. Board still populates, but if it stalls 8 more days it will go stale. Watch the next doctor run; the correct fix then is to keep or slightly widen the gate, not to interpolate daily values.
6. The earlier CNBC/Yahoo/Stooq index investigations remain historical. Tencent/Sina restored 9/9 index coverage in the 2026-10-08 LXC doctor run; revisit those only if coverage regresses. (The Tencent *index-quote* host `qt.gtimg.cn` is unaffected by the K-line WAF block.)
7. **Recovery if a commit breaks the dashboard (cron now auto-applies bad commits):** `rm -f /etc/cron.d/econ-update && cd /opt/econ && git reset --hard <last-good-sha> && ./install.sh` — remove the cron file first so it does not re-apply the bad commit, then restore and re-run `install.sh` to re-enable the cron entry. Logs: `/var/log/econ-update.log`, `journalctl -u econ-dashboard`. `install.sh`'s import smoke test leaves the running service on the old code if Python imports break.

## 9. Session log

### 2026-12-05 — Breakout checklist tab (`/breakout`) — gold rules A/B/C

- **Ask:** add a new tab that computes a gold "Breakout Confirmation Checklist" like the
  user's example: Rule A (composite ≥ +35), Rule B (10Y TIPS 20D slope < 0 OR DXY
  downtrend), Rule C (3 daily closes ≥ consolidation ceiling +1.5%), plus key price
  triggers and a positioning note.
- **Implemented:**
  - `dashboard/breakout.py` (new): pure calculations, no network. OLS 20-session slope,
    composite = (tailwinds − headwinds) ÷ loaded Pulse metals channels × 100, ceiling =
    highest close in the 20 sessions before the last 3, trigger = ceiling × 1.015,
    floor = lowest close in that same window. Rule B passes if either leg is falling; a
    leg with too little history makes the rule `unavailable`, not `fail`.
  - `dashboard/drawdown.py`: `from_history` keeps the last 60 closes as
    `recent_closes`, so Rule C reuses the gold history already fetched (no new upstream call).
  - `dashboard/config.py`, `dashboard/app.py`: `config.FRED_USD = DTWEXBGS`, a new
    `fred:usd` cache entry, `build_breakout_view()` in `summary()`, the `/breakout` page,
    `/api/breakout`, and a nav tab.
  - `dashboard/render.py`: `build_breakout_page()` plus `.bo-*` styles; `tabs()` gains
    a Breakout link.
  - `dashboard/demo.py`: demo level for DTWEXBGS. `tests/test_breakout.py` (25 tests).
  - `README.md`: new "Breakout checklist" section.
- **Known limitations / proxies (decision needed):**
  - DXY is not on FRED. The USD leg uses the broad trade-weighted index (DTWEXBGS), which
    is a different level (~120 vs DXY ~105), so only its trend is used. A true DXY feed
    would need a new provider.
  - The composite is a dashboard proxy from the Pulse metals signals, not the user's own
    composite formula. It will not reproduce a hand-scored −5.00 exactly.
  - The user's narrative probabilities (e.g. "<25% near-term") and calendar events
    (Dec 9 FOMC) are not hard-coded; they go stale.
  - Levels such as $3,842 and $3,550 are derived from the cached close history, not typed in.
- **Verification:** `py_compile`, **322/322** Python unit tests (297 existing + 25 new),
  and an `ECON_DEMO=1` run of `/breakout` and `/api/breakout` (2 of 3 rules pass in demo data).

### 2026-12-04 — Market Pulse (`/pulse` + `/` glance strip): macro drivers, precious-metals ratios & world news — D33

- **Ask:** review the repo with finance and world-economics expertise, add news snippets and world happenings that influence stock and precious-metal prices in an easy-to-understand glanceable layout/tab for laymen, and merge when done.
- **Finance & macro review findings:** the dashboard already captured raw prices/rates (`/`), annual US-vs-MY history (`/economies`), index/gold peaks (`/drawdowns`), and ticker-specific headlines for the 7 small/mid-cap stock passers (`/stocks`), **but lacked**: (a) world/macro/bullion news (Fed, CPI/jobs, geopolitics/tariffs/oil, central-bank gold & industrial silver, S&P/AI earnings), (b) cross-asset precious-metal valuation ratios (**Gold/Silver ratio** and **S&P 500 priced in Gold**) plus indicative **Silver `RM/gram` & `RM/100g`** alongside Gold `RM/gram`, and (c) a layman synthesis translating how today's real yields, inflation/oil, yield curve, global breadth, and `USD/MYR` simultaneously pull **Stocks** vs. **Gold & Silver**.
- **Implemented (`dashboard/pulse.py` new, `dashboard/config.py`, `dashboard/sources.py`, `dashboard/demo.py`, `dashboard/app.py`, `dashboard/render.py`, `.env.example`, `tests/test_pulse.py` new, `README.md`, `handoff.md`):**
  - **Dedicated `/pulse` tab + `/api/pulse` JSON + `/api/status.pulse` + compact `/` wall-board glance strip.**
  - **Side-by-side Backdrop Scorecards:** *Precious Metals Backdrop (Gold & Silver)* vs *Stock Market Backdrop (US & Global Equities)* across 5 live channels with segmented Tailwind / Mixed / Headwind force meters and `<3/5` "Awaiting data" coverage guard.
  - **Precious Metals & Cross-Asset Yardsticks:** Gold & Silver `USD/oz` + indicative `RM/gram` (and Silver `RM/100g`, gated on fresh non-demo `USD/MYR`), Gold peak-drawdown link, **Gold/Silver Ratio (`Au ÷ Ag`)**, and **S&P 500 Priced in Gold (`S&P ÷ Gold`)** with ~60-observation inline SVG line charts.
  - **5-Stream World & Market RSS Snippets (`TTL = 1800`):** *Gold, Silver & Bullion*, *Central Banks, Rates & Bond Yields*, *Inflation, Jobs & Growth Watch*, *Geopolitics, Tariffs & Oil Shocks*, and *Stock Market, Earnings & AI/Chips* via the LXC-proven `Google News RSS -> Bing News RSS -> Yahoo Finance RSS` cascade under isolated `pulse_news:*` breakers (`?refresh=1` forces an immediate refresh and resets `pulse_news:*` breakers). Undated items are dropped, duplicates across topics are removed, `<6h` cached fallback absorbs transient outages without polluting `/` board errors, and each headline gets a transparent rule-based textbook channel tag.
  - **6 Deep-Dive Force Cards + 7-Row Layman Cheat Sheet:** side-by-side *"For Stocks"* and *"For Gold & Silver"* plain-English explanations (including why a firmer USD can weigh on USD/oz gold while cushioning `RM/gram` value in Malaysia).
- **Verification (sandbox, offline faked transport + DEMO server):** `py_compile` clean; **297/297** Python unittests pass (10 new in `tests/test_pulse.py`); `bash tests/test_auto_update.sh` **22/22** pass; `git diff --check` clean; DEMO HTTP preview verified `200` across all 11 routes. Live RSS probe on `root@econ` (`sources.py --doctor` §[13/13]) follows automatically once cron deploys `main`.

### 2026-11-28 — Inflation meter: show the US series, never clamp the print

- **Ask:** "review the inflation meter and the values, the US seems to be reporting a much higher value."
- **Root cause found:** the `/summary` meter used `cpi[0]` as its fallback when the 10y breakeven (`T10YIE`) did not load. `sources.worldbank_indicator()` returns countries **sorted by value**, so `cpi[0]` is whichever country has the *highest* inflation — in the demo that was **India 4.9%**, not the US 2.9% — and the gauge labelled it just "CPI" with a caption that still said the needle was the 10y breakeven. A reader reasonably reads that panel as the US, so the meter could appear to report a much higher US number than the breakeven (~2.3%) and than the US CPI row. The fallback also mixed two different measures (a daily market-implied 10y forward rate vs. a trailing annual CPI print).
- **Fix (`dashboard/render.py`):** new `us_cpi_row()` picks the US row by `code` (`US`/`USA`) or name; the meter now uses the breakeven when loaded and otherwise the **US** CPI row, labelled `US CPI · <year>`, with a note saying the breakeven did not load and that annual CPI is a trailing 12-month change. `inflation_gauge()` now prints the **true** input and only clamps the needle: an 8.0% print reads "8.00% … above the 0–5% scale" instead of being silently shown as 5.00%. Colour bands now match the caption exactly (green <2%, amber 2–3%, red >3%).
- **Demo (`dashboard/demo.py`):** the synthetic annual paths are now labelled from a fixed first year (2014 → 2025) instead of `date.today() - 2`, which had shifted the whole Economy 101 inflation chart by one year and printed the **8.0% US 2022 spike in 2021**. Demo values are still synthetic and are not live evidence.
- **Tests:** new `tests/test_inflation_meter.py` (8 cases) covers the US-row fallback with India sorted first, the "8% is not 5%" clamp, labels/notes, missing data, and the demo year mapping. Full suite **287/287** passes.
- **Not changed:** the board's macro CPI bars, the briefing's `US CPI` card, and the Economy 101 tab already select the US row by code/name and show the observation year, so their numbers were correct. Live-server verification is still owner-side (the sandbox cannot reach FRED or the World Bank): on `/summary`, a caption of `US 10y breakeven` should read ~2.2–2.5%; a caption of `US CPI · 2024` means the breakeven failed to load and the number is the annual print.

### 2026-11-20 — Index drawdown tab

- Added `/drawdowns`, `/api/drawdowns`, summary data, independent hourly cached index histories and synthetic demo data. Values are daily index points; drawdown is measured against the highest available close, not intraday highs. Source, dates, coverage, cache state and history limitations are visible. Yahoo max-history is attempted first; FRED up to 10 years is the US fallback, and MSCI has no proxy.
- Validation: 249 offline Python tests, 22 updater assertions; live upstream/LXC behavior still needs owner verification. A merge to `main` triggers the existing cron auto-deploy; it is not evidence of live upstream success.

### 2026-11-05 — Session 22: Pick tab — best pick, buy price, Malaysian-time window, sell plan — D29

- **Ask:** "check my stock tab… I need another tab to pick the best stock to buy from the selection, what price to buy and what is the suitable time to buy in Malaysian time, and if you could give me an estimate of price to sell after buying."
- **Implemented (`dashboard/pick.py` new, `dashboard/charts.py`, `dashboard/config.py`, `dashboard/app.py`, `dashboard/render.py`, `tests/test_pick.py` new, `README.md`, `.env.example`):**
  - **`/pick` page + `/api/pick` JSON + `summary["pick"]` + `/api/status.pick`.** Pure derivation from the screen already in the cache — no new upstream, no new TTL, no broker connection.
  - **Selection:** `0.35×trend + 0.25×buyable-now + 0.20×calm + 0.10×shallow drawdown + 0.10×liquidity`, min-max normalised inside the displayed list. `buyable-now` is 1.0 inside the planned zone and falls to 0 past the invalidation line, so a name you would have to chase scores worse than the same trend you can buy properly.
  - **Levels** (`pick._levels`), all one rule set: σ = vol20 ÷ √252; plan width = 2σ clamped to [2.5%, 8%]; buy zone = close → close − 0.6σ (never below SMA20), reference = midpoint; stop = reference − width; TP1 = +1.4 widths, TP2 = +2.3 widths; do-not-chase = zone top + 0.5 width; setup invalid = zone bottom − 0.5 width. Each level shown in USD, indicative RM (existing ECB/Frankfurter cache), percent, and net of the assumed 0.35% round trip.
  - **Malaysian timing** (`pick.session_plan`): next weekday U.S. session converted to Asia/Kuala_Lumpur every render — regular 21:30–04:00 MYT (22:30–05:00 on EST), preferred entry = first 90 min, avoid = final 30 min. Reports state (open / pre-market / closed / weekend) on the New York clock, the concrete date, hours-to-window and minutes-left-inside-it, plus the two-season table and the holiday caveat as printed rules.
  - **Sell plan:** TP1/TP2 with 1.4:1 and 2.3:1 reward:risk, hard stop, a hold range derived from the 20-session daily pace, and an explicit "exit on a daily close below X" line.
  - **UI (`render.build_pick_page`, `charts.plan_chart`):** nav tab "Pick" on every page; session bar; hero card for the top pick with a price line + buy-zone band + stop/target lines drawn on the last 12 closes; score-component bars; why/caveat lists; a full ranked table where every runner-up carries the same buy/stop/target/hold numbers; a permanently open method panel listing the formulas, weights, cost assumption and limitations. Cross-link added on `/stocks`.
  - **Safety rails kept:** DEMO banner disables RM conversion ("synthetic prices"), cached/stale source states are badged above the plan, disabled state (`ECON_PICK=0`) says so, missing σ skips a candidate (counted, never invented), and the footer states this is not advice and that stops gap.
- **Verification (sandbox, offline/none):** `py_compile` clean; **234/234** stdlib unittests pass (**30 new** in `tests/test_pick.py`: ranking/normalisation, buyable-now preference, verdict states, skipped candidates, level ordering, stop floor/cap, net-of-cost, RM attach/omit, hold range, MYT summer vs EST windows, avoid window, open/pre-market/closed/weekend states, escaping, missing-plan/disabled/stale/demo renders, `app.build_pick` flag handling). Demo HTTP smoke: `/`, `/summary`, `/economies`, `/stocks`, `/pick`, `/api/pick`, `/api/stocks`, `/api/status`, `/healthz` all **200** (`/pick` 32.5 KB). Demo numbers are synthetic — not live evidence.
- **Not verified live:** no LXC access from this sandbox, so the tab has only run against demo/synthetic bars and faked fixtures. After merge: open `http://192.168.0.149:8080/pick`, confirm the hero pick is a name that also appears on `/stocks`, that the MYT window matches the current U.S. clock state (est ≈ 22:30–00:00, summer ≈ 21:30–23:00), and that RM levels appear only when `/stocks` shows a fresh USD/MYR reference.
- **Docs:** README gained "Pick tab — what to buy, when (Malaysian time), and where to sell" with the level/timing tables; `.env.example` documents `ECON_PICK*`; handoff §3 D29, §6 status and this entry updated.

### 2026-11-02 — Session 21: auto-updater test-gate failure after the Telegram merge — D28

- **Ask:** diagnose why `sudo /opt/econ/tools/auto_update.sh` reported "test gate failed", rolled back to `d4de6d82`, and left the service running old code (so `tools/telegram_alert.py` was missing). The same commit (`git archive 48151c17`) passed **202/202** in `/tmp` on Python 3.11.2, so the release code was not assumed broken. Constraint: do not change the running service, do not bypass the rollback, and never print `.env`, tokens, or environment dumps.
- **Root cause found and reproduced here (not a Telegram or network failure):** the gate runs `python3 -m unittest discover -s tests` **inside `/opt/econ`**, and `tests/test_telegram_alerts.SetupTests.test_default_check_is_offline_and_systemd_loads_env_and_persistent_state` ran `tools/telegram_alert.py --check` with **no `--env-file`**, so the CLI loaded the deployment's real, git-ignored `/opt/econ/.env`. That turns server configuration into a unit-test input. Reproduced in the sandbox by adding a `.env` to the checkout: **202/202 OK without `.env` → 1 failure with `.env`**. Failing variants confirmed: `ECON_TELEGRAM_ENABLED=1` with `ECON_TELEGRAM_CHAT_ID=` (the CLI's documented "do not enable yet" exit 1), `export ECON_TELEGRAM_BOT_TOKEN=…` (`Invalid env assignment`), and `ECON_TELEGRAM_BOT_TOKEN="…"  # comment` (`Unclosed quote`). A fully valid enabled `.env` passes, which is why any state between "empty" and "valid" produced a partly-scoped failure. The `git archive` copy has no `.env`, which exactly explains the 202/202 result in `/tmp`. The `[telegram] notification cycle skipped (RuntimeError)` line is unrelated (the intentional offline failure-handling test) and appears in passing runs too.
- **Fix (test hermeticity, no behavior change to the app):** the offline test now passes an explicit empty `--env-file` and asserts the CLI's default env path is still `ROOT/.env`. New `DeploymentCheckoutTests` mirrors the deployed layout in a temp dir (copied `dashboard/`, `tools/telegram_alert.py`, `tests/`, `systemd/`, `install.sh` + a real `.env`) and runs `SetupTests` there for four `.env` variants, so "a server-local config problem fails the gate" cannot come back. A second test pins the production behavior: `--check` still exits 1 for enabled-with-incomplete credentials, exits 0 for a valid pair, and never prints the token or chat ID. No change to `auto_update.sh`, `install.sh`, the systemd unit, alert thresholds, freshness rules, dedupe state, or dashboard rendering.
- **Verification:** suite is **204/204** (202 + 2 new) with no `.env`, with enabled-but-incomplete, shell-style, quoted-with-comment, and fully valid `.env` files; `bash tests/test_auto_update.sh` → **22/22**; `python3 -m py_compile dashboard/*.py tests/*.py` passes. Reverting the one-line test fix makes `DeploymentCheckoutTests` fail on three subtests, so the regression test really guards the failure. The `--check` CLI was exercised only against throwaway credentials in temp dirs; nothing was read from or written to the owner's `.env`, `/var/lib/econ`, or the live service.
- **Owner-side diagnosis left open (cannot be observed from this sandbox):** which of the failure modes actually tripped on the LXC is recorded in `/var/log/econ-update.log` (the gate's unittest traceback precedes the "test gate failed" line). README §"If the auto-updater reports test gate failed" now gives read-only triage commands, a faithful throwaway-copy reproduction (so the running service and rollback are untouched), and a pristine `git archive` comparison. Treat `/tmp/econ-telegram-check.log` as evidence that the commit is sound, not as evidence about `/opt/econ`.
- **Rollback/deploy note:** the live checkout is still at `d4de6d82` and the service was never restarted; nothing here changed that. After this branch merges, the next cron run applies it and the gate passes regardless of what `.env` contains.

### 2026-11-02 — Session 20: Telegram delivery for stock-movement alerts — D27

- **Ask:** revisit the previously implemented stock-movement alerting and also send Telegram messages. Inspection found only the Stocks-tab **+3% intraday rise badge**, not an existing push sender. Implemented the same positive-rise trigger rather than silently adding falls or seven-day alerts.
- **Branch/baseline:** `arena/89929696-econ`, from `main` at `b10ad53` (PR #19). Changes are not merged/deployed by this session.
- **Implementation:** `dashboard/alerts.py` filters fresh displayed candidates, batches plain-text messages, sends through the fixed Telegram Bot API host, and persists per-chat/session acknowledgements plus failure cooldown. `app.warm_all()` invokes it only after a quote refresh; HTTP page/API reads never send. `render.py` and Telegram share `ECON_STOCK_ALERT_THRESHOLD` (default 3). `/api/status.telegram` exposes safe diagnostics only.
- **Freshness/noise rules:** regular U.S. session, valid same-session quote timestamp ≤1800 s (configurable), recent batch write and provider fetch; no demo, cached outage, undated, stale, extended-hours or hidden-universe alerts. Once per ticker/session, including across restart/token rotation. No repeated alert on every five-minute observation.
- **Ops/security:** systemd now loads the previously documented but unused `EnvironmentFile=-__APP_DIR__/.env`; installer chmods an existing env file 0600. `.gitignore` covers local env variants. `StateDirectory=econ` keeps dedupe outside `PrivateTmp`; atomic state file is 0600. Bot token is never a CLI argument, source constant, API response or log message. Redirects are refused; HTTP/network errors are sanitized. Uninstall deliberately preserves secrets/state and says so.
- **Setup:** `tools/telegram_alert.py --check` is offline; `--discover-chats` reads recent chat metadata after the owner messages the bot; `--test` explicitly sends one real test even if automatic alerts remain disabled. README has the full BotFather → private `.env` → chat discovery → test → enable/restart procedure.
- **Verification:** `python3 -m unittest discover -s tests -q` → **202/202 pass** (29 new); `bash tests/test_auto_update.sh` → **22/22 pass**; Python compilation, shell syntax, `git diff --check`, and `systemd-analyze verify` pass. Demo HTTP smoke passed: `/`, `/summary`, `/economies`, `/stocks`, `/api/summary`, `/api/stocks`, `/api/status`, `/healthz` all returned 200; the Stocks page showed DEMO suppression and `/api/status.telegram.last_attempt_utc` remained null (no send). **No live Telegram call:** the sandbox allowlist excludes `api.telegram.org`, and no owner bot/chat credentials were provided. Live delivery remains pending.
- **Limitations:** best-effort/at-least-once edge cases, not guaranteed or exactly-once; no historical stale-quote replay after outages. Only the displayed screen is monitored. No falls, extended-hours percentage alerts, broker actions or investment recommendations.
- **Merge readiness follow-up (2026-11-02):** owner reports adding `.env` with bot details. That file is not present in the Arena workspace, so its location/values/enabled flag have not been independently verified. Re-ran 202/202 unit tests, 22/22 updater assertions, compile/shell/diff checks; confirmed `.env` is ignored/untracked and no bot-token-shaped strings occur in commit-eligible files. Proceeding with the code merge; server-side test message and live delivery remain the post-deployment gate.

### 2026-10-29 — Session 19: 5-minute ~15m-delayed stock quote overlay on `/stocks` — D26

- **Ask:** first verify whether `/stocks` results are real-time and whether they can be made real-time; after confirming ~15-minute delay is fine, overlay keyless ~15m-delayed quotes onto the displayed picks every 5 minutes without re-screening or re-ranking intraday. Working branch `arena/1cd71bfc-econ` from `main` at `929f79f` (after PR #17).
- **Implemented (`dashboard/config.py`, `dashboard/sources.py`, `dashboard/demo.py`, `dashboard/app.py`, `dashboard/render.py`, `.env.example`, `tests/test_stock_quotes.py`, `tests/test_sources.py`):**
  - **Config:** `STOCK_QUOTES_ENABLED` (`ECON_STOCK_QUOTES`, default `1`), `STOCK_QUOTE_TTL` (`ECON_STOCK_QUOTE_TTL`, min `60`, default `300`), and `TTL["stock_quotes"] = 300`, keeping `TTL["stocks"] = 3600` untouched.
  - **Cascade (`sources.stock_quotes_batch`, `sources.us_market_session`):** 1-request Sina US quote batch (`https://hq.sinajs.cn/list=gb_...`, `Referer: https://finance.sina.com.cn/`, `.` / `-` encoded as `$`) → paced Nasdaq `/api/quote/{SYM}/info?assetclass=stocks` → Tencent `qt.gtimg.cn/q=us...` (`v_pv_none_match` treated as symbol miss, never tripping a breaker) → Yahoo `v8/finance/chart` meta (skipped immediately when Yahoo's IP breaker is cooling). Isolated under `stock_quote:sina`, `stock_quote:nasdaq`, and `stock_quote:tencent` breakers so quote hiccups never disable index or daily-history breakers.
  - **App & cache (`app.py`):** new `stock_quotes` registry entry (`TTL = 300s`). `warm_all()` runs `stock_screen` before `stock_quotes` whenever `stock_screen` refreshes (and immediately quotes newly promoted picks if `stock_screen` refreshes inside `stock_quotes`'s 5m TTL). `_with_stock_quotes()` overlays `candidate["quote"]` (`price`, `change`, `change_pct`, `day_low`, `day_high`, `extended_price`, `as_of_utc`, `age_seconds`, `source`) and `screen["quotes"]` without touching `close`, momentum returns, or rank order; `_with_indicative_myr()` attaches `quote["price_myr_indicative"]` when ECB USD/MYR is fresh and non-demo. Transient quote outages fall back to <1h cached quotes (`status: "cached"`) without writing to `CACHE["stock_quotes"]["err"]` (keeping `/` macro board errors clean). Exposed in `/api/stocks`, `/api/summary`, and `/api/status`.
  - **UI (`render.py`):** stock cards show the delayed USD price (`~15m delayed` pill), intraday `$`/`%` move, day range, optional extended-hours print, indicative MYR conversion, explicit `Screen close` anchor, and MYT quote timestamp + source, plus a `Delayed quotes (~15m):` status/session line below `Refresh cadence:`.
  - **Diagnostics & Demo:** `sources.py --doctor` §[11/11] (`_doctor_stock_quotes`) and `self_test` (`stock_quote:PFE`); `demo.stock_quotes_batch` generates deterministic offline synthetic quotes (`DEMO synthetic`, zero network, MYR suppressed).
- **Verification (sandbox, offline faked transport):** `py_compile` clean across `dashboard/*.py` and `tests/*.py`; **173/173** stdlib unittests pass (`11` new tests across `tests/test_stock_quotes.py` and `TestStockQuoteDoctor`); `bash tests/test_auto_update.sh` passes; `ECON_DEMO=1` end-to-end HTTP smoke check passes across `/`, `/summary`, `/economies`, `/stocks`, `/api/stocks`, `/api/status`, `/healthz`.

### 2026-10-24 — Session 18: Economy 101 tab (US vs Malaysia, for laymen) — D25

- **Ask:** add another tab that gives a simple explanation with graphs/charts summarizing the US and Malaysian economies, simple enough for laymen to understand how it affects those countries; read `handoff.md` first and update it before merging. New branch `arena/deed0992-econ` from `main` at `a0cb2ba` (after PR #16).
- **Implemented (new files: `dashboard/economy.py`, `tests/test_economy.py`):**
  - **`/economies` page + `/api/economies` JSON** (also `summary()["economy"]` and `summary()["economy_history"]`), fourth tab "Economy 101" in the shared nav.
  - **Data:** `sources.worldbank_history(country_codes, indicator, years)` — a second World Bank parser beside `worldbank_indicator()` because the existing one asks for `mrnev=1` (latest value only) and cannot draw a chart. Bounded `date=YYYY:YYYY` window, 1000 rows/page, nulls skipped, series sorted ascending, `RuntimeError` when nothing usable comes back. Four indicators: GDP growth `NY.GDP.MKTP.KD.ZG`, inflation `FP.CPI.TOTL.ZG`, unemployment `SL.UEM.TOTL.ZS`, trade openness `NE.TRD.GNFS.ZS`. `app.economy_history()` fetches all four into **one** cache key (`TTL["economy"]` = 24 h), records a per-indicator error string instead of blanking the tab, and raises only if every indicator fails (so the disk cache keeps the last good payload).
  - **Reused, not added:** USD/MYR from the existing ECB/Frankfurter `fx` cache; Fed funds from the existing FRED `DFF` cache. **No new upstream provider.**
  - **`economy.py` rule engine:** fixed, printed thresholds (growth 0/2/4/7%, inflation 0/2/3/5%, unemployment 3.5/5.5/8%, trade 50/100% of GDP) produce the tone + layman sentence for every indicator; missing values say "awaiting data"/"not loaded yet" and never invent a number. Builds per-country reads ("In 2024, the economy grew 2.8%, prices rose 2.9% and 4.1% of workers were unemployed"), US-vs-MY comparison lines, the ringgit card (rate, ~60-day change, explicit "rising line = weaker ringgit"), the Fed-vs-OPR rate-gap card, imported-inflation / energy & palm oil / chips & AI / risk-off-dollar cards, "if you live in Malaysia / the United States" household explainers, and a 7-term glossary.
  - **Malaysia's OPR is manual** (`ECON_MY_OPR` default 3.00%, `ECON_MY_OPR_AS_OF` default 2023-05-03) because BNM has no stable key-less endpoint that could be verified from this sandbox; it renders as "manual reference · as of <date>" with a bnm.gov.my link and is never shown as live. The Fed funds rate on the same card *is* live.
  - **`charts.dual_line_chart()`:** two year-indexed series on one shared axis, legend with last values, dashed zero line, and **gaps are gaps** — a missing year breaks the line rather than being interpolated. Used for growth and inflation; trade openness uses the existing bar-row CSS; USD/MYR uses the existing `line_chart()`.
  - **Malaysia added to `WB_COUNTRIES`**, so the board's macro bars and the Summary tab now include Malaysia too (bonus, same provider).
  - **Discoverability + diagnostics:** `sources.py --doctor` §[1/10] gained `wb history growth (US/MY)` and `wb history trade (US/MY)` probes (plus a `worldbank_history` line in the quick `self_test`); `.env.example` documents `ECON_HISTORY_YEARS`, `ECON_MY_OPR`, `ECON_MY_OPR_AS_OF`.
- **Verification (sandbox, no data-host egress — all provider I/O faked):** `py_compile` clean; **162/162** stdlib unittests pass (131 before, 31 new in `tests/test_economy.py` covering the parser, thresholds, view model, escaping, awaiting-data rendering, chart gaps and the per-indicator fetch); demo smoke: `/`, `/summary`, `/economies`, `/stocks`, `/api/summary`, `/api/economies`, `/api/status`, `/healthz` all HTTP 200, `/economies` 31.9 KB with three inline SVG charts and the new tab marked active. Demo numbers are synthetic and are not live World Bank evidence.
- **Not verified live:** `api.worldbank.org` is unreachable from the sandbox, so the Malaysia series (and the 12-year window for both countries) is unproven against the real API. The doctor probes above are the first check after merge; the tab degrades per indicator and says so rather than substituting values.
- **Docs:** README gained an "Economy 101 — US vs Malaysia, in plain English" section plus a data-source table row; handoff §2 branch, §3 D25, §4 architecture/routes/tests, §5 `/api/economies` check, §6 status, §7 risks (annual lag, manual OPR, unattributed qualitative claims), §8 next steps updated.

### 2026-10-25 — Dashboard clarity + autosync safety

- **Ask:** implement the overall dashboard improvements and keep changes synced as work is made. Working branch `arena/904cc014-econ`, based on `c34504d`.
- **Implemented:** global/per-section freshness and coverage labels, cache-age details in summary/API, a compact `/api/status` endpoint, improved narrow-screen layout, explicit FX quote direction, and briefing coverage/provenance. The briefing now avoids prescriptive asset allocation language and shows “Awaiting data” rather than assigning a broad posture when fewer than 3 of 6 signal groups are available.
- **Auto-deploy safety:** `tools/auto_update.sh` now compiles and runs the offline unit suite before installing, rolls back a failed test revision, and attempts to restore/reinstall the prior revision if installation fails. The LXC continues to track `main`; these protections reach production after this branch merges.
- **Verification:** `py_compile`; 131/131 Python unittests; `bash tests/test_auto_update.sh` 22/22; demo endpoints `/`, `/summary`, `/stocks`, `/api/summary`, `/api/stocks`, `/api/status`, `/healthz` all returned HTTP 200. Demo content is synthetic, not live provider evidence.
- **Autosync/deploy distinction:** this branch is pushed to its matching GitHub branch after changes; the production LXC still updates from `main` only, so no production deployment occurs before merge.


### 2026-10-21 — Session 17: live verdict — stock fix deployed & verified, cron active (docs-only)

- **Ask:** docs-only handoff update like Session 6: record the live verdict of the Session 16 stock-history fix, open a PR, do not change code and do not deploy manually (cron now auto-deploys `main`). New branch `arena/1007195a-econ` from `main` at `59f6972` (PR #14 merged as `shashidaren/arena/a92bdd81-econ`). If the `/stocks` confirmation revealed a bug, fix it with tests instead — no bug revealed in this session, so **no code/test change**.
- **Live evidence (root@econ, deployed 2026-10-21 01:00 UTC via manual `git fetch --all && git reset --hard origin/main && ./install.sh`; service restarted clean; `/etc/cron.d/econ-update` now installed so D21 is ACTIVE — merges to `main` auto-deploy within ~30 min from now on):**
  - **Doctor `2026-10-21T01:00:34+00:00` — [9/10] US stock history 5/5 PASSED.** Sina daily K PFE: HTTP 200, 10734 rows, last 2026-10-20 = 30.11 (3.83 s; note the body starts with a `/*<script>location.href='//sina.com';</script>*/` prefix before `var s=(` which the parser already tolerates). Nasdaq historical PFE: HTTP 200, 162 rows, last 2026-10-20 = 30.11. **BOTH Tencent K-line hosts HTTP 200 with 131 rows** (payload uses `day`, last 2026-10-20 = 30.11) — the 501 WAF block from ~00:20 UTC the same night was **intermittent, not permanent**. Cascade probe: Sina daily K, 130 rows. All providers agree on the 30.11 close, validating the parsers. No `sina`/`nasdaq`/`tencent_kline` breakers tripped. This closes the "Stocks tab DOWN" incident — D24 cascade is live-verified and Sina stays primary by design.
  - **[10/10] Headlines 2/3 PASSED:** Google News RSS OK (35 items, newest 2026-10-20T17:53Z), Bing News RSS OK (11 items), Yahoo Finance RSS 429 (same IP-level Yahoo block). Session 15's open question is closed: headlines work via Google → Bing; Yahoo is breaker-cooled.
  - **[1/10] FX/macro 4/4 PASSED; [3/10] FRED quotes 11/11:** Brent 126.55 @2026-10-14; IMF monthly set now **112 d old vs the 120 d gate** — watch item (was 99 d); [8/10] Tencent/Sina indices 5/5; CoinGecko gold 4121.41 / silver 58.18. Unchanged dead: Yahoo crumb/charts/spark 429, CNBC 500 ×6, Stooq timeouts ×3. [2/10] 7/8: ECB DFR *fallback* now HTTP 500 (was timeout in Session 6); FRED `ECBDFR` primary fine (board unaffected).
  - **Deployment:** `origin/main` at `59f6972` (PR #14, D24) is what was pulled; `install.sh` re-ran `apt` (`python3` + `curl` + `cron`), rewrote the systemd unit, reloaded, enabled and restarted `econ-dashboard.service` — `systemctl` reported clean restart. Cron file `/etc/cron.d/econ-update` verified present (`*/30 * * * * root /opt/econ/tools/auto_update.sh >> /var/log/econ-update.log 2>&1`, `644`, script `755`).
- **Still to confirm (owner to run on `root@econ` / LAN browser; sandbox has no egress to the LXC or any market host):**
  ```bash
  curl -s localhost:8080/api/stocks | python3 -c "import json,sys; s=json.load(sys.stdin); print(s['status'], '|', s['usable_history_count'], '/', s['universe_size'], '|', s['source'], '|', s.get('history_providers'), '| candidates:', len(s['candidates']))"
  ```
  Expected: `ok | 32 / 32 | Sina daily K | ['sina']` (or `['sina','nasdaq',...]` if both served) `| candidates: 7` (up to 7 displayed). Plus a browser glance at `http://192.168.0.149:8080/stocks` for cards + headlines + "32/32 tickers with usable history". **No live `/api/stocks` output was supplied in the chat at handoff time, so no live numbers are recorded beyond the doctor output above and the expectation** — this entry will be amended via a follow-up commit/PR if the owner's check shows anything different; the instruction was docs-only unless a bug appeared (none did).
- **Handoff updates in this session (§2/§3/§6/§7/§8):** §2 working-branch row → `arena/1007195a-econ` from `main` `59f6972`; §3 D21 marked ACTIVE (cron installed 2026-10-21 01:00 UTC) and D24 live-verified (5/5 + intermittent WAF note, pacing + per-host breakers + body capture as standing mitigation); §6 "Stocks tab DOWN" bullet replaced with deployed + verified status, headline live-check marked done ([10/10] 2/3), D21 "not yet active" bullet marked done, display-cap and cadence bullets corrected to deployed; §7 vendor-WAF bullet updated (Tencent recovered within hours — intermittent/burst-triggered), headline-feeds bullet marked verified (Yahoo RSS dead), added IMF 112d/120d, ECB DFR HTTP 500, and Sina ~10.7k-row payload size watch items; §8 dropped completed deploy/doctor checks and kept headline-quality review, env tuning, IMF watch, and recovery — with note that future merges auto-deploy via cron. No code, no tests, no deploy.
- **README:** no changes needed — it already describes the shipped behaviour (cron auto-update, 7-passer cap, headlines cascade, cadence visibility). Verified in this checkout and noted here.

### 2026-10-21 — Session 16: fix the dead US stock-history pipeline (D24)

- **Ask:** fix the Stocks tab, which shows "0/32 tickers with usable history … Fresh stock history
  is unavailable" live on the LXC while board/macro panels are fine. Open a PR; do not deploy.
  Branch `arena/a92bdd81-econ` from `main` at `b6b9977` (PR #13 / Session 15 merged).
- **Live evidence supplied (root@econ 192.168.0.149, 2026-10-21 ~00:20 UTC):** Tencent K-line is
  WAF-blocked on **both** hosts (`web.ifzq.gtimg.cn`, `proxy.finance.qq.com`) — HTTP 501, body
  `<!DOCTYPE html>…window.location.href=https://waf.tencent.com/501page.html?…` — for
  percent-encoded and literal commas and for 5-bar and 130-bar windows (encoding/window ruled
  out). `curl -fsSL` discarded the body, so the app only logged "curl: (22) … HTTP 501".
  `qt.gtimg.cn/q=usPFE.N` → 200 but `v_pv_none_match` (no US symbols there). Eastmoney
  `push2his` → HTTP 000 empty reply (do not use). Yahoo 429 (IP-level since 2026-10-08), Stooq
  connect-timeouts. **Working:** Sina US daily K
  (`stock.finance.sina.com.cn/usstock/api/jsonp.php/var%20s=/US_MinKService.getDailyK`, JSONP
  `var s=([{d,o,h,l,c,v}, …])`, history to 1982) and Nasdaq historical
  (`api.nasdaq.com/api/quote/PFE/historical?…`, JSON `data.tradesTable.rows`, needs browser UA).
- **New cascade (D24): Sina daily K → Nasdaq historical → Tencent K-line (best effort) → Yahoo
  spark batch → Stooq**, same `[(date, close, volume)]` row contract, so `stocks.py` (7-day
  window, risk buckets, filters) is untouched. New `_parse_sina_daily_k_payload` (strips the
  `var s=(…)` wrapper, sorts, dedupes) and `_parse_nasdaq_historical_payload` (strips `$`/commas,
  `N/A` volume → None, ascending order; URL spans ~235 calendar days at `limit≥200` for
  `STOCK_HISTORY_SESSIONS=130`).
- **Per-host breakers:** `sina:stock.finance.sina.com.cn`, `nasdaq:api.nasdaq.com`,
  `tencent_kline:<host>` (both K-line hosts now tried independently). Bare `sina` remains the
  hq.sinajs.cn index-quote breaker, deliberately distinct from the daily-K host so neither Sina
  service can disable the other; `_stock_breaker_family` prefix-matches host-scoped keys to
  families (`sina`, `nasdaq`, `tencent_kline`, `yahoo`, `stooq`) for the tab's scoped diagnostics.
- **WAF detection + body capture:** transport gained `capture_error_body` (drops `curl -f` on
  the stock path only; `HttpStatusError` carries status+body; never urllib-retried). A body
  starting `<!DOCTYPE`/`<html` or containing `waf.tencent.com` is a HOST BLOCK → 30-min
  cooldown for that host only and "blocked by WAF" in the per-ticker diagnostics. Symbol misses
  (empty payload, HTTP 404) raise `_SymbolMiss` and never trip a breaker.
- **Pacing/budget:** per-symbol stages keep ≤4 workers; `_pace_host` enforces 0.3 s + jitter
  between requests to one host (`ECON_STOCK_PACE`); `_RequestBudget` caps one refresh at 128
  HTTP requests (`ECON_STOCK_REQUEST_BUDGET`), reported as `_meta.history_requests`.
- **Never blank the tab:** the last good screen was already persisted (memory + disk cache) but
  `stocks.current_view` suppressed its picks after 5 days, so a long outage still emptied the
  page. `current_view(keep_stale=…)` (passed by `app.py` while the refresh entry carries an
  error) now keeps the picks with honest quote ages, status `cached`; the API carries
  `served_from_cache` + `sources_blocked`; the page shows a
  `cached · sources blocked · data as of <date>` badge (`.badge.cached`). Default (no refresh
  error) freshness suppression is unchanged.
- **Doctor:** new §[9/10] "US stock history" probes Sina, Nasdaq and both Tencent hosts for
  PFE/usPFE.N printing HTTP status + first 120 body bytes (the absence of this is why the outage
  looked like a blank tab), plus a real `stock_history_batch(["PFE"])` cascade probe; sections
  renumbered to /10, headlines now §[10/10]. The short self-test gained a `stock:PFE` check.
- **Drive-by fix found in verification (pre-existing, Session 15):** `render.build_stocks_page`
  reassigned `coverage = news.get("coverage")`, so with headlines active the status line printed
  a dict repr instead of "N/32 tickers with usable history". Renamed to `news_coverage` +
  regression test.
- **Verification (offline only — the sandbox has no egress to any market host; Sina/Nasdaq/
  Tencent fail the TLS handshake here, so live verification must happen on `root@econ`):**
  `python3 -m py_compile dashboard/*.py tests/*.py` clean; `python3 -m unittest discover -s
  tests` **127/127 passed** (106 before; 21 new, 5 rewritten). New coverage: real-shape Sina
  JSONP + Nasdaq payload fixtures, WAF 501 body (as HTTP error and as HTTP 200), Tencent
  percent-encoding round-trip, per-host breaker isolation (host1 WAF → host2 serves; Sina/hq
  untouched), "Sina down → Nasdaq serves" at the faked `sources._get` seam, request-budget cap,
  pacing gap, transport `-f` drop + `HttpStatusError`, doctor probes, cached-badge rendering and
  the `app.summary()` degrade path. `ECON_DEMO=1` server on :8099: `/`, `/summary`, `/stocks`,
  `/api/stocks`, `/api/summary`, `/healthz` all 200; `/stocks` renders "32/32 tickers with usable
  history" and 7 synthetic cards. Demo values are synthetic and say nothing about live picks.
- **Not done:** no deploy, no live probe — Sina/Nasdaq availability and payload shapes from
  `192.168.0.149` remain to be confirmed by `--doctor` §[9/10] after merge (§8). No new
  dependencies, keys, or services; Eastmoney deliberately not used.

### 2026-10-21 — Session 15: recent stock headlines + 7-day price movement (D22, D23)

- **Ask:** "If we can have like some recent news on the stocks selected on the dashboard and maybe
  some price movement within 7 days will help." (After reading `handoff.md` for the latest state.)
- **Scope chosen:** both additions live on the Stocks tab (`/stocks`), where the selected names are.
  No change to the board, the universe, the filters, the rank score, the risk buckets, the price
  cascade, or the 1 h screen TTL. Headlines are fetched **after** the ranking, from the displayed
  candidates only, and are never read back by the screener.
- **New `dashboard/news.py`** (D22). Cascade per ticker: Google News RSS
  (`news.google.com/rss/search?q="Name" stock when:7d`) → Bing News RSS (`format=RSS`) → Yahoo
  Finance headline RSS (`feeds.finance.yahoo.com/rss/2.0/headline?s=SYM`). All public, key-less
  RSS 2.0; parsed with `xml.etree.ElementTree` (namespace-tolerant, also accepts Atom). Filters:
  publication date inside the window (default 7 days, 1–30), undated items dropped, title must
  mention the ticker as a word / the company name / a distinctive name token, titles deduplicated
  after normalisation, at most 3 per ticker (1–5), newest first. Google's ` - Publisher` suffix is
  removed when the feed states the publisher; Bing/Yahoo do not, so their titles keep it and the
  publisher column names the feed host. Every failure becomes a per-symbol sentence; the shared
  `sources` breakers (`google_news`, `bing_news`, `yahoo_news`) stop hammering a dead feed, and a
  news failure cannot fail the screen. `sources.fetch_news(...)` is a lazy-import wrapper so
  `app.py` can call the same `backend.fetch_news(...)` in live and demo modes.
- **Demo mode** (`demo.fetch_news`) generates locally-seeded `DEMO headline …` items with no links;
  the page keeps its DEMO banner, so a preview can never look like live news.
- **Seven-day movement (D23) in `stocks.py`:** `ret7_pct` compares the latest close with the last
  close at or before (latest bar − 7 calendar days) — normally 5 U.S. sessions — and the same metric
  block carries `week_start`, `week_end`, `week_high`, `week_low`, and `recent_bars` (last 12
  sessions). The screen adds a `week` summary over the **displayed** names: average move, up/down/
  flat counts, strongest and weakest. All of it is descriptive and ends at the latest bar, so it can
  never imply intraday data.
- **UI (`render.py`):** new `stock-week` strip above the cards, per-card sparkline coloured by the
  7-day direction, `1 day` / `7 days` / `20 sessions` / `60 sessions` / volatility / drawdown /
  dollar-volume stats, a 7-day range in the meta line, and a `stock-news` block with linked
  headlines (http(s)-only hrefs, `rel="noopener noreferrer"`, escaped text, age). The intro, method
  panel and footer say plainly that headlines are third-party, unverified, and never part of the
  screen. A news outage or a `ECON_STOCK_NEWS=0` disablement is stated; cards still render.
- **Wiring:** `config.STOCK_NEWS_ENABLED/WINDOW_DAYS/PER_SYMBOL` (env: `ECON_STOCK_NEWS`,
  `ECON_STOCK_NEWS_DAYS`, `ECON_STOCK_NEWS_PER_SYMBOL`); `app.stock_screen_data()` attaches
  `screen["news"]`, with the empty-screen path returning a neutral `waiting` object so the API shape
  is stable; `--doctor` gained §[9/9] and its earlier headings were renumbered `/9`;
  `install.sh`'s import smoke test now imports `news`; README and `.env.example` document the knobs.
- **Verification (offline only — no egress to any news host from this sandbox):**
  `python3 -m py_compile dashboard/*.py tests/*.py` clean; `python3 -m unittest discover -s tests -v`
  **106/106 passed** (79 before; 27 new in `tests/test_stock_news.py` covering RSS+Atom parsing,
  window/relevance/dedup, Google→Bing→Yahoo fallback, breaker skipping, unsafe links, 7-day math and
  breadth, escaping, demo labelling, and the no-news/no-week degrade path). Demo server on `:8094`:
  `/`, `/summary`, `/stocks`, `/api/stocks`, `/api/summary`, `/healthz` all 200; `/stocks` rendered
  7 synthetic cards with the 7-day strip; `/api/stocks` reported `week` (avg +4.47%, 7 up / 0 down)
  and `news` (7/7 tickers, DEMO items). Demo values are synthetic and say nothing about live picks.
- **Not done:** no LXC deploy or live feed probe; headline availability from `192.168.0.149`
  remains unverified until `--doctor` §[9/9] runs there. No new dependencies, keys, or services.

### 2026-10-21 — Session 14: unattended cron auto-update (D21)

- **Ask:** "can we also add a git pull to cron job, i will update crontab so i dont have to manage this manually in future".
- **Owner's three choices (asked up front, since this restarts a service unattended):** track **`main` only**; **pull + restart with no test/compile gate** (the verify-then-rollback option was explicitly declined); **`install.sh` always installs the cron entry**.
- **New `tools/auto_update.sh`** (chmod 755): fetch → compare `HEAD` with `origin/main` → `git reset --hard origin/main` → `./install.sh`, and **only when the commit actually changed**, so an idle run never disturbs the dashboard. Extras that come free with doing it sanely: `flock -n` serialisation (an overlapping run skips rather than queues), a branch guard that refuses to run unless the checkout is on the tracked branch (otherwise `git pull` could merge `main` into a feature branch), `ECON_UPDATE_DRY_RUN=1` reporting mode, and UTC-timestamped logging. `git reset --hard` matches the documented manual deploy, so hand edits in `/opt/econ` are discarded by design. Guard the main-guard: `install.sh` still runs its import smoke test before touching systemd, so a commit that breaks Python imports leaves the **running** service on the old code and logs `install.sh failed`.
- **`install.sh`** now has 5 steps: step [4/5] writes `/etc/cron.d/econ-update` (`SHELL`, `PATH`, `*/30 * * * * root /opt/econ/tools/auto_update.sh >> /var/log/econ-update.log 2>&1`, file `644`), chmods the script `755`, and touches the log. `cron` was added to the apt line so the drop-in actually runs. Schedule overridable: `ECON_UPDATE_SCHEDULE='0 * * * *' ./install.sh`. **`uninstall.sh` removes the cron file too.** Cron filename has no dot (run-parts silently ignores dotted PDATE_DRY_RUN=1` reporting mode, and UTC-timestamped logging. `git reset --hard` matches the documented manual deploy, so hand edits in `/opt/econ` are discarded by design. Guard the main-guard: `install.sh` still runs its import smoke test before touching systemd, so a commit that breaks Python imports leaves the **running** service on the old code and logs `install.sh failed`.
- **`install.sh`** now has 5 steps: step [4/5] writes `/etc/cron.d/econ-update` (`SHELL`, `PATH`, `*/30 * * * * root /opt/econ/tools/auto_update.sh >> /var/log/econ-update.log 2>&1`, file `644`), chmods the script `755`, and touches the log. `cron` was added to the apt line so the drop-in actually runs. Schedule overridable: `ECON_UPDATE_SCHEDULE='0 * * * *' ./install.sh`. **`uninstall.sh` removes the cron file too.** Cron filename has no dot (run-parts silently ignores dotted names).
- **Verification:** `bash -n` clean on all four shell files. New `tests/test_auto_update.sh` — **17/17 assertions pass**, fully offline with throwaway local git repos (no network/root/systemd): up-to-date no-op, update applies and runs the stub installer, dry run changes nothing, wrong branch refuses, local edits discarded by `reset --hard`, lock contention skips cleanly. The real `install.sh` was exercised end-to-end in this sandbox with stub `apt-get`/`systemctl` under `sudo -n`: all 5 steps ran, the generated `/etc/cron.d/econ-update` was byte-checked (valid cron.d syntax with the user field), perms `644`/`755` confirmed; sandbox artefacts were removed afterwards. Python suite re-run: **79/79**.
- **Not done / owner action:** nothing on `192.168.0.149` changed. The cron entry only appears after the owner runs `cd /opt/econ && git pull && ./install.sh` once. PR #11 (7-passer list + cadence) is tracked by `main`, so merging it is what pushes those changes out automatically ~30 min later.
- **Risks recorded (§7):** `main` is now a root-level production deploy path (guard GitHub write access/2FA); a bad `main` commit can take the dashboard down with no auto-rollback (owner's choice — recovery steps written into §8.4); hand edits on the server are wiped within 30 min.

### 2026-10-20 — Session 13: full passer list (3 → 7) + screen update-cadence check

- **Ask:** (a) stop limiting the Stocks tab to three names — show the full listing of the seven that passed the screen; (b) check whether this information is updated frequently enough; (c) update `handoff.md` and open a PR.
- **(a) Cap 3 → 7, every passer shown.** `dashboard/stocks.py`: `MAX_RESULTS` 3 → 7 (default display cap) with a new `MAX_RESULTS_CEILING = 32` hard clamp so a bad override cannot dump the whole universe; `limit` is now coerced with `int()` and clamped instead of `min(MAX_RESULTS, limit)`. `max_candidates` reports the *effective* cap. Message text now distinguishes "Showing all N stock(s) that passed" from "N passed … showing the top 7 by rank score", and `eligible_count` is always the full count. `dashboard/config.py`: `STOCK_MAX_RESULTS` is now `ECON_STOCK_MAX_RESULTS` (default 7). `dashboard/render.py`: the page no longer hard-slices to 3 — it renders every candidate up to the screen's `max_candidates`; header reads "every passer, up to 7 names"; the method panel gained a "Display" bullet stating that a longer list is a wider watchlist, not a stronger signal. **No filter, threshold, ranking weight, risk bucket, provider, or universe change.**
- **(b) Frequency — measured in this checkout, not assumed.** Board refresh cycle 300 s (`ECON_REFRESH`); the stock screen's own TTL is 3600 s (`TTL["stocks"]`), and `warm_all()` additionally skips the screen entirely while a *failed* refresh is younger than 1 h. Inputs are daily K-lines, so the values only change after the U.S. close (~04:00–05:00 MYT). Conclusion: the list is capped at one real update per trading day and re-checked hourly — polling keyless providers 12× more often would add load and no new information. Kept the 1 h TTL and made the cadence visible instead: `/stocks` prints "Refresh cadence: providers re-checked at most every 60 min · next re-check in about N min · the underlying daily bars only change after the U.S. close, so this list is not intraday", and `/api/stocks` + `/api/summary.stock_screen` expose `refresh_interval_seconds`, `checked_at_utc`, `next_check_in_seconds` (added by `app._with_stock_refresh_meta`). Recorded as **D20**.
- **Verification (offline only — the sandbox has no egress to market providers):** `python3 -m py_compile dashboard/*.py tests/*.py` clean; `python3 -m unittest discover -s tests -v` **79/79 passed** (was 74; 5 added/updated: every-passer ranking, 9-passer cap + clamp, page renders 5/7 cards, cap honoured when lowered, and 3 cadence tests). Demo server on `:8091`: `/`, `/summary`, `/stocks`, `/api/summary`, `/api/stocks`, `/healthz` all 200. Demo screen reported **12 eligible → 7 shown** (`max_candidates` 7, message "12 stock(s) passed … top 7"), 7 `stock-card` elements rendered, cadence line present. Demo data is synthetic — it exercises layout/API shape only and is not evidence about live passers.
- **Not done:** no LXC deploy (`git reset --hard origin/main` on `192.168.0.149` remains owner-gated, §5/§8), no live provider probe, no change to the 1 h TTL.

### 2026-10-13 — Session 12: Moomoo Malaysia usability, timestamps, and feed diagnostics

- **Ask:** continue the merged/deployed Stocks tab without changing its U.S.-listed under-$50 scope, gates, ranking, or three-total cap; check official Moomoo MY documentation; keep it read-only and do not deploy.
- **Moomoo docs checked:** [U.S. fractional-share guide](https://www.moomoo.com/my/support/topic9_193) says only certain U.S. stocks/ETFs are eligible and the app's list can change; [U.S. fee schedule](https://www.moomoo.com/my/support/topic9_136) lists broker, settlement/regulatory, and Malaysia stamp-duty items. No per-symbol Moomoo availability was inferred or claimed.
- **Implementation:** Stocks page now displays Kuala Lumpur (MYT) and U.S. Eastern timestamps; daily-bar dates are labelled as U.S. market session dates. It links the Moomoo guides, explains that availability is not queried, and shows a non-executable MYR share-price estimate only while the existing ECB/Frankfurter USD/MYR reference is fresh (reference date + fetch time). Fees, spreads, stamp duty and FX conversion charges are explicitly excluded. Synthetic demo FX conversions are suppressed.
- **Freshness/diagnostics:** coverage now counts histories with the minimum 61-session metrics available. Partial unresolved-ticker errors and relevant provider breaker states appear on `/stocks` and in `stock_screen`; existing stale-pick suppression remains. No changes to ticker universe, price, dollar-volume, freshness, trend, risk/ranking rules, providers, or trading integration.
- **Verification:** `python3 -m py_compile dashboard/*.py tests/*.py` passed; `python3 -m unittest discover -s tests -v` passed **70/70 tests**. No LXC deployment; owner-reported live baseline remains 32/32 history, Tencent K-line, seven passing, up to three displayed.

### 2026-10-13 — Session 11: Short-term stock watchlist tab

- **Ask:** add another tab for short-term stock research, classify High/Medium/Low risk, show no more than three stocks, and keep candidate share prices below $50.
- **UI/API:** added `/stocks`, `/api/stocks`, and `stock_screen` in `/api/summary`; all pages share the existing disk-backed cache. Output is capped at three US-listed names from an editable 32-symbol watchlist.
- **Screen:** daily data must be fresh (≤5 calendar days), price $5–<$50, average 20-session dollar volume ≥$5M, positive 20-session return, and close above its 20-day average. Ranking combines 5/20/60-session returns, a 50-day trend bonus, and realized-volatility/drawdown penalties. Risk labels use trailing 20-session annualized volatility and 60-session drawdown; thresholds and limitations are shown in the tab.
- **Providers:** Tencent adjusted daily K-lines with four-way concurrency → one Yahoo Finance spark batch for misses → Stooq `.us` history. The sandbox has no market-provider egress; Tencent's US K-line endpoint/exchange suffixes/volume units remain unverified on the LXC. Existing Yahoo 429 + Stooq timeout may leave the screen without live data; it returns no picks rather than using demo data.
- **Demo/tests:** demo backend generates synthetic bars with a visible DEMO-only banner. `py_compile` passed and `python3 -m unittest discover -s tests -v` passed **63 tests**. Demo HTTP checks for `/stocks`, `/api/stocks`, `/api/summary`, and `/healthz` returned 200; demo candidates are synthetic, not live.
- **Not done:** no LXC deploy/live provider validation. See §8 for exact verification commands.

### 2026-10-08 — Session 10: Summary tab

- **Inflation meter:** semicircle on `/summary`, needle on 10y breakeven (0–5%, green/amber/red). No new fetch.
- **Recession meter:** semicircle on `/summary`, needle on the 10y–2y spread (−1 to +1.5). Red inverted, amber flat, green positive. No new fetch.

- **Fix:** summary Commodities said "Nothing loaded" even when the board had cards. Formatter now keeps a quote with a missing close as "awaiting data" and no longer drops the row. Same cache as the board.

- **Ask:** another tab that summarizes the data already gathered.
- **Wiring:** `GET /summary` renders `build_summary_page` from the same `summary()` cache as `/`. Header tabs on both pages. Sections: posture, briefing lines, rates and inflation, indices, commodities, FX, CPI, GDP, coverage. No new upstreams. Server version `econ/0.9`.
- **Pull:** `cd /opt/econ && git fetch --all && git reset --hard origin/main && ./install.sh`, then open `http://192.168.0.149:8080/summary`.

### 2026-10-08 — Session 9: Real yield as the gold inflation indicator
 Real yield as the gold inflation indicator

- **Ask:** an inflation indicator to help a gold-heavy book. Not a price forecast.
- **Choice:** FRED `DFII10` (10-year TIPS real yield), the opportunity cost of holding gold.
  Breakeven (`T10YIE`, already on the board) is expected inflation only. A Gold read card
  uses DFII10 when loaded, otherwise Fed funds − breakeven: ≥1.5 headwind, 0.5–1.5 caution,
  negative = classic tailwind. Chart sits under breakeven. Copy says it is not a forecast.
- **Wiring:** `config.FRED_REAL`, cache key `fred:real`, `/api/summary` fields `real_yield`
  and `real_yield_meta`, briefing card `gold`. Server version `econ/0.8`.
- **Not done:** not probed on the LXC. Same FRED path as `T10YIE`, which was green at 02:09 UTC.

### 2026-10-08 — Session 8: Tencent/Sina fallback for the five empty index cards
 Tencent/Sina fallback for the five empty index cards

- **Ask:** the five "awaiting data" index cards are expected (no FRED series; Yahoo 429,
  CNBC 500, Stooq timeout). Probe alternatives, then wire a working one and update this file.
- **Probe (this environment, 2026-10-08 02:01 UTC, not the LXC):**
  - Tencent `qt.gtimg.cn` HTTP 200. `sh000001` 3851.62 at 10:01 +08, `hkHSI` 24090.14 at
    09:46, `ukUKX` 10458.50 at 2026-10-07 16:35. No symbol found for DAX or Euro Stoxx 50
    (`b_DAX`, `deDAX`, `euSX5E`, and others returned `v_pv_none_match`).
  - Sina `hq.sinajs.cn` HTTP 200. `s_sh000001` live; `int_hangseng` 24130.50 with a zero
    change; `b_UKX` 10458.50; `b_DAX` 25104.36 at 2026-10-07 23:30; `b_SX5E` 6180.30 at
    2026-10-08 00:00. `int_dax` / `int_fsx5e` / `int_eurstx50` empty. `int_ftse` 9284.83
    disagrees with the 10458.50 print — not used.
  - Eastmoney `push2delay` HTTP 502.
- **Wiring:** `ASIA_QUOTE_MAP` in `sources.py`. One Tencent batch and one Sina batch,
  10 min cache, own circuit breakers. Tencent wins when both answer. Two-point history so
  the existing spark/change card works. Cascade order unchanged for FRED-backed cards.
  `--doctor` §[8/8]. `tests/test_asia_quotes.py`. Server version `econ/0.7`.
- **Also this session:** confirmed PR #7 already on `main` (`c2dc6b9`); deleted the seven
  merged `arena/*` branches. Only `main` remains.
- **Live verdict (2026-10-08T02:09:21+00:00, `root@econ`):** owner pulled `5fd45e6` and ran
  `--doctor`. §[8/8] 5/5. Levels as in §6. Yahoo crumb/charts/spark still HTTP 429, CNBC
  still HTTP 500, Stooq still 5 s timeouts. Rates fallbacks recovered to 8/8 (NY Fed EFFR
  and ECB DFR green again). No further index work unless a card stays empty after the
  service warm (install restarted the unit).

### 2026-10-08 — Session 7: Investment briefing strip (v0.6)
 Investment briefing strip (v0.6)

- **Ask:** additional improvements or a summary on the dashboard to help with investments,
  then update this handoff.
- **Choice:** do not add upstreams (Yahoo still IP-429, CNBC still HTTP 500, Stooq dead).
  The useful gap was interpretation, not another quote. New `dashboard/briefing.py` reads
  the summary dict already assembled in `app.summary()`:
  - curve: inverted / flat (<0.50) / positive
  - policy: Fed funds, ECB deposit, real-rate proxy = funds − 10y breakeven
    (≥1.5 restrictive, <0 easy)
  - inflation: US CPI row if present, plus breakeven
  - growth: contracting economies and sub-1% real GDP
  - markets: populated index breadth, Brent/WTI and gold day-change, USD-cross direction,
    and a note when index cards are still awaiting data
- **Posture rule:** Defensive if the curve is inverted (or two risk flags); Cautious if any
  risk flag or two caution flags; Constructive otherwise; Awaiting data if every card is muted.
  Copy states it is a read of this board, not a forecast and not advice.
- **Wiring:** strip under the header in `render.py` (dark cards, tone colors already used by
  the board). `/api/summary` gains `briefing`. `Handler.server_version` bumped to `econ/0.6`.
- **Tests:** `tests/test_briefing.py` — inverted → Defensive, healthy → Constructive, empty
  board does not crash, page contains the strip. Offline, stdlib unittest.
- **Not done:** no deploy (branch only until merged). Index trim vs CNBC-500 investigation
  unchanged — still the owner's call in step 1 below.

### 2026-10-08 — Session 6: Post-merge (PR #5) live verdict — Yahoo IP-banned, CNBC 500, docs-only handoff update
 Post-merge (PR #5) live verdict — Yahoo IP-banned, CNBC 500, docs-only handoff update

- **Input:** owner merged PR #5 to `main` (`e22471c`), deployed on `root@econ:/opt/econ`
  (`git fetch && git reset --hard origin/main && ./install.sh`), and ran
  `python3 /opt/econ/dashboard/sources.py --doctor` at `2026-10-08T01:13:43+00:00`.
  The output contains the v0.5 probes (`crumb handshake`, §[6/7] CNBC) so the deploy is confirmed.
  Section-by-section observations vs the 00:52 (PR #4) run:
  - **[1/7] FX & macro 4/4** — stable. Frankfurter `.app` 1.08 s / `.dev` 0.33 s (-> 2026-10-07);
    World Bank CPI 0.15 s (-> 2.95), GDP 0.13 s (-> 2.16). Same values, normal latency jitter.
  - **[2/7] Rates 6/8 (was 8/8)** — FRED primaries all green in 0.13–0.51 s
    (`DFF` 3.88 @ 10-06, `ECBDFR` 2.5 @ 10-07, `T10Y2Y` 0.51, `T10YIE` 2.36) and both Treasury
    fallbacks green (10y-2y 1.77 s, breakeven 2.91 s). **New: `nyfed EFFR` SSL connection timeout
    (5.01 s) + `ecb DFR` 10.01 s timeout.** Fallback-only impact (board still 100% via FRED), but
    rates redundancy is degraded until re-probed — possibly transient.
  - **[3/7] FRED quotes 11/11** — byte-identical story to 00:52: daily Brent 125.44 (2d old),
    US/Nikkei 1–2d old, monthly IMF set 99d old accepted by the 120-day gate. No data drift.
  - **[4/7] FRED candidates** — `(no unverified candidates)` as expected; everything confirmed is wired.
  - **[5/7] Yahoo — IP-level 429 proven.** Cookie set (1.23 s, slower than 0.16 s = jitter), but
    **`crumb handshake` fails with HTTP 429 in 0.23 s on `query2`**, and all charts
    (`^GSPC` 0.35 s, `^GDAXI` 1.64 s, `^HSI` 1.48 s) + spark batch (1.18 s) are 429.
    The crumb *endpoint* rejecting the IP rules out any auth/pacing fix from this address.
    Breaker correctly cooling (`retry_in=879s` ≈ 15-min 429 policy). The 1.5 s pacing +
    cookie+crumb pipeline is implemented correctly — the network identity is what's blocked.
  - **[6/7] CNBC 0/6 — all HTTP 500 (not the predicted 403).** `.GDAXI` 2.58 s, `.FTSE` 0.15 s,
    `.HSI` 0.11 s, `.SSEC` 0.12 s, `.STOXX50E` 0.09 s, batch 1.18 s. Fast 500s = request reaches
    CNBC, server errors. Most likely symbol-format/param rejection or endpoint drift
    (`quote-html-webservice/quote.htm?...&requestMethod=quick`), less likely headers/IP block.
    Doctor does not log the 500 body today, so root cause needs the manual curls in §8.2.
    Breaker: `cnbc: degraded retry_in=0s`.
  - **[7/7] Stooq 0/3 + CoinGecko 2/2** — Stooq still 5.01 s connect timeouts ×3 (dead, ~0 ms in
    normal warming via breakers). CoinGecko fresh: PAX Gold 4133.21, Kinesis Silver 60.79
    (2026-10-08, <0.5 s) — small upticks vs 00:52, proving daily quotes flow.
- **Changes in this session (`arena/cda0bd47-econ`): docs-only, no code touched.**
  `handoff.md`: §2 branch → `arena/cda0bd47-econ`, §4 → v0.5-deployed, new D13 verdict row,
  §6 rewritten with the 01:13 measurements + unchanged board coverage (indices es still 4/9:
  `^stx`/`^dax`/`^ukx`/`^shc`/`^hsi` empty; everything else 100%), §7 risks updated
  (Yahoo settled as IP ban; CNBC 500 suspects ordered; NY Fed/ECB flagged transient-or-redundant),
  §8 replaced with the owner decision (trim-to-4 / keep-9 / investigate-CNBC) + the two curl
  commands that unblock diagnosis + cooldown re-probe + summary check.
- **What this rules in/out:** Yahoo needs no further code iteration from this IP (any retry logic
  already exists and behaves correctly). CNBC is the only remaining cheap path to 9/9 indices,
  and only if the 500 body shows a fixable request problem. FRED/Treasury/CoinGecko/Frankfurter/
  World Bank are a verified-solid core — no changes proposed there.
- **Still needs owner/LXC:** the §8 decision + (for option C) the two CNBC curl bodies + a
  ≥30-min-cooldown `--doctor` re-run of §§[2/7]+[5/7] to classify Yahoo/NYFed/ECB as
  transient vs permanent.

### 2026-10-08 — Session 5: Live doctor verification of PR #4, Yahoo crumb auth, CNBC index fallback

- **Input:** owner deployed PR #4 (`e17d018`) to `root@econ:/opt/econ` and ran
  `python3 /opt/econ/dashboard/sources.py --doctor` at `2026-10-08T00:52:13+00:00`.
  Measured ground truth from the LXC:
  - Frankfurter `.app`/`.dev`: 1.34 / 0.16 s; World Bank CPI/GDP: 0.14 / 0.14 s (4/4 passed).
  - Rates & curve: 8/8 passed! `ustreasury breakeven` PASSED in 3.55 s -> ('2026-10-07', 2.36),
    verifying the case-insensitive header fix live.
  - FRED quote series: 11/11 passed (0.11–0.55 s). WTI monthly `POILWTIUSDM` (0.51 s) and Brent
    daily `DCOILBRENTEU` (0.11 s) + monthly `POILBREUSDM` (0.43 s), copper, wheat, aluminum, nickel
    all accepted by the 120-day IMF gate; daily indices fresh (1–2d old).
  - Yahoo Finance: cookie set in 0.16 s. But `chart ^GSPC` (0.17 s), `chart ^GDAXI` (1.50 s),
    `chart ^HSI` (1.48 s), and `spark batch` (1.50 s) all failed with `HTTP 429`. Conclusively proved
    that cookie alone does not resolve Yahoo's 429 on the LXC.
  - Stooq: connect timeouts bounded to 5.02 s each (15 s total probe vs old 63 s).
    CoinGecko `pax-gold` (0.46 s -> 4123.7) and `kinesis-silver` (0.48 s -> 60.2) passed.
  - Live board status: Commodities 8/8 (100%), FX 8/8 (100%), CPI 7/7 (100%), GDP 7/7 (100%),
    Rates & Curve 100%. Indices: 4/9 populated, 5/9 unpopulated (`^stx`, `^dax`, `^ukx`, `^shc`, `^hsi`).
- **Implemented on `arena/3caf56b5-econ` (v0.5 follow-up):**
  - **Yahoo Crumb Authentication:**
    * Modern Yahoo query APIs require a session crumb (`v1/test/getcrumb`) matching the `fc.yahoo.com`
      cookie to authorize requests.
    * Implemented `_fetch_yahoo_crumb(cookie)` and `_yahoo_session_crumb()` with 1-hour caching.
    * Appended `&crumb={crumb}` to `_yahoo_history` and `_yahoo_spark_batch` requests.
    * Added `crumb handshake` probe in `_doctor_yahoo`.
  - **CNBC Quote Provider & Cascade:**
    * Implemented `CNBC_MAP` (`.SPX`, `.NDX`, `.DJI`, `.STOXX50E`, `.GDAXI`, `.FTSE`, `.N225`,
      `.SSEC`, `.HSI`).
    * Implemented `_parse_cnbc_quotes`, `_cnbc_quote_to_history`, `_cnbc_batch`, and `_cnbc_history`
      with 10-minute caching. In warming, all 5 unmapped indices resolve in 1 single HTTP request.
    * Added CNBC to the cascade in `stooq_history`: `Yahoo -> FRED -> CNBC -> Stooq -> CoinGecko`.
    * Added Section `[6/7]` to `sources.py --doctor` to independently probe CNBC for `.GDAXI`,
      `.FTSE`, `.HSI`, `.SSEC`, and `.STOXX50E`, plus batch fetch.
  - **Transport & Simulation:**
    * Updated `tools/sim_lxc_network.py` to support CNBC simulation. Baseline `warm_all()`:
      **6.6 s / 24 of 24 keys filled** (indices 9/9, commodities 8/8, FX 8/8, CPI/GDP 7/7).
      When simulating CNBC 403 failure (`ECON_SIM_CNBC_FAIL=1`), gracefully completes in 6.8 s
      with 19/24 keys filled and breaker tripped.
  - **Verification — offline:**
    * `python3 -m unittest discover -s tests -v` → **47 passed** (all 37 existing + 10 new tests).
    * `python3 dashboard/sources.py --doctor` exits 0 with all 7 probe sections.
    * Demo mode on port 8080: summary has 9 indices and 8 commodities; HTML renders 29 inline SVGs.
- **Still needs LXC evidence:** rerun `python3 /opt/econ/dashboard/sources.py --doctor` after
  deploying PR #5 to verify whether Yahoo crumb handshake succeeds or if CNBC answers. Follow §8.

### 2026-10-08 — Session 4: LXC doctor evidence → confirmed series, bounded transport, Yahoo probe fix

- **Input:** owner supplied the live `root@econ` doctor output captured at `2026-10-08T00:18:04Z`.
  This is the LXC's measured ground truth; the sandbox could not independently re-query data hosts.
  Key results:
  - Frankfurter `.app`/`.dev`: 0.69/0.72 s; World Bank CPI/GDP: 1.81/0.48 s.
  - FRED policy/curve IDs (`DFF`, `ECBDFR`, `T10Y2Y`, `T10YIE`) all worked in about 0.6–0.7 s;
    NY Fed EFFR and Treasury 10y–2y worked. Treasury breakeven failed with `no 10Y breakeven data`
    in 3.81 s and no cause detail.
  - FRED `SP500`, `NASDAQ100`, `DJIA`, `NIKKEI225`, and daily Brent `DCOILBRENTEU` were live.
    `DCOILWTI` returned 404 in 24.47 s. Copper/wheat and the monthly WTI/Brent/aluminum/nickel
    candidates were live, with their latest observations 99 days old. `PSILVUSDM` and
    `GOLDAMGBD228NLBM` returned 404 in 12.60/25.42 s.
  - Yahoo cookie handshake succeeded; spark batch got HTTP 429 in 0.30 s. The old doctor then
    skipped v8 chart tests in 0.00 s because the spark 429 had already tripped Yahoo's breaker;
    chart+cookie behavior remains untested on the LXC.
  - Stooq `.com`, `.pl`, and HTTP `.com` all timed out at about 21.06 s each. CoinGecko
    `pax-gold`/`kinesis-silver` both worked in 0.47/0.54 s.
- **Implemented on `arena/8d320fd8-econ` (v0.4 follow-up, pending owner merge):**
  - FRED: replace WTI `DCOILWTI` with monthly `POILWTIUSDM`; keep daily Brent `DCOILBRENTEU` and
    add monthly `POILBREUSDM` fallback; remove 404 silver/gold FRED candidates; set monthly IMF
    freshness limits to 120 days. Add optional FRED-only aluminum/nickel cards from `PALUMUSDM` and
    `PNICKUSDM`. Gold/silver CoinGecko mappings are unchanged.
  - `_fred_csv_series`: 8 s regular request, one 5 s widen to at most 5 years, then a process-local
    24 h `_FRED_DEAD` negative cache after a confirmed 404. Monthly quote histories request 5 years.
  - `_get`: do not retry TCP failures or completed HTTP errors through urllib; allow only
    TLS/HTTP-protocol fallback and share one total time budget between curl and urllib.
  - Treasury CSV headers are normalized case-insensitively (`10 Yr`/`10 YR`); Yahoo `--doctor`
    now probes cookie-backed v8 charts before spark and clears Yahoo breakers between probes.
  - Updated the simulator with the measured per-provider latencies; it now fakes curl and urllib
    separately so each checkout's real `_get()` fallback policy is exercised.
- **Verification — offline only:**
  - `python3 -m unittest discover -s tests -v` → **37 passed**; `py_compile` passed.
  - Demo mode on port 8091: `/`, `/api/summary`, `/healthz` → **200**; 9/9 indices, 8/8 commodities,
    8/8 FX, 7 CPI, 7 GDP, 1460 curve points, 365 breakeven points, `providers: []`; 29 inline SVGs.
  - `python3 dashboard/sources.py --doctor` in the sandbox exited **0** and failed external checks
    gracefully (no data-host egress). Its Yahoo chart probes were no longer masked by the spark
    breaker, but these failures are not evidence about the LXC.
  - Same simulated LXC network, baseline PR #3 code (`bd8c6d2`) vs this branch: `warm_all()`
    **35.8 s / 14 of 22 keys → 6.3 s / 19 of 24 keys**; indices 4/9 → 4/9, commodities 3/6 → 8/8,
    FX 8/8 and CPI/GDP 7/7 on both. The synthetic sim returns 30 curve/breakeven points; this is a
    transport/cascade A/B, not a live-deploy measurement.
- **Still needs LXC evidence:** rerun `--doctor` after deployment to confirm the new FRED mappings,
  Treasury breakeven, Stooq cost, and especially whether v8 chart works with the cookie. Follow
  §8; do not infer an answer from the sandbox.
- **PR #4** (`arena/8d320fd8-econ` → `main`) is open for owner review/merge; it has not been merged
  or deployed. The agent stops before merging.

### 2026-10-08 — Session 3: v0.2 live-deploy diagnosis → v0.3 (breakers, batched Yahoo, FRED gate) v0.2 live-deploy diagnosis → v0.3 (breakers, batched Yahoo, FRED gate)
- **Input:** the v0.2 deploy output pasted from `root@econ:/opt/econ`. Working: `fx` 8/8 (1.06 s),
  `wb_cpi`/`wb_gdp` 7/7 (3.47 s), `DFF`/`ECBDFR`/`T10Y2Y`/`T10YIE` all live off FRED CSV in
  0.11–0.61 s, curve 1043 pts. Broken: **indices 4/9, commodities 4/6**, and two quotes that took
  43.2 s / 55.4 s to resolve.
- **Root causes, from the pasted error strings (not guessed):**
  1. Yahoo **HTTP 429** on every symbol after the first (`^GDAXI`, `^FTSE`, `000001.SS`,
     `^STOXX50E`, `^HSI`, `CL=F`) — 15 sequential chart calls from one IP.
  2. `stooq.com` **and** `stooq.pl` TCP connect timeout after 5 s, retried for *every* symbol
     (~10 s/card/cycle wasted, and it is what pushed `cl.f` to 55 s).
  3. FRED **HTTP 404** for `DCOILWTI` → no oil fallback at all. (Session 2's "FRED tarpits from
     the LXC" theory was wrong: FRED answered in 0.11 s.)
- **Implemented v0.3** (`dashboard/sources.py`, `app.py`, `render.py`):
  - **Circuit breakers per provider** (`provider_available` / `note_provider_*`; 30 min cooldown,
    15 min after a 429, instant on TCP failure). `curl` now reports the HTTP status via a `-w`
    marker so a 429 is distinguishable from a timeout. State is exposed as `providers` in
    `/api/summary` and rendered as a footer "upstream health" line.
  - **Pre-flight** `warm_providers()`: parallel 3 s probes of all `STOOQ_ENDPOINTS` (shared list,
    so fetcher and probe cannot drift), plus `--connect-timeout 3` for stooq.
  - **Yahoo**: `prefetch_yahoo()` pulls every stale symbol in **one** `v7/finance/spark` request
    per cycle; pacing 0.45 s → 1.5 s (`ECON_YAHOO_PACE`); `fc.yahoo.com` cookie handshake
    (`ECON_YAHOO_COOKIE=0` disables); stop at the first 429 instead of hammering host 2.
  - **FRED**: `_fred_quote_history` refuses observations older than the series' `max_age_days`;
    `_fred_csv_series(window_years=…)` widens the window once on a 404, so the error becomes
    "last observation 2020-04-24 is 2357d old" instead of a bare 404. FRED is now breaker-tracked
    so a tarpitting FRED costs ~0 ms instead of 12 s × 13 series.
  - **Misc**: `COINGECKO_MAP` (adds a silver fallback, unverified), `_ustreasury_*` now surface the
    underlying cause, `sources.py --doctor` (6-section probe incl. FRED candidates).
- **Verification — all offline; the sandbox has no egress to any data host:**
  - `python3 -m unittest discover -s tests` → **22 passed** (cascade order, breakers, FRED gate,
    404 widening, stooq cooldown, curl status parsing, footer rendering, `warm_all` pre-flight).
  - Demo mode on `:8097` → `/healthz` 200; `/api/summary` 200 with 9/9 indices, 6/6 commodities,
    8/8 fx, 7 cpi, 7 gdp, 1460 curve pts, 365 breakeven pts, `providers: []`; `/` 200, 81.7 kB,
    26 inline SVG charts.
  - Live mode with every host blocked → all three endpoints still 200, 6 error lines, breaker
    footer rendered, no crash.
  - `tools/sim_lxc_network.py` replaying the LXC's measured latencies against the real cascade:
    **`warm_all()` 38.4 s → 8.6 s, keys filled 14/22 → 16/22** (indices 4/9 → 5/9,
    commodities 3/6 → 4/6) on the identical fake network. The old code reproduced the deploy
    numbers (4/9 indices, fx 8/8, cpi/gdp 7/7) before the fix, which is what makes the sim credible.
- **Still open:** none of the new Yahoo-spark / cookie / FRED-candidate behaviour is confirmed
  against the real network. One `python3 /opt/econ/dashboard/sources.py --doctor` run on the LXC
  settles all of it (§8.2).
- **Follow-up (2026-10-08):** owner merged PR #3 into `main` (branch commit `bd8c6d2`) and
  deployed it. This is recorded from the owner's report; the session that merged it lost
  GitHub access afterward, so the merge was not independently verified here.

### 2026-10-07 — Session 2: live-deploy root-cause fixes + v0.2 pushed to Git
- Reviewed terminal logs from the first live run on `root@econ:/opt/econ`:
  1. `fx` (8/8), `wb_cpi` (7/7), and `wb_gdp` (7/7) succeeded in ~1s once the refresher
     reached them, but were starved behind 15 sequential market-quote timeouts on restart.
  2. `stooq.com` timed out, `query1.finance.yahoo.com` returned HTTP 429 (bot User-Agent /
     bursting), and `fred.stlouisfed.org` timed out in `ssl.read` after 15s (Akamai tarpitting
     Python's HTTP/1.1 `urllib` + unwindowed `fredgraph.csv` generating full history since 1954).
  3. The ad-hoc shell patches from the end of Session 1 (Yahoo map + Plan B FRED quotes) had
     been pasted on the server `/opt/econ` only and were not yet in Git.
- **Implemented & committed v0.2 in Git (`dashboard/config.py`, `sources.py`, `app.py`, `render.py`, `demo.py`, `install.sh`):**
  - **Transport:** `_get()` now uses `curl -4 -g -fsSL --compressed` (HTTP/2, IPv4-forced,
    browser UA, 5s connect timeout) with an IPv4-first `urllib` fallback.
  - **Market quotes cascade:** Yahoo Finance (`query2`/`query1` v8 chart with URL-encoded
    tickers and 0.45s rate lock) → FRED (`SP500`, `NASDAQ100`, `DJIA`, `NIKKEI225`,
    `DCOILWTI`, `DCOILBRENTEU`, `PCOPPUSDM`, `PWHEAMTUSDM`) → Stooq (`.com`/`.pl`) →
    CoinGecko (`pax-gold` for `xauusd`). Added `fred_quote()` helper and `FRED_QUOTES` in `config.py`.
  - **Policy rates & yield curve cascade:** Added `&cosd=YYYY-MM-DD` to all `fredgraph.csv`
    requests AND added automatic official fallbacks: NY Fed Markets API (`DFF`), ECB Data
    Portal API (`ECBDFR`), and US Treasury Daily Par/Real Yield Curve CSVs (`T10Y2Y`, `T10YIE`).
  - **Refresher & cache:** Reordered registry so fast macro sources warm first, parallelized
    warming across 4 worker threads, and added atomic disk cache persistence
    (`/var/tmp/econ-dashboard-cache.json`) so `systemctl restart` keeps last good data.
  - **UI fixes:** Fixed market card titles to display human names (`S&P 500`) instead of raw
    tickers (`^spx`), added dynamic source & `stale` badges, and wired `errors` into the footer.
  - Added CLI self-test (`python3 /opt/econ/dashboard/sources.py`).

### 2026-10-07 — Session 1: kickoff + v0.1 built
- Inspected repo: empty (`README.md` only) at commit `8e74b84`.
- Server confirmed: Debian LXC `econ` at `192.168.0.149`, root access.
- Established this `handoff.md` convention.
- **Decisions locked (D1–D3):** custom app, native install, no-key sources.
- **Built v0.1 of the dashboard:** stdlib-only Python app (see §4), systemd unit,
  idempotent `install.sh`/`uninstall.sh`, demo mode for offline previews.
- Tested in sandbox: all 7 sections render, `/api/summary` OK, graceful per-source
  error handling in place. 27 inline SVG charts, dark wall-board UI, 5-min auto-refresh.
- Merged PR #1 (`arena/4b243469-econ` → `main` at `b594350`).

### 2026-11-13 — Reliability, accessibility, and release checks

- Baseline: 234 offline Python tests passed.
- Fixed failed refreshes resetting last-good `at`: retain the original data age,
  record `attempted_at` separately, and retain hourly stock failure backoff.
- Serialized disk snapshot/replacement and use unique, private temporary files,
  fsync, atomic replace, and cleanup. Disk restore ignores unknown registry keys
  and invalid/future/non-finite timestamp or TTL metadata.
- Added shared refresh pause/resume/manual controls with browser persistence,
  hidden-tab timer suspension, and no-JS timed-refresh fallback. No CDN/deps.
- Added skip link, focus styling, main landmark, active-tab semantics, and mobile
  navigation wrapping.
- Added nosniff, no-referrer, restrictive resource policy (inline local CSS/JS
  permitted), and HEAD support. Preview embedding remains supported.
- Added GitHub Actions offline gates on Python 3.10–3.13 and seven regression tests.
  Existing injection tests now permit exactly one bundled refresh script while
  retaining assertions that untrusted content and links stay escaped/sanitized.
- Validation: 241 Python tests; 22 updater shell assertions; py_compile; diff check;
  all 11 HTML/API/health routes returned 200 in the local demo server and JSON
  parsed successfully. Preview uses bundled sample data, not live quotes.
- Live upstream market availability cannot be tested in the restricted sandbox;
  verify `/api/status` on LXC after deployment. Trading logic is unchanged.

### 2026-11-21 — Drawdowns live-reconciliation upgrade (D31)

- **Symptom reported:** `/drawdowns` values differed from live-reported figures (both latest index points and peak / drawdown %, plus MSCI World missing when Yahoo 429s on the LXC).
- **Root causes identified:**
  1. Yahoo `v8/finance/chart` silently answers `range=max&interval=1d` with `dataGranularity: "1mo"` (monthly candles), distorting peaks or failing the 10-day freshness gate.
  2. Yahoo HTTP 429 on the LXC forced US indices onto `FRED` (`SP500`, `NASDAQ100`, `DJIA` — 1–2 business days behind live markets, closes only, 10y cap) and left MSCI World (`^990100-USD-STRD`) completely unavailable.
  3. Live financial sites differ between intraday-high drawdown and closing-high drawdown; showing only daily closes could never match intraday-high trackers even on identical feeds.
  4. Hourly-only cache with no 5-min index quote overlay left `/drawdowns` static during US trading hours.
- **Changes implemented (`dashboard/drawdown.py`, `sources.py`, `app.py`, `render.py`, `config.py`, `demo.py`, `.env.example`, `README.md`, `tests/test_drawdowns.py`):**
  - `drawdown.from_history` now supports `(date, close)` and `(date, close, high)` rows, tracking `intraday_peak` / `intraday_drawdown_pct` alongside `close_peak` / `close_drawdown_pct` (keeping `peak` / `drawdown_pct` aliases backward-compatible and leaving `intraday_peak=None` on close-only feeds). `drawdown.apply_quote` overlays fresh 5-min index quotes, rejecting stale quotes older than `daily_close_date` or >7 days.
  - `sources.index_drawdown_history` uses `period1=0&period2=<now>&interval=1d` on Yahoo (rejecting non-`1d` `dataGranularity`), then cascades across Sina US daily K (`.INX`/`.NDX`/`.DJI`), Nasdaq index historical (`NDX`), Tencent raw `kline/kline` (`us.INX`/`us.NDX`/`us.DJI`), official MSCI `getLevelDataForGraph` (`990100 USD STRD`, strictly verifying echoed code/variant/currency), and FRED (`SP500`/`NASDAQ100`/`DJIA`).
  - `sources.index_quotes_batch` cascades Sina `hq.sinajs.cn/list=gb_$inx,gb_$ndx,gb_$dji` (resolving US trade date via Sina's ET field `[25]`+`[29]` so UTC+8 morning timestamps don't shift Friday closes to Saturday) → Nasdaq `NDX` `/info?assetclass=index` → Tencent `qt.gtimg.cn/q=usINX,usNDX,usDJI` → Yahoo `v8/finance/chart`.
  - `app.py` registers `drawdown_quotes` (`TTL=300`), immediately refreshes pre-upgrade close-only `drawdown:*` entries on startup, and resets drawdown/quote breakers on `/drawdowns?refresh=1`. `render.py` renders live index points, session move, history-bar close anchor, and a 2×2 **Intraday high** + **Closing high** grid. `--doctor` gained §[12/12] (`_doctor_drawdowns`).
- **Verification:** `py_compile`, **258/258** Python unit tests, **22/22** `test_auto_update.sh` assertions, and `ECON_DEMO=1` smoke check across `/drawdowns`, `/api/drawdowns`, `/api/status`, and `/summary`. After merging to `main` (auto-deployed within ~30 min by `auto_update.sh` or immediately via `sudo /opt/econ/tools/auto_update.sh`), verify on `root@econ` with `python3 /opt/econ/dashboard/sources.py --doctor` §[12/12] and `curl -s localhost:8080/api/drawdowns | python3 -m json.tool`.

### 2026-11-22 — Gold drawdown peak correction (D32)

- **Symptom reported:** the Gold card on `/drawdowns` showed **4,672.31** as the
  highest value, while gold's actual all-time high is **~$5,590–5,602 on
  2026-01-28** (spot intraday; LBMA PM fix peaked near $5,405).
- **Root cause:** `app.fetch_gold_drawdown` reused `sources.stooq_history()`, the
  generic market-quote cascade. That cascade is **close-only** and its last-resort
  provider, `_coingecko_history()`, hard-capped `days` to **90**:
  `...market_chart?...&days={min(days, 90)}&interval=daily`. On the LXC Yahoo
  returns 429 and Stooq times out, so CoinGecko was the only reachable gold source.
  A 365-day request was silently truncated to 90 days (~2026-08-24 → 2026-11-22),
  whose highest close was ~4,672.31; the January 2026 record fell outside the
  window. A second defect: every gold source returned closes only, so the card's
  **Intraday high** column was permanently `—` and the true intraday record
  ($5,602.22) could never appear.
- **Fix (`dashboard/sources.py`, `drawdown.py`, `app.py`, `demo.py`, `README.md`,
  `handoff.md`, `tests/test_drawdowns.py`):**
  - New `sources.gold_drawdown_history()` dedicated cascade: Yahoo `GC=F`
    (`period1=0&period2=<now>&interval=1d`, maximum available daily OHLC) →
    Stooq `xauusd` daily OHLC (`Date,Open,High,Low,Close,Volume`) → CoinGecko
    PAX Gold daily closes (up to 365 days). Returns `(rows, source)` with
    `(date, close, high)` rows where available.
  - Factored the index cascade's Yahoo full-history request into
    `_yahoo_chart_ohlc_history()` and reused it for gold; added
    `_parse_stooq_csv_ohlc()` and an `ohlc=True` mode on `_stooq_raw_history()`.
  - Raised `_coingecko_history`'s cap from 90 to 365 days (CoinGecko's free API
    maximum) and `drawdown.GOLD_HISTORY_DAYS` from 365 to 3650, with each
    provider clamping to its own maximum.
  - `app.fetch_gold_drawdown` now calls `backend.gold_drawdown_history()` and
    tags items with `history_kind="gold-deep-ohlc"`; `warm_all()` refreshes
    pre-upgrade gold entries immediately so the old 4,672.31 cache value does not
    linger for the hourly TTL after deployment.
  - `--doctor` §[12/12] gained a `drawdown cascade gold` probe; demo mode now
    generates a deterministic January 2026 record run-up (~$5,591 close /
    ~$5,625 intraday high) so offline previews show the corrected card.
- **Verification:** `py_compile`, **278/278** Python unit tests, **22/22**
  `test_auto_update.sh` assertions, and an `ECON_DEMO=1` smoke check of
  `/drawdowns` + `/api/drawdowns` showing Gold **Intraday high 5,624.64** and
  **Closing high 5,591.09**, both dated **2026-01-28**, with drawdowns of
  −21.51% and −21.04%. After merging to `main`, verify on the LXC with
  `python3 /opt/econ/dashboard/sources.py --doctor` §[12/12] and
  `curl -s localhost:8080/api/drawdowns | python3 -m json.tool`; the gold
  `close_peak` should be ~5,400–5,600 (depending on whether Yahoo, Stooq or
  CoinGecko serves), not ~4,672.
