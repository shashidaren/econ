"""HTML rendering — builds the whole single-page board server-side.

No client-side frameworks, no CDN: CSS is inline, charts are inline SVG,
and the page reloads itself every few minutes (wall-board friendly).
"""

import html
import math
import urllib.parse
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from charts import dual_line_chart, line_chart, plan_chart, sparkline

import alerts
import briefing
import config

STYLE = """
:root{
  --bg:#0b0e14; --panel:#12161f; --panel2:#171c27; --line:#232a38;
  --text:#e6e9f0; --muted:#8b93a7; --accent:#4a9eff;
  --up:#26a69a; --down:#ef5350; --warn:#e5a50a;
}
html{color-scheme:dark}
:focus-visible{outline:3px solid var(--accent);outline-offset:4px}
.skip-link{position:absolute;left:12px;top:-100px;background:var(--panel);padding:12px;z-index:20}
.skip-link:focus{top:12px}
.refresh-controls{display:flex;flex-wrap:wrap;align-items:center;gap:10px;margin:0 0 16px;color:var(--muted);font-size:12px}
.refresh-controls button{background:var(--panel);color:var(--text);border:1px solid var(--line);border-radius:8px;padding:8px 12px;cursor:pointer;min-height:40px}
@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto!important}}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--text);
  font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
  padding:20px 24px 40px}
a{color:var(--accent);text-decoration:none}
header{display:flex;flex-wrap:wrap;align-items:baseline;gap:12px;margin-bottom:8px}
nav.tabs{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 18px}
nav.tabs a{font-size:13px;color:var(--muted);border:1px solid var(--line);border-radius:8px;padding:4px 10px}
nav.tabs a.on{color:var(--text);border-color:var(--accent);background:#121a28}
.sum{display:grid;gap:12px}
.sum section{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.sum h3{font-size:13px;letter-spacing:1.2px;text-transform:uppercase;color:var(--muted);margin-bottom:8px}
.sum p{font-size:14.5px;margin:0 0 8px}
.sum ul{margin:0;padding-left:18px}
.sum li{margin:3px 0}
.gauge{width:min(420px,100%);height:auto;display:block;margin:4px 0 8px}
header h1{font-size:22px;font-weight:700;letter-spacing:.5px}
header h1 span{color:var(--accent)}
.updated{color:var(--muted);font-size:13px}
.badge{font-size:11px;padding:2px 8px;border-radius:10px;border:1px solid var(--line);
  color:var(--muted)}
.badge.demo{color:var(--warn);border-color:var(--warn)}
.badge.cached{color:var(--warn);border-color:var(--warn);font-weight:700}
h2{font-size:13px;font-weight:600;letter-spacing:1.5px;text-transform:uppercase;
  color:var(--muted);margin:26px 0 10px;display:flex;align-items:center;gap:10px}
h2 .src{font-weight:400;letter-spacing:0;text-transform:none;font-size:11px}
h2:after{content:"";flex:1;height:1px;background:var(--line)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(235px,1fr));gap:12px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;
  padding:12px 14px;display:flex;flex-direction:column;gap:6px}
.card .name{color:var(--muted);font-size:12.5px;font-weight:600;letter-spacing:.3px}
.card .row{display:flex;align-items:baseline;justify-content:space-between;gap:8px}
.price{font-size:20px;font-weight:700;font-variant-numeric:tabular-nums}
.chg{font-size:13px;font-weight:600;font-variant-numeric:tabular-nums}
.chg.up{color:var(--up)} .chg.down{color:var(--down)} .chg.flat{color:var(--muted)}
.card .meta{color:var(--muted);font-size:11px}
.spark{width:100%;height:38px}
.section-empty{color:var(--muted);background:var(--panel);border:1px dashed var(--line);
  border-radius:10px;padding:18px;font-size:13px}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:24px}
.bar-row{display:grid;grid-template-columns:150px 1fr 58px;gap:10px;align-items:center;
  padding:4px 0}
.bar-label{font-size:13px;color:var(--text);white-space:nowrap;overflow:hidden;
  text-overflow:ellipsis}
.bar-label small{color:var(--muted)}
.bar-track{background:var(--panel2);border-radius:4px;height:14px;overflow:hidden}
.bar-fill{height:100%;border-radius:4px}
.bar-fill.hot{background:var(--down)} .bar-fill.warm{background:var(--warn)}
.bar-fill.cool{background:var(--up)}
.bar-val{font-size:13px;font-weight:700;text-align:right;font-variant-numeric:tabular-nums}
.big-chart{background:var(--panel);border:1px solid var(--line);border-radius:10px;
  padding:14px}
.chart{width:100%;height:auto}
.chart-empty{color:var(--muted);font-size:13px;padding:20px 0}
.note{color:var(--muted);font-size:12px;margin-top:8px}
.brief{display:grid;grid-template-columns:minmax(240px,1.15fr) repeat(auto-fit,minmax(200px,1fr));gap:10px;margin:4px 0 8px}
.brief .card{gap:4px}
.brief .card.posture{border-color:#2c4f78;background:#101820}
.brief .kicker{font-size:11px;letter-spacing:1.2px;text-transform:uppercase;color:var(--muted);font-weight:600}
.brief .posture-name{font-size:22px;font-weight:700;letter-spacing:.2px}
.brief p{font-size:12.5px;color:var(--text)}
.stock-intro{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-bottom:14px}
.stock-intro p{font-size:13px;color:var(--muted);margin-top:5px}
.stock-status{padding:11px 14px;background:var(--panel);border:1px solid var(--line);border-radius:9px;margin:12px 0;font-size:13px}
.stock-status.ok{border-color:#27685e}.stock-status.warn{border-color:#78631e}.stock-status.bad{border-color:#773c3a}
.stock-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px;margin:12px 0}
.stock-card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px;display:flex;flex-direction:column;gap:8px}
.stock-head{display:flex;align-items:flex-start;justify-content:space-between;gap:8px}
.stock-rank{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:1px}
.stock-symbol{font-size:21px;font-weight:750;letter-spacing:.2px}
.stock-name{color:var(--muted);font-size:12px}
.stock-price{font-size:23px;font-weight:700;font-variant-numeric:tabular-nums;display:flex;align-items:baseline;flex-wrap:wrap;gap:6px}
.quote-delay-pill{display:inline-block;border:1px solid #2c4f78;background:#101820;color:var(--accent);border-radius:999px;padding:1px 7px;font-size:10px;font-weight:650;letter-spacing:.2px;vertical-align:middle}
.quote-delay-pill.warn{border-color:#78631e;background:#211d10;color:var(--warn)}
.stock-intraday{font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums;margin-top:2px}
.stock-move-alert{display:inline-block;border:1px solid #27685e;background:#10221f;color:var(--up);border-radius:999px;padding:3px 8px;margin-top:5px;font-size:10px;font-weight:750;letter-spacing:.35px;text-transform:uppercase}
.stock-extended{font-size:11px;color:var(--muted);font-variant-numeric:tabular-nums;margin-top:1px}
.stock-close-anchor{font-size:11px;color:var(--muted);font-variant-numeric:tabular-nums;margin-top:2px}
.stock-quote-meta{font-size:10.5px;color:var(--muted);border-top:1px dashed var(--line);padding-top:6px}
.stock-myr{color:var(--muted);font-size:11px;font-variant-numeric:tabular-nums}
.stock-myr b{color:var(--text);font-size:12px}
.stock-myr small{margin-left:4px}
.stock-currency-note,.stock-verification{color:var(--muted);font-size:11.5px;margin-top:7px}
.stock-currency-note a,.stock-verification a{text-decoration:underline}
.stock-diagnostics{border-top:1px solid var(--line);padding-top:7px;margin-top:7px;color:var(--warn);font-size:11px;overflow-wrap:anywhere}
.risk-badge{display:inline-block;border:1px solid;border-radius:999px;padding:2px 9px;font-size:11px;font-weight:700;white-space:nowrap}
.risk-low{color:var(--up);border-color:#27685e;background:#10221f}
.risk-medium{color:var(--warn);border-color:#78631e;background:#211d10}
.risk-high{color:var(--down);border-color:#773c3a;background:#251414}
.stock-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(78px,1fr));gap:7px}
.stock-stat{background:var(--panel2);border-radius:7px;padding:7px 8px}
.stock-stat small{display:block;color:var(--muted);font-size:10px;text-transform:uppercase;letter-spacing:.5px}
.stock-stat b{display:block;font-size:13px;margin-top:2px;font-variant-numeric:tabular-nums}
.stock-pct.up{color:var(--up)} .stock-pct.down{color:var(--down)} .stock-pct.flat{color:var(--muted)}
.stock-reasons{padding-left:18px;color:var(--muted);font-size:12px}
.stock-reasons li{margin:2px 0}
.stock-meta{color:var(--muted);font-size:10.5px;border-top:1px solid var(--line);padding-top:7px}
.stock-spark svg{width:100%;height:44px;display:block}
.stock-week{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin:12px 0}
.stock-week h3{font-size:12px;letter-spacing:1.1px;text-transform:uppercase;color:var(--muted);display:flex;flex-wrap:wrap;align-items:baseline;gap:8px;margin-bottom:8px}
.stock-week h3 .src{font-weight:400;letter-spacing:0;text-transform:none;font-size:11px}
.stock-week-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:8px}
.stock-week-stat{background:var(--panel2);border-radius:8px;padding:8px 10px}
.stock-week-stat small{display:block;color:var(--muted);font-size:10px;text-transform:uppercase;letter-spacing:.5px}
.stock-week-stat b{display:block;font-size:15px;margin-top:2px;font-variant-numeric:tabular-nums}
.stock-week p{color:var(--muted);font-size:11.5px;margin-top:8px}
.stock-news{border-top:1px solid var(--line);padding-top:8px}
.stock-news .news-head{font-size:10px;letter-spacing:1px;text-transform:uppercase;color:var(--muted);margin-bottom:5px}
.stock-news ul{list-style:none;padding:0;margin:0;display:flex;flex-direction:column;gap:6px}
.stock-news li{font-size:12.5px;line-height:1.35}
.stock-news a{color:var(--text)}
.stock-news a:hover{color:var(--accent);text-decoration:underline}
.stock-news small{display:block;color:var(--muted);font-size:10.5px;margin-top:1px}
.stock-news .news-empty{color:var(--muted);font-size:11.5px}
.pick-intro{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-bottom:12px}
.pick-intro p{font-size:13px;color:var(--muted);margin-top:5px}
.pick-intro p:first-child{margin-top:0}
.pick-alert{border:1px solid var(--warn);background:#211d10;color:var(--warn);border-radius:8px;padding:9px 12px;font-size:12px;margin-bottom:10px}
.pick-session-bar{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:8px;margin:12px 0}
.pick-session-bar div{background:var(--panel);border:1px solid var(--line);border-radius:9px;padding:9px 12px}
.pick-session-bar span{display:block;color:var(--muted);font-size:10px;text-transform:uppercase;letter-spacing:.7px}
.pick-session-bar b{display:block;font-size:15px;margin-top:2px;font-variant-numeric:tabular-nums}
.pick-hero{background:var(--panel);border:1px solid #2c4f78;border-radius:12px;padding:16px 18px;margin:12px 0}
.pick-hero-head{display:flex;flex-wrap:wrap;gap:14px;justify-content:space-between;align-items:flex-start}
.pick-kicker{font-size:10.5px;letter-spacing:1.2px;text-transform:uppercase;color:var(--muted)}
.pick-symbol{font-size:28px;font-weight:750;letter-spacing:.3px;margin:3px 0 0;text-transform:none;display:block;color:var(--text)}
.pick-symbol span{font-size:14px;font-weight:500;color:var(--muted);margin-left:8px}
.pick-sub{color:var(--muted);font-size:12px;margin-top:3px}
.pick-quote{text-align:right}
.pick-quote-price{font-size:26px;font-weight:750;font-variant-numeric:tabular-nums}
.pick-quote-sub{color:var(--muted);font-size:11px;max-width:260px}
.pick-verdict{margin:11px 0 4px;padding:9px 12px;border-left:3px solid var(--accent);background:var(--panel2);border-radius:6px;font-size:13.5px}
.pick-alt{margin-top:8px;padding:9px 12px;border:1px dashed var(--line);border-radius:7px;background:var(--panel);font-size:12.5px;color:var(--muted)}
.pick-alt b{color:var(--text)}
.pick-hero .chart{width:100%;height:auto;margin:10px 0 6px;background:var(--panel2);border-radius:8px}
.pick-plan{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:9px;margin:12px 0}
.pick-level{background:var(--panel2);border:1px solid var(--line);border-radius:9px;padding:10px 12px}
.pick-level-label{font-size:10px;letter-spacing:.8px;text-transform:uppercase;color:var(--muted)}
.pick-level-price{font-size:19px;font-weight:700;font-variant-numeric:tabular-nums;margin-top:3px}
.pick-level-price small{font-size:11px;font-weight:500;color:var(--muted);display:block;margin-top:1px}
.pick-level-sub{font-size:11px;color:var(--muted);margin-top:3px}
.pick-level.buy{border-color:#2c4f78;background:#101820}
.pick-level.target{border-color:#27685e}
.pick-level.target .pick-level-price{color:var(--up)}
.pick-level.stop{border-color:#773c3a}
.pick-level.stop .pick-level-price{color:var(--down)}
.pick-grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:10px;margin-top:10px}
.pick-box{background:var(--panel2);border-radius:9px;padding:12px 14px}
.pick-box h4{font-size:11px;letter-spacing:1px;text-transform:uppercase;color:var(--muted);margin-bottom:7px}
.pick-box p{font-size:12.5px;margin-top:6px}
.pick-when{font-size:20px;font-weight:750;font-variant-numeric:tabular-nums;letter-spacing:.3px}
.pick-small{color:var(--muted);font-size:11px}
.pick-list{margin:0;padding-left:17px;color:var(--muted);font-size:12px}
.pick-list li{margin:3px 0}
.pick-parts{margin-top:10px;display:flex;flex-direction:column;gap:5px}
.pick-parts-group{display:flex;flex-direction:column;gap:5px}
.pick-parts-group+.pick-parts-group{margin-top:6px;padding-top:6px;border-top:1px solid var(--line)}
.pick-part{display:grid;grid-template-columns:124px 1fr 30px;gap:8px;align-items:center;font-size:11px;color:var(--muted)}
.pick-part b{text-align:right;color:var(--text);font-variant-numeric:tabular-nums}
.pick-part-track{background:#0d1119;border-radius:4px;height:7px;overflow:hidden}
.pick-part-track i{display:block;height:100%;background:var(--accent)}
.pick-table-wrap{margin:16px 0}
.pick-table-scroll{overflow-x:auto;border:1px solid var(--line);border-radius:10px}
.pick-table{width:100%;border-collapse:collapse;font-size:12.5px;font-variant-numeric:tabular-nums}
.pick-table th{text-align:left;font-size:10px;letter-spacing:.7px;text-transform:uppercase;color:var(--muted);padding:9px 10px;border-bottom:1px solid var(--line);white-space:nowrap}
.pick-table td{padding:9px 10px;border-bottom:1px solid var(--line);vertical-align:top}
.pick-table tr:last-child td{border-bottom:none}
.pick-table .pick-rank{color:var(--muted)}
.pick-table .pick-small{display:block;margin-top:1px}
.pick-note{color:var(--muted);font-size:11.5px;margin-top:8px}
.stock-method{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:13px 16px;margin-top:16px}
.stock-method summary{cursor:pointer;font-weight:650;font-size:13px}
.stock-method p,.stock-method li{color:var(--muted);font-size:12px;margin-top:6px}
.stock-method ul{padding-left:19px;margin-top:6px}
.tone-risk{color:var(--down)} .tone-caution{color:var(--warn)} .tone-ok{color:var(--up)} .tone-muted{color:var(--muted)}
footer{margin-top:36px;color:var(--muted);font-size:12px;border-top:1px solid var(--line);
  padding-top:14px}
.warn-inline{color:var(--warn);font-size:11px}
.freshness{display:flex;flex-wrap:wrap;align-items:center;gap:7px;background:var(--panel);
  border:1px solid var(--line);border-radius:9px;padding:9px 12px;margin:0 0 16px}
.freshness-label{font-size:11px;color:var(--muted);margin-right:3px}
.status-pill{display:inline-flex;align-items:center;gap:5px;border:1px solid var(--line);
  border-radius:999px;padding:2px 8px;font-size:10px;font-weight:650;white-space:nowrap}
.status-fresh{color:var(--up);border-color:#27685e;background:#10221f}
.status-partial,.status-delayed,.status-stale{color:var(--warn);border-color:#78631e;background:#211d10}
.status-unavailable{color:var(--muted);border-color:var(--line);background:var(--panel2)}
.status-inline{margin-left:auto;color:var(--muted);font-size:10px}
.brief-coverage{font-size:11px;color:var(--muted);margin:0 0 8px}
.econ-intro{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-bottom:14px}
.econ-intro p{font-size:13.5px;margin-top:7px}
.econ-intro p:first-child{margin-top:0}
.econ-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:14px;margin:12px 0}
.econ-country{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:15px 16px}
.econ-country-head{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:8px}
.econ-country-head h3{font-size:18px;letter-spacing:.2px}
.econ-tag{color:var(--muted);font-size:11px}
.econ-read{font-size:13.5px;margin:8px 0 10px}
.econ-stats{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.econ-stat{background:var(--panel2);border-radius:8px;padding:9px 10px}
.econ-stat small{display:block;color:var(--muted);font-size:10px;letter-spacing:.6px;text-transform:uppercase}
.econ-stat b{display:block;font-size:19px;font-weight:700;font-variant-numeric:tabular-nums;margin-top:2px}
.econ-stat b i{font-style:normal;font-size:11px;color:var(--muted);margin-left:2px;font-weight:600}
.econ-stat span{display:block;color:var(--muted);font-size:10.5px;margin-top:1px}
.econ-policy{margin-top:10px;background:#101820;border:1px solid #2c4f78;border-radius:8px;padding:9px 11px}
.econ-policy small{display:block;color:var(--muted);font-size:10px;text-transform:uppercase;letter-spacing:.6px}
.econ-policy b{font-size:17px;font-variant-numeric:tabular-nums}
.econ-policy .econ-src{color:var(--muted);font-size:10.5px;margin-left:6px}
.econ-policy p{color:var(--muted);font-size:11.5px;margin-top:5px}
.econ-country h4{font-size:11px;letter-spacing:1.1px;text-transform:uppercase;color:var(--muted);margin:14px 0 6px}
.econ-signals{list-style:none;padding:0;margin:0;display:flex;flex-direction:column;gap:7px}
.econ-signals li{font-size:12.5px;line-height:1.4;padding-left:13px;position:relative}
.econ-signals li:before{content:"";position:absolute;left:0;top:5px;width:6px;height:6px;border-radius:50%;background:currentColor}
.econ-signals b{color:var(--text);font-weight:650}
.econ-quote{font-size:12.5px;margin:8px 0 0;padding-left:13px;position:relative}
.econ-quote:before{content:"";position:absolute;left:0;top:5px;width:6px;height:6px;border-radius:50%;background:var(--accent)}
.econ-quote b{color:var(--text);font-weight:650}
.econ-cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px;margin:12px 0}
.econ-card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:13px 15px}
.econ-card h4{font-size:13.5px;margin-bottom:5px}
.econ-card p{font-size:12.5px;color:var(--muted)}
.econ-card ul{padding-left:17px;margin:0}
.econ-card li{font-size:12.5px;color:var(--muted);margin:4px 0}
.econ-card li b{color:var(--text);font-weight:650}
.chart-title{font-size:11.5px;letter-spacing:1px;text-transform:uppercase;color:var(--muted);margin-bottom:6px}
.econ-bar{margin:2px 0}
.econ-bar .bar-label{white-space:normal}
.bar-fill.econ-us{background:#4a9eff}
.bar-fill.econ-my{background:#e5a50a}
.econ-glossary{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:13px 16px;margin-top:16px}
.econ-glossary summary{cursor:pointer;font-weight:650;font-size:13px}
.econ-glossary dl{margin-top:9px;display:grid;gap:8px}
.econ-glossary dt{font-weight:650;font-size:12.5px}
.econ-glossary dd{color:var(--muted);font-size:12px;margin:0}
.econ-coverage{color:var(--muted);font-size:11.5px;margin-top:10px}
.pulse-strip{background:linear-gradient(180deg,#121a28,#12161f);border:1px solid #2c4f78;border-radius:11px;padding:12px 15px;margin:12px 0 8px}
.pulse-strip-head{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin-bottom:8px}
.pulse-strip-pills{display:flex;flex-wrap:wrap;align-items:center;gap:8px;font-size:12px}
.pulse-cta{display:inline-block;background:#16243a;border:1px solid var(--accent);color:var(--text);padding:4px 11px;border-radius:8px;font-size:12px;font-weight:650}
.pulse-cta:hover{background:#1d3150}
.pulse-strip-news{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:8px;margin-top:6px}
.pulse-strip-item{background:var(--panel2);border:1px solid var(--line);border-radius:8px;padding:8px 10px;font-size:12px;line-height:1.35}
.pulse-strip-item small{display:block;color:var(--muted);font-size:10.5px;margin-top:3px}
.pulse-backdrops{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px;margin:12px 0}
.pulse-backdrop{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:15px 17px;display:flex;flex-direction:column;gap:9px}
.pulse-backdrop.metals{border-color:#6d5a24}
.pulse-backdrop.stocks{border-color:#2c4f78}
.pulse-posture{font-size:23px;font-weight:750;letter-spacing:.2px}
.pulse-meter{display:flex;height:10px;border-radius:999px;overflow:hidden;background:var(--panel2);border:1px solid var(--line)}
.pulse-meter i{display:block;height:100%}
.pulse-meter .seg-tw{background:var(--up)}
.pulse-meter .seg-mx{background:var(--warn)}
.pulse-meter .seg-hw{background:var(--down)}
.pulse-meter-legend{display:flex;flex-wrap:wrap;gap:10px;font-size:11px;color:var(--muted)}
.pulse-sig-list{list-style:none;padding:0;margin:2px 0 0;display:flex;flex-direction:column;gap:6px;border-top:1px solid var(--line);padding-top:9px}
.pulse-sig-list li{font-size:12.5px;line-height:1.38;display:flex;gap:8px;align-items:baseline}
.pulse-dot{display:inline-block;width:8px;height:8px;border-radius:50%;flex:0 0 8px}
.pulse-dot.tailwind{background:var(--up)}
.pulse-dot.mixed{background:var(--warn)}
.pulse-dot.headwind{background:var(--down)}
.pulse-dot.missing{background:var(--muted);opacity:.5}
.pulse-spot-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(245px,1fr));gap:12px;margin:12px 0}
.pulse-rm{background:#171812;border:1px solid #4d431e;border-radius:8px;padding:7px 9px;font-size:12px;font-variant-numeric:tabular-nums}
.pulse-rm b{color:#f5c542;font-size:14px}
.pulse-highlights{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px;margin:10px 0 14px}
.pulse-hl-card{background:var(--panel);border:1px solid #2c4f78;border-radius:10px;padding:11px 13px;display:flex;flex-direction:column;gap:5px}
.pulse-topics{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:13px;margin:12px 0}
.pulse-topic{background:var(--panel);border:1px solid var(--line);border-radius:11px;padding:14px 15px;display:flex;flex-direction:column;gap:9px}
.pulse-topic-guide{background:var(--panel2);border-left:3px solid var(--accent);border-radius:6px;padding:8px 10px;font-size:12px;color:var(--muted)}
.pulse-news-list{list-style:none;padding:0;margin:0;display:flex;flex-direction:column;gap:10px}
.pulse-news-item{border-top:1px solid var(--line);padding-top:9px}
.pulse-news-item:first-child{border-top:none;padding-top:0}
.pulse-news-title{font-size:13.5px;font-weight:600;line-height:1.36}
.pulse-news-title a{color:var(--text)}
.pulse-news-title a:hover{color:var(--accent);text-decoration:underline}
.pulse-news-meta{font-size:11px;color:var(--muted);margin-top:2px}
.pulse-tags{display:flex;flex-wrap:wrap;gap:5px;margin-top:5px}
.pulse-tag{display:inline-block;font-size:10px;font-weight:650;padding:2px 7px;border-radius:999px;border:1px solid var(--line);background:var(--panel2);color:var(--muted)}
.pulse-tag.ok{color:var(--up);border-color:#27685e;background:#10221f}
.pulse-tag.caution{color:var(--warn);border-color:#78631e;background:#211d10}
.pulse-tag.risk{color:var(--down);border-color:#773c3a;background:#251414}
.pulse-why{font-size:11.5px;color:var(--muted);margin-top:4px;line-height:1.35}
.pulse-drivers{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:12px;margin:12px 0}
.pulse-driver{background:var(--panel);border:1px solid var(--line);border-radius:11px;padding:14px 15px;display:flex;flex-direction:column;gap:8px}
.pulse-driver-effects{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:2px}
.pulse-effect{background:var(--panel2);border-radius:8px;padding:8px 10px;font-size:12px;line-height:1.38;color:var(--muted)}
.pulse-effect small{display:block;font-size:10px;text-transform:uppercase;letter-spacing:.6px;font-weight:700;margin-bottom:3px;color:var(--text)}
.pulse-effect.metals small{color:#f5c542}
.pulse-effect.stocks small{color:var(--accent)}
@media(max-width:640px){
  body{padding:12px 12px 28px;font-size:14px}
  header{gap:7px;align-items:flex-start;flex-direction:column}
  header h1{font-size:20px}
  nav.tabs{position:sticky;top:0;z-index:5;background:var(--bg);padding:8px 0;margin-bottom:12px}
  nav.tabs a{padding:7px 11px}
  .grid,.stock-grid,.pulse-topics,.pulse-drivers,.pulse-backdrops{grid-template-columns:1fr;gap:9px}
  .pulse-driver-effects{grid-template-columns:1fr}
  .cols{grid-template-columns:1fr;gap:12px}
  .bar-row{grid-template-columns:minmax(95px,34%) 1fr 54px;gap:6px}
  .brief{grid-template-columns:1fr}
  .freshness{gap:6px}
  .status-inline{width:100%;margin-left:0}
  .stock-week-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
  .pick-hero{padding:12px 13px}
  .pick-symbol{font-size:23px}
  .pick-quote{text-align:left}
  .pick-level-price{font-size:17px}
}
.bo-hero{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:0 0 14px}
.bo-hero h3{margin:0 0 6px;font-size:18px}
.bo-count{font-size:28px;font-weight:700;margin:4px 0 8px}
.bo-bias{border-left:4px solid var(--muted);padding:8px 12px;background:var(--panel2);border-radius:6px}
.bo-bias.tone-ok{border-color:var(--up)}
.bo-bias.tone-caution{border-color:var(--warn)}
.bo-bias.tone-risk{border-color:var(--down)}
.bo-rules{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:0 0 14px}
.bo-rule{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px}
.bo-rule h4{margin:0 0 4px;font-size:15px}
.bo-req{color:var(--muted);font-size:12px;margin:0 0 10px}
.bo-pill{display:inline-block;padding:3px 9px;border-radius:999px;font-size:11px;font-weight:700;letter-spacing:.04em}
.bo-pill.pass{background:rgba(38,166,154,.18);color:var(--up)}
.bo-pill.fail{background:rgba(239,83,80,.18);color:var(--down)}
.bo-pill.unavailable{background:rgba(139,147,167,.18);color:var(--muted)}
.bo-detail{font-size:13px;line-height:1.5;margin:10px 0 0}
.bo-table{width:100%;border-collapse:collapse;font-size:14px}
.bo-table th,.bo-table td{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line);vertical-align:top}
.bo-table td.num{text-align:right;white-space:nowrap}
.bo-note{color:var(--muted);font-size:12px}
@media (max-width:820px){.bo-rules{grid-template-columns:1fr}}
"""

PAGE = """<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<noscript><meta http-equiv="refresh" content="__REFRESH__"></noscript>
<title>econ — world at a glance</title>
<style>__STYLE__</style>
</head><body>
<a class="skip-link" href="#main-content">Skip to dashboard content</a>
<div class="refresh-controls" aria-label="Refresh controls">
<button type="button" id="refresh-toggle" aria-pressed="false">Pause auto-refresh</button>
<button type="button" id="refresh-now">Refresh now</button>
<span id="refresh-status" role="status">Auto-refresh enabled</span>
</div>
<main id="main-content" tabindex="-1">__BODY__</main>
<script>
(() => {
  const interval = __REFRESH__ * 1000;
  const toggle = document.getElementById('refresh-toggle');
  const status = document.getElementById('refresh-status');
  let paused = false;
  try { paused = localStorage.getItem('econ-refresh-paused') === '1'; } catch (_) {}
  let timer;
  function schedule() {
    clearTimeout(timer);
    if (!paused && !document.hidden) timer = setTimeout(() => location.reload(), interval);
  }
  function update() {
    toggle.textContent = paused ? 'Resume auto-refresh' : 'Pause auto-refresh';
    toggle.setAttribute('aria-pressed', String(paused));
    status.textContent = paused ? 'Auto-refresh paused — data may become stale' :
      'Auto-refresh every ' + Math.round(interval / 60000) + ' min';
    schedule();
  }
  toggle.addEventListener('click', () => {
    paused = !paused;
    try { localStorage.setItem('econ-refresh-paused', paused ? '1' : '0'); } catch (_) {}
    update();
  });
  document.getElementById('refresh-now').addEventListener('click', () => location.reload());
  document.addEventListener('visibilitychange', schedule);
  update();
})();
</script>
</body></html>"""


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def _parse_timestamp(value):
    if isinstance(value, datetime):
        moment = value
    else:
        raw = str(value or "").strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        moment = datetime.fromisoformat(raw)
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment


def _dual_market_time(value):
    """Format a timestamp in explicit Malaysia and U.S. Eastern zones."""
    if not value:
        return "not yet refreshed"
    try:
        moment = _parse_timestamp(value)
        myt = moment.astimezone(ZoneInfo("Asia/Kuala_Lumpur"))
        eastern = moment.astimezone(ZoneInfo("America/New_York"))
        return (
            f"Kuala Lumpur: {myt.strftime('%Y-%m-%d %H:%M')} MYT · "
            f"U.S. Eastern: {eastern.strftime('%Y-%m-%d %H:%M %Z')}"
        )
    except (TypeError, ValueError, OverflowError, OSError):
        return esc(value)


def _myt_timestamp(value):
    if not value:
        return "timestamp unavailable"
    try:
        moment = _parse_timestamp(value).astimezone(ZoneInfo("Asia/Kuala_Lumpur"))
        return moment.strftime("%Y-%m-%d %H:%M MYT")
    except (TypeError, ValueError, OverflowError, OSError):
        return esc(value)


def fmt_num(v, dec=2) -> str:
    if v is None:
        return "—"
    return f"{v:,.{dec}f}"


def _safe_link(url):
    """Return an href only for absolute http(s) URLs from a third-party feed."""
    if not isinstance(url, str):
        return None
    candidate = url.strip()
    try:
        parsed = urllib.parse.urlparse(candidate)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return candidate


def _news_age(value, now=None) -> str:
    """Coarse age for a headline timestamp; empty string when unparseable."""
    try:
        published = _parse_timestamp(value)
        moment = _parse_timestamp(now) if now is not None else datetime.now(timezone.utc)
        seconds = (moment - published).total_seconds()
    except (TypeError, ValueError, OverflowError, OSError):
        return ""
    if seconds < 0:
        return "just now"
    if seconds < 90 * 60:
        return f"{max(1, round(seconds / 60))} min ago"
    if seconds < 36 * 3600:
        return f"{round(seconds / 3600)} h ago"
    return f"{round(seconds / 86400)} d ago"


def _pct_span(value) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return '<span class="stock-pct flat">—</span>'
    cls = "up" if number > 0 else ("down" if number < 0 else "flat")
    return f'<span class="stock-pct {cls}">{number:+.1f}%</span>'


def _stock_week_html(week) -> str:
    """The 7-day movement strip above the cards (descriptive, not a forecast)."""
    if not isinstance(week, dict) or not week.get("count"):
        return ""
    best = week.get("best") or {}
    worst = week.get("worst") or {}

    def named(item):
        symbol = esc(item.get("symbol") or "?")
        return f"{symbol} {_pct_span(item.get('ret7_pct'))}"

    start = esc(week.get("start_date") or "?")
    end = esc(week.get("end_date") or "?")
    window = int(week.get("window_days") or 7)
    return (
        '<section class="stock-week">'
        f'<h3>7-day price movement <span class="src">daily closes · '
        f'{start} → {end}</span></h3>'
        '<div class="stock-week-grid">'
        f'<div class="stock-week-stat"><small>Average {window}-day move</small>'
        f'<b>{_pct_span(week.get("average_ret7_pct"))}</b></div>'
        '<div class="stock-week-stat"><small>Up / down</small>'
        f'<b>{int(week.get("up") or 0)} / {int(week.get("down") or 0)}</b></div>'
        f'<div class="stock-week-stat"><small>Strongest</small><b>{named(best)}</b></div>'
        f'<div class="stock-week-stat"><small>Weakest</small><b>{named(worst)}</b></div>'
        '</div>'
        f'<p>{int(week.get("count") or 0)} displayed stock(s) · {window} calendar '
        'days ≈ five U.S. trading sessions. The window starts at the last close '
        'at or before that boundary and ends at the latest daily bar, so it is '
        'not an intraday move.</p>'
        '</section>'
    )


def fmt_auto(v) -> str:
    if v is None:
        return "—"
    return f"{v:,.2f}" if abs(v) >= 100 else f"{v:,.4f}".rstrip("0").rstrip(".") \
        if abs(v) < 10 else f"{v:,.2f}"


def chg_html(chg, pct):
    if chg is None:
        return '<span class="chg flat">—</span>'
    cls = "up" if chg > 0 else ("down" if chg < 0 else "flat")
    arrow = "▲" if chg > 0 else ("▼" if chg < 0 else "•")
    return (f'<span class="chg {cls}">{arrow} {fmt_num(abs(chg))} '
            f'({pct:+.2f}%)</span>')


def market_card(q):
    if not q:
        return '<div class="card"><div class="name">…</div>' \
               '<div class="section-empty">awaiting data</div></div>'
    up = (q["chg"] or 0) > 0
    src = esc(q.get("source") or "stooq")
    stale = ' · <span class="warn-inline">stale</span>' if q.get("stale") else ""
    return f"""<div class="card">
  <div class="name">{esc(q["name"])}</div>
  <div class="row"><span class="price">{fmt_auto(q["close"])}</span>
  {chg_html(q["chg"], q["chg_pct"])}</div>
  {sparkline(q.get("spark"), up=up)}
  <div class="meta">as of {esc(q.get("date") or "?")} · {src}{stale}</div>
</div>"""


def bar_rows(rows, maxv=None):
    if not rows:
        return '<div class="section-empty">awaiting World Bank data…</div>'
    mx = maxv or max((abs(r["value"]) for r in rows), default=1.0) or 1.0
    out = []
    for r in rows:
        v = r["value"]
        cls = "hot" if v >= 5 else ("warm" if v >= 2.5 else "cool")
        w = max(2.0, min(100.0, abs(v) / mx * 100.0))
        out.append(
            f'<div class="bar-row">'
            f'<span class="bar-label">{esc(r["name"])} <small>({esc(r["year"])})</small></span>'
            f'<div class="bar-track"><div class="bar-fill {cls}" style="width:{w:.0f}%"></div></div>'
            f'<span class="bar-val">{v:+.1f}%</span></div>')
    return "".join(out)


def rate_cards(pairs, series_map):
    """pairs: [(series_id, title)] with series_map: id -> history list."""
    out = []
    for sid, title in pairs:
        hist = series_map.get(sid)
        if not hist:
            out.append(f'<div class="card"><div class="name">{esc(title)}</div>'
                       f'<div class="section-empty">awaiting data…</div></div>')
            continue
        latest = next((v for _, v in reversed(hist) if v is not None), None)
        first = next((v for _, v in hist if v is not None), None)
        diff = None if (latest is None or first is None) else latest - first
        out.append(f"""<div class="card">
  <div class="name">{esc(title)}</div>
  <div class="row"><span class="price">{fmt_num(latest)}%</span>
  {chg_html(diff, abs(diff) / first * 100 if (diff and first) else 0.0) if diff is not None else ""}</div>
  {sparkline([v for _, v in hist[-90:]])}
  <div class="meta">series {esc(sid)} · window ≈ 90 obs</div>
</div>""")
    return "".join(out)


def provider_html(providers, limit=5):
    """One compact footer line explaining which upstreams are being skipped.

    Without this, an empty panel looks like a bug; with it, the board says
    "yahoo: cooling down (HTTP 429), retry in 9m" and nobody panics.
    """
    if not providers:
        return ""
    bits = []
    for p in providers[:limit]:
        mins = int(round((p.get("retry_in") or 0) / 60.0))
        reason = (p.get("reason") or "").strip()
        reason = reason.split(" | ")[0][:70]
        state = "retry in %dm" % mins if p.get("state") == "cooling" and mins else "degraded"
        bits.append(f"{esc(p.get('provider'))}: {state}"
                    + (f" — {esc(reason)}" if reason else "")
                    + (f" ({p.get('fails')} fails)" if p.get("fails") else ""))
    more = f" · +{len(providers) - limit} more" if len(providers) > limit else ""
    return ("<br><span class='warn-inline'>⧗ upstream health: "
            + " · ".join(bits) + esc(more) + "</span>")



def briefing_html(brief):
    """Top-of-board investment read. Missing inputs render as muted cards."""
    if not brief:
        return ""
    tone = esc(brief.get("tone") or "muted")
    cards = [
        f"""<div class="card posture">
  <div class="kicker">Investment briefing</div>
  <div class="posture-name tone-{tone}">{esc(brief.get("posture") or "—")}</div>
  <p>{esc(brief.get("headline") or "")}</p>
  <div class="meta">{esc(brief.get("disclaimer") or "")}</div>
</div>"""
    ]
    for c in brief.get("cards") or []:
        ct = esc(c.get("tone") or "muted")
        cards.append(
            f"""<div class="card">
  <div class="kicker">{esc(c.get("label") or "")}</div>
  <div class="price tone-{ct}">{esc(c.get("value") or "—")}</div>
  <p>{esc(c.get("text") or "")}</p>
</div>"""
        )
    coverage = brief.get("coverage") or {}
    coverage_text = ""
    if coverage:
        available = int(coverage.get("available_groups") or 0)
        expected = int(coverage.get("expected_groups") or 0)
        missing = coverage.get("missing_labels") or []
        missing_text = f' · waiting on: {esc(", ".join(missing))}' if missing else ""
        coverage_text = (
            f'<p class="brief-coverage">Signals available: {available}/{expected} groups'
            f'{missing_text}. Each indicator is descriptive; inputs can have different release dates.</p>'
        )
    return coverage_text + '<div class="brief">' + "".join(cards) + "</div>"



def tabs(active):
    def link(href, key, label):
        cls = "on" if active == key else ""
        current = ' aria-current="page"' if active == key else ""
        return f'<a class="{cls}" href="{href}"{current}>{label}</a>'
    return ('<nav class="tabs" aria-label="Main navigation">'
            + link("/", "board", "Board")
            + link("/summary", "summary", "Summary")
            + link("/pulse", "pulse", "Pulse")
            + link("/economies", "economies", "Economy 101")
            + link("/drawdowns", "drawdowns", "Drawdowns")
            + link("/breakout", "breakout", "Breakout")
            + link("/stocks", "stocks", "Stocks")
            + link("/pick", "pick", "Pick")
            + "</nav>")



def _status_badge(meta, *, compact=False):
    if not isinstance(meta, dict):
        return '<span class="status-pill status-unavailable">Awaiting data</span>'
    state = str(meta.get("status") or "unavailable")
    allowed = {"fresh", "partial", "delayed", "stale", "unavailable"}
    if state not in allowed:
        state = "unavailable"
    label = esc(meta.get("label") or state.title())
    coverage = ""
    if meta.get("expected"):
        coverage = f' {int(meta.get("available") or 0)}/{int(meta["expected"])}'
    age = meta.get("cache_age_seconds")
    age_text = ""
    if isinstance(age, (int, float)):
        age_text = f' · checked {max(0, int(age // 60))}m ago'
    title = esc("; ".join(meta.get("issues") or []))
    title_attr = f' title="{title}"' if title else ""
    suffix = coverage if compact else coverage + age_text
    return f'<span class="status-pill status-{state}"{title_attr}>{label}{esc(suffix)}</span>'


def _freshness_strip(sections):
    statuses = sections.get("data_status") or {}
    if not statuses:
        return ""
    labels = (("indices", "Indices"), ("commodities", "Commodities"),
              ("fx", "FX"), ("macro", "Macro"), ("rates", "Rates"))
    items = "".join(
        f'<span class="freshness-label">{name}</span>{_status_badge(statuses.get(key), compact=True)}'
        for key, name in labels
    )
    return ('<div class="freshness" aria-label="Data freshness by section">'
            '<span class="freshness-label"><b>Data status</b></span>'
            + items + '<span class="status-inline">Status reflects cache/provider health; '
            'card dates show the observation date.</span></div>')


def _section_heading(title, source, section, sections):
    meta = (sections.get("data_status") or {}).get(section)
    return (f'<h2>{esc(title)} <span class="src">· {esc(source)} '
            f'{_status_badge(meta)}</span></h2>')


def us_cpi_row(rows):
    """The United States row from a World Bank CPI list, or None.

    ``sources.worldbank_indicator`` returns countries sorted by value, so
    ``rows[0]`` is whichever country has the *highest* inflation — never assume
    the first row is the US.
    """
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        code = str(row.get("code") or "").strip().upper()
        name = " ".join(str(row.get("name") or "").split()).lower()
        if code in ("US", "USA") or name.startswith("united states"):
            return row
    return None


def inflation_gauge(value, label="10y breakeven"):
    """Semicircle meter, 0-5%. Needle is market-expected inflation, not a forecast.

    The printed number is always the true input, even when it sits outside the
    drawn 0-5% arc; only the needle is clamped, and an out-of-range reading is
    labelled as such instead of being quietly displayed as 5%.
    """
    if value is None:
        return "<p>Inflation meter needs a breakeven or CPI print.</p>"
    import math
    try:
        raw = float(value)
    except (TypeError, ValueError):
        return "<p>Inflation meter needs a numeric breakeven or CPI print.</p>"
    if math.isnan(raw) or math.isinf(raw):
        return "<p>Inflation meter needs a numeric breakeven or CPI print.</p>"
    top = 5.0
    v = max(0.0, min(top, raw))
    ang = math.radians(180 - (v / top) * 180)
    cx, cy, r = 110, 108, 78
    nx = cx + r * math.cos(ang)
    ny = cy - r * math.sin(ang)
    word = "below target" if raw < 2 else ("near a 2% anchor" if raw < 3 else "hot")
    if raw > top:
        word += f" · above the 0–{top:.0f}% scale"
    elif raw < 0:
        word += f" · below the 0–{top:.0f}% scale"
    return (
        f'<svg class="gauge" viewBox="0 0 220 130" role="img" '
        f'aria-label="inflation meter {raw:.2f} percent">'
        f'<path d="M32 108 A78 78 0 0 1 188 108" fill="none" stroke="#232a38" stroke-width="14" stroke-linecap="round"/>'
        f'<path d="M32 108 A78 78 0 0 1 86 34" fill="none" stroke="#26a69a" stroke-width="14"/>'
        f'<path d="M86 34 A78 78 0 0 1 134 34" fill="none" stroke="#e5a50a" stroke-width="14"/>'
        f'<path d="M134 34 A78 78 0 0 1 188 108" fill="none" stroke="#ef5350" stroke-width="14" stroke-linecap="round"/>'
        f'<line x1="{cx}" y1="{cy}" x2="{nx:.1f}" y2="{ny:.1f}" stroke="#e6e9f0" stroke-width="3" stroke-linecap="round"/>'
        f'<circle cx="{cx}" cy="{cy}" r="4" fill="#e6e9f0"/>'
        f'<text x="28" y="124" fill="#8b93a7" font-size="11">0</text>'
        f'<text x="100" y="22" fill="#8b93a7" font-size="11">2.5</text>'
        f'<text x="184" y="124" fill="#8b93a7" font-size="11">5%</text>'
        f'<text x="110" y="78" fill="#e6e9f0" font-size="18" font-weight="700" text-anchor="middle">{raw:.2f}%</text>'
        f'<text x="110" y="96" fill="#8b93a7" font-size="11" text-anchor="middle">{esc(label)} · {esc(word)}</text>'
        f'</svg>'
    )



def recession_gauge(spread):
    """Semicircle for the 10y-2y spread. Left is inverted, right is a normal slope."""
    if spread is None:
        return "<p>Recession meter needs the 10y-2y spread.</p>"
    import math
    # Map -1.0 (inverted, left/red) to +1.5 (steep, right/green) onto the arc.
    lo, hi = -1.0, 1.5
    v = max(lo, min(hi, float(spread)))
    frac = (v - lo) / (hi - lo)
    ang = math.radians(180 - frac * 180)
    cx, cy, r = 110, 108, 78
    nx = cx + r * math.cos(ang)
    ny = cy - r * math.sin(ang)
    if spread < 0:
        word = "inverted — recession warning"
    elif spread < 0.5:
        word = "flat — little cushion"
    else:
        word = "positive — not inverted"
    return (
        f'<svg class="gauge" viewBox="0 0 220 130" role="img" aria-label="recession meter {spread:.2f} percent">'
        f'<path d="M32 108 A78 78 0 0 1 188 108" fill="none" stroke="#232a38" stroke-width="14" stroke-linecap="round"/>'
        f'<path d="M32 108 A78 78 0 0 1 94 36" fill="none" stroke="#ef5350" stroke-width="14"/>'
        f'<path d="M94 36 A78 78 0 0 1 126 36" fill="none" stroke="#e5a50a" stroke-width="14"/>'
        f'<path d="M126 36 A78 78 0 0 1 188 108" fill="none" stroke="#26a69a" stroke-width="14" stroke-linecap="round"/>'
        f'<line x1="{cx}" y1="{cy}" x2="{nx:.1f}" y2="{ny:.1f}" stroke="#e6e9f0" stroke-width="3" stroke-linecap="round"/>'
        f'<circle cx="{cx}" cy="{cy}" r="4" fill="#e6e9f0"/>'
        f'<text x="18" y="124" fill="#8b93a7" font-size="11">-1</text>'
        f'<text x="96" y="22" fill="#8b93a7" font-size="11">0</text>'
        f'<text x="176" y="124" fill="#8b93a7" font-size="11">+1.5</text>'
        f'<text x="110" y="78" fill="#e6e9f0" font-size="18" font-weight="700" text-anchor="middle">{spread:.2f}%</text>'
        f'<text x="110" y="96" fill="#8b93a7" font-size="11" text-anchor="middle">10y-2y · {word}</text>'
        f'</svg>'
    )


def _fmt_quote(q):
    if not q:
        return None
    name = q.get("name") or "quote"
    close = q.get("close")
    if close is None:
        return f"{name}: awaiting data"
    try:
        close_s = f"{float(close):,.2f}"
    except (TypeError, ValueError):
        close_s = str(close)
    chg = q.get("chg_pct")
    move = ""
    if chg is not None:
        try:
            move = f" {float(chg):+.1f}%"
        except (TypeError, ValueError):
            move = ""
    src = q.get("source") or ""
    when = q.get("date") or "?"
    stale = " stale" if q.get("stale") else ""
    return f"{name}: {close_s}{move} ({when}, {src}{stale})"


def build_summary_page(sections, *, demo=False, generated_at=None, refresh=300):
    """A second tab: prose summary of whatever the board has already fetched."""
    now = generated_at or datetime.now(timezone.utc).astimezone()
    banner = ('<span class="badge demo">DEMO MODE — sample data '
              '(live on the server)</span>' if demo else "")
    brief = sections.get("briefing") or {}
    indices = list(sections.get("indices") or [])
    commodities = list(sections.get("commodities") or [])
    fx = list(sections.get("fx") or [])
    cpi = sections.get("cpi") or []
    gdp = sections.get("gdp") or []

    def bullets(items, limit=12):
        lines = []
        for q in items[:limit]:
            text = _fmt_quote(q)
            if text:
                lines.append(f"<li>{esc(text)}</li>")
            elif q:
                lines.append(f"<li>{esc(q.get('name') or 'quote')}: awaiting data</li>")
        if not lines:
            return "<p>Nothing loaded yet — the refresher has not filled this panel.</p>"
        return "<ul>" + "".join(lines) + "</ul>"

    def macro_lines(rows, suffix="%"):
        if not rows:
            return "<p>Nothing loaded.</p>"
        bits = "".join(
            f"<li>{esc(r.get('name'))} {r.get('value'):+.1f}{suffix} ({esc(r.get('year') or '?')})</li>"
            for r in rows if r.get("value") is not None)
        return "<ul>" + bits + "</ul>"

    curve = sections.get("curve") or []
    curve_v = next((v for _, v in reversed(curve) if v is not None), None)
    be = sections.get("breakeven") or []
    be_v = next((v for _, v in reversed(be) if v is not None), None)
    real = sections.get("real_yield") or []
    real_v = next((v for _, v in reversed(real) if v is not None), None)
    policy = sections.get("policy_series") or {}
    fed = next((v for _, v in reversed(policy.get("DFF") or []) if v is not None), None)
    ecb = next((v for _, v in reversed(policy.get("ECBDFR") or []) if v is not None), None)

    rates = []
    if curve_v is not None:
        rates.append(f"<li>10y–2y spread {curve_v:.2f}%</li>")
    if fed is not None:
        rates.append(f"<li>Fed funds {fed:.2f}%</li>")
    if ecb is not None:
        rates.append(f"<li>ECB deposit {ecb:.2f}%</li>")
    if be_v is not None:
        rates.append(f"<li>10y breakeven {be_v:.2f}%</li>")
    if real_v is not None:
        rates.append(f"<li>10y real yield {real_v:.2f}%</li>")
    rates_html = "<ul>" + "".join(rates) + "</ul>" if rates else "<p>Rates not loaded.</p>"

    # Inflation meter: the 10y breakeven (a US, market-implied, forward-looking
    # number) when it loads. Only fall back to the *US* annual CPI row — the
    # World Bank list is sorted by value, so its first row is usually another
    # country, and an annual CPI print is a different measure from a breakeven.
    us_cpi = us_cpi_row(cpi)
    if be_v is not None:
        meter_value, meter_label = be_v, "US 10y breakeven"
        meter_note = ("Green under 2%, amber to 3%, red above. Needle is the US "
                      "10y breakeven — the market's average expected inflation "
                      "over the next decade. Not a forecast.")
    elif us_cpi is not None and us_cpi.get("value") is not None:
        meter_value = us_cpi.get("value")
        meter_label = f"US CPI · {us_cpi.get('year') or '?'}"
        meter_note = ("Green under 2%, amber to 3%, red above. The 10y breakeven "
                      "did not load, so the needle is the US's latest annual CPI "
                      "print — a trailing 12-month change, not the market's 10y "
                      "expectation. Not a forecast.")
    else:
        meter_value, meter_label = None, "US 10y breakeven"
        meter_note = ("Green under 2%, amber to 3%, red above. Needle is the US "
                      "10y breakeven when loaded, else the US CPI print. "
                      "Not a forecast.")

    cards = brief.get("cards") or []
    read = "".join(
        f"<li><b>{esc(c.get('label'))}</b> — {esc(c.get('value'))}. {esc(c.get('text'))}</li>"
        for c in cards)
    posture = esc(brief.get("posture") or "Awaiting data")
    headline = esc(brief.get("headline") or "Not enough series loaded to summarize.")
    brief_coverage = brief.get("coverage") or {}
    signal_coverage = ""
    if brief_coverage:
        signal_coverage = (
            f'<p class="meta">Signals available: '
            f'{int(brief_coverage.get("available_groups") or 0)}/'
            f'{int(brief_coverage.get("expected_groups") or 0)} groups. '
            'Inputs have different release dates; this is a descriptive snapshot.</p>'
        )

    missing = sum(1 for q in (sections.get("indices") or []) if not q)
    cov = (f"{len(indices)} index cards, {len(commodities)} commodities, {len(fx)} FX crosses, "
           f"{len(cpi)} CPI rows, {len(gdp)} GDP rows"
           + (f", {missing} index card(s) still empty" if missing else ""))


    body = f"""<header>
  <h1>ECON<span>.</span>world</h1>
  <span class="updated">updated {esc(now.strftime("%Y-%m-%d %H:%M %Z"))}</span>
  {banner}
</header>
{tabs("summary")}
{_freshness_strip(sections)}
<div class="sum">
  <section>
    <h3>Posture</h3>
    <p class="posture-name tone-{esc(brief.get("tone") or "muted")}">{posture}</p>
    <p>{headline}</p>
    {signal_coverage}
    <p class="meta">{esc(brief.get("disclaimer") or "Descriptive signals from available data, not a forecast or investment advice.")}</p>
  </section>
  <section>
    <h3>What the board is saying</h3>
    <ul>{read or "<li>Briefing not ready.</li>"}</ul>
  </section>
  <section>
    <h3>Inflation meter</h3>
    {inflation_gauge(meter_value, meter_label)}
    <p class="meta">{esc(meter_note)}</p>
  </section>
  <section>
    <h3>Recession meter</h3>
    {recession_gauge(curve_v)}
    <p class="meta">Red is an inverted 10y-2y spread, amber is flat, green is a normal slope. Same series as the curve chart. Not a forecast.</p>
  </section>
  <section>
    <h3>Rates and inflation</h3>
    {rates_html}
  </section>
  <section>
    <h3>Indices</h3>
    {bullets(indices)}
  </section>
  <section>
    <h3>Commodities</h3>
    {bullets(commodities)}
  </section>
  <section>
    <h3>Currencies, USD base</h3>
    {bullets(fx)}
  </section>
  <section>
    <h3>Inflation, CPI % YoY</h3>
    {macro_lines(cpi)}
  </section>
  <section>
    <h3>Real GDP growth, % YoY</h3>
    {macro_lines(gdp)}
  </section>
  <section>
    <h3>Coverage</h3>
    <p>{esc(cov)}. Same cache as the board. Empty cards are missing sources, not a failed page.</p>
  </section>
</div>
<footer>Summary of data already gathered. Not a forecast and not investment advice.</footer>
"""
    return (PAGE.replace("__STYLE__", STYLE)
                .replace("__REFRESH__", str(max(60, int(refresh))))
                .replace("__BODY__", body))


def _econ_stat_tile(stat):
    value = stat.get("value")
    unit = str(stat.get("unit") or "")
    if value is None:
        return (f'<div class="econ-stat"><small>{esc(stat.get("label"))}</small>'
                f'<b>—</b><span>awaiting data</span></div>')
    shown_unit = f"<i>{esc(unit)}</i>" if unit else ""
    return (f'<div class="econ-stat"><small>{esc(stat.get("label"))}</small>'
            f'<b>{value:,.1f}{shown_unit}</b>'
            f'<span>{esc(stat.get("year") or "")}</span></div>')


def _econ_signal_item(signal, unit="%"):
    value = signal.get("value")
    year = signal.get("year")
    label = esc(signal.get("label"))
    if value is None:
        head = f"{label} — awaiting data"
    else:
        shown = (f"{value:,.1f}%" if unit == "%"
                 else f"{value:,.1f} {unit}".strip())
        head = f"{label} {shown}" + (f" ({year})" if year else "")
    tone = esc(signal.get("tone") or "muted")
    return (f'<li class="tone-{tone}"><b>{head}</b> — '
            f'{esc(signal.get("text"))}</li>')


def _econ_compare_bars(comparison, unit="%"):
    """Two horizontal bars for one indicator (latest year each)."""
    rows = []
    for code, name, cls in (("US", "United States", "econ-us"),
                            ("MY", "Malaysia", "econ-my")):
        item = comparison.get(code) or {}
        value = item.get("value")
        if value is None:
            continue
        year = item.get("year") or ""
        rows.append((name, float(value), year, cls))
    if not rows:
        return ""
    span = max(abs(value) for _, value, _, _ in rows) or 1.0
    out = []
    for name, value, year, cls in rows:
        width = max(2.0, min(100.0, abs(value) / span * 100.0))
        out.append(
            f'<div class="bar-row econ-bar">'
            f'<span class="bar-label">{esc(name)} <small>({esc(year)})</small></span>'
            f'<div class="bar-track"><div class="bar-fill {cls}" '
            f'style="width:{width:.0f}%"></div></div>'
            f'<span class="bar-val">{value:,.0f}{esc(unit)}</span></div>')
    return "".join(out)


def build_economy_page(view, *, demo=False, generated_at=None, refresh=300):
    """Economy 101 — plain-language US vs Malaysia explainer tab.

    Renders only what ``economy.build_economy`` assembled from cached data, so a
    missing World Bank series shows "awaiting data" instead of breaking the tab.
    """
    now = generated_at or datetime.now(timezone.utc).astimezone()
    view = view or {}
    countries = list(view.get("countries") or [])
    coverage = view.get("coverage") or {}
    banner = ('<span class="badge demo">DEMO MODE — synthetic annual series; '
              'not live World Bank data</span>' if demo else "")

    # --- Country panels ------------------------------------------------------
    panels = []
    for country in countries:
        stats = "".join(_econ_stat_tile(stat) for stat in country.get("stats") or [])
        policy = country.get("policy") or {}
        rate = policy.get("value")
        rate_text = f"{rate:,.2f}%" if isinstance(rate, (int, float)) else "awaiting data"
        manual = ('<span class="econ-src">manual reference · as of '
                  f'{esc(policy.get("as_of") or "?")}</span>'
                  if policy.get("manual") else
                  f'<span class="econ-src">live · {esc(policy.get("source") or "?")} · '
                  f'{esc(policy.get("as_of") or "?")}</span>')
        link = policy.get("link")
        note = esc(policy.get("note") or "")
        if isinstance(link, str) and link.startswith("https://"):
            note += f' <a href="{esc(link)}" rel="noopener noreferrer">source</a>'
        signals = "".join(
            _econ_signal_item(signal, str(signal.get("unit") or "%"))
            for signal in country.get("signals") or [])
        panels.append(f"""<article class="econ-country">
  <div class="econ-country-head">
    <h3>{esc(country.get("name"))}</h3>
    <span class="econ-tag">{esc(country.get("currency"))} · {esc(country.get("central_bank"))}</span>
  </div>
  <p class="econ-read">{esc(country.get("read"))}</p>
  <div class="econ-stats">{stats}</div>
  <div class="econ-policy">
    <small>Policy rate · {esc(policy.get("label") or "—")}</small>
    <b>{esc(rate_text)}</b>{manual}
    <p>{note}</p>
  </div>
  <h4>What the numbers mean</h4>
  <ul class="econ-signals">{signals}</ul>
</article>""")

    if not panels:
        panels.append('<div class="section-empty">Fetching the annual World Bank '
                      'series for the US and Malaysia… first load runs in the '
                      'background.</div>')

    # --- Charts --------------------------------------------------------------
    series_by_code = {c.get("code"): (c.get("series") or {}) for c in countries}
    chart_labels = [c.get("name") or c.get("code") or "" for c in countries]

    def chart_for(key):
        return [(series_by_code.get(c.get("code")) or {}).get(key) or []
                for c in countries]

    def chart_card(title, key, note, color_unit="%"):
        pairs = chart_for(key)
        if not any(pairs):
            return (f'<div class="big-chart"><div class="chart-title">{esc(title)}</div>'
                    f'<div class="chart-empty">awaiting World Bank data</div></div>')
        return (f'<div class="big-chart"><div class="chart-title">{esc(title)}</div>'
                + dual_line_chart(pairs, labels=chart_labels)
                + f'<div class="note">{esc(note)}</div></div>')

    years = int(coverage.get("history_years") or 12)
    growth_chart = chart_card(
        f"Growth — % change a year, last {years} years", "gdp_growth",
        "Real GDP growth, year on year. Below the dashed line = output shrank.")
    inflation_chart = chart_card(
        f"Inflation — % change in consumer prices, last {years} years", "inflation",
        "Average consumer prices, year on year. The dashed line is zero.")

    comparisons = list(view.get("comparisons") or [])
    trade_comparison = next(
        (item for item in comparisons if item.get("key") == "trade"), None)
    trade_chart = ""
    if trade_comparison:
        trade_chart = (
            f'<div class="big-chart"><div class="chart-title">Trade openness — '
            f'exports + imports, % of GDP</div>'
            + _econ_compare_bars(trade_comparison, unit="%")
            + '<div class="note">A higher bar means the outside world moves that '
              'economy more.</div></div>')

    comparison_cards = "".join(
        f'<div class="econ-card"><h4>{esc(item.get("label"))}</h4>'
        f'<p>{esc(item.get("text"))}</p></div>'
        for item in comparisons)
    comparison_block = (f'<div class="econ-cols">{comparison_cards}</div>'
                        if comparison_cards else "")

    # --- Ringgit chart -------------------------------------------------------
    ringgit = view.get("ringgit") or {}
    ringgit_block = '<div class="section-empty">Awaiting the USD/MYR reference rate.</div>'
    if ringgit.get("rate") is not None:
        spark = ringgit.get("spark") or []
        change = ringgit.get("change_pct")
        change_text = ""
        if isinstance(change, (int, float)):
            change_text = (f" · {change:+.1f}% over ~60 reference days "
                           f"({'ringgit weaker' if change > 0 else 'ringgit stronger'})")
        chart = (line_chart(spark, color="#e5a50a", fmt=lambda v: f"{v:.3f}")
                 if len(spark) >= 2 else "")
        ringgit_block = (
            f'<div class="big-chart"><div class="chart-title">USD/MYR — ringgit '
            f'per dollar</div>{chart}'
            f'<div class="note">{ringgit["rate"]:.3f} ringgit per dollar · '
            f'{esc(ringgit.get("date") or "?")} · {esc(ringgit.get("source") or "ECB")}'
            f'{esc(change_text)}. A rising line means a weaker ringgit.</div></div>')

    connections = "".join(
        f'<div class="econ-card"><h4>{esc(item.get("title"))}</h4>'
        f'<p>{esc(item.get("text"))}</p></div>'
        for item in view.get("connections") or [])

    households = view.get("households") or {}

    def household_card(title, key):
        items = households.get(key) or []
        if not items:
            return ""
        rows = "".join(
            f'<li><b>{esc(item.get("title"))}</b> — {esc(item.get("text"))}</li>'
            for item in items)
        return (f'<div class="econ-card"><h4>{esc(title)}</h4>'
                f'<ul>{rows}</ul></div>')

    # --- Coverage ------------------------------------------------------------
    indicator_coverage = coverage.get("indicators") or {}
    cov_lines = []
    for meta in view.get("indicators") or []:
        info = indicator_coverage.get(meta.get("key")) or {}
        got = info.get("countries_with_data")
        expected = info.get("expected")
        if got is None:
            continue
        state = "ok" if got == expected else ("partial" if got else "missing")
        cov_lines.append(
            f'<li>{esc(meta.get("label"))} — {int(got)}/{int(expected)} countries'
            + (f' <span class="warn-inline">({esc(info.get("error"))})</span>'
               if info.get("error") else "")
            + f' · {state}</li>')
    latest_year = coverage.get("latest_year")
    cov_html = (
        '<p class="econ-coverage">Source: World Bank annual indicators (same '
        "provider as the board's macro panel), ECB reference rates via "
        'Frankfurter for USD/MYR, and FRED DFF for the Fed funds rate. '
        + (f'Newest annual observation loaded: {esc(latest_year)}. ' if latest_year else "")
        + 'Annual values are revised and usually published 6–18 months after '
          'the year they describe, so the newest point is history, not today. '
          'The OPR figure is typed into the dashboard config, not fetched live.'
          '</p>'
        + ('<ul class="econ-coverage">' + "".join(cov_lines) + '</ul>'
           if cov_lines else ""))

    waiting_note = ""
    if not coverage.get("has_data"):
        waiting_note = ('<div class="section-empty">Fetching the annual World Bank '
                        'series for the United States and Malaysia. The first load '
                        'takes a few seconds and then refreshes once a day; this '
                        'page shows "awaiting data" until it lands.</div>')

    glossary = "".join(
        f'<dt>{esc(item.get("term"))}</dt><dd>{esc(item.get("text"))}</dd>'
        for item in view.get("glossary") or [])


    body = f"""<header>
  <h1>ECON<span>.</span>world</h1>
  <span class="updated">updated {esc(now.strftime("%Y-%m-%d %H:%M %Z"))}</span>
  {banner}
</header>
{tabs("economies")}
<div class="econ-intro">
  <p><b>Two economies, in plain English.</b> The United States is the world's
  largest economy and sets the price of dollars. Malaysia is a small, very open
  economy that trades heavily with the US and the rest of Asia. This tab puts the
  same four numbers next to each other — growth, inflation, unemployment and
  trade — then explains what they mean and how the two countries affect each
  other.</p>
  <p class="meta">Reading rule: every sentence below sits next to the number it
  is based on. If a number is missing, the page says so. Nothing here is a
  forecast, a recommendation, or advice.</p>
</div>

<h2>At a glance <span class="src">· annual World Bank data, newest print per indicator</span></h2>
<div class="econ-grid">{"".join(panels)}</div>

<h2>Two lines, ten years <span class="src">· United States vs Malaysia</span></h2>
{waiting_note}
<div class="econ-cols">{growth_chart}{inflation_chart}</div>
{trade_chart}
{comparison_block}

<h2>How Malaysia and the United States are linked <span class="src">· transmission channels, not forecasts</span></h2>
<div class="econ-cols">{ringgit_block}</div>
<div class="econ-cols">{connections}</div>

<h2>What it means for households <span class="src">· general explanation, not advice</span></h2>
<div class="econ-cols">{household_card("If you live in Malaysia", "MY")}{household_card("If you live in the United States", "US")}</div>

<details class="econ-glossary">
  <summary>Plain-language glossary</summary>
  <dl>{glossary}</dl>
</details>
{cov_html}
<footer>Descriptive comparison of published annual data · World Bank / FRED / ECB.
Not a forecast and not investment advice.</footer>
"""
    return (PAGE.replace("__STYLE__", STYLE)
                .replace("__REFRESH__", str(max(60, int(refresh))))
                .replace("__BODY__", body))



def build_stocks_page(screen, *, demo=False, generated_at=None, refresh=300):
    """Render the top-three, US stock watchlist and its transparent risk rules."""
    now = generated_at or datetime.now(timezone.utc)
    screen = screen or {}
    banner = ('<span class="badge demo">DEMO MODE — synthetic stock history; not live</span>'
              if demo else "")
    status = str(screen.get("status") or "waiting")
    state_class = "ok" if status == "ok" else (
        "bad" if status in ("unavailable", "stale") else "warn")
    message = esc(screen.get("message") or "Waiting for stock data.")
    if screen.get("refresh_error"):
        state_class = "warn"
        message += " Last refresh failed; showing the last successful screen."
    # A last-good screen served during a source outage must say so up front:
    # degraded and dated, never silently presented as fresh (or blanked).
    cached_badge = ""
    if screen.get("served_from_cache"):
        as_of_text = esc(screen.get("data_date") or "unknown date")
        cached_badge = (f'<span class="badge cached">cached · sources blocked · '
                        f'data as of {as_of_text}</span> ')
    quote_count = int(screen.get("usable_history_count", screen.get("quote_count")) or 0)
    history_count = int(screen.get("history_count") or quote_count)
    universe_size = int(screen.get("universe_size") or 0)
    missing_history = max(0, universe_size - quote_count)
    min_sessions = int((screen.get("filters") or {}).get("minimum_sessions", 61))
    coverage = (f"{quote_count}/{universe_size} tickers with usable history "
                f"(at least {min_sessions} sessions)"
                if universe_size else "No ticker universe loaded")
    if missing_history:
        coverage += f" · {missing_history} missing/insufficient"
    insufficient_sessions = max(0, history_count - quote_count)
    if insufficient_sessions:
        coverage += f" · {insufficient_sessions} below {min_sessions} sessions"
    if status == "ok" and (missing_history or screen.get("provider_issues")):
        state_class = "warn"
    data_date = esc(screen.get("data_date") or "—")
    data_source = esc(screen.get("source") or "not yet available")
    generated_screen = _dual_market_time(screen.get("generated_at"))
    display_cap = screen.get("max_candidates")
    try:
        display_cap = max(0, int(display_cap))
    except (TypeError, ValueError):
        display_cap = 7
    candidates = list(screen.get("candidates") or [])[:display_cap]
    currency_reference = screen.get("currency_reference") or {}
    if demo:
        currency_reference = {
            "available": False,
            "reason": "MYR conversion is disabled for synthetic demo data.",
        }

    # How often this screen actually re-checks its providers, so an unchanged
    # board is explainable: the feed is daily, not intraday.
    cadence_bits = []
    try:
        interval_min = round(int(screen.get("refresh_interval_seconds")) / 60)
    except (TypeError, ValueError):
        interval_min = 0
    if interval_min > 0:
        cadence_bits.append(f"providers re-checked at most every {interval_min} min")
    next_check = screen.get("next_check_in_seconds")
    if isinstance(next_check, (int, float)) and next_check >= 0:
        cadence_bits.append(
            "next re-check due now" if next_check < 60
            else f"next re-check in about {round(next_check / 60)} min")
    if cadence_bits:
        cadence_bits.append(
            "the underlying daily bars only change after the U.S. close, so this "
            "list is not intraday")
    cadence_html = (f'<div class="stock-currency-note">Refresh cadence: '
                    f'{esc(" · ".join(cadence_bits))}.</div>') if cadence_bits else ""

    def pct(value):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return '<span class="stock-pct flat">—</span>'
        cls = "up" if number > 0 else ("down" if number < 0 else "flat")
        return f'<span class="stock-pct {cls}">{number:+.1f}%</span>'

    if currency_reference.get("available"):
        try:
            fx_rate_text = f"{float(currency_reference.get('rate')):,.4f}"
        except (TypeError, ValueError):
            fx_rate_text = "—"
        rate_date = esc(currency_reference.get("rate_date") or "unknown date")
        fetched_myt = _myt_timestamp(currency_reference.get("fetched_at_utc"))
        currency_note = (
            '<p class="stock-currency-note">MYR figures are indicative share-price conversions only: '
            f"USD/MYR {fx_rate_text}, {esc(currency_reference.get('source') or 'unknown source')}, "
            f"reference date {rate_date}; fetched {fetched_myt}. "
            "Not an executable or all-in price. Broker, regulatory, stamp-duty, spread and FX "
            f"conversion costs are excluded. See <a href=\"https://www.moomoo.com/my/support/topic9_136\" "
            'target="_blank" rel="noopener noreferrer">Moomoo Malaysia’s current U.S. fee schedule</a>.</p>'
        )
    else:
        currency_reason = esc(currency_reference.get("reason") or "No fresh USD/MYR reference is available.")
        currency_note = (
            f'<p class="stock-currency-note">MYR estimate omitted: {currency_reason} '
            "Any conversion would be indicative only, not an executable or all-in price; broker, "
            "regulatory, stamp-duty, spread and FX conversion costs are excluded. See "
            '<a href="https://www.moomoo.com/my/support/topic9_136" target="_blank" '
            'rel="noopener noreferrer">Moomoo Malaysia’s current U.S. fee schedule</a>.</p>'
        )

    alert_threshold = f"{config.STOCK_ALERT_THRESHOLD_PCT:g}"
    telegram_note = ""
    if config.TELEGRAM_ENABLED:
        telegram_state = (
            "suppressed in DEMO mode" if demo or config.DEMO else
            ("awaiting bot token/chat ID" if alerts.credentials_error() else "enabled")
        )
        telegram_note = (
            f'<p class="stock-currency-note">Telegram sharp-rise alerts: {telegram_state} · '
            f'+{alert_threshold}% threshold · displayed picks only · fresh regular-session quotes · '
            'once per ticker per U.S. session. Delivery status: <a href="/api/status">API status</a>.</p>'
        )

    quotes = screen.get("quotes") if isinstance(screen.get("quotes"), dict) else {}
    quotes_status = str(quotes.get("status") or "")
    quotes_served_cached = bool(quotes.get("served_from_cache"))
    quotes_note = ""
    if quotes:
        session_info = quotes.get("market_session") if isinstance(quotes.get("market_session"), dict) else {}
        session_label = str(session_info.get("label") or "").strip()
        session_prefix = f"{esc(session_label)} · " if session_label else ""
        try:
            q_interval_min = max(1, round(int(quotes.get("refresh_interval_seconds") or 300) / 60))
        except (TypeError, ValueError):
            q_interval_min = 5
        q_next = quotes.get("next_check_in_seconds")
        q_next_txt = ""
        if isinstance(q_next, (int, float)) and q_next >= 0:
            q_next_txt = (
                " · next quote re-check due now"
                if q_next < 60
                else f" · next quote re-check in about {max(1, round(q_next / 60))} min"
            )
        if quotes_status == "disabled":
            quotes_note = (
                f'<p class="stock-currency-note">'
                f'{esc(quotes.get("message") or "Delayed stock quotes are disabled.")}</p>'
            )
        elif quotes_status == "waiting":
            quotes_note = (
                f'<p class="stock-currency-note">Delayed quotes (~15m): '
                f'{esc(quotes.get("message") or "Waiting for quote refresh.")} '
                f'Checked every {q_interval_min} min; daily-close ranking is unaffected.</p>'
            )
        elif quotes_status in ("unavailable", "stale"):
            quotes_note = (
                f'<p class="stock-currency-note">Delayed quotes unavailable: '
                f'{esc(quotes.get("message") or "no quote feed answered")} '
                f'Showing settled daily closes; the stock screen is unaffected.</p>'
            )
        else:
            q_cov = quotes.get("coverage") if isinstance(quotes.get("coverage"), dict) else {}
            q_providers = ", ".join(str(p) for p in q_cov.get("providers") or [])
            q_fetched = _myt_timestamp(quotes.get("fetched_at_utc"))
            cached_tag = " (serving last-good cached quotes)" if quotes_served_cached else ""
            quotes_note = (
                f'<p class="stock-currency-note">Delayed quotes (~15m){esc(cached_tag)}: '
                f'{session_prefix}{esc(quotes.get("message") or "")} '
                f'Re-checked every {q_interval_min} min{esc(q_next_txt)} · '
                f'sources: {esc(q_providers or "none")} · fetched {q_fetched}. '
                'Overlay only — filters and rank order stay anchored to settled daily closes.</p>'
            )

    news = screen.get("news") if isinstance(screen.get("news"), dict) else {}
    news_items = news.get("items") if isinstance(news.get("items"), dict) else {}
    news_errors = news.get("errors") if isinstance(news.get("errors"), dict) else {}
    news_days = 7
    try:
        news_days = max(1, int(news.get("window_days") or 7))
    except (TypeError, ValueError):
        pass
    news_active = bool(news) and news.get("status") != "disabled"
    news_note = ""
    if news:
        if news.get("status") == "disabled":
            news_note = (f'<p class="stock-currency-note">'
                         f'{esc(news.get("message") or "Headlines are disabled.")}</p>')
        elif news.get("status") == "unavailable":
            news_note = (
                '<p class="stock-currency-note">Headlines unavailable: '
                f'{esc(news.get("message") or "no feed answered")} '
                'Quotes and the stock screen are unaffected.</p>')
        else:
            # Named news_coverage: `coverage` above is the "N/32 tickers with
            # usable history" status string, and shadowing it here printed a
            # dict repr in the status line whenever headlines were active.
            news_coverage = news.get("coverage") or {}
            providers = ", ".join(str(p) for p in news_coverage.get("providers") or [])
            fetched = _myt_timestamp(news.get("fetched_at_utc"))
            news_note = (
                f'<p class="stock-currency-note">Headlines: '
                f'{esc(news.get("message") or "")} '
                f'Sources: {esc(providers or "none")} · fetched {fetched}. '
                'Third-party RSS, not verified, and never used in the ranking.</p>')

    cards = []
    for rank, item in enumerate(candidates, 1):
        risk = str(item.get("risk") or "Unknown")
        risk_class = risk.lower() if risk.lower() in ("low", "medium", "high") else "medium"
        adv = item.get("avg_dollar_volume20")
        try:
            adv_text = f"${float(adv) / 1_000_000:.1f}M"
        except (TypeError, ValueError):
            adv_text = "—"
        try:
            close_price_val = float(item.get("close"))
            close_price_text = f"${close_price_val:,.2f}"
        except (TypeError, ValueError):
            close_price_val = None
            close_price_text = "—"

        quote = item.get("quote") if isinstance(item.get("quote"), dict) else None
        quote_price_val = None
        if quote is not None:
            try:
                qp = float(quote.get("price"))
                if math.isfinite(qp) and qp > 0:
                    quote_price_val = qp
            except (TypeError, ValueError):
                quote_price_val = None

        intraday_html = ""
        move_alert_html = ""
        extended_html = ""
        close_anchor_html = ""
        quote_meta_html = ""
        if quote_price_val is not None:
            if demo or quote.get("demo"):
                pill = '<span class="quote-delay-pill warn">DEMO quote</span>'
            elif quotes_served_cached:
                pill = '<span class="quote-delay-pill warn">cached ~15m quote</span>'
            else:
                delay_m = int(quote.get("delay_minutes") or 15)
                pill = f'<span class="quote-delay-pill">~{delay_m}m delayed</span>'
            price_text = f"${quote_price_val:,.2f} {pill}"
            # Intraday $ / % move + day range
            chg_val = quote.get("change")
            chg_pct_val = quote.get("change_pct")
            intraday_bits = []
            try:
                c_f = float(chg_val)
                cp_f = float(chg_pct_val)
                if math.isfinite(c_f) and math.isfinite(cp_f):
                    cls = "up" if cp_f > 0 else ("down" if cp_f < 0 else "flat")
                    if cp_f >= config.STOCK_ALERT_THRESHOLD_PCT:
                        move_alert_html = (
                            f'<div class="stock-move-alert" role="status">'
                            f'Sharp intraday rise · {cp_f:+.2f}% vs previous close · delayed quote'
                            f'</div>'
                        )
                    sign_dollar = "+" if c_f > 0 else ("-" if c_f < 0 else "")
                    intraday_bits.append(
                        f'<span class="stock-pct {cls}">{sign_dollar}${abs(c_f):,.2f} '
                        f'({cp_f:+.2f}%)</span> vs prev close'
                    )
            except (TypeError, ValueError):
                pass
            try:
                d_low, d_high = float(quote.get("day_low")), float(quote.get("day_high"))
                if math.isfinite(d_low) and math.isfinite(d_high) and d_low > 0 and d_high >= d_low:
                    intraday_bits.append(f"day range ${d_low:,.2f}–${d_high:,.2f}")
            except (TypeError, ValueError):
                pass
            if intraday_bits:
                intraday_html = f'<div class="stock-intraday">{" · ".join(intraday_bits)}</div>'

            # Optional extended-hours print when outside regular session
            m_state = str(quote.get("market_status") or quote.get("market_state") or "").lower()
            if m_state != "regular":
                try:
                    ext_p = float(quote.get("extended_price"))
                    if math.isfinite(ext_p) and ext_p > 0:
                        ext_lbl = esc(
                            quote.get("extended_label")
                            or ("Pre-market" if "pre" in m_state else "After-hours")
                        )
                        ext_pct = quote.get("extended_change_pct")
                        ext_pct_str = ""
                        try:
                            ep_f = float(ext_pct)
                            if math.isfinite(ep_f):
                                ext_cls = "up" if ep_f > 0 else ("down" if ep_f < 0 else "flat")
                                ext_pct_str = f' <span class="stock-pct {ext_cls}">({ep_f:+.2f}%)</span>'
                        except (TypeError, ValueError):
                            pass
                        extended_html = (
                            f'<div class="stock-extended">{ext_lbl}: ${ext_p:,.2f}{ext_pct_str}</div>'
                        )
                except (TypeError, ValueError):
                    pass

            # Indicative MYR from delayed quote price when FX reference is fresh
            myr_price_html = ""
            if currency_reference.get("available"):
                try:
                    myr_q = quote.get("price_myr_indicative")
                    if myr_q is None and isinstance(currency_reference.get("rate"), (int, float)):
                        myr_q = round(quote_price_val * float(currency_reference["rate"]), 2)
                    myr_price = float(myr_q)
                    if math.isfinite(myr_price) and myr_price > 0:
                        myr_price_html = (
                            f'<div class="stock-myr">≈ <b>RM {myr_price:,.2f}</b> '
                            "<small>indicative</small></div>"
                        )
                except (TypeError, ValueError):
                    pass

            close_myr_suffix = ""
            if currency_reference.get("available"):
                try:
                    c_myr = float(item.get("close_myr_indicative"))
                    if math.isfinite(c_myr) and c_myr > 0:
                        close_myr_suffix = f" · ≈ RM {c_myr:,.2f}"
                except (TypeError, ValueError):
                    pass
            close_anchor_html = (
                f'<div class="stock-close-anchor">Screen close {close_price_text} '
                f'({esc(item.get("as_of") or "?")}{close_myr_suffix})</div>'
            )
            q_as_of_myt = (
                _myt_timestamp(quote.get("as_of_utc"))
                if quote.get("as_of_utc")
                else esc(quote.get("as_of_display") or quote.get("as_of") or "recent")
            )
            q_src = esc(quote.get("source") or "public quote feed")
            quote_meta_html = (
                f'<div class="stock-quote-meta">Delayed quote as of {q_as_of_myt} · {q_src}</div>'
            )
        else:
            price_text = close_price_text
            myr_price_html = ""
            if currency_reference.get("available"):
                try:
                    myr_price = float(item.get("close_myr_indicative"))
                    if math.isfinite(myr_price) and myr_price > 0:
                        myr_price_html = (
                            f'<div class="stock-myr">≈ <b>RM {myr_price:,.2f}</b> '
                            "<small>indicative</small></div>"
                        )
                except (TypeError, ValueError):
                    pass
        try:
            score_text = f"{float(item.get('rank_score')):+.2f}"
        except (TypeError, ValueError):
            score_text = "—"
        quote_age = max(0, int(item.get("quote_age_days") or 0))
        quote_age_unit = "day" if quote_age == 1 else "days"
        reasons = "".join(f"<li>{esc(reason)}</li>" for reason in item.get("reasons") or [])
        symbol = str(item.get("symbol") or "").upper()
        bars = [row for row in item.get("recent_bars") or []
                if isinstance(row, (list, tuple)) and len(row) >= 2]
        spark_values = [row[1] for row in bars
                        if isinstance(row[1], (int, float)) and math.isfinite(row[1])]
        ret7 = item.get("ret7_pct")
        try:
            ret7_num = float(ret7)
        except (TypeError, ValueError):
            ret7_num = None
        spark_up = None if ret7_num in (None, 0) else ret7_num > 0
        spark_html = (
            f'<div class="stock-spark">{sparkline(spark_values, width=280, height=44, up=spark_up)}</div>'
            if len(spark_values) >= 2 else "")
        week_range = ""
        try:
            low, high = float(item.get("week_low")), float(item.get("week_high"))
            if math.isfinite(low) and math.isfinite(high):
                week_range = f"7-day range ${low:,.2f}–${high:,.2f} · "
        except (TypeError, ValueError):
            week_range = ""
        hits = news_items.get(symbol) or []
        if hits:
            rows_html = []
            for hit in hits[:3]:
                title = esc(hit.get("title") or "")
                link = _safe_link(hit.get("link"))
                headline = (f'<a href="{esc(link)}" target="_blank" '
                            f'rel="noopener noreferrer">{title}</a>' if link else title)
                meta = esc(hit.get("publisher") or "unknown publisher")
                age = _news_age(hit.get("published_utc"), now)
                if age:
                    meta += f" · {age}"
                rows_html.append(f"<li>{headline}<small>{meta}</small></li>")
            news_html = ('<div class="stock-news"><div class="news-head">Recent headlines</div>'
                         f'<ul>{"".join(rows_html)}</ul></div>')
        elif news_active:
            detail = str(news_errors.get(symbol) or "")[:180]
            suffix = f" Feed detail: {esc(detail)}" if detail else ""
            news_html = ('<div class="stock-news"><div class="news-head">Recent headlines</div>'
                         f'<div class="news-empty">No headline inside the last {news_days} '
                         f'days matched this ticker.{suffix}</div></div>')
        else:
            news_html = ""
        cards.append(f"""<article class="stock-card">
  <div class="stock-head">
    <div><div class="stock-rank">Rank #{rank}</div>
      <div class="stock-symbol">{esc(item.get("symbol") or "?")}</div>
      <div class="stock-name">{esc(item.get("name") or "")}</div>
    </div>
    <span class="risk-badge risk-{risk_class}">{esc(risk)} risk</span>
  </div>
  <div class="stock-head"><div><div class="stock-price">{price_text}</div>{move_alert_html}{intraday_html}{extended_html}{myr_price_html}{close_anchor_html}</div>
    <div class="stock-name">{esc(item.get("sector") or "")}</div>
  </div>
  {spark_html}
  <div class="stock-stats">
    <div class="stock-stat"><small>1 day</small><b>{pct(item.get("ret1_pct"))}</b></div>
    <div class="stock-stat"><small>7 days</small><b>{pct(item.get("ret7_pct"))}</b></div>
    <div class="stock-stat"><small>20 sessions</small><b>{pct(item.get("ret20_pct"))}</b></div>
    <div class="stock-stat"><small>60 sessions</small><b>{pct(item.get("ret60_pct"))}</b></div>
    <div class="stock-stat"><small>20d volatility</small><b>{fmt_num(item.get("vol20_annual_pct"), 1)}%</b></div>
    <div class="stock-stat"><small>60d drawdown</small><b>{fmt_num(item.get("drawdown60_pct"), 1)}%</b></div>
    <div class="stock-stat"><small>20d $ volume</small><b>{adv_text}</b></div>
  </div>
  <ul class="stock-reasons">{reasons}</ul>
  {news_html}
  {quote_meta_html}
  <div class="stock-meta">{week_range}relative rank score {score_text} · U.S. daily-bar date {esc(item.get("as_of") or "?")} (Eastern Time) ·
    {esc(item.get("source") or "unknown source")} · quote age {quote_age} calendar {quote_age_unit}</div>
</article>""")

    cards_html = ("<div class='stock-grid'>" + "".join(cards) + "</div>") if cards else (
        '<div class="section-empty">No stock picks are being shown. '
        'This can mean the feeds are warming, quotes are stale, or no ticker passed the filters.</div>')
    week_html = _stock_week_html(screen.get("week"))
    fetch_error = screen.get("fetch_error") or screen.get("refresh_error")
    error_label = "Refresh issue / using last-good data" if screen.get("refresh_error") else "Data-source detail"
    error_html = (f'<p class="note">{error_label}: {esc(fetch_error)}</p>'
                  if fetch_error else "")

    diagnostics = []
    if screen.get("refresh_error"):
        diagnostics.append(f"Last refresh failed: {str(screen.get('refresh_error'))[:240]}")
    elif status in ("unavailable", "stale") and screen.get("fetch_error"):
        diagnostics.append(f"History fetch detail: {str(screen.get('fetch_error'))[:240]}")
    if quotes.get("refresh_error"):
        diagnostics.append(f"Quote refresh failed (using cached quotes): {str(quotes.get('refresh_error'))[:240]}")
    history_errors = screen.get("history_errors") or {}
    if isinstance(history_errors, dict):
        history_error_count = int(history_errors.get("count") or 0)
        samples = history_errors.get("samples") or {}
        if history_error_count:
            sample_text = "; ".join(
                f"{symbol}: {detail}" for symbol, detail in list(samples.items())[:4]
            ) if isinstance(samples, dict) else ""
            suffix = f" Sample: {sample_text}" if sample_text else ""
            omitted = max(0, history_error_count - len(samples)) if isinstance(samples, dict) else history_error_count
            if omitted:
                suffix += f" (+{omitted} more not shown)"
            diagnostics.append(
                f"{history_error_count} ticker(s) lacked usable history after the provider cascade.{suffix}"
            )
    provider_issues = list(screen.get("provider_issues") or []) + list(quotes.get("provider_issues") or [])
    seen_prov = set()
    for issue in provider_issues:
        name = str(issue.get("provider") or "stock data provider")
        if name in seen_prov:
            continue
        seen_prov.add(name)
        if len(seen_prov) > 6:
            break
        state = "cooling down" if issue.get("state") == "cooling" else "degraded"
        retry = int(issue.get("retry_in") or 0)
        detail = (str(issue.get("reason") or "").split(" | ")[0])[:120]
        retry_text = f"; retry in about {max(1, round(retry / 60))} min" if retry > 0 else ""
        reason_text = f" — {detail}" if detail else ""
        diagnostics.append(f"{name}: {state}{retry_text}{reason_text}")
    diagnostics_html = (
        '<div class="stock-diagnostics"><b>Data notes:</b> '
        + "<br>".join(esc(line) for line in diagnostics)
        + "</div>"
    ) if diagnostics else ""
    exclusions = screen.get("exclusions") or {}
    excluded_html = " · ".join(
        f"{esc(key.replace('_', ' '))}: {int(value)}"
        for key, value in exclusions.items() if value
    ) or "none"


    body = f"""<header>
  <h1>ECON<span>.</span>world</h1>
  <span class="updated">Page time · {_dual_market_time(now)}</span>
  {banner}
</header>
{tabs("stocks")}
<section class="stock-intro">
  <h2>Short-term stock watchlist <span class="src">· U.S.-listed · every passer, up to {display_cap} names</span></h2>
  <p>Daily closing-price screen of a configured ticker universe. It looks for recent positive momentum and liquidity, then labels recent realized volatility/drawdown risk. Every ticker that clears all filters is listed, ranked by relative score. This is not a forecast, trade signal, or order recommendation.</p>
  <p>Each card overlays a ~15-minute-delayed quote (refreshed every 5 minutes), the last seven calendar days of price movement, and recent third-party headlines. A +{alert_threshold}% or greater intraday move versus the previous close is highlighted as a sharp rise; it is an observed, delayed move, not a forecast. These overlays are context for your own research: none are scored, and none change which tickers pass or how they rank.</p>
  <p><b>Want a concrete plan instead of a watchlist?</b> The <a href="/pick">Pick tab</a> ranks these same names for buyability and turns the top one into a buy zone, a hard stop, two sell targets and a Malaysian-time window.</p>
  <p class="stock-verification">This editable universe is not checked against Moomoo Malaysia’s live symbol availability or order eligibility. Verify each ticker in the app before relying on it; fractional-share eligibility is limited to selected U.S. securities and the list can change. See <a href="https://www.moomoo.com/my/support/topic9_193" target="_blank" rel="noopener noreferrer">Moomoo Malaysia’s fractional-share guide</a>.</p>
</section>
<div class="stock-status {state_class}">{cached_badge}<b>{message}</b><br>
  {esc(coverage)} · latest daily-bar date {data_date} (U.S. market session date, Eastern Time) · source(s): {data_source} ·
  screen generated {generated_screen}
  {diagnostics_html}
</div>
{cadence_html}
{quotes_note}
{telegram_note}
{news_note}
{currency_note}
{week_html}
{cards_html}
<details class="stock-method">
  <summary>How the screen and risk labels work</summary>
  <ul>
    <li>Price filter: ${fmt_num((screen.get("filters") or {}).get("price_min"), 2)} to under ${fmt_num((screen.get("filters") or {}).get("price_max_exclusive"), 2)}. The $5 floor excludes penny stocks; a low share price does not mean a company is cheap.</li>
    <li>History: at least {int((screen.get("filters") or {}).get("minimum_sessions", 61))} daily sessions are required for usable 60-session analysis.</li>
    <li>Freshness: the latest daily close must be no more than {int((screen.get("filters") or {}).get("max_quote_age_days", 5))} calendar days old.</li>
    <li>Liquidity: at least ${fmt_num((screen.get("filters") or {}).get("min_avg_dollar_volume", 5_000_000) / 1_000_000, 1)}M average daily dollar volume over the last 20 sessions.</li>
    <li>Trend screen: positive 20-session return and latest close above its 20-day average. {esc(screen.get("method") or "The relative score is not a probability or expected return.")}</li>
    <li>Risk buckets: {esc(screen.get("risk_method") or "Not available.")}</li>
    <li>Display: every passing ticker is shown, ranked highest score first, up to {display_cap} names. Ranking is relative within this universe, so a longer list is a wider watchlist, not a stronger signal.</li>
    <li>Delayed quotes (~15 min): key-less public quote cascade (Sina Finance → Nasdaq → Tencent → Yahoo) re-checked every 5 minutes for the displayed picks only. Quotes show intraday move, day range, U.S. session status, and indicative MYR conversion without re-screening or re-ranking the universe intraday.</li>
    <li>7-day movement: the change from the last close at or before seven calendar days before the latest bar (about five U.S. trading sessions) to the latest close. The strip above the cards averages that window across the displayed names; it is a description of past closes, not a forecast.</li>
    <li>Headlines: one key-less RSS search per displayed ticker (Google News → Bing News → Yahoo Finance headline feed), newest first, keeping only unduplicated items published inside the last {news_days} days whose title mentions the ticker or company. Headlines are third-party context, are not verified, and never change which tickers pass or how they rank. A ticker with no matching article says so.</li>
    <li>Excluded counts: {excluded_html}. Universe size: {universe_size} tickers.</li>
  </ul>
  <p>{esc(screen.get("limitations") or "Technical data only; verify the quote and research the company before investing.")}</p>
  {error_html}
</details>
<footer>Screen and ranking use settled daily closes; overlaid quotes are ~15-minute delayed public feeds, not real-time NBBO execution prices. Headlines are third-party RSS links that may be delayed, syndicated or inaccurate; they are not verified and are not part of the screen. Short-term stock investing can lose money quickly. Check current price, bid/ask spread, upcoming earnings/news, company filings, and your broker’s execution details before acting. The screen does not personalize risk or guarantee performance.</footer>
"""
    return (PAGE.replace("__STYLE__", STYLE)
                .replace("__REFRESH__", str(max(60, int(refresh))))
                .replace("__BODY__", body))


# ---------------------------------------------------------------------------
# Pick tab — "what would I buy, at what price, when, and where do I sell?"
# ---------------------------------------------------------------------------

def _usd(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    return f"${number:,.2f}"


def _rm(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return f"RM {number:,.2f}"


def _usd_rm(usd_value, myr_value):
    """'$44.79 · ≈ RM 188.57' — the RM half is dropped when FX is missing."""
    text = _usd(usd_value)
    rm = _rm(myr_value)
    return f"{text} <small>≈ {rm}</small>" if rm else text


def _pfx(value, dec=1):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    return f"{number:+.{dec}f}%"


def _hold_text(row):
    """"5–12 sessions", or "—" when the plan has no hold estimate."""
    sessions = (row.get("hold") or {}).get("sessions") or []
    if len(sessions) < 2:
        return "—"
    low, high = sessions[0], sessions[-1]
    return f"{low}–{high}" if low != high else str(low)


def _plan_row(label, price, myr, sub_html="", css=""):
    return (f'<div class="pick-level {css}">'
            f'<div class="pick-level-label">{esc(label)}</div>'
            f'<div class="pick-level-price">{_usd_rm(price, myr)}</div>'
            f'<div class="pick-level-sub">{sub_html}</div></div>')


def _pick_accuracy_html(view, *, demo=False):
    """Accuracy section: walk-forward backtest, live ledger, confidence gate.

    Every number is an out-of-sample estimate with its sample size and
    interval — never a bare score. Missing evidence renders as "testing",
    not as zero.
    """
    view = view or {}
    confidence = view.get("confidence") or {}
    backtest = view.get("backtest") or {}
    ledger = view.get("ledger_summary") or {}
    regime = view.get("regime") or {}
    oos = (backtest.get("oos") or {}) if isinstance(backtest, dict) else {}
    if not confidence and not backtest and not ledger:
        return ('<section class="pick-table-wrap"><h2>Accuracy — backtest &amp; live testing '
                '<span class="src">· walk-forward, out-of-sample, net of costs</span></h2>'
                '<p class="pick-small">No backtest or ledger evidence yet — the daily '
                'backtest runs in the background and live picks accumulate one per '
                'U.S. session. Until then this tab stays in <b>testing</b>: the plan '
                'is shown, but the rule has not earned a buy.</p></section>')
    demo_tag = ' <span class="badge demo">DEMO — synthetic history, not evidence</span>' if demo else ""
    conf_score = confidence.get("score")
    conf_label = esc(confidence.get("label") or "testing")
    conf_text = f"{fmt_num(conf_score, 0)}/100 · {conf_label}" if conf_score is not None else "testing"
    reasons = "".join(f"<li>{esc(r)}</li>" for r in (confidence.get("reasons") or []))
    # Backtest stats.
    bt_n = oos.get("n") or 0
    hit = oos.get("hit_rate")
    hit_ci = oos.get("hit_ci") or (None, None)
    hit_text = (f"{hit * 100:.0f}% ({hit_ci[0] * 100:.0f}–{hit_ci[1] * 100:.0f}%, N={bt_n})"
                if hit is not None and hit_ci[0] is not None else "—")
    exp = oos.get("expectancy_pct")
    exp_text = f"{exp:+.2f}%/trade" if exp is not None else "—"
    sharpe = oos.get("sharpe")
    sharpe_text = f"{sharpe:+.2f}" if sharpe is not None else "—"
    dsr = backtest.get("deflated_sharpe") if isinstance(backtest, dict) else None
    dsr_text = f"{dsr:.2f}" if dsr is not None else "—"
    bench = (backtest.get("benchmark") or {}) if isinstance(backtest, dict) else {}
    excess = bench.get("mean_excess_pct")
    excess_text = f"{excess:+.2f}%/trade" if excess is not None else "—"
    folds = backtest.get("folds") or [] if isinstance(backtest, dict) else []
    def _fold_row(f):
        f_hit = f.get("hit_rate")
        f_exp = f.get("expectancy_pct")
        hit_s = f"{f_hit * 100:.0f}%" if f_hit is not None else "—"
        exp_s = f"{f_exp:+.2f}%" if f_exp is not None else "—"
        return (f"<tr><td>{esc(f.get('fold'))}</td><td>{esc(f.get('chosen') or '')}</td>"
                f"<td>{esc(f.get('n') or 0)}</td><td>{esc(hit_s)}</td><td>{esc(exp_s)}</td></tr>")

    fold_rows = "".join(_fold_row(f) for f in folds)
    fold_table = (f'<div class="pick-table-scroll"><table class="pick-table">'
                  f'<thead><tr><th>Fold</th><th>Weights</th><th>N</th><th>Hit %</th><th>Expectancy %</th></tr></thead>'
                  f'<tbody>{fold_rows}</tbody></table></div>') if folds else ""
    # Ledger stats.
    led_n = ledger.get("n_matured") or 0
    led_pending = ledger.get("n_pending") or 0
    led_hit = ledger.get("hit_rate")
    led_ci = ledger.get("hit_ci") or (None, None)
    led_text = (f"{led_hit * 100:.0f}% ({led_ci[0] * 100:.0f}–{led_ci[1] * 100:.0f}%, N={led_n})"
                if led_hit is not None and led_ci[0] is not None else "—")
    led_exp = ledger.get("expectancy_pct")
    led_exp_text = f"{led_exp:+.2f}%/pick" if led_exp is not None else "—"
    min_n = confidence.get("min_n") or 30
    required = confidence.get("required_ledger_n")
    progress = f"{led_n}/{min_n} matured" + (f" · {required} more needed" if required else "")
    breadth = regime.get("breadth")
    breadth_text = f"{breadth:.0%} above 20-day average" if breadth is not None else "unknown"
    regime_text = esc(regime.get("label") or "")
    return f"""<section class="pick-table-wrap">
  <h2>Accuracy — backtest &amp; live testing <span class="src">· walk-forward, out-of-sample, net of costs{demo_tag}</span></h2>
  <div class="pick-plan">
    <div class="pick-level buy"><div class="pick-level-label">Confidence</div><div class="pick-level-price">{esc(conf_text)}</div><div class="pick-level-sub">{esc(confidence.get('buy_allowed') and 'validated — buy allowed' or 'testing — wait for evidence')}</div></div>
    <div class="pick-level"><div class="pick-level-label">Backtest hit rate (OOS)</div><div class="pick-level-price">{esc(hit_text)}</div><div class="pick-level-sub">expectancy {esc(exp_text)} · Sharpe {esc(sharpe_text)} · deflated {esc(dsr_text)}</div></div>
    <div class="pick-level"><div class="pick-level-label">Excess vs equal-weight</div><div class="pick-level-price">{esc(excess_text)}</div><div class="pick-level-sub">same dates, same costs</div></div>
    <div class="pick-level"><div class="pick-level-label">Live ledger</div><div class="pick-level-price">{esc(led_text)}</div><div class="pick-level-sub">expectancy {esc(led_exp_text)} · {esc(progress)} · {led_pending} pending</div></div>
    <div class="pick-level"><div class="pick-level-label">Regime</div><div class="pick-level-price">{esc(breadth_text)}</div><div class="pick-level-sub">{regime_text}</div></div>
  </div>
  <ul class="pick-list">{reasons}</ul>
  {fold_table}
  <p class="pick-small">Backtest: entry at the next session's close, stop-first simulation on daily closes, net of the assumed round-trip cost. Weights tuned on prior folds only (purge/embargo = horizon) and shrunk toward equal weights; the deflated Sharpe penalises the {esc(backtest.get('n_trials') or '—')} variants tried. Intervals are Wilson (hit rate) and block-bootstrap (mean). Past performance is not a forecast.</p>
</section>"""


def build_pick_page(view, *, demo=False, generated_at=None, refresh=300,
                    title="Pick — what to buy, when, and where to sell"):
    """Render the Pick tab from ``pick.build_pick_view``.

    The page answers four questions in order — which name, at what price, when
    in Malaysian time, and where to sell — then shows its own rules, the cost
    assumption and the runner-up plans so the choice stays the reader's.
    """
    now = generated_at or datetime.now(timezone.utc).astimezone()
    view = view or {}
    banner = ('<span class="badge demo">DEMO MODE — synthetic prices; '
              'never trade from this page</span>' if demo else "")
    session = view.get("session") or {}
    top = view.get("top") or None
    picks = list(view.get("picks") or [])
    currency = view.get("currency_reference") or {}
    status = str(view.get("status") or "waiting")

    # --- honesty banners ----------------------------------------------------
    caveats = []
    if view.get("served_from_cache"):
        caveats.append(f"Sources are blocked; this plan uses the last good "
                       f"screen from {esc(view.get('data_date') or 'an earlier date')}.")
    if view.get("refresh_error"):
        caveats.append(f"Last refresh failed: {esc(str(view.get('refresh_error'))[:180])}")
    if status in ("stale", "cached"):
        caveats.append("The daily closes behind this plan are older than the "
                       "freshness gate, so treat the prices as reference only.")
    caveat_html = ("".join(f'<div class="pick-alert">{text}</div>' for text in caveats))

    # --- hero: the pick, the price, the time --------------------------------
    disabled = status == "disabled"
    if not top:
        if disabled:
            opening = ("The Pick tab is switched off "
                       f"({esc(view.get('message') or 'ECON_PICK=0')}). The Stocks "
                       "tab is unaffected.")
        else:
            opening = ('No plan yet. The Pick tab reuses the Stocks screen, so it '
                       'needs at least one ticker with a fresh daily close and '
                       'enough history to measure volatility. '
                       + esc(view.get("message")
                             or "Waiting for the first stock refresh.")
                       + (f" {int(view.get('skipped_count') or 0)} candidate(s) had "
                          "no usable close or volatility."
                          if view.get("skipped_count") else ""))
        hero = f'<div class="section-empty">{opening}</div>'
    else:
        levels = top.get("levels") or {}
        targets = levels.get("targets") or []
        flags = top.get("flags") or []
        parts = top.get("score_parts") or {}
        quote_price = top.get("quote_price")
        chart = plan_chart(
            [b for b in (top.get("recent_bars") or []) if isinstance(b, (list, tuple))],
            {"buy_zone_low": levels.get("buy_zone_low"),
             "buy_zone_high": levels.get("buy_zone_high"),
             "stop": levels.get("stop"),
             "targets": [{"price": target.get("price"), "label": f"TP{index}"}
                         for index, target in enumerate(targets, 1)]})

        def part_bar(key, label):
            value = parts.get(key)
            try:
                pct = max(0.0, min(100.0, float(value)))
            except (TypeError, ValueError):
                return ""
            return (f'<div class="pick-part"><span>{esc(label)}</span>'
                    f'<div class="pick-part-track"><i style="width:{pct:.0f}%"></i></div>'
                    f'<b>{pct:.0f}</b></div>')

        score_html = "".join(part_bar(key, label) for key, label in (
            ("trend", "Trend"), ("entry", "Buyable now"), ("calm", "Calm"),
            ("drawdown", "Shallow drawdown"), ("liquidity", "Liquidity")))
        ens_parts = top.get("ensemble_parts") or {}

        def ens_bar(key, label):
            value = ens_parts.get(key)
            try:
                pct = max(0.0, min(100.0, float(value)))
            except (TypeError, ValueError):
                return ""
            return (f'<div class="pick-part"><span>{esc(label)}</span>'
                    f'<div class="pick-part-track"><i style="width:{pct:.0f}%"></i></div>'
                    f'<b>{pct:.0f}</b></div>')

        ens_html = "".join(ens_bar(key, label) for key, label in (
            ("trend", "Ensemble · Trend"),
            ("mean_reversion", "Ensemble · Pullback"),
            ("risk_adjusted", "Ensemble · Risk-adj"),
            ("volume_breakout", "Ensemble · Volume"),
            ("calm", "Ensemble · Calm/liq")))
        if ens_html:
            score_html = f'<div class="pick-parts-group">{ens_html}</div><div class="pick-parts-group">{score_html}</div>'

        if not quote_price:
            quote_line = ("No delayed quote yet — these are the last settled "
                          "daily closes.")
        else:
            quote_rm = _rm(top.get("quote_price_myr"))
            quote_line = (f"Latest delayed quote{f' · ≈ {quote_rm}' if quote_rm else ''}"
                          f" · screen close {_usd(top.get('close'))}")

        target_rows = "".join(
            _plan_row(target.get("label") or "Take-profit",
                      target.get("price"), target.get("price_myr"),
                      f'{_pfx(target.get("move_pct"), 2)} gross · '
                      f'{_pfx(target.get("net_move_pct"), 2)} after ≈cost · '
                      f'{target.get("r_multiple")}× risk · '
                      f'{esc(target.get("note") or "")}',
                      css="target")
            for target in targets)

        buy_row = _plan_row(
            "Buy zone", levels.get("buy_reference"), levels.get("buy_reference_myr"),
            f'{_usd(levels.get("buy_zone_low"))} – {_usd(levels.get("buy_zone_high"))} '
            f'· reference {_usd(levels.get("buy_reference"))}', css="buy")
        stop_row = _plan_row(
            "Hard stop", levels.get("stop"), levels.get("stop_myr"),
            f'{_pfx(levels.get("stop_pct_from_entry"), 2)} from the reference · '
            f'sell if it closes below', css="stop")
        chase_row = _plan_row(
            "Do not chase above", levels.get("chase_above"),
            levels.get("chase_above_myr"),
            "paying more makes the stop too tight", css="muted")
        invalid_row = _plan_row(
            "Setup invalid below", levels.get("invalidate_below"),
            levels.get("invalidate_below_myr"),
            "walk away and let the screen refresh", css="muted")

        flags_html = ("".join(f"<li>{esc(flag)}</li>" for flag in flags)
                      if flags else "<li>No extra caveats from the screen.</li>")
        why_html = "".join(f"<li>{esc(line)}</li>" for line in top.get("why") or [])
        hold = top.get("hold") or {}

        alternative_html = ""
        if top.get("alternative_symbol"):
            alternative_html = (
                '<div class="pick-alt">If you want something buyable today, the next '
                f'best is <b>{esc(top.get("alternative_symbol"))}</b> '
                f'({esc(top.get("alternative_name"))}) — buy ≈ '
                f'{_usd(top.get("alternative_buy"))}, stop '
                f'{_usd(top.get("alternative_stop"))}, first target '
                f'{_usd(top.get("alternative_target"))}; '
                f'{esc(top.get("alternative_tag"))}. Full numbers in the table below.</div>')

        ens_sub = (f" · ensemble {esc(fmt_num(top.get('ensemble_score'), 1))}/100"
                   if top.get("ensemble_score") is not None else "")
        size_sub = (f" · size hint {esc(fmt_num(top.get('position_hint_pct'), 1))}%"
                    if top.get("position_hint_pct") is not None else "")
        hero = f"""
<section class="pick-hero">
  <div class="pick-hero-head">
    <div>
      <div class="pick-kicker">Best candidate in today's screen</div>
      <h2 class="pick-symbol">{esc(top.get("symbol"))} <span>{esc(top.get("name"))}</span></h2>
      <div class="pick-sub">{esc(top.get("sector"))}{ens_sub} · legacy score {esc(fmt_num(top.get("pick_score"), 1))}/100{size_sub}
        · {esc(top.get("risk"))} risk · daily bars to {esc(top.get("as_of") or "?")}</div>
    </div>
    <div class="pick-quote">
      <div class="pick-quote-price">{_usd(quote_price or top.get("close"))}</div>
      <div class="pick-quote-sub">{quote_line}</div>
    </div>
  </div>
  <div class="pick-verdict">{esc(top.get("verdict") or "")}</div>
  {alternative_html}
  {chart}
  <div class="pick-plan">
    {buy_row}
    {target_rows}
    {stop_row}
    {chase_row}
    {invalid_row}
  </div>
  <div class="pick-grid2">
    <div class="pick-box">
      <h4>When to buy — Malaysian time</h4>
      <div class="pick-when">{esc(session.get("entry_window") or "—")}</div>
      <p>{esc(session.get("timing") or "")}</p>
      <p class="pick-small">U.S. session: {esc(session.get("session_window_myt") or "—")}
        ({esc(session.get("entry_window_et") or "—")}) ·
        preferred date: {esc(session.get("entry_date_local_label") or "next weekday")} ·
        avoid {esc(session.get("avoid_window_myt") or "—")}</p>
    </div>
    <div class="pick-box">
      <h4>How long to hold</h4>
      <div class="pick-when">{esc("–".join(str(n) for n in (hold.get("sessions") or []) ) or "—")} sessions</div>
      <p>{esc(hold.get("text") or "")}</p>
      <p class="pick-small">Sell plan: take-profit 1 near {_pfx((targets[0] or {}).get("move_pct") if targets else None, 2)},
        take-profit 2 near {_pfx((targets[1] or {}).get("move_pct") if len(targets) > 1 else None, 2)},
        or exit on a daily close below {_usd(levels.get("stop"))}.</p>
    </div>
  </div>
  <div class="pick-grid2">
    <div class="pick-box">
      <h4>Why this one</h4>
      <ul class="pick-list">{why_html}</ul>
      <div class="pick-parts">{score_html}</div>
    </div>
    <div class="pick-box">
      <h4>What could go wrong</h4>
      <ul class="pick-list">{flags_html}</ul>
    </div>
  </div>
</section>"""

    # --- runner-up table ----------------------------------------------------
    def rank_row(index, row):
        row_levels = row.get("levels") or {}
        row_targets = row_levels.get("targets") or []
        t1 = row_targets[0] if row_targets else {}
        return f"""<tr>
  <td class="pick-rank">{index}</td>
  <td><b>{esc(row.get("symbol"))}</b><div class="pick-small">{esc(row.get("name"))}</div></td>
  <td>{esc(fmt_num(row.get("ensemble_score"), 1))} <span class="pick-small">({esc(fmt_num(row.get("pick_score"), 1))})</span></td>
  <td>{_usd_rm(row_levels.get("buy_reference"), row_levels.get("buy_reference_myr"))}</td>
  <td>{_usd( row_levels.get("stop"))} <span class="pick-small">({_pfx(row_levels.get("stop_pct_from_entry"), 1)})</span></td>
  <td>{_usd(t1.get("price"))} <span class="pick-small">({_pfx(t1.get("move_pct"), 1)})</span></td>
  <td>{esc(fmt_num(row_levels.get("risk_reward"), 2))}:1</td>
  <td>{esc(_pfx(row.get("ret20_pct"), 1))}</td>
  <td>{esc(row.get("risk"))}</td>
  <td>{esc(_hold_text(row))}</td>
</tr>"""

    # --- accuracy: backtest + live testing + confidence --------------------
    accuracy_html = _pick_accuracy_html(view, demo=demo)

    table_rows = "".join(rank_row(i, row) for i, row in enumerate(picks, 1))
    table_html = (f"""<section class="pick-table-wrap">
  <h2>Full selection, ranked <span class="src">· same daily bars as the Stocks tab · buy price = midpoint of the buy zone</span></h2>
  <div class="pick-table-scroll">
  <table class="pick-table">
    <thead><tr><th>#</th><th>Ticker</th><th>Ensemble (legacy)</th><th>Buy ≈</th><th>Stop</th>
      <th>Target 1</th><th>Reward:risk</th><th>20-session</th><th>Risk</th><th>Hold</th></tr></thead>
    <tbody>{table_rows}</tbody>
  </table>
  </div>
  <p class="pick-small">Ensemble scores use fixed bounds (comparable across
  days); legacy scores in parentheses are min-max normalised inside this list
  only. A name can rank first and still be a "testing" or "do not buy now" —
  the verdict above says which.</p>
</section>""" if picks else "")

    # --- cost + FX note -----------------------------------------------------
    fx_ok = currency.get("available")
    cost_pct = view.get("cost_pct")
    cost_html = (
        f'<p class="pick-note">Net percentages subtract an estimated '
        f'{esc(fmt_num(cost_pct, 2))}% round-trip friction (commission + spread + '
        f'FX conversion). That is an assumption, not a quote — confirm the real '
        f'fees on <a href="https://www.moomoo.com/my/support/topic9_136" '
        f'target="_blank" rel="noopener noreferrer">Moomoo Malaysia’s fee '
        f'schedule</a>. Market orders can fill away from every price here.</p>')
    if fx_ok:
        fx_html = (
            f'<p class="pick-note">RM figures are indicative share-price '
            f'conversions at USD/MYR {esc(fmt_num(currency.get("rate"), 4))} '
            f'({esc(currency.get("source") or "ECB")} reference, '
            f'{esc(currency.get("rate_date") or "date unknown")}). They exclude '
            f'spread, stamp duty and FX conversion charges, and are not '
            f'executable prices.</p>')
    else:
        fx_html = (f'<p class="pick-note">RM figures are omitted: '
                   f'{esc(currency.get("reason") or "no fresh USD/MYR reference")}</p>')

    method = view.get("method") or ""
    level_method = view.get("level_method") or ""
    limitations = view.get("limitations") or ""
    weights = view.get("weights") or {}
    weight_text = ", ".join(f"{esc(key)} {esc(fmt_num(value, 2))}"
                            for key, value in weights.items())
    ens_weights = view.get("ensemble_weights") or []
    ens_names = ("trend", "mean_reversion", "risk_adjusted", "volume_breakout", "calm")
    ens_weight_text = (
        ", ".join(f"{esc(name)} {esc(fmt_num(val, 2))}"
                  for name, val in zip(ens_names, ens_weights))
        if ens_weights else "equal (0.20 each)")

    rules_html = "".join(f"<li>{esc(rule)}</li>"
                         for rule in (session.get("rules") or []))

    session_bar = "" if disabled else f"""
<div class="pick-session-bar">
  <div><span>Now</span><b>{esc(session.get("runtime_myt") or "—")}</b></div>
  <div><span>Next buy window</span><b>{esc(session.get("entry_window") or "—")}</b></div>
  <div><span>U.S. session</span><b>{esc(session.get("session_window_myt") or "—")}</b></div>
  <div><span>U.S. clock state</span><b>{esc((session.get("state") or "unknown").replace("_", " "))}</b></div>
</div>"""

    body = f"""<header>
  <h1>ECON<span>.</span>world</h1>
  <span class="updated">Pick · page time · {_dual_market_time(now)}</span>
  {banner}
</header>
{tabs("pick")}
<div class="pick-intro">
  <p><b>What to buy, at what price, when in Malaysian time, and where to sell.</b>
  This tab reuses the Stocks screen's daily closes and delayed quotes — it does
  not fetch anything new. It ranks the same names for <i>buyability</i>, then
  turns the top one into a concrete plan: a buy zone, a hard stop, two sell
  targets, a holding estimate and a Malaysian clock for the U.S. session.</p>
  <p>Every price is a rule computed from that stock's own recent volatility, not
  a prediction. The plan is arithmetic you can check against the formulas below.</p>
</div>
{caveat_html}
{session_bar}
{hero}
{accuracy_html}
{table_html}
<details class="stock-method" open>
  <summary>How these numbers are calculated (and what they are not)</summary>
  <ul>
    <li><b>Selection:</b> {esc(method)}</li>
    <li><b>Ensemble weights used today:</b> {ens_weight_text}.</li>
    <li><b>Legacy weights used today:</b> {weight_text}.</li>
    <li><b>Buy zone, stop and targets:</b> {esc(level_method)}</li>
    <li><b>Timing:</b><ul>{rules_html}</ul></li>
    <li><b>Costs:</b> net figures subtract an assumed {esc(fmt_num(cost_pct, 2))}% round trip.</li>
  </ul>
  <p>{esc(limitations)}</p>
</details>
{cost_html}
{fx_html}
<footer>This is a rule-based plan generated from free daily closes and
~15-minute-delayed public quotes. It is not investment advice, not a
personalised recommendation, and not a guarantee. Prices gap; a stop is not a
floor. Verify the live quote, the spread, upcoming earnings and your own
position size before placing any order. Short-term trading can lose money
quickly.</footer>
"""
    page_html = PAGE.replace("__STYLE__", STYLE)
    page_html = page_html.replace("__REFRESH__", str(max(60, int(refresh))))
    page_html = page_html.replace("__BODY__", body)
    page_html = page_html.replace("<title>econ — world at a glance</title>",
                                 f"<title>{esc(title)}</title>")
    return page_html

def _fmt_dd_pct(val, *, above_pct=0.0):
    if val is None:
        return "<b>—</b>"
    try:
        vf = float(val)
    except (TypeError, ValueError):
        return "<b>—</b>"
    if not math.isfinite(vf):
        return "<b>—</b>"
    if above_pct and above_pct > 0.005:
        return f'<b class="stock-pct up">{vf:.2f}%</b>'
    cls = "down" if vf < -0.005 else "flat"
    return f'<b class="stock-pct {cls}">{vf:.2f}%</b>'


def build_drawdown_page(view, *, demo=False, generated_at=None, refresh=300):
    now = generated_at or datetime.now(timezone.utc).astimezone()
    banner = '<span class="badge demo">DEMO MODE — sample data</span>' if demo else ""

    quotes = view.get("quotes") if isinstance(view.get("quotes"), dict) else {}
    q_status = str(quotes.get("status") or "")
    q_interval_min = max(1, int(round(int(quotes.get("refresh_interval_seconds") or 300) / 60)))
    q_next = quotes.get("next_check_in_seconds")
    q_next_txt = (f", next in ~{max(1, int(round(q_next / 60)))} min"
                  if isinstance(q_next, (int, float)) and q_next > 0 else "")
    quotes_note = ""
    if quotes:
        if q_status == "disabled":
            quotes_note = (
                f'<p class="stock-currency-note">'
                f'{esc(quotes.get("message") or "Live index quotes are disabled.")}</p>'
            )
        elif q_status == "waiting":
            quotes_note = (
                f'<p class="stock-currency-note">Index quotes (~15m): '
                f'{esc(quotes.get("message") or "Waiting for quote refresh.")} '
                f'Checked every {q_interval_min} min.</p>'
            )
        elif q_status in ("unavailable", "stale"):
            quotes_note = (
                f'<p class="stock-currency-note">Index quotes unavailable: '
                f'{esc(quotes.get("message") or "no quote feed answered")} '
                f'Showing settled daily closes.</p>'
            )
        else:
            q_cov = quotes.get("coverage") if isinstance(quotes.get("coverage"), dict) else {}
            q_providers = ", ".join(str(p) for p in (q_cov.get("providers") or []))
            q_fetched = _myt_timestamp(quotes.get("fetched_at_utc"))
            cached_tag = " (serving last-good cached quotes)" if quotes.get("served_from_cache") else ""
            quotes_note = (
                f'<p class="stock-currency-note">Live / ~15m index quotes{esc(cached_tag)}: '
                f'{esc(quotes.get("message") or "")} '
                f'Re-checked every {q_interval_min} min{esc(q_next_txt)} · '
                f'sources: {esc(q_providers or "none")} · fetched {q_fetched}.</p>'
            )

    cards = []
    for item in view.get("items", []):
        name = esc(item.get("name") or "Index")
        if item.get("current") is None:
            cards.append(f'<article class="stock-card"><h3>{name}</h3>'
                         '<p class="note">Awaiting index history. No estimate available.</p></article>')
            continue

        quote = item.get("quote") if isinstance(item.get("quote"), dict) else None
        is_live_quote = bool(item.get("current_is_live_quote") and quote)
        served_cached_q = bool(item.get("quote_served_from_cache"))

        if item.get("status") == "cached":
            status = '<span class="badge cached">CACHED / STALE</span>'
        elif is_live_quote:
            if demo or quote.get("demo"):
                status = '<span class="quote-delay-pill warn">DEMO quote</span>'
            elif served_cached_q:
                status = '<span class="quote-delay-pill warn">cached ~15m quote</span>'
            else:
                delay_m = int(quote.get("delay_minutes") or 15)
                status = f'<span class="quote-delay-pill">~{delay_m}m / live quote</span>'
        else:
            status = '<span class="badge">Daily close</span>'

        intraday_move_html = ""
        close_anchor_html = ""
        quote_meta_line = ""
        if is_live_quote:
            move_bits = []
            try:
                chg_f = float(quote.get("change"))
                pct_f = float(quote.get("change_pct"))
                if math.isfinite(chg_f) and math.isfinite(pct_f):
                    cls = "up" if pct_f > 0 else ("down" if pct_f < 0 else "flat")
                    move_bits.append(
                        f'<span class="stock-pct {cls}">{chg_f:+,.2f} ({pct_f:+.2f}%)</span>'
                    )
            except (TypeError, ValueError):
                pass
            try:
                dl_f = float(quote.get("day_low"))
                dh_f = float(quote.get("day_high"))
                if math.isfinite(dl_f) and math.isfinite(dh_f) and dl_f > 0 and dh_f >= dl_f:
                    move_bits.append(f"Day {fmt_num(dl_f)}–{fmt_num(dh_f)}")
            except (TypeError, ValueError):
                pass
            if move_bits:
                intraday_move_html = f'<div class="stock-intraday">{" · ".join(move_bits)}</div>'

            d_close = item.get("daily_close")
            d_date = item.get("daily_close_date")
            try:
                dc_f = float(d_close) if d_close is not None else None
                cur_f = float(item["current"])
                if dc_f is not None and (abs(cur_f - dc_f) >= 0.01 or d_date != item.get("current_date")):
                    close_anchor_html = (
                        f'<div class="stock-close-anchor">History bar close: '
                        f'{fmt_num(dc_f)} ({esc(d_date or "?")})</div>'
                    )
            except (TypeError, ValueError):
                pass

            q_stamp = (
                _myt_timestamp(quote.get("as_of_utc"))
                if quote.get("as_of_utc")
                else esc(quote.get("as_of_display") or item.get("current_date") or "recent")
            )
            quote_meta_line = f"Quote as of: {q_stamp} ({esc(quote.get('source') or 'public feed')})<br>"

        close_peak = item.get("close_peak") if item.get("close_peak") is not None else item.get("peak")
        close_peak_date = item.get("close_peak_date") or item.get("peak_date")
        close_dd = (item.get("close_drawdown_pct")
                    if item.get("close_drawdown_pct") is not None
                    else item.get("drawdown_pct"))
        above_close = float(item.get("above_close_peak_pct") or 0.0)

        intraday_peak = item.get("intraday_peak")
        intraday_peak_date = item.get("intraday_peak_date")
        intraday_dd = item.get("intraday_drawdown_pct")
        intraday_note = item.get("intraday_peak_note")

        if intraday_peak is not None:
            intra_peak_val = f"<b>{fmt_num(intraday_peak)}</b>"
            intra_peak_sub = esc(intraday_peak_date or intraday_note or "available history")
            intra_dd_val = _fmt_dd_pct(intraday_dd)
            intra_dd_sub = esc(intraday_note or "vs intraday high")
        else:
            intra_peak_val = "<b>—</b>"
            intra_peak_sub = "close-only history feed"
            intra_dd_val = "<b>—</b>"
            intra_dd_sub = "no intraday highs in source"

        close_peak_val = f"<b>{fmt_num(close_peak)}</b>" if close_peak is not None else "<b>—</b>"
        close_peak_sub = esc(close_peak_date or "available history")
        close_dd_val = _fmt_dd_pct(close_dd, above_pct=above_close)
        metric_unit = "USD/oz" if item.get("symbol") == "xauusd" else "pts"
        gold_myr_price = item.get("price_per_gram_myr")
        gold_myr_html = (
            f'<div class="stock-price" style="font-size:1.25rem;margin-top:5px">'
            f'RM {fmt_num(gold_myr_price, 2)} <span class="stock-name">per gram</span></div>'
            f'<div class="stock-close-anchor">Indicative · USD/MYR reference {fmt_num(item.get("myr_rate"), 4)} '
            f'({esc(item.get("myr_rate_date") or "date unknown")})</div>'
            f'<div class="stock-close-anchor">{esc(item.get("price_per_gram_note") or "")}</div>'
            if gold_myr_price is not None else (
                '<div class="stock-close-anchor">MYR/gram unavailable: '
                + esc(item.get("price_per_gram_note") or "fresh USD/MYR reference unavailable")
                + '</div>')
        ) if item.get("symbol") == "xauusd" else ""
        close_dd_sub = (
            f"+{above_close:.2f}% above prior close high"
            if above_close > 0.005
            else "vs highest daily close"
        )

        cards.append(f'''<article class="stock-card">
  <div class="stock-head"><h3>{name}</h3>{status}</div>
  <div>
    <div class="stock-price">{fmt_num(item["current"])} <span class="stock-name">{esc(item.get("unit") or "points")}</span></div>
    {gold_myr_html}{intraday_move_html}{close_anchor_html}
  </div>
  <div class="econ-stats" style="margin-top:10px">
    <div class="econ-stat"><small>Intraday high · {metric_unit}</small>{intra_peak_val}<span>{intra_peak_sub}</span></div>
    <div class="econ-stat"><small>From intraday high</small>{intra_dd_val}<span>{intra_dd_sub}</span></div>
    <div class="econ-stat"><small>Closing high · {metric_unit}</small>{close_peak_val}<span>{close_peak_sub}</span></div>
    <div class="econ-stat"><small>From closing high</small>{close_dd_val}<span>{esc(close_dd_sub)}</span></div>
  </div>
  <p class="stock-meta">{quote_meta_line}Latest session date: {esc(item.get("current_date"))}<br>
  Available history: {esc(item.get("history_start"))} to {esc(item.get("history_end"))}<br>
  History source: {esc(item.get("source"))} · Last history check: {esc(item.get("checked_at_utc") or "unknown")}</p>
</article>''')
    body = f'''<header><h1>ECON<span>.</span>world</h1>
<span class="updated">updated {esc(now.strftime("%Y-%m-%d %H:%M %Z"))}</span>{banner}</header>
{tabs("drawdowns")}
<div class="stock-intro"><h2>Market drawdowns</h2>
<p>Track how far each index and the gold price sit below their <strong>intraday high</strong> (where available) and <strong>highest daily close</strong>. Indexes use live / ~15-min-delayed levels where available; gold uses USD per troy ounce. Drawdown = (latest ÷ high − 1) × 100.</p>
<p>Gold's indicative Malaysian-ringgit price per gram converts the latest USD/oz close using the dashboard's USD/MYR reference rate. It is not a local dealer quote and excludes premiums, spreads and jewellery costs.</p>
<p><strong>Why two columns?</strong> Financial headlines and terminals differ: some quote drawdown from the record intraday print, while others measure from the highest settled close. Showing both side-by-side reconciles either convention.</p>
<p><strong>History coverage matters:</strong> peaks reflect the history returned by the active source, not a verified all-time record back to index inception. Index values are points, not ETF prices. Gold history is USD per troy ounce. MSCI World is the official USD price-return index (<code>990100 USD STRD</code>, daily end-of-day closes).</p>
<p>US index quotes re-check every 5 minutes; daily histories and gold re-check hourly. Cached readings are flagged. Use <strong>Fetch latest values</strong> above to force a fresh pull now. Not investment advice.</p>{quotes_note}</div>
<div class="stock-grid">{''.join(cards)}</div>'''
    return (PAGE.replace("__STYLE__", STYLE)
                .replace("__REFRESH__", str(max(60, int(refresh))))
                .replace("__BODY__", body)
                .replace('<button type="button" id="refresh-now">Refresh now</button>',
                         '<button type="button" id="refresh-now">Fetch latest values</button>')
                .replace("document.getElementById('refresh-now').addEventListener('click', () => location.reload());",
                         "document.getElementById('refresh-now').addEventListener('click', () => { status.textContent = 'Fetching latest drawdown histories & quotes…'; location.assign('/drawdowns?refresh=1'); });")
                .replace("<title>econ — world at a glance</title>",
                         "<title>Market drawdowns — econ</title>"))


def _bo_pct(val) -> str:
    try:
        vf = float(val)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(vf):
        return "—"
    return f"{vf:+.2f}%"


def _bo_num(val, dec=2, unit="") -> str:
    try:
        vf = float(val)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(vf):
        return "—"
    return f"{vf:,.{dec}f}{unit}"


_BO_STATUS_LABEL = {"pass": "PASS", "fail": "FAIL", "unavailable": "AWAITING DATA"}


def _bo_rule_card(rule: dict) -> str:
    status = str(rule.get("status") or "unavailable")
    if status not in _BO_STATUS_LABEL:
        status = "unavailable"
    return (
        f'<article class="bo-rule" aria-label="Rule {esc(rule.get("id"))}">'
        f'<h4>Rule {esc(rule.get("id"))} — {esc(rule.get("title"))}</h4>'
        f'<p class="bo-req">{esc(rule.get("requirement"))}</p>'
        f'<span class="bo-pill {status}">{_BO_STATUS_LABEL[status]}</span>'
        f'<p class="bo-detail">{esc(rule.get("detail"))}</p>'
        '</article>'
    )


def build_breakout_page(view, *, demo=False, generated_at=None, refresh=300):
    now = generated_at or datetime.now(timezone.utc).astimezone()
    view = view if isinstance(view, dict) else {}
    banner = '<span class="badge demo">DEMO MODE — sample data</span>' if demo else ""
    passed = int(view.get("passed") or 0)
    total = int(view.get("total") or 3)
    headline = esc(view.get("headline") or f"0 of {total} Rules Passed")
    pos = view.get("positioning") if isinstance(view.get("positioning"), dict) else {}
    tone = esc(pos.get("tone") or "muted")
    ref = view.get("reference") if isinstance(view.get("reference"), dict) else {}
    comp = view.get("composite") if isinstance(view.get("composite"), dict) else {}
    rules = view.get("rules") if isinstance(view.get("rules"), list) else []

    if view.get("status") != "ok":
        hero_note = ('<p class="bo-note">Waiting for gold daily closes and the FRED '
                     'real-yield and USD series. Rules show as awaiting data until they load.</p>')
    else:
        hero_note = ""

    bias_html = (f'<div class="bo-bias tone-{tone}"><strong>{esc(pos.get("bias") or "—")}.</strong> '
                 f'{esc(pos.get("text") or "")}</div>')

    cards = "".join(_bo_rule_card(r) for r in rules if isinstance(r, dict))

    level_rows = []
    for lvl in view.get("levels") or []:
        if not isinstance(lvl, dict):
            continue
        level_rows.append(
            f'<tr><td>{esc(lvl.get("label"))}<br><span class="bo-note">{esc(lvl.get("note"))}</span></td>'
            f'<td class="num"><b>${_bo_num(lvl.get("price"), 2)}</b></td>'
            f'<td class="num">{_bo_pct(lvl.get("pct_vs_spot"))}</td></tr>')
    if level_rows:
        levels_html = ('<table class="bo-table"><thead><tr><th>Level</th>'
                       '<th style="text-align:right">USD / oz</th>'
                       '<th style="text-align:right">vs spot</th></tr></thead><tbody>'
                       + "".join(level_rows) + "</tbody></table>")
    else:
        levels_html = '<p class="bo-note">Levels appear once 23 daily gold closes are loaded.</p>'

    comp_score = comp.get("score")
    comp_txt = (f"{float(comp_score):+.2f}" if isinstance(comp_score, (int, float))
                else "—")
    ref_html = (
        '<div class="econ-stats" style="margin-top:6px">'
        f'<div class="econ-stat"><small>Gold close</small><b>${_bo_num(ref.get("gold_close"), 2)}</b>'
        f'<span>{esc(ref.get("gold_date") or "no close yet")}</span></div>'
        f'<div class="econ-stat"><small>10Y TIPS real yield</small><b>{_bo_num(ref.get("tips_real_yield"), 2, "%")}</b>'
        f'<span>{esc(ref.get("tips_as_of") or "awaiting FRED")}</span></div>'
        f'<div class="econ-stat"><small>USD index (DXY proxy)</small><b>{_bo_num(ref.get("usd_index"), 2)}</b>'
        f'<span>{esc(ref.get("usd_as_of") or "awaiting FRED")}</span></div>'
        f'<div class="econ-stat"><small>Composite score</small><b>{esc(comp_txt)}</b>'
        f'<span>{esc(comp.get("tailwind", 0))} tailwind · {esc(comp.get("headwind", 0))} headwind · '
        f'{esc(comp.get("mixed", 0))} mixed of {esc(comp.get("available", 0))} loaded</span></div>'
        '</div>')

    body = f'''<header><h1>ECON<span>.</span>world</h1>
<span class="updated">updated {esc(now.strftime("%Y-%m-%d %H:%M %Z"))}</span>{banner}</header>
{tabs("breakout")}
<div class="stock-intro"><h2>Gold breakout checklist</h2>
<p>Three rule gates that must all pass before a gold breakout counts as confirmed: a macro composite at or above +35, a falling real-rate or dollar trend, and three consecutive daily closes at least 1.5% above the consolidation ceiling. Levels are computed from the latest cached closes and show their distance from spot.</p>
<p><strong>Proxies:</strong> the composite is the net Pulse metals signal score; the dollar leg uses the broad trade-weighted USD index (FRED DTWEXBGS) because DXY itself is not published on FRED. Both use trend, not level.</p>
<p class="bo-note">{esc(view.get("disclaimer") or "")}</p>
</div>
<section class="bo-hero" aria-label="Checklist summary">
<h3>{esc(view.get("title") or "Breakout Confirmation Checklist")} ({headline})</h3>
<div class="bo-count">{passed} <span class="bo-note">of {total}</span></div>
{bias_html}{hero_note}
</section>
<div class="bo-rules">{cards}</div>
<section class="bo-hero" aria-label="Price triggers">
<h3>Key price triggers</h3>
{levels_html}
</section>
<section class="bo-hero" aria-label="Inputs">
<h3>Inputs behind the rules</h3>
{ref_html}
<p class="bo-note">Composite method: {esc(comp.get("method") or "")}. Generated {esc(view.get("generated_at_utc") or "")}.</p>
</section>'''
    return (PAGE.replace("__STYLE__", STYLE)
                .replace("__REFRESH__", str(max(60, int(refresh))))
                .replace("__BODY__", body)
                .replace("<title>econ — world at a glance</title>",
                         "<title>Breakout checklist — econ</title>"))


def build_page(sections, *, demo=False, generated_at=None, refresh=300,
               errors=None, providers=None):
    """sections: dict with keys indices, commodities, fx, cpi, gdp,
    policy_pairs, policy_series, curve, breakeven."""
    if errors is None:
        errors = sections.get("errors") or []
    if providers is None:
        providers = sections.get("providers") or []
    now = generated_at or datetime.now(timezone.utc).astimezone()
    banner = ('<span class="badge demo">DEMO MODE — sample data '
              '(live on the server)</span>' if demo else "")

    body = [f"""<header>
  <h1>ECON<span>.</span>world</h1>
  <span class="updated">updated {esc(now.strftime("%Y-%m-%d %H:%M %Z"))}</span>
  {banner}
</header>
{tabs("board")}
{_freshness_strip(sections)}"""]

    brief = sections.get("briefing")
    if brief is None:
        try:
            brief = briefing.build_briefing(sections)
        except Exception:
            brief = None
    if brief:
        body.append(briefing_html(brief))

    pulse_view = sections.get("pulse")
    if isinstance(pulse_view, dict) and pulse_view.get("status") == "ok":
        body.append(pulse_strip_html(pulse_view, now=now))

    # --- Markets ------------------------------------------------------------
    body.append(_section_heading(
        "World indices", "daily close (Yahoo / FRED / CNBC / Tencent / Sina / Stooq)",
        "indices", sections))
    if sections["indices"]:
        body.append('<div class="grid">' + "".join(market_card(q) for q in sections["indices"]) + "</div>")
    else:
        body.append('<div class="section-empty">Fetching index history… first load takes '
                    'a few seconds (server warms its cache in the background).</div>')

    body.append(_section_heading(
        "Commodities", "the pulse of the real economy", "commodities", sections))
    if sections["commodities"]:
        body.append('<div class="grid">' + "".join(market_card(q) for q in sections["commodities"]) + "</div>")
    else:
        body.append('<div class="section-empty">Awaiting commodity data…</div>')

    # --- FX ------------------------------------------------------------------
    body.append(_section_heading(
        "Currencies", "ECB reference rates · 1 USD = shown amount", "fx", sections))
    if sections["fx"]:
        body.append('<div class="grid">' + "".join(market_card(q) for q in sections["fx"]) + "</div>")
    else:
        body.append('<div class="section-empty">Awaiting FX data…</div>')

    # --- Macro bars ----------------------------------------------------------
    body.append(_section_heading(
        "Macro — inflation & growth", "World Bank, annual", "macro", sections))
    body.append('<div class="cols">'
                '<div><div class="card"><div class="name">Inflation — CPI, % YoY</div>'
                + bar_rows(sections["cpi"]) + "</div></div>"
                '<div><div class="card"><div class="name">Real GDP growth, % YoY</div>'
                + bar_rows(sections["gdp"], maxv=8.0) + "</div></div>"
                "</div>")

    # --- Policy rates --------------------------------------------------------
    body.append(_section_heading(
        "Central-bank policy rates", "FRED / NY Fed / ECB", "rates", sections))
    body.append('<div class="grid">' +
                rate_cards(sections["policy_pairs"], sections["policy_series"]) + "</div>")

    # --- Yield curve ---------------------------------------------------------
    sid, title, years = sections["curve_meta"]
    hist = sections["curve"]
    body.append(_section_heading(
        "Yield curve", f"{sid} · last {years}y", "rates", sections))
    if hist:
        vals = [v for _, v in hist]
        latest = next((v for v in reversed(vals) if v is not None), None)
        inverted = latest is not None and latest < 0
        color = "#ef5350" if inverted else "#26a69a"
        note = ("⚠ Inverted — spread below zero (classic recession warning)"
                if inverted else "Positive — curve not inverted")
        body.append(f'<div class="big-chart">{line_chart(vals, color=color)}'
                    f'<div class="note">{esc(title)} · latest <b>{fmt_num(latest)}%</b> — '
                    f'{note}</div></div>')
    else:
        body.append('<div class="section-empty">Awaiting yield-curve data…</div>')

    # --- Breakeven inflation ---------------------------------------------------
    bsid, btitle = sections["breakeven_meta"]
    bhist = sections["breakeven"]
    body.append(_section_heading("Breakeven inflation", bsid, "rates", sections))
    if bhist:
        bvals = [v for _, v in bhist]
        latest = next((v for v in reversed(bvals) if v is not None), None)
        body.append(f'<div class="big-chart">{line_chart(bvals, color="#4a9eff")}'
                    f'<div class="note">{esc(btitle)} · market-implied avg inflation over 10y · '
                    f'latest <b>{fmt_num(latest)}%</b></div></div>')
    else:
        body.append('<div class="section-empty">Awaiting breakeven data…</div>')

    # --- Real yield (gold) -----------------------------------------------------
    rmeta = sections.get("real_yield_meta") or ("DFII10", "US 10Y Real Yield")
    rsid, rtitle = rmeta
    rhist = sections.get("real_yield") or []
    body.append(_section_heading(
        "Real yield", f"{rsid} · gold macro driver", "rates", sections))
    if rhist:
        rvals = [v for _, v in rhist]
        latest = next((v for v in reversed(rvals) if v is not None), None)
        if latest is None:
            note = "no print"
        elif latest >= 1.5:
            note = "High real yield — historical headwind for gold"
        elif latest >= 0.5:
            note = "Positive real yield — gold needs a weaker dollar or falling yields to trend"
        elif latest >= 0:
            note = "Low positive real yield — less of a headwind"
        else:
            note = "Negative real yield — the classic gold tailwind"
        body.append(f'<div class="big-chart">{line_chart(rvals, color="#e5a50a")}'
                    f'<div class="note">{esc(rtitle)} · latest <b>{fmt_num(latest)}%</b> — '
                    f'{esc(note)}. Not a forecast.</div></div>')
    else:
        body.append('<div class="section-empty">Awaiting real-yield data…</div>')

    # --- Footer ----------------------------------------------------------------
    warn = ""
    if errors:
        warn = "<br><span class='warn-inline'>⚠ source issues: " + esc("; ".join(errors)) + "</span>"
    prov = provider_html(providers)
    body.append(f"""<footer>
Sources: Yahoo Finance / FRED / Stooq (quotes) · Frankfurter/ECB (FX) · World Bank (macro aggregates) ·
FRED / NY Fed / ECB / US Treasury (rates &amp; curve). Data for information only — not investment advice.{warn}{prov}
</footer>""")

    return (PAGE.replace("__STYLE__", STYLE)
                .replace("__REFRESH__", str(max(60, int(refresh))))
                .replace("__BODY__", "".join(body)))


# ---------------------------------------------------------------------------
# Market Pulse — Stocks & Precious Metals drivers + world news snippets
# ---------------------------------------------------------------------------

def _pulse_tag_cls(tone: str | None) -> str:
    return tone if tone in ("ok", "caution", "risk") else "muted"


def pulse_strip_html(pulse_view: dict, *, now=None) -> str:
    """Compact glance strip on the main `/` wall-board linking to `/pulse`."""
    if not isinstance(pulse_view, dict) or pulse_view.get("status") != "ok":
        return ""
    backdrops = pulse_view.get("backdrops") or {}
    m_bd = backdrops.get("metals") or {}
    s_bd = backdrops.get("stocks") or {}
    spot = pulse_view.get("metals_spot") or {}
    gs = (spot.get("gold_silver_ratio") or {}).get("value")
    gold_rm = (spot.get("gold") or {}).get("rm_per_gram")
    silver_rm = (spot.get("silver") or {}).get("rm_per_gram")

    pills = []
    if m_bd.get("posture"):
        pills.append(
            f'<span class="pulse-tag {_pulse_tag_cls(m_bd.get("tone"))}">'
            f'Gold &amp; Silver: {esc(m_bd["posture"])}</span>'
        )
    if s_bd.get("posture"):
        pills.append(
            f'<span class="pulse-tag {_pulse_tag_cls(s_bd.get("tone"))}">'
            f'Stocks: {esc(s_bd["posture"])}</span>'
        )
    if gs is not None:
        pills.append(f'<span class="pulse-tag">Gold/Silver {fmt_num(gs, 1)}x</span>')
    if gold_rm is not None:
        pills.append(f'<span class="pulse-tag">Gold ~RM {fmt_num(gold_rm, 2)}/g</span>')
    if silver_rm is not None:
        pills.append(f'<span class="pulse-tag">Silver ~RM {fmt_num(silver_rm, 2)}/g</span>')

    news_block = pulse_view.get("news") or {}
    highlights = (news_block.get("highlights") or [])[:3]
    hl_cards = []
    for item in highlights:
        href = _safe_link(item.get("link"))
        title_html = (
            f'<a href="{esc(href)}" target="_blank" rel="noopener noreferrer">'
            f'{esc(item.get("title") or "")}</a>'
            if href else esc(item.get("title") or "")
        )
        age = _news_age(item.get("published_utc"), now=now)
        chan = item.get("channel") or {}
        meta_bits = [esc(item.get("topic_title") or ""), esc(item.get("publisher") or "")]
        if age:
            meta_bits.append(esc(age))
        if chan.get("label"):
            meta_bits.append(esc(chan["label"]))
        hl_cards.append(
            f'<div class="pulse-strip-item">{title_html}'
            f'<small>{" · ".join(b for b in meta_bits if b)}</small></div>'
        )

    news_html = (
        '<div class="pulse-strip-news">' + "".join(hl_cards) + "</div>"
        if hl_cards else
        f'<div class="meta">{esc(news_block.get("message") or "World & bullion headlines warming in background.")}</div>'
    )
    return (
        '<section class="pulse-strip" aria-label="Stocks and precious metals pulse">'
        '<div class="pulse-strip-head">'
        '<div class="pulse-strip-pills">'
        '<b style="font-size:12.5px;letter-spacing:.3px">Stocks &amp; Precious Metals Pulse</b>'
        + "".join(pills) +
        '</div>'
        '<a class="pulse-cta" href="/pulse">Open Market Pulse &amp; News →</a>'
        '</div>'
        + news_html +
        '</section>'
    )


def _pulse_backdrop_card(bd: dict, variant: str) -> str:
    if not isinstance(bd, dict):
        return ""
    tone = esc(bd.get("tone") or "muted")
    counts = bd.get("counts") or {}
    avail = max(1, int(counts.get("available") or 0))
    tw = int(counts.get("tailwind") or 0)
    mx = int(counts.get("mixed") or 0)
    hw = int(counts.get("headwind") or 0)
    ms = int(counts.get("missing") or 0)

    if int(counts.get("available") or 0) > 0:
        w_tw = round(tw / avail * 100.0, 1)
        w_mx = round(mx / avail * 100.0, 1)
        w_hw = max(0.0, round(100.0 - w_tw - w_mx, 1))
        meter = (
            '<div class="pulse-meter" role="img" aria-label="Macro force balance">'
            f'<i class="seg-tw" style="width:{w_tw}%"></i>'
            f'<i class="seg-mx" style="width:{w_mx}%"></i>'
            f'<i class="seg-hw" style="width:{w_hw}%"></i>'
            '</div>'
        )
    else:
        meter = '<div class="pulse-meter"></div>'

    sig_items = []
    for sig in bd.get("signals") or []:
        bias = str(sig.get("bias") or "missing")
        if bias not in ("tailwind", "mixed", "headwind", "missing"):
            bias = "missing"
        sig_items.append(
            f'<li><span class="pulse-dot {bias}"></span>'
            f'<span><b>{esc(sig.get("label") or "")}:</b> {esc(sig.get("detail") or "")}</span></li>'
        )

    return (
        f'<section class="pulse-backdrop {esc(variant)}">'
        f'<div class="pick-kicker">{esc(bd.get("subtitle") or "")}</div>'
        f'<div class="row" style="align-items:baseline;justify-content:space-between">'
        f'<h3 style="font-size:17px">{esc(bd.get("title") or "")}</h3>'
        f'<span class="pulse-posture tone-{tone}">{esc(bd.get("posture") or "—")}</span>'
        f'</div>'
        f'{meter}'
        f'<div class="pulse-meter-legend">'
        f'<span><b class="tone-ok">{tw}</b> Tailwind</span>'
        f'<span><b class="tone-caution">{mx}</b> Mixed</span>'
        f'<span><b class="tone-risk">{hw}</b> Headwind</span>'
        + (f'<span><b>{ms}</b> Awaiting</span>' if ms else "")
        + '</div>'
        f'<p style="font-size:13px;color:var(--text)">{esc(bd.get("summary") or "")}</p>'
        f'<ul class="pulse-sig-list">{"".join(sig_items)}</ul>'
        f'</section>'
    )


def _pulse_spot_section(spot: dict) -> str:
    if not isinstance(spot, dict):
        return ""
    gold = spot.get("gold") or {}
    silver = spot.get("silver") or {}
    gs = spot.get("gold_silver_ratio") or {}
    sg = spot.get("spx_gold_ratio") or {}
    myr_ref = spot.get("myr_reference") or {}

    def metal_card(title: str, unit_label: str, data: dict, *, is_silver=False) -> str:
        if not data.get("available"):
            return (
                f'<div class="card"><div class="name">{esc(title)}</div>'
                '<div class="section-empty">awaiting quote…</div></div>'
            )
        up = (data.get("chg") or 0) > 0
        rm_g = data.get("rm_per_gram")
        if rm_g is not None:
            extra_rm = (
                f' · <b>RM {fmt_num(data.get("rm_per_100g"), 2)}</b> / 100g'
                if is_silver and data.get("rm_per_100g") is not None else ""
            )
            rm_html = (
                f'<div class="pulse-rm">Indicative: <b>RM {fmt_num(rm_g, 2)}</b> / gram{extra_rm}'
                f'<div class="meta" style="margin-top:2px">USD/MYR {fmt_num(myr_ref.get("rate"), 4)} '
                f'({esc(myr_ref.get("date") or "?")}) · spot math only</div></div>'
            )
        else:
            rm_html = (
                f'<div class="meta">Indicative MYR/g omitted: '
                f'{esc(spot.get("myr_note") or "USD/MYR unavailable")}</div>'
            )
        dd_line = ""
        if not is_silver and data.get("close_drawdown_pct") is not None:
            dd_pct = float(data["close_drawdown_pct"])
            peak = data.get("close_peak")
            peak_d = data.get("close_peak_date") or "history"
            dd_line = (
                f'<div class="meta">Peak distance: <b>{dd_pct:+.2f}%</b> vs closing high '
                f'(${fmt_num(peak, 2)} on {esc(peak_d)})</div>'
            )
        stale = ' · <span class="warn-inline">stale</span>' if data.get("stale") else ""
        return (
            f'<div class="card">'
            f'<div class="name">{esc(title)} · {esc(unit_label)}</div>'
            f'<div class="row"><span class="price">${fmt_num(data.get("usd_oz"), 2)}</span>'
            f'{chg_html(data.get("chg"), data.get("chg_pct") or 0.0)}</div>'
            f'{sparkline(data.get("spark") or [], up=up)}'
            f'{rm_html}{dd_line}'
            f'<div class="meta">as of {esc(data.get("date") or "?")} · '
            f'{esc(data.get("source") or "market")}{stale}</div>'
            f'</div>'
        )

    gs_val = gs.get("value")
    gs_win = gs.get("window_chg_pct")
    gs_card = (
        '<div class="card">'
        '<div class="name">Gold / Silver Ratio · oz of Silver per 1 oz Gold</div>'
        + (
            f'<div class="row"><span class="price">{fmt_num(gs_val, 1)}x</span>'
            f'{_pct_span(gs_win) if gs_win is not None else ""}</div>'
            f'{sparkline(gs.get("series") or [], color="#e5a50a")}'
            f'<p style="font-size:12px;color:var(--muted)">{esc(gs.get("read") or "")}</p>'
            if gs_val is not None else
            f'<div class="section-empty">{esc(gs.get("read") or "awaiting data")}</div>'
        )
        + '</div>'
    )

    sg_val = sg.get("value")
    sg_win = sg.get("window_chg_pct")
    sg_card = (
        '<div class="card">'
        '<div class="name">S&amp;P 500 Priced in Gold · oz of Gold per S&amp;P unit</div>'
        + (
            f'<div class="row"><span class="price">{fmt_num(sg_val, 2)} oz</span>'
            f'{_pct_span(sg_win) if sg_win is not None else ""}</div>'
            f'{sparkline(sg.get("series") or [], color="#4a9eff")}'
            f'<p style="font-size:12px;color:var(--muted)">{esc(sg.get("read") or "")}</p>'
            if sg_val is not None else
            f'<div class="section-empty">{esc(sg.get("read") or "awaiting data")}</div>'
        )
        + '</div>'
    )

    return (
        '<div class="pulse-spot-grid">'
        + metal_card("Gold Spot / Futures", "USD / troy oz", gold, is_silver=False)
        + metal_card("Silver Spot / Futures", "USD / troy oz", silver, is_silver=True)
        + gs_card
        + sg_card
        + "</div>"
        + (f'<p class="note">{esc(spot.get("myr_note") or "")}</p>'
           if myr_ref.get("available") else "")
    )


def _pulse_news_item_html(item: dict, *, now=None, show_topic=False) -> str:
    href = _safe_link(item.get("link"))
    title = esc(item.get("title") or "")
    title_html = (
        f'<a href="{esc(href)}" target="_blank" rel="noopener noreferrer">{title}</a>'
        if href else title
    )
    age = _news_age(item.get("published_utc"), now=now)
    myt = _myt_timestamp(item.get("published_utc"))
    pub = esc(item.get("publisher") or "RSS feed")
    meta_parts = []
    if show_topic and item.get("topic_title"):
        meta_parts.append(f'<b>{esc(item["topic_title"])}</b>')
    meta_parts.append(pub)
    if age:
        meta_parts.append(esc(age))
    if myt and myt != "timestamp unavailable":
        meta_parts.append(esc(myt))

    chan = item.get("channel") or {}
    tag_cls = _pulse_tag_cls(chan.get("tone"))
    tags = []
    if chan.get("label"):
        tags.append(f'<span class="pulse-tag {tag_cls}">{esc(chan["label"])}</span>')
    if chan.get("stocks_tag"):
        tags.append(f'<span class="pulse-tag">{esc(chan["stocks_tag"])}</span>')
    if chan.get("metals_tag"):
        tags.append(f'<span class="pulse-tag">{esc(chan["metals_tag"])}</span>')
    why_html = (
        f'<div class="pulse-why">Usual channel: {esc(chan["why"])}</div>'
        if chan.get("why") else ""
    )
    return (
        f'<div class="pulse-news-title">{title_html}</div>'
        f'<div class="pulse-news-meta">{" · ".join(meta_parts)}</div>'
        f'<div class="pulse-tags">{"".join(tags)}</div>'
        f'{why_html}'
    )


def _pulse_news_section(news_block: dict, *, now=None) -> str:
    if not isinstance(news_block, dict):
        return '<div class="section-empty">Awaiting world &amp; bullion news…</div>'

    status = str(news_block.get("status") or "waiting")
    status_cls = (
        "ok" if status == "ok"
        else ("warn" if status in ("partial", "cached", "waiting", "disabled") else "bad")
    )
    checked = news_block.get("checked_at_utc") or news_block.get("fetched_at_utc")
    next_sec = news_block.get("next_check_in_seconds")
    interval_min = max(1, round((news_block.get("refresh_interval_seconds") or 1800) / 60))
    cadence_bits = [f"RSS re-checked every {interval_min} min"]
    if checked:
        cadence_bits.append(_dual_market_time(checked))
    if isinstance(next_sec, int):
        cadence_bits.append(f"next check in ~{max(0, round(next_sec / 60))} min")
    cached_badge = (
        ' <span class="badge cached">cached · temporary feed outage</span>'
        if news_block.get("served_from_cache") else ""
    )
    demo_badge = (
        ' <span class="badge demo">DEMO synthetic snippets</span>'
        if news_block.get("demo") else ""
    )
    refresh_err = (
        f'<div class="stock-diagnostics">Last refresh issue: '
        f'{esc(news_block.get("refresh_error"))}</div>'
        if news_block.get("refresh_error") else ""
    )
    prov_issues = news_block.get("provider_issues") or []
    prov_diag = provider_html(prov_issues, limit=3) if prov_issues else ""

    parts = [
        f'<div class="stock-status {status_cls}">'
        f'<b>{esc(news_block.get("message") or "")}</b>{cached_badge}{demo_badge}'
        f'<div class="meta" style="margin-top:4px">{" · ".join(cadence_bits)}</div>'
        f'{refresh_err}{prov_diag}'
        f'</div>'
    ]

    highlights = news_block.get("highlights") or []
    if highlights:
        hl_cards = [
            f'<article class="pulse-hl-card">'
            f'{_pulse_news_item_html(item, now=now, show_topic=True)}'
            f'</article>'
            for item in highlights[:4]
        ]
        parts.append(
            '<div class="pick-kicker" style="margin:12px 0 6px">'
            'Latest snippets across all channels</div>'
            '<div class="pulse-highlights">' + "".join(hl_cards) + "</div>"
        )

    topic_cards = []
    for topic in news_block.get("topics") or []:
        items = topic.get("items") or []
        src_badge = (
            f'<span class="badge">{esc(topic["provider"])}</span>'
            if topic.get("provider") else ""
        )
        if items:
            list_html = (
                '<ul class="pulse-news-list">'
                + "".join(
                    f'<li class="pulse-news-item">'
                    f'{_pulse_news_item_html(it, now=now, show_topic=False)}</li>'
                    for it in items
                )
                + "</ul>"
            )
        else:
            err_msg = topic.get("error") or "No dated headlines matched inside the window."
            list_html = f'<p class="news-empty">{esc(err_msg)}</p>'

        topic_cards.append(
            f'<section class="pulse-topic">'
            f'<div class="stock-head">'
            f'<div><div class="pick-kicker">{esc(topic.get("kicker") or "")}</div>'
            f'<h3 style="font-size:16px;margin-top:2px">{esc(topic.get("title") or "")}</h3></div>'
            f'{src_badge}'
            f'</div>'
            f'<div class="pulse-topic-guide"><b>Why laymen watch this:</b> '
            f'{esc(topic.get("guide") or "")}</div>'
            f'{list_html}'
            f'</section>'
        )
    if topic_cards:
        parts.append('<div class="pulse-topics">' + "".join(topic_cards) + "</div>")
    return "".join(parts)


def _pulse_drivers_section(drivers: list[dict]) -> str:
    if not drivers:
        return '<div class="section-empty">Awaiting macro driver data…</div>'
    cards = []
    for d in drivers:
        tone = esc(d.get("tone") or "muted")
        cards.append(
            f'<article class="pulse-driver">'
            f'<div class="stock-head">'
            f'<div><div class="pick-kicker">{esc(d.get("kicker") or "")}</div>'
            f'<h3 style="font-size:15.5px;margin-top:2px">{esc(d.get("title") or "")}</h3></div>'
            f'<span class="price tone-{tone}" style="font-size:18px">{esc(d.get("reading") or "—")}</span>'
            f'</div>'
            f'<div class="meta">{esc(d.get("meta") or "")}</div>'
            f'<p style="font-size:12.5px">{esc(d.get("what_it_is") or "")}</p>'
            f'<div class="pulse-driver-effects">'
            f'<div class="pulse-effect stocks"><small>For Stocks</small>{esc(d.get("stocks_effect") or "")}</div>'
            f'<div class="pulse-effect metals"><small>For Gold &amp; Silver</small>{esc(d.get("metals_effect") or "")}</div>'
            f'</div>'
            f'</article>'
        )
    return '<div class="pulse-drivers">' + "".join(cards) + "</div>"


def _pulse_cheatsheet_html(rows: list[dict]) -> str:
    if not rows:
        return ""
    body_rows = []
    for row in rows:
        s_tone, s_txt = row.get("stocks") or ("muted", "—")
        g_tone, g_txt = row.get("gold") or ("muted", "—")
        ag_tone, ag_txt = row.get("silver") or ("muted", "—")
        body_rows.append(
            "<tr>"
            f'<td><b>{esc(row.get("event") or "")}</b></td>'
            f'<td><span class="pulse-tag {_pulse_tag_cls(s_tone)}">{esc(s_txt)}</span></td>'
            f'<td><span class="pulse-tag {_pulse_tag_cls(g_tone)}">{esc(g_txt)}</span></td>'
            f'<td><span class="pulse-tag {_pulse_tag_cls(ag_tone)}">{esc(ag_txt)}</span></td>'
            f'<td style="color:var(--muted)">{esc(row.get("why") or "")}</td>'
            "</tr>"
        )
    return (
        '<div class="pick-table-wrap">'
        '<div class="pick-table-scroll">'
        '<table class="pick-table">'
        '<thead><tr>'
        '<th>World Event / Happening</th>'
        '<th>Stocks</th>'
        '<th>Gold</th>'
        '<th>Silver</th>'
        '<th>Plain-English Why (incl. MYR lens)</th>'
        '</tr></thead>'
        f'<tbody>{"".join(body_rows)}</tbody>'
        '</table></div></div>'
    )


def build_pulse_page(pulse_view, *, demo=False, generated_at=None, refresh=300):
    """Render `/pulse` — layman-friendly drivers & news for stocks and metals."""
    now = generated_at or datetime.now(timezone.utc).astimezone()
    banner = (
        '<span class="badge demo">DEMO MODE — sample data (live on the server)</span>'
        if demo else ""
    )
    pulse_view = pulse_view if isinstance(pulse_view, dict) else {}

    if pulse_view.get("status") == "disabled":
        body = (
            f'<header><h1>ECON<span>.</span>world</h1>'
            f'<span class="updated">updated {esc(now.strftime("%Y-%m-%d %H:%M %Z"))}</span>'
            f'{banner}</header>'
            f'{tabs("pulse")}'
            f'<div class="stock-status warn">{esc(pulse_view.get("message") or "Disabled.")}</div>'
        )
        return (PAGE.replace("__STYLE__", STYLE)
                    .replace("__REFRESH__", str(max(60, int(refresh))))
                    .replace("__BODY__", body)
                    .replace("<title>econ — world at a glance</title>",
                             "<title>Market Pulse — econ</title>"))

    backdrops = pulse_view.get("backdrops") or {}
    spot = pulse_view.get("metals_spot") or {}
    gs_series = ((spot.get("gold_silver_ratio") or {}).get("series")) or []
    sg_series = ((spot.get("spx_gold_ratio") or {}).get("series")) or []

    charts_html = (
        '<div class="cols">'
        '<div class="big-chart">'
        '<div class="chart-title">Gold-to-Silver Ratio (oz of Silver per 1 oz Gold · recent window)</div>'
        + (line_chart(gs_series, color="#e5a50a", zero_line=False,
                      fmt=lambda v: f"{v:,.1f}x")
           if len(gs_series) >= 2 else '<div class="chart-empty">awaiting Gold &amp; Silver history</div>')
        + '<div class="note">Higher = gold outperforming silver (often safe-haven or recession tone); '
          'lower = silver catching up (often industrial / solar / broad commodity strength).</div>'
        '</div>'
        '<div class="big-chart">'
        '<div class="chart-title">S&amp;P 500 Priced in Gold (troy oz of Gold · recent window)</div>'
        + (line_chart(sg_series, color="#4a9eff", zero_line=False,
                      fmt=lambda v: f"{v:,.2f} oz")
           if len(sg_series) >= 2 else '<div class="chart-empty">awaiting S&amp;P 500 &amp; Gold history</div>')
        + '<div class="note">Measures US equities in real bullion rather than paper currency. '
          'Rising line = stocks beating gold; falling line = gold beating stocks.</div>'
        '</div>'
        '</div>'
    )

    news_block = pulse_view.get("news") or {}
    body = [
        f'<header><h1>ECON<span>.</span>world</h1>'
        f'<span class="updated">updated {esc(now.strftime("%Y-%m-%d %H:%M %Z"))}</span>'
        f'{banner}</header>',
        tabs("pulse"),
        '<div class="stock-intro">'
        '<h2 style="margin-top:0">Market Pulse — Stocks &amp; Precious Metals at a Glance</h2>'
        '<p>Plain-English view of <strong>what is happening in the world</strong> and '
        '<strong>how the big economic forces are pushing or pulling Stocks, Gold, and Silver</strong> '
        'right now — including indicative Malaysian Ringgit (<code>RM/gram</code>) translations.</p>'
        f'<p>{esc(pulse_view.get("disclaimer") or "")}</p>'
        '</div>',
        '<h2>1. Macro Tug-of-War at a Glance <span class="src">· derived live from board indicators</span></h2>',
        '<div class="pulse-backdrops">'
        + _pulse_backdrop_card(backdrops.get("metals") or {}, "metals")
        + _pulse_backdrop_card(backdrops.get("stocks") or {}, "stocks")
        + '</div>',
        '<h2>2. Precious Metals &amp; Cross-Asset Yardsticks <span class="src">· USD spot + indicative MYR</span></h2>',
        _pulse_spot_section(spot),
        '<h2>3. World &amp; Market News Snippets <span class="src">· key-less public RSS · context only</span></h2>',
        _pulse_news_section(news_block, now=now),
        '<h2>4. The 6 Forces Moving Prices — In Plain English <span class="src">· live readings + layman guide</span></h2>',
        _pulse_drivers_section(pulse_view.get("drivers") or []),
        '<h2>5. Stocks vs. Gold vs. Silver Ratio Charts <span class="src">· ~60-observation history</span></h2>',
        charts_html,
        '<h2>6. Layman Cheat Sheet — How World Events Usually Move Prices <span class="src">· textbook rules of thumb</span></h2>',
        _pulse_cheatsheet_html(pulse_view.get("cheatsheet") or []),
        '<details class="stock-method">'
        '<summary>How Market Pulse works &amp; important limitations</summary>'
        f'<p>{esc(news_block.get("limitations") or "")}</p>'
        '<ul>'
        '<li><b>No extra market-data risk:</b> all macro readings, ratios, and MYR conversions '
        'reuse the cached series already fetched for the Board and Drawdowns tabs.</li>'
        '<li><b>Isolated news breakers:</b> world &amp; bullion RSS feeds run on a 30-minute cadence '
        'under dedicated <code>pulse_news:*</code> circuit breakers so a news outage cannot slow down '
        'stock quotes, drawdowns, or macro charts.</li>'
        '<li><b>Textbook channels, not predictions:</b> markets look forward — if a rate cut or war '
        'risk was already expected, prices can move in the opposite direction ("buy the rumour, sell the news").</li>'
        '<li><b>Indicative MYR figures:</b> spot math only (<code>USD/oz × USD/MYR ÷ 31.1034768</code>); '
        'physical coins/bars and jewellery carry dealer spreads, minting premiums, and workmanship charges.</li>'
        '</ul>'
        '</details>',
        f'<footer>Market Pulse combines cached macro/commodity series with public RSS headlines '
        f'(Google News / Bing News / Yahoo Finance). Educational context only — not investment advice.</footer>',
    ]

    return (
        PAGE.replace("__STYLE__", STYLE)
            .replace("__REFRESH__", str(max(60, int(refresh))))
            .replace("__BODY__", "".join(body))
            .replace('<button type="button" id="refresh-now">Refresh now</button>',
                     '<button type="button" id="refresh-now">Fetch latest news</button>')
            .replace("document.getElementById('refresh-now').addEventListener('click', () => location.reload());",
                     "document.getElementById('refresh-now').addEventListener('click', () => { status.textContent = 'Refreshing world & bullion news feeds…'; location.assign('/pulse?refresh=1'); });")
            .replace("<title>econ — world at a glance</title>",
                     "<title>Market Pulse — Stocks & Precious Metals — econ</title>")
    )
