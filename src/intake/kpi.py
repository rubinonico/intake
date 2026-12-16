"""The operator dashboard. One page, no dependencies, no charts library.

It answers one question: is anyone using this, and what are they doing. Counts and coarse
categories only. No IP addresses, no filenames, no document content.
"""
import html

CSS = """
:root{--bg:#fbfbfd;--panel:#fff;--ink:#1d1d1f;--muted:#515154;--faint:#6e6e73;
--hair:#d2d2d7;--accent:#0066cc;--soft:#f5f5f7}
@media (prefers-color-scheme: dark){:root{--bg:#000;--panel:#1c1c1e;--ink:#f5f5f7;
--muted:#c7c7cc;--faint:#98989d;--hair:#38383a;--accent:#0a84ff;--soft:#161618}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI",Roboto,Helvetica,Arial,sans-serif;
-webkit-font-smoothing:antialiased}
.wrap{max-width:940px;margin:0 auto;padding:44px 24px 80px}
h1{font-size:32px;letter-spacing:-.02em;font-weight:600;margin:0 0 6px}
p.lede{color:var(--muted);font-size:15px;margin:0 0 34px}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}
@media (max-width:760px){.grid{grid-template-columns:repeat(2,1fr)}}
.card{background:var(--panel);border:1px solid var(--hair);border-radius:16px;padding:18px}
.card b{display:block;font-size:30px;font-weight:600;letter-spacing:-.03em;
font-variant-numeric:tabular-nums;line-height:1}
.card span{display:block;font-size:12.5px;color:var(--faint);margin-top:7px}
h2{font-size:13px;font-weight:600;color:var(--faint);margin:38px 0 10px}
.spark{display:flex;align-items:flex-end;gap:3px;height:72px}
.spark div{flex:1;background:var(--accent);border-radius:3px 3px 0 0;min-height:2px;opacity:.85}
.axis{display:flex;justify-content:space-between;font-size:11px;color:var(--faint);margin-top:6px}
table{width:100%;border-collapse:collapse;font-size:13.5px}
th,td{text-align:left;padding:9px 6px;border-top:1px solid var(--hair)}
th{font-size:11.5px;color:var(--faint);font-weight:600;border-top:0}
td.num{font-variant-numeric:tabular-nums;text-align:right}
.note{font-size:12.5px;color:var(--faint);line-height:1.6;margin-top:26px;
border-top:1px solid var(--hair);padding-top:16px}
"""


def _bars(series):
    peak = max([c for _, c in series] or [1]) or 1
    return "".join(f'<div style="height:{max(2, round(c / peak * 72))}px" title="{html.escape(d)}: {c}"></div>'
                   for d, c in series)


def _rows(pairs, head, cols=("", "")):
    body = "".join(f"<tr><td>{html.escape(str(a))}</td><td class='num'>{b}</td></tr>"
                   for a, b in pairs) or "<tr><td>no data yet</td><td class='num'>0</td></tr>"
    return (f"<table><thead><tr><th>{head}</th><th style='text-align:right'>{cols[1]}</th></tr>"
            f"</thead><tbody>{body}</tbody></table>")


def render(s, token):
    peak_day = max([c for _, c in s["series"]] or [0])
    recent = "".join(
        f"<tr><td>{html.escape(str(r[0]))}</td><td>{html.escape(str(r[1]))}</td>"
        f"<td>{html.escape(str(r[2] or ''))}</td><td class='num'>{r[3] or 0}</td>"
        f"<td class='num'>{r[5] or ''}</td><td>{html.escape(str(r[6] or ''))}</td>"
        f"<td>{html.escape(str(r[7] or ''))}</td></tr>" for r in s["recent"])

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><title>Intake, usage</title><style>{CSS}</style></head>
<body><div class="wrap">
<h1>Usage</h1>
<p class="lede">Who opened the page, what they ran, and how long it took. Counts only.</p>

<div class="grid">
  <div class="card"><b>{s['views']}</b><span>page views</span></div>
  <div class="card"><b>{s['visitors']}</b><span>visitors, today-salted</span></div>
  <div class="card"><b>{s['runs']}</b><span>runs</span></div>
  <div class="card"><b>{s['docs']}</b><span>documents processed</span></div>
</div>
<div class="grid" style="margin-top:14px">
  <div class="card"><b>{s['today_visitors']}</b><span>visitors in 24h</span></div>
  <div class="card"><b>{s['week_views']}</b><span>views this week</span></div>
  <div class="card"><b>{s['p50'] if s['p50'] is not None else 'n/a'}</b><span>median run, ms</span></div>
  <div class="card"><b>{s['p95'] if s['p95'] is not None else 'n/a'}</b><span>p95 run, ms</span></div>
</div>

<h2>Views, last 14 days (peak {peak_day})</h2>
<div class="spark">{_bars(s['series'])}</div>
<div class="axis"><span>{html.escape(s['series'][0][0]) if s['series'] else ''}</span>
<span>{html.escape(s['series'][-1][0]) if s['series'] else ''}</span></div>

<h2>Where they came from</h2>
{_rows(s['refs'], 'referrer', ('', 'views'))}

<h2>Browser</h2>
{_rows(s['uas'], 'user agent family', ('', 'views'))}

<h2>Recent events</h2>
<table><thead><tr><th>when</th><th>kind</th><th>source</th><th class="num">docs</th>
<th class="num">ms</th><th>browser</th><th>from</th></tr></thead>
<tbody>{recent or '<tr><td colspan=7>nothing yet</td></tr>'}</tbody></table>

<p class="note">Stored per event: timestamp, kind, source, document count, review count, duration,
browser family, referrer host, and a visitor hash salted with the date. Not stored: IP addresses,
filenames, document text, extracted values. The hash resets at midnight, so the same person is a new
visitor tomorrow. Errors: {s['errors']}. <a href="/kpi?token={html.escape(token)}">reload</a></p>
</div></body></html>"""
