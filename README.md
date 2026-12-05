# econ

Self-hosted, glanceable **global macro dashboard** for a Debian LXC container
(hostname `econ`, LAN IP `192.168.0.149`, port `8080`).

A dark-mode wall-board for world indices, commodities, currencies, inflation,
central-bank rates, and the US yield curve — plus a **Pulse** tab connecting
world & bullion news snippets with plain-English macro drivers for stocks, gold,
and silver, an **Economy 101** tab that explains the US and Malaysian economies
in plain English, and a **Stocks** tab that screens a fixed US watchlist and
lists every short-term technical candidate under $50 that passes (up to seven,
ranked) with backward-looking low/medium/high risk labels. Served
by a **Python-stdlib-only app** (no pip, no venv, no Docker, no CDN). Market data
needs no API keys; optional Telegram notifications need your own bot token.

**Start here → [`handoff.md`](handoff.md)** — project state, decisions, ops runbook,
and the session log. It is updated on every change session.

## Quick start (on the server)

```bash
apt install -y git curl
git clone https://github.com/shashidaren/econ /opt/econ
cd /opt/econ && ./install.sh
# → http://192.168.0.149:8080
```

Deploy updates any time (resets any local ad-hoc edits on the server):

```bash
cd /opt/econ && git fetch --all && git reset --hard origin/main && ./install.sh
```

## Automatic updates (cron)

`install.sh` also drops a cron entry, so merged work reaches the LXC hands-free:

| Item | Default |
|---|---|
| Cron file | `/etc/cron.d/econ-update` (written by `install.sh`, safe to edit) |
| Schedule | every 30 min — override with `ECON_UPDATE_SCHEDULE='0 * * * *' ./install.sh` |
| Script | `/opt/econ/tools/auto_update.sh` (tracks `origin/main`) |
| Log | `/var/log/econ-update.log` — `tail -f /var/log/econ-update.log` |

```bash
sudo /opt/econ/tools/auto_update.sh                    # run it now
ECON_UPDATE_DRY_RUN=1 sudo /opt/econ/tools/auto_update.sh   # report only, change nothing
sudo rm -f /etc/cron.d/econ-update                     # stop unattended updates
```

How it behaves:

- **Only `main` is tracked.** Anything merged to `main` goes live on the next run
  (up to 30 min later); feature branches and open PRs are ignored until merged.
- **It restarts the service only when the commit actually changed**, so an idle
  run never disturbs the dashboard.
- **It runs `git reset --hard origin/main`, exactly like the manual deploy above,
  so every hand edit inside `/opt/econ` is discarded.** Edit in git, never on
  the server — the next run will overwrite it.
- Runs are serialised with `flock`; an overlapping run skips instead of queueing.
- If the checkout is on some other branch, the job refuses rather than merging
  `main` into it.
- Before install/restart, the updater runs `py_compile` and the offline
  `unittest` suite. If either fails, it restores the previous checkout and
  leaves the running service untouched. `install.sh` also runs its import smoke
  test before restarting. If installation itself fails, the updater restores
  and attempts to reinstall the previous revision.

### If the updater reports "test gate failed"

The gate output (the Python traceback) is in the run log, so the failing test name
is always recoverable — read-only, no service change:

```bash
sudo grep -nE '^(FAIL|ERROR):|^Ran [0-9]+ tests|^(OK|FAILED)' /var/log/econ-update.log | tail -20
sudo grep -n -A25 "test gate failed" /var/log/econ-update.log | tail -40
```

The gate runs inside `/opt/econ`, not in a pristine export, so **server-local
state participates**: the ignored `.env`, `__pycache__`, and any untracked
leftovers. Reproduce it faithfully in a throwaway copy (this copies `.env`
without printing it; delete the copy afterwards because it contains credentials):

```bash
sudo install -d -m 700 /tmp/econ-gate
sudo cp -a /opt/econ /tmp/econ-gate/econ
cd /tmp/econ-gate/econ && python3 -m py_compile dashboard/*.py tests/*.py
cd /tmp/econ-gate/econ && python3 -m unittest discover -s tests -v
cd / && sudo rm -rf /tmp/econ-gate      # do not leave a copy of .env behind
```

Then compare against the committed revision only — if this passes, the failure
came from local state, not the release:

```bash
mkdir -p /tmp/econ-pristine && cd /tmp/econ-pristine
git -C /opt/econ archive <commit> | tar -x
python3 -m unittest discover -s tests
```

Useful read-only checks: `sudo python3 /opt/econ/tools/telegram_alert.py --check`
(reports enabled/credential *format* only — never the token or chat ID),
`sudo git -C /opt/econ status --porcelain --ignored | head -20` (what local,
ignored state exists), and `sudo find /opt/econ -name '__pycache__' -o -name '*.pyc'`
(stale bytecode; `python3 -m compileall -q` or a fresh copy invalidates it).

`.env` is production configuration, not code, and the offline suite never reads
it: tests always pass an explicit `--env-file`. A credential or syntax problem
there is reported by `--check` and never by the auto-updater's gate.

Preview without a server (sample data): `ECON_DEMO=1 python3 dashboard/app.py`

## Market Pulse — Stocks & Precious Metals at a glance

- `/pulse` — plain-English macro drivers, relative-value ratios, and curated
  world/bullion RSS snippets; `/api/pulse` returns the JSON view model (also
  nested in `/api/summary` as `pulse` and summarised on `/` via a compact
  glance strip).
- **Macro Tug-of-War scorecards:** side-by-side **Precious Metals Backdrop
  (Gold & Silver)** and **Stock Market Backdrop** cards built from five live
  channels already cached on the board — real interest rates (`DFII10` or
  `Fed funds − 10Y breakeven`), inflation & crude oil, the `10Y–2Y` yield curve
  & global GDP breadth, global equity risk mood (`up/populated` + Copper vs
  Gold), and USD breadth with a Malaysian Ringgit (`USD/MYR`) lens.
- **Precious metals & cross-asset yardsticks:** spot Gold and Silver in
  `USD / troy oz` alongside indicative `RM / gram` (and Silver `RM / 100g`)
  when both metal and ECB `USD/MYR` quotes are fresh (`USD/oz × USD/MYR ÷ 31.1034768`,
  excluding dealer spreads/workmanship), plus **Gold/Silver Ratio** (`Au ÷ Ag`)
  and **S&P 500 Priced in Gold** (`S&P ÷ Gold`) with ~60-observation inline SVG
  charts.
- **World & market news snippets:** five curated RSS streams (*Gold, Silver &
  Bullion*, *Central Banks, Rates & Bond Yields*, *Inflation, Jobs & Growth*,
  *Geopolitics, Tariffs & Oil*, *Stock Market, Earnings & AI/Chips*) via
  Google News RSS → Bing News RSS → Yahoo Finance RSS on a 30-minute cadence
  (`ECON_PULSE_NEWS_TTL=1800`) under isolated `pulse_news:*` circuit breakers.
  Undated items are dropped, duplicates across streams are removed, and each
  headline carries a rule-based textbook channel tag explaining how markets
  *usually* read that theme. Click **Fetch latest news** (`/pulse?refresh=1`)
  to reset `pulse_news:*` breakers and pull fresh feeds immediately.
- **Layman cheat sheet:** a 7-scenario reference table showing how rate cuts,
  sticky rates, inflation/oil shocks, wars/tariffs, strong earnings/AI booms,
  recessions, and USD/MYR moves typically affect **Stocks**, **Gold**, and
  **Silver**. Configure with `ECON_PULSE=0`, `ECON_PULSE_NEWS=0`,
  `ECON_PULSE_NEWS_DAYS=7`, and `ECON_PULSE_NEWS_PER_TOPIC=4`. Educational
  context only — never a forecast or investment advice.

## Economy 101 — US vs Malaysia, in plain English

- `/economies` — a layman-oriented explainer tab; `/api/economies` returns the
  same view model as JSON (also nested in `/api/summary` as `economy`).
- **At a glance:** one panel per country with the same four annual indicators —
  real GDP growth, CPI inflation, unemployment, and trade openness
  (exports + imports as a share of GDP) — each print labelled with its year, plus
  a one-sentence read and a plain-language "what the numbers mean" list driven by
  fixed thresholds (growth 0/2/4/7%, inflation 0/2/3/5%, unemployment
  3.5/5.5/8%, trade 50/100% of GDP).
- **Charts:** two-line SVG comparison charts (US vs Malaysia) for growth and
  inflation over `ECON_HISTORY_YEARS` (default 12 years), a trade-openness bar
  comparison, and a USD/MYR line chart. Missing years are gaps, never
  interpolated. All charts are inline SVG — no JS, no CDN.
- **How the two are linked:** short cards on the ringgit, the Fed funds/OPR
  interest-rate gap, imported inflation, energy and palm oil, the electronics
  and semiconductor cycle, and risk-off dollar flows. These are described as
  transmission channels, not modelled causal estimates.
- **Households:** "If you live in Malaysia" and "If you live in the United
  States" cards (prices, loan repayments, jobs/exports, dollar abroad), plus a
  plain-language glossary.
- **Data:** the same key-less World Bank API the macro panel uses (annual,
  revised, usually 6–18 months behind), the existing ECB/Frankfurter USD/MYR
  quote, and the existing FRED `DFF` Fed funds series. **No new upstream
  services.** A single failing indicator is reported on the page and does not
  blank the others; the tab caches for 24 h (`TTL["economy"]`).
- **Malaysia's OPR is a manual config value** (`ECON_MY_OPR`,
  `ECON_MY_OPR_AS_OF`) because BNM has no stable key-less endpoint. It is
  labelled "manual reference · as of <date>" everywhere it appears, with a link
  to bnm.gov.my. Update it when BNM moves the rate; it is never presented as a
  live print.
- Descriptive only. Annual data is history, not today's economy, and nothing on
  the tab is a forecast or investment advice.

## Breakout checklist (gold)

Open **Breakout** (`/breakout`) for a rule-based gold checklist with three gates:

- **Rule A — Macro gate:** net Pulse metals composite score ≥ +35.
- **Rule B — Rate / FX tailwind:** 10Y TIPS (`DFII10`) 20-session slope < 0, **or** a
  falling broad USD index (`DTWEXBGS`, used as a DXY proxy because DXY is not on FRED).
- **Rule C — Technical trigger:** three consecutive daily gold closes ≥ the consolidation
  ceiling (highest close in the prior 20 sessions) + 1.5%.

It also lists the ceiling, trigger, and range floor with their distance from spot, and
a rule-driven positioning note. `/api/breakout` returns the same data as JSON. This is
a computed checklist, not a forecast or trade signal. Computation is offline, from
cached data only.

## Index drawdowns

Open **Drawdowns** (`/drawdowns`) for the S&P 500, Nasdaq 100, MSCI World
(USD price-return index), Dow Jones Industrial Average, and gold. `/api/drawdowns`
returns the same data; `/api/summary` includes it as `drawdowns`.

Each index card displays the latest live / ~15-minute-delayed level in points
(or latest settled daily close) alongside **both** drawdown conventions
side-by-side so it reconciles with either live reporting style. Gold is shown
in USD per troy ounce using its deepest available daily OHLC history; its card
also shows an indicative MYR-per-gram conversion when both the gold close and
USD/MYR reference are fresh. The calculation is `USD/oz × USD/MYR ÷ 31.1034768`;
it is not a local retail quote and excludes dealer premiums, spreads and
jewellery costs.
- **Intraday high & drawdown from intraday high:** `(latest / intraday_high - 1) × 100`
  when daily OHLC history is available (Sina US daily K, Nasdaq index historical,
  Tencent raw K-line, or Yahoo daily bars).
- **Closing high & drawdown from closing high:** `(latest / close_high - 1) × 100`
  measured against the highest settled daily close in the available history.

**Sources & fallbacks:**
- **Daily history (`TTL = 3600`):** Yahoo Finance (`period1=0&period2=<now>&interval=1d`
  to avoid Yahoo's `range=max` monthly-candle coercion) → Sina US daily K
  (`.INX`, `.NDX`, `.DJI`) → Nasdaq index historical (`NDX`) → Tencent raw
  daily K-line (`us.INX`, `us.NDX`, `us.DJI`) → MSCI's official public
  `getLevelDataForGraph` JSON endpoint (`990100 USD STRD`, daily end-of-day
  closes since 1997 — exact same USD price-return index, never an ETF or total
  return) → FRED (`SP500`, `NASDAQ100`, `DJIA`, up to 10 years of daily closes).
- **Gold history (`TTL = 3600`):** Yahoo Finance `GC=F`
  (`period1=0&period2=<now>&interval=1d`, maximum available daily OHLC) →
  Stooq `xauusd` daily OHLC (`Date,Open,High,Low,Close,Volume`) → CoinGecko
  PAX Gold daily closes (up to 365 days). This is a dedicated cascade: the
  generic market-quote cascade is close-only and its CoinGecko fallback is
  90-day capped, which previously made the gold card report a ~3-month high
  (~$4,672) instead of gold's January 2026 all-time high (~$5,590).
- **Live / ~15-min-delayed quote overlay (`TTL = 300`, `ECON_DRAWDOWN_QUOTES=1`):**
  Sina `hq.sinajs.cn/list=gb_$inx,gb_$ndx,gb_$dji` → Nasdaq `/api/quote/NDX/info?assetclass=index`
  → Tencent `qt.gtimg.cn/q=usINX,usNDX,usDJI` → Yahoo chart meta. Close-only
  sources (such as MSCI EOD or FRED) leave the intraday-high column blank (`—`)
  unless a verified 52-week intraday high covers a peak inside the past 52 weeks.
- Peaks reflect the history returned by the active source, not a verified
  all-time record back to index inception. Click **Fetch latest values** on
  `/drawdowns` to reset drawdown circuit breakers and refresh histories and
  quotes immediately. Verify live reachability on the LXC with
  `python3 /opt/econ/dashboard/sources.py --doctor` (§[12/12]).

## Stocks watchlist

- `/stocks` — every passing name from the editable universe in
  `dashboard/config.py`, ranked, up to **seven** (override with
  `ECON_STOCK_MAX_RESULTS=10`, hard-capped at 32); `/api/stocks` returns the
  same screen as JSON and `/api/summary` includes it as `stock_screen`.
- US-listed names only; last daily close must be **$5 to under $50**, average
  20-session dollar volume at least **$5 million**, quote no more than five
  calendar days old, positive 20-session return, and price above its 20-day
  average. The screen ranks 5/20/60-session momentum after small volatility and
  drawdown penalties. Every passer is listed; the page shows the eligible count
  even when the display is capped.
- **Update cadence & ~15-minute-delayed quote overlay:** the daily-close screen
  re-checks its history providers at most once an hour (`TTL["stocks"] = 3600`),
  so the filter and ranking stay anchored to settled U.S. closes (~04:00–05:00
  Malaysia time) rather than churning intraday. On top of those ranked picks,
  the dashboard overlays **~15-minute-delayed keyless quotes** every **5
  minutes** (`TTL["stock_quotes"] = 300`, Sina `hq.sinajs.cn` batch → Nasdaq
  `/api/quote/{SYM}/info` → Tencent `qt.gtimg.cn` → Yahoo `v8/finance/chart`
  meta): latest delayed USD price + indicative MYR conversion, intraday `$`/`%`
  move vs previous close, day low–high range, optional pre-market/after-hours
  print, U.S. session status, and quote timestamp in MYT, alongside the explicit
  `Screen close` anchor. A **+3% or greater intraday rise** versus previous close
  gets a visible badge; this is a delayed observed move, not a forecast. Delayed
  quotes are **overlay only** — they never alter
  which tickers pass or how they rank, and if every quote feed fails the cards
  cleanly fall back to daily closes (or recent <1h cached quotes). Configure
  with `ECON_STOCK_QUOTES=0` (off) and `ECON_STOCK_QUOTE_TTL=300` (min 60s).
  The threshold is configurable with `ECON_STOCK_ALERT_THRESHOLD=3`. Optional
  [Telegram delivery](#telegram-stock-alerts) uses the same rise threshold.
- **Seven-day movement:** each card shows the change from the last close at or
  before seven calendar days before the latest bar (normally five U.S. trading
  sessions), a 12-session sparkline, and the 7-day high/low range. A strip above
  the cards averages the same window across the displayed names and counts how
  many are up, down, and flat. `week` in `/api/stocks` carries the same numbers.
  It describes past closes; it is not a forecast.
- **Recent headlines:** up to three per displayed ticker, newest first, from
  key-less public RSS — Google News, then Bing News, then Yahoo Finance's
  headline feed. Only unduplicated items published inside the last seven days
  whose title mentions the ticker or company are kept; undated items are
  discarded. Headlines are **context only** and never enter the filter, the
  score, or the ranking; a feed outage says so and cannot blank the screen.
  Configure with `ECON_STOCK_NEWS=0` (off), `ECON_STOCK_NEWS_DAYS=14`, and
  `ECON_STOCK_NEWS_PER_SYMBOL=2`.
- Risk labels use 20-session annualized realized volatility and 60-session
  drawdown only. They are backward-looking, not a measure of total or future
  risk. The screen has no fundamentals, earnings calendar, analyst targets,
  real-time NBBO execution prices, or trade execution, and its ranking ignores
  both delayed quotes and headlines. A share price under $50 does not mean the
  stock is cheap; this is a research shortlist, not a buy signal.
- History sources: Sina US daily K, then Nasdaq's historical API, then Tencent
  K-lines (both hosts — WAF-blocked from the LXC since 2026-10-21, kept as
  best effort), one batched Yahoo Finance spark request, then Stooq. Every
  host has its own circuit breaker, requests are paced with jitter under a
  per-refresh request budget, and WAF/HTML block pages are recognised from
  the captured response body ("blocked by WAF", 30-minute cooldown for that
  host only). Tune with `ECON_STOCK_PACE` and `ECON_STOCK_REQUEST_BUDGET`.
  The page labels Kuala Lumpur and U.S. Eastern timestamps, identifies
  daily-bar dates as U.S. market session dates, and shows incomplete
  history/provider errors rather than concealing them. If every provider
  fails, the tab serves the last good screen (persisted on disk) with a
  `cached · sources blocked · data as of <date>` badge instead of blanking;
  only a box that has never completed a refresh shows unavailable/no
  candidates. Guessed or synthetic live picks are never substituted. DEMO
  mode is synthetic and must not be used for investment decisions.
- For Moomoo Malaysia users, the 32-symbol universe remains editable but is not
  validated against Moomoo's live symbol/trading-eligibility list. Confirm the
  ticker in the app. The optional MYR amount uses the dashboard's fresh ECB
  reference rate via Frankfurter, is not an executable conversion or all-in
  price, and excludes applicable fees, stamp duty, spreads, and FX conversion
  charges. See the [Moomoo Malaysia fractional-share guide](https://www.moomoo.com/my/support/topic9_193)
  and [current U.S. fee schedule](https://www.moomoo.com/my/support/topic9_136).

Test live upstream sources directly on the server:

```bash
python3 /opt/econ/dashboard/sources.py            # one check per panel
python3 /opt/econ/dashboard/sources.py --doctor   # every provider + FRED series, with timings
```

Run the offline test suite (no network, faked transport):

```bash
python3 -m unittest discover -s tests -v
```

## Pick tab — what to buy, when (Malaysian time), and where to sell

`/pick` (JSON: `/api/pick`, also `pick` in `/api/summary`) answers the questions
the watchlist leaves open, **from the same daily bars and delayed quotes the
Stocks tab already fetches**. No new provider, no new cache key, no broker
connection.

**1. Which one.** The displayed candidates are re-ranked for *buyability*:
`0.35×trend + 0.25×buyable-now + 0.20×calm + 0.10×shallow drawdown +
0.10×liquidity`. "Buyable now" is 1.0 when the latest price sits inside the
planned buy zone and falls to 0 as it drifts away or breaks the invalidation
line — so a great chart you can only buy by overpaying does not win. Trend and
buyable-now are relative to the list; the three risk terms use **fixed bounds**
(volatility 90%→30%, drawdown −30%→−5%, dollar volume $3M→$300M), so a wild
outlier cannot win merely by being the only extreme value. Names above the
`ECON_PICK_MAX_VOL` ceiling (120% annualized) get **no plan at all** and are
counted on the page: a stop wide enough to survive that noise is a loss no
normal position should carry. If the top-scoring name is a "wait", the hero card
names the next name that is actually inside its zone.

**2. At what price.** Everything scales off the ticker's own one-session
volatility σ (20-session realized volatility ÷ √252):

| Level | Rule |
|---|---|
| Buy zone | last close → close − 0.6σ (never below the 20-day average); reference = midpoint |
| Plan width | 2σ, floored at 2.5% and capped at 8% of the entry |
| Hard stop | reference − one plan width |
| Take-profit 1 | reference + 1.4 plan widths (≈1.4:1 reward:risk) |
| Take-profit 2 | reference + 2.3 plan widths (≈2.3:1) |
| Do-not-chase | buy-zone top + half a plan width |
| Setup invalid | below the zone bottom − half a plan width |

Every level appears in USD, in indicative RM (existing ECB/Frankfurter
USD/MYR), as a percentage, and net of an assumed `ECON_PICK_COST_PCT` (0.35%)
round trip. A verdict sentence says whether the latest delayed quote is **inside
the zone**, **above the no-chase line** (wait), or **past invalidation** (void).

**3. When — on a Malaysian clock.** A U.S. listing only trades in U.S. hours:

| Window | Summer (MYT) | U.S. standard time (MYT) |
|---|---|---|
| Regular session | 21:30–04:00 | 22:30–05:00 |
| **Preferred entry (first 90 min)** | **21:30–23:00** | **22:30–00:00** |
| Avoid (final 30 min) | 03:30–04:00 | 04:30–05:00 |

The page converts the next weekday session into MYT every time it renders, says
whether the market is open, pre-market, closed or at the weekend, names the
concrete date, and counts down the hours. It notes the two U.S. clock states
because the conversion shifts by an hour twice a year, and states that
Malaysian/U.S. holidays are not modelled.

**4. How long, and where to sell.** The hold estimate divides the first
target's percentage by the current 20-session daily pace and widens it to a
range (e.g. "5–12 U.S. sessions, roughly 1–2 weeks of trading"). The sell plan
is always the same three exits: take-profit 1 (sell half or a third), take-profit
2 (final target or trail the stop), or a daily close below the stop.

Every candidate in the table carries the same buy/stop/target/hold numbers, so
the selection stays the reader's choice; the top pick gets the full card and a
chart with the zone, stop and targets drawn on the recent closes.

Limitations, printed on the page: daily closes only, no intraday book, spread,
fundamentals, earnings calendar or analyst targets; levels are arithmetic rules,
not predictions; prices gap through stops; position sizing is yours. Disable
with `ECON_PICK=0`. Tune with `ECON_PICK_MIN_STOP_PCT` (2.5), `ECON_PICK_MAX_STOP_PCT`
(8), `ECON_PICK_COST_PCT` (0.35), `ECON_PICK_ENTRY_SIGMA` (0.6),
`ECON_PICK_HOLD_SESSIONS` (20), `ECON_PICK_MAX_VOL` (120) and `ECON_PICK_TZ`.

## Telegram stock alerts

Telegram delivery extends the existing **sharp intraday rise** badge. It is
**off by default**, uses the same **+3% versus previous close** threshold, and
monitors only the tickers currently displayed on `/stocks` (up to seven by
default), not the entire hidden watch universe. It does not alert on falls,
seven-day returns, or extended-hours percentage moves.

The background refresher checks the existing public quotes every five minutes.
Quotes may already be about 15 minutes delayed. Telegram alerts additionally
require a regular U.S. session, a valid quote timestamp no more than 30 minutes
old, and a fresh provider fetch. Demo, undated, stale, and cached outage quotes
never send alerts. The dashboard badge remains available outside those stricter
notification rules.

A message includes the ticker/company, observed percentage rise, delayed USD
price, previous close when available, quote time in MYT, and provider. Multiple
new movements in one refresh are batched. Each ticker alerts **once per U.S.
trading session**, even if it stays above the threshold, dips and rises again,
or the service restarts. This is an observed-move notification, not a buy signal.

### Configure on the LXC

Deploy this code first (merges to `main` auto-deploy; see above). Then:

1. In Telegram, open the official **@BotFather**, send `/newbot`, and follow its
   prompts. Keep the resulting token private. Do not paste it into this chat,
   commit it, or put it in a command-line argument.
2. Create the server-local settings file without overwriting existing settings:

   ```bash
   sudo touch /opt/econ/.env
   sudo chmod 600 /opt/econ/.env
   sudo nano /opt/econ/.env
   ```

   Add the following, replacing the token only inside that file. Leave alerts
   disabled and the chat ID empty until the connection test succeeds:

   ```dotenv
   ECON_TELEGRAM_ENABLED=0
   ECON_TELEGRAM_BOT_TOKEN=YOUR_BOT_TOKEN
   ECON_TELEGRAM_CHAT_ID=
   ```

   Use one `KEY=value` per line, with comments on separate lines. `.env` is
   git-ignored, loaded by systemd, and preserved by the updater's hard reset.
3. Send your new bot a private message (press **Start** or send `/start`). For a
   group, add the bot and send `/start@YourBotUsername`. Then discover the chat:

   ```bash
   sudo python3 /opt/econ/tools/telegram_alert.py --discover-chats
   ```

   Put the intended numeric ID in `ECON_TELEGRAM_CHAT_ID` in `.env`. Group IDs
   are commonly negative; keep the minus sign. If no group appears, adjust the
   bot's privacy setting in BotFather and send another group message. The helper
   reads recent chat metadata, not message contents, and does not delete a
   webhook. If the bot already uses webhooks, obtain the chat ID through that
   existing integration instead.
4. Validate and explicitly send a test message:

   ```bash
   sudo python3 /opt/econ/tools/telegram_alert.py --check
   sudo python3 /opt/econ/tools/telegram_alert.py --test
   ```

   `--check` is offline. `--test` sends one real message even while automatic
   alerts are disabled; it does not change alert dedupe state.
5. Change `ECON_TELEGRAM_ENABLED=1` in `.env`, then restart:

   ```bash
   sudo systemctl restart econ-dashboard
   curl -s http://localhost:8080/api/status | python3 -c 'import json,sys; print(json.load(sys.stdin)["telegram"])'
   journalctl -u econ-dashboard -n 30 --no-pager
   ```

   The status reports enabled/configured flags, threshold, last attempt/success,
   and a credential-free last error. It never returns the token or chat ID.
   `last_success_utc` starts empty after a restart; persisted dedupe still lives
   in `/var/lib/econ/telegram-state.json` (mode 0600, directory mode 0700).

Optional settings (restart after changes):

| Environment variable | Default | Meaning |
|---|---|---|
| `ECON_STOCK_ALERT_THRESHOLD` | `3` | Positive percent move vs previous close; shared with the badge; clamped to 0.1–100 |
| `ECON_TELEGRAM_MAX_QUOTE_AGE` | `1800` | Maximum quote age in seconds; clamped to 60–3600 |
| `ECON_TELEGRAM_STATE_FILE` | `/var/lib/econ/telegram-state.json` | Persistent per-chat/session dedupe and retry cooldown |

To pause notifications, set `ECON_TELEGRAM_ENABLED=0` and restart. Disabling
`ECON_STOCK_QUOTES` also stops movement alerts. `ECON_DEMO=1` always suppresses
automatic Telegram delivery. If the token leaks, revoke it with BotFather and
replace it in `.env`; rotating the token does not replay already sent alerts.

**Delivery limitations:** the LXC must reach `https://api.telegram.org` over
HTTPS. Requests have a 10-second timeout; network/server failures cool down for
60 seconds, configuration/permission failures for 15 minutes, and HTTP 429
honors Telegram's `retry_after`. There is no immediate POST retry after an
ambiguous timeout. A still-eligible, unacknowledged movement can be retried on a
later refresh; movements that disappear during an outage are not replayed from
old quotes. A crash between Telegram accepting a message and recording its state
can produce a duplicate. Telegram receives the alert's stock names, prices, and
timestamps; use a private chat/group you control. Notification errors do not
change screening, ranking, or dashboard availability.

The implementation and failure handling are covered by
`tests/test_telegram_alerts.py` using faked transport. A live bot/chat and an
LXC connectivity test are still required before claiming live delivery.

## Data sources & automatic fallbacks (market data free, no keys)

| Panel | Primary | Automatic Fallback(s) |
|---|---|---|
| World indices & commodities | Yahoo Finance — current warm path tries one batched `v7/finance/spark` request first, then v8 chart per unserved symbol; `--doctor` probes v8 charts with the cookie before spark | FRED public CSV, freshness-gated (`SP500`, `NASDAQ100`, `DJIA`, `NIKKEI225`, monthly `POILWTIUSDM`, daily `DCOILBRENTEU` → monthly `POILBREUSDM`, `PCOPPUSDM`, `PWHEAMTUSDM`, `PALUMUSDM`, `PNICKUSDM`; 120-day freshness for monthly IMF data) → Stooq (`.com`/`.pl`, https+http) → CoinGecko tokenised metals (`pax-gold`, `kinesis-silver`) |
| Currencies (FX, USD base) | Frankfurter (`api.frankfurter.app`, ECB rates) | `api.frankfurter.dev/v1` |
| Annual inflation & GDP growth | World Bank API (`api.worldbank.org`) | Cached last-good snapshot on disk |
| Economy 101 annual series (US + Malaysia growth, inflation, unemployment, trade) | World Bank API (`api.worldbank.org`, bounded `date=` window) | Cached last-good payload on disk; one failing indicator is reported, not substituted |
| Central-bank policy rates (`DFF`, `ECBDFR`) | FRED public CSV (`fredgraph.csv?cosd=...`) | NY Fed Markets API (`markets.newyorkfed.org`) for `DFF`; ECB Data Portal (`data-api.ecb.europa.eu`) for `ECBDFR` |
| US 10Y–2Y yield curve & 10Y breakeven | FRED public CSV (`T10Y2Y`, `T10YIE`) | Official US Treasury Daily Par & Real Yield Curve CSV (`home.treasury.gov`) |
| Short-term US stock history | Sina US daily K (`stock.finance.sina.com.cn` JSONP) | Nasdaq historical API (`api.nasdaq.com`) → Tencent K-lines (both hosts, per-host breakers) → one Yahoo Finance `v7/finance/spark` batch → Stooq `.us` daily CSV; last good screen is served badged `cached · sources blocked · data as of …` if all fail |
| Delayed US stock quotes (overlay only, every 5 min) | Sina US quote batch (`hq.sinajs.cn/list=gb_...`, 1 batched call) | Nasdaq quote API (`api.nasdaq.com/api/quote/{SYM}/info`) → Tencent quote batch (`qt.gtimg.cn/q=us...`) → Yahoo `v8/finance/chart` meta; falls back to <1h cached quotes or settled daily closes |
| Stock headlines (context only) | Google News RSS (`news.google.com/rss/search`, 7-day query) | Bing News RSS (`format=RSS`) → Yahoo Finance headline RSS |
| Market Pulse macro & bullion news (context only, every 30 min) | Google News RSS (`news.google.com/rss/search`, 5 topic streams, isolated `pulse_news:*` breakers) | Bing News RSS (`format=RSS`) → Yahoo Finance RSS; transient outages serve <6h cached snippets without polluting `/` board errors |
| Optional Telegram alerts (not a market-data source) | Telegram Bot API (`api.telegram.org`); your bot token stays in server-local `.env` | Persistent dedupe/cooldown; failed delivery never changes the screen; no stale-quote replay |

### Resilience

Every upstream sits behind a **circuit breaker**: a host that 429s or times out is skipped for
30 minutes (15 after a rate limit) instead of being retried by all quote fetchers, and a 3-second
pre-flight probe catches dead hosts before the fan-out starts. The HTTP transport does not retry
TCP failures with a second client; urllib fallback is reserved for TLS/HTTP-protocol errors and
shares curl's remaining time budget. Confirmed FRED 404s are negatively cached for 24 hours, and
the one wider FRED probe is limited to five years. Slow providers therefore cost milliseconds
rather than repeated multi-second retries, and the board's footer names the provider that is
failing instead of leaving an empty card unexplained.

The stock-history cascade goes further because vendor WAFs actively block this IP: each host has
its **own** breaker (`sina:…`, `nasdaq:…`, `tencent_kline:<host>`), requests are paced per host
under a per-refresh request budget, and error bodies are **captured** (no `curl -f` on that path)
so an HTML WAF block page is reported as "blocked by WAF" for that host only. `--doctor` §[9/10]
probes Sina, Nasdaq and both Tencent hosts and prints the HTTP status plus the first 120 bytes of
each body, so a total stock outage names itself instead of looking like a blank tab.

`/api/summary` includes the breaker state (`providers`) and per-section freshness (`data_status`). `/api/status` is a compact health/freshness view; `/healthz` remains a liveness-only probe.

Not investment advice — it's a glance-board, not a trading terminal.

## Reading controls and development checks

Every tab has **Pause auto-refresh**, **Resume auto-refresh**, and **Refresh now**
controls. The pause preference is remembered in this browser across tabs and
reloads. Paused data can become stale; use the existing source timestamps and
freshness badges before acting. Hidden browser tabs suspend their reload timer;
returning to a tab starts a new refresh interval. With JavaScript disabled, the
original timed page refresh remains available.

Keyboard users can skip directly to dashboard content; the active navigation tab
is announced to assistive technology, and navigation wraps on narrow screens.
No external JavaScript, fonts, or build dependencies are required.

Run the same offline checks used by CI before deploying:

```bash
python3 -m py_compile dashboard/*.py tests/*.py tools/*.py
python3 -m unittest discover -s tests -v
bash tests/test_auto_update.sh
```

GitHub Actions runs these checks on Python 3.10–3.13. Cache regression tests cover
concurrent disk writes, corrupt-file recovery, invalid timestamps, and retention
of the original data age after a failed refresh. HTTP tests cover liveness, HEAD,
404s, and response security headers. These checks do not prove live market-feed
availability; use `/api/status` on the deployed host to inspect provider health.
