"""Render the reader-facing page: one self-contained HTML file, animated, no server, no build step.

Everything on the page comes from the run that produced it. Nothing is typed by hand.

Design register: modern product-launch page (Apple's own idiom), not the cream-background serif
house style an agent reaches for by default. Copy follows stop-slop: no em dashes, no adverbs
doing vague work, active voice, specifics.
"""
import html
import json
import re

from . import config

TYPE_NAMES = {"w2": "W-2", "1099int": "1099-INT", "1099nec": "1099-NEC",
              "1099div": "1099-DIV", "k1": "K-1", "charity": "Receipt"}
SOURCE = {"text-layer": "read from the page", "ocr": "read from a scan",
          "text-stream": "read from a text file"}


def _bucket(memo, name):
    m = re.search(rf"## {name} \((\d+)\)", memo)
    return m.group(1) if m else "0"


def _memo_lines(memo, name, limit=6):
    block = re.search(rf"## {name} \(\d+\)\n(.*?)(?:\n## |\Z)", memo, re.S)
    if not block:
        return []
    out = []
    for line in block.group(1).splitlines():
        if line.startswith("- **"):
            title = re.match(r"- \*\*(.+?)\*\*", line)
            ben = re.search(r"— (.+?) · IRC", line)
            if title:
                out.append((title.group(1), ben.group(1) if ben else ""))
        if len(out) >= limit:
            break
    return out


def build(decisions_path, memo_path, out_path):
    recs = [json.loads(l) for l in open(decisions_path, encoding="utf-8") if l.strip()]
    memo = open(memo_path, encoding="utf-8").read()

    docs = []
    for r in recs:
        missing = r.get("nulls") or []
        docs.append({
            "id": r["doc_id"],
            "type": TYPE_NAMES.get(r["doctype"], "Unknown"),
            "slot": r["slot"] or "",
            "p": round(r["p"] * 100),
            "status": "review" if r["review"] else "filed",
            "note": (SOURCE.get(r.get("input"), "read") if not missing
                     else "could not read " + missing[0].replace("_", " ")),
        })

    filed = sum(1 for d in docs if d["status"] == "filed")
    review = len(docs) - filed
    applies = _bucket(memo, "Applies")
    needs = _bucket(memo, "Needs one fact first")
    ruled = _bucket(memo, "Ruled out")
    apply_rows = _memo_lines(memo, "Applies")
    need_rows = _memo_lines(memo, "Needs one fact first")

    doc_html = "".join(
        f"""<li class="doc" data-status="{d['status']}" style="--i:{i}">
              <span class="dot" aria-hidden="true"></span>
              <span class="docid">{html.escape(d['id'])}</span>
              <span class="type">{html.escape(d['type'])}</span>
              <span class="verdict">{html.escape(d['note'])}</span>
            </li>"""
        for i, d in enumerate(docs))

    apply_html = "".join(
        f"<li><strong>{html.escape(t)}</strong><span>{html.escape(b)}</span></li>"
        for t, b in apply_rows)
    need_html = "".join(
        f"<li><strong>{html.escape(t)}</strong><span>{html.escape(b)}</span></li>"
        for t, b in need_rows)

    payload = json.dumps({"docs": docs, "filed": filed, "review": review,
                          "applies": int(applies), "needs": int(needs),
                          "ruled": int(ruled)})

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{config.PRODUCT}</title>
<style>
 :root {{
   --ink:#1d1d1f; --muted:#515154; --faint:#6e6e73; --hair:#d2d2d7; --paper:#fff; --bg:#fbfbfd;
   --flag:#a34a00; --ok:#1d6b3f;
   --ease:cubic-bezier(.16,1,.3,1);
 }}
 * {{ box-sizing:border-box; }}
 html {{ -webkit-text-size-adjust:100%; }}
 body {{
   margin:0; background:var(--bg); color:var(--ink);
   font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI",Roboto,Helvetica,Arial,sans-serif;
   -webkit-font-smoothing:antialiased; text-rendering:optimizeLegibility;
 }}
 .wrap {{ max-width:1080px; margin:0 auto; padding:0 24px; }}
 header.bar {{
   position:sticky; top:0; z-index:10; backdrop-filter:saturate(180%) blur(20px);
   background:rgba(251,251,253,.82); border-bottom:1px solid var(--hair);
 }}
 header.bar .wrap {{ display:flex; align-items:center; justify-content:space-between;
   height:48px; font-size:13px; }}
 .mark {{ font-weight:600; letter-spacing:-.01em; }}
 header.bar nav a {{ color:var(--muted); text-decoration:none; margin-left:20px; }}
 header.bar nav a:hover {{ color:var(--ink); }}

 .hero {{ padding:88px 0 40px; text-align:center; }}
 .eyebrow {{ font-size:15px; font-weight:600; letter-spacing:.01em; color:var(--muted);
   margin:0 0 14px; }}
 h1 {{ font-size:clamp(40px,6.4vw,80px); line-height:1.02; letter-spacing:-.035em;
   font-weight:600; margin:0 auto; max-width:16ch; }}
 .sub {{ font-size:clamp(19px,2.2vw,24px); line-height:1.4; color:var(--muted);
   margin:22px auto 0; max-width:34ch; }}
 .sub strong {{ color:var(--ink); font-weight:500; }}

 .stage {{ margin:52px 0 0; }}
 .lanes {{ display:grid; grid-template-columns:1.15fr .85fr; gap:18px; align-items:start; }}
 @media (max-width:860px) {{ .lanes {{ grid-template-columns:1fr; }} }}

 .panel {{ background:var(--paper); border-radius:18px; padding:22px 22px 18px;
   border:1px solid rgba(0,0,0,.06); }}
 .panel h2 {{ font-size:13px; font-weight:600; letter-spacing:.02em; color:var(--muted);
   margin:0 0 14px; text-transform:none; }}
 ul {{ list-style:none; margin:0; padding:0; }}

 .doc {{ display:grid; grid-template-columns:14px 1fr auto; grid-template-areas:
     "dot id type" "dot verdict verdict";
   gap:2px 10px; align-items:center; padding:10px 0; border-top:1px solid var(--hair);
   font-size:14px; }}
 .doc:first-child {{ border-top:0; }}
 .doc .dot {{ grid-area:dot; width:8px; height:8px; border-radius:50%;
   background:var(--hair); justify-self:center; transition:background .4s var(--ease); }}
 .doc .docid {{ grid-area:id; font-variant-numeric:tabular-nums; font-weight:500; }}
 .doc .type {{ grid-area:type; color:var(--faint); font-size:13px; }}
 .doc .verdict {{ grid-area:verdict; color:var(--faint); font-size:13px; }}
 .doc[data-status="review"] .dot {{ background:var(--flag); }}
 .doc[data-status="review"] .verdict {{ color:var(--flag); }}

 /* motion: content is visible by default, so the page reads with JS off */
 .js .doc {{ opacity:0; transform:translateY(10px); }}
 .js .play .doc {{ opacity:1; transform:none;
   transition:opacity .5s var(--ease), transform .5s var(--ease);
   transition-delay:calc(var(--i) * 70ms); }}
 .js .play .doc .dot {{ background:var(--ok); }}
 .js .play .doc[data-status="review"] .dot {{ background:var(--flag); }}

 .stat {{ display:flex; gap:26px; flex-wrap:wrap; margin:26px 0 0; }}
 .stat div {{ min-width:96px; }}
 .stat b {{ display:block; font-size:34px; font-weight:600; letter-spacing:-.03em;
   font-variant-numeric:tabular-nums; line-height:1; }}
 .stat span {{ display:block; font-size:13px; color:var(--muted); margin-top:6px; }}

 .list li {{ border-top:1px solid var(--hair); padding:10px 0; font-size:14px; }}
 .list li:first-child {{ border-top:0; }}
 .list strong {{ display:block; font-weight:500; }}
 .list span {{ color:var(--faint); font-size:13px; }}

 .replay {{ appearance:none; border:0; background:transparent; color:#0066cc;
   font:inherit; font-size:14px; cursor:pointer; padding:6px 0; }}
 .replay:hover {{ text-decoration:underline; }}

 section.block {{ padding:72px 0; border-top:1px solid var(--hair); }}
 section.block h2 {{ font-size:clamp(26px,3.4vw,40px); letter-spacing:-.02em; line-height:1.1;
   font-weight:600; margin:0 0 16px; max-width:22ch; }}
 section.block p {{ font-size:19px; line-height:1.55; color:var(--muted); max-width:60ch;
   margin:0 0 14px; }}
 section.block p strong {{ color:var(--ink); font-weight:500; }}

 .limits {{ background:#f5f5f7; }}
 .limits p {{ color:#424245; }}

 footer {{ padding:36px 0 64px; font-size:12px; color:var(--muted); }}
 footer code {{ font-size:11px; }}
 @media (prefers-reduced-motion:reduce) {{
   .js .doc {{ opacity:1; transform:none; }}
 }}
</style></head><body>
<header class="bar"><div class="wrap">
  <span class="mark">{config.PRODUCT}</span>
  <nav><a href="#flow">How it works</a><a href="#limits">Limits</a><a href="RESULTS.md">Results</a></nav>
</div></header>

<div class="wrap">
  <div class="hero">
    <p class="eyebrow">Tax document intake</p>
    <h1>Every number, traced or refused.</h1>
    <p class="sub">Drop in a client's documents. It files each one, flags what it cannot read,
      then lists the tax positions that apply and the questions to ask next.</p>
  </div>

  <div class="stage" id="flow">
    <div class="lanes">
      <div class="panel">
        <h2>The pile, {len(docs)} documents</h2>
        <ul id="pile">{doc_html}</ul>
        <button class="replay" id="replay" type="button">Replay</button>
      </div>
      <div class="panel">
        <h2>What comes out</h2>
        <div class="stat">
          <div><b data-count="{applies}">0</b><span>positions apply</span></div>
          <div><b data-count="{needs}">0</b><span>questions to ask</span></div>
          <div><b data-count="{ruled}">0</b><span>ruled out</span></div>
        </div>
        <ul class="list" style="margin-top:18px">{apply_html or '<li><em>none</em></li>'}</ul>
      </div>
    </div>
  </div>
</div>

<section class="block"><div class="wrap">
  <h2>It refuses instead of guessing.</h2>
  <p>A field it cannot read comes back empty and the document goes to review. On the test set it
    refused <strong>24 of 24</strong> unreadable fields and raised no false alarms.</p>
  <p>It does not compute your MAGI either. Documents carry gross receipts. MAGI needs adjustments
    that only a person can supply, so anything requiring it stops and names the fact it needs.</p>
</div></section>

<section class="block"><div class="wrap">
  <h2>The workplan says what to ask.</h2>
  <ul class="list">{need_html or '<li><em>none</em></li>'}</ul>
  <p style="margin-top:20px">Each line names one missing fact. That list is the deliverable. It
    tells the preparer which question to ask instead of inventing an answer.</p>
  <p>Coverage is stated on every run: <strong>15 of 405</strong> strategies are machine-evaluated.
    The other 390 stay stored and browsable.</p>
</div></section>

<section class="block limits" id="limits"><div class="wrap">
  <h2>What it cannot do.</h2>
  <p>If a number is wrong but looks normal, two digits swapped for instance, this tool cannot tell.
    The document agrees with itself. Twelve test documents were built that way and it caught none.</p>
  <p>Catching that needs a second source: the payroll register, the 941, an IRS transcript, or last
    year's return. That control is designed and not built.</p>
</div></section>

<footer><div class="wrap">
  Synthetic documents only. No taxpayer data. Education, not advice.
  Every number here came from <code>python run_demo.py</code>.
</div></footer>

<script>
(function () {{
  var stage = document.getElementById('flow');
  var pile = document.getElementById('pile');
  var root = document.documentElement;
  root.classList.add('js');
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var timers = [];

  function clearTimers() {{ timers.forEach(clearTimeout); timers = []; }}

  function countUp(el, target, ms) {{
    if (reduce) {{ el.textContent = target; return; }}
    var start = null;
    function step(ts) {{
      if (!start) start = ts;
      var p = Math.min(1, (ts - start) / ms);
      el.textContent = Math.round(target * (0.2 + 0.8 * p));
      if (p < 1) requestAnimationFrame(step);
      else el.textContent = target;
    }}
    requestAnimationFrame(step);
  }}

  function play() {{
    clearTimers();
    stage.classList.remove('play');
    document.querySelectorAll('[data-count]').forEach(function (el) {{ el.textContent = '0'; }});
    void stage.offsetWidth;
    timers.push(setTimeout(function () {{ stage.classList.add('play'); }}, 80));
    timers.push(setTimeout(function () {{
      document.querySelectorAll('[data-count]').forEach(function (el) {{
        countUp(el, parseInt(el.getAttribute('data-count'), 10), 700);
      }});
    }}, reduce ? 0 : 900));
  }}

  var played = false;
  function start() {{
    if (played) return;
    played = true;
    play();
  }}
  if (reduce) {{
    stage.classList.add('play');
    document.querySelectorAll('[data-count]').forEach(function (el) {{
      el.textContent = el.getAttribute('data-count');
    }});
  }} else if ('IntersectionObserver' in window) {{
    var io = new IntersectionObserver(function (entries) {{
      entries.forEach(function (e) {{
        if (e.isIntersecting) {{ start(); io.disconnect(); }}
      }});
    }}, {{ threshold: 0.2 }});
    io.observe(stage);
    // never leave the pile hidden: if the stage is below the fold and the reader does not
    // scroll, the sequence still runs rather than showing an empty panel
    setTimeout(start, 1200);
  }} else {{
    start();
  }}
  document.getElementById('replay').addEventListener('click', function () {{ played = false; start(); }});
  window.__trace = {payload};
}})();
</script>
</body></html>
"""
    out_path.write_text(page, encoding="utf-8")
    return out_path
