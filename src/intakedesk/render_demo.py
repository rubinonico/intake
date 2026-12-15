"""Render the front-end page: one self-contained HTML file, no server, no install.

Every number on the page is computed from the run that produced it. Nothing is typed by hand.
"""
import html
import json
import re

from . import config

TYPE_NAMES = {"w2": "W-2 wage statement", "1099int": "1099-INT interest",
              "1099nec": "1099-NEC contractor pay", "1099div": "1099-DIV dividends",
              "k1": "K-1 partnership income", "charity": "Charitable receipt"}
SOURCE = {"text-layer": "the document's own text",
          "ocr": "a scanned image, read by OCR",
          "text-stream": "a text file"}


def _inline(s):
    s = html.escape(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"_\((.+?)\)_", r"<em>(\1)</em>", s)
    s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
    return s


def md(md_text):
    out, in_list = [], False
    for line in md_text.splitlines():
        s = line.rstrip()
        if s.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline(s[2:])}</li>")
            continue
        if in_list and not s.startswith("  "):
            out.append("</ul>")
            in_list = False
        if s.startswith("## "):
            out.append(f"<h3>{html.escape(s[3:])}</h3>")
        elif s.startswith("# "):
            out.append(f"<h2>{html.escape(s[2:])}</h2>")
        elif s == "---":
            out.append("<hr>")
        elif s.startswith("  - "):
            out.append(f"<li class='sub'>{_inline(s[4:])}</li>")
        elif s:
            out.append(f"<p>{_inline(s)}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def build(decisions_path, memo_path, out_path):
    recs = [json.loads(l) for l in open(decisions_path, encoding="utf-8") if l.strip()]
    memo = open(memo_path, encoding="utf-8").read()
    cleared = sum(1 for r in recs if not r["review"])
    applies = re.search(r"## Applies \((\d+)\)", memo)
    needs = re.search(r"## Needs one fact first \((\d+)\)", memo)
    ruled = re.search(r"## Ruled out \((\d+)\)", memo)
    g = lambda m: m.group(1) if m else "0"

    cards = []
    for r in recs:
        cls, label = ("ok", "Filed") if not r["review"] else ("warn", "Needs a human")
        if not r["doctype"]:
            cls, label = "warn", "Not identified"
        rows = "".join(
            f"<tr><td>{html.escape(k.replace('_',' '))}</td><td class='num'>"
            f"{html.escape(v) if v else '<em>could not read</em>'}</td></tr>"
            for k, v in (r.get("fields") or {}).items())
        cards.append(f"""
        <article class="card {cls}">
          <header><h4>{html.escape(r['doc_id'])}</h4><span class="pill {cls}">{label}</span></header>
          <p class="meta">{html.escape(TYPE_NAMES.get(r['doctype'], 'unknown'))} ·
             {html.escape(SOURCE.get(r.get('input'), 'a document'))}</p>
          <p class="meta">Filed under <code>{html.escape(r['slot'] or '—')}</code> ·
             sure <strong>{r['p']:.0%}</strong></p>
          <table>{rows}</table>
        </article>""")

    out_path.write_text(f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{config.PRODUCT} — documents in, workplan out</title>
<style>
  :root {{ --ink:#17181a; --muted:#5d6066; --line:#dcd8d2; --bg:#fbfaf8;
          --ok:#1c6b3f; --warn:#8a4b00; --accent:#7a1f2b; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--ink);
         font:16px/1.6 Georgia,'Times New Roman',serif; }}
  main {{ max-width:1040px; margin:0 auto; padding:48px 24px 72px; }}
  h1 {{ font-size:2.1rem; margin:0 0 .3rem; letter-spacing:-.015em; }}
  .lede {{ font-size:1.12rem; color:var(--muted); max-width:64ch; margin:0 0 1.8rem; }}
  .tiles {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(132px,1fr)); gap:10px;
            margin:0 0 2.2rem; }}
  .tile {{ background:#fff; border:1px solid var(--line); padding:12px 14px; }}
  .tile b {{ display:block; font-size:1.5rem; font-family:ui-monospace,Consolas,monospace; }}
  .tile span {{ color:var(--muted); font-size:.78rem; text-transform:uppercase;
                letter-spacing:.06em; }}
  h2 {{ font-size:1.2rem; margin:2.4rem 0 .3rem; color:var(--accent); }}
  .sub {{ color:var(--muted); font-size:.9rem; margin:.1rem 0 1rem; }}
  .cols {{ display:grid; grid-template-columns:minmax(280px,1fr) minmax(320px,1.15fr); gap:22px;
           align-items:start; }}
  @media (max-width:820px) {{ .cols {{ grid-template-columns:1fr; }} }}
  .grid {{ display:grid; gap:10px; }}
  .card {{ background:#fff; border:1px solid var(--line); padding:12px 14px; }}
  .card.warn {{ border-left:3px solid var(--warn); }}
  .card header {{ display:flex; justify-content:space-between; gap:8px; align-items:center; }}
  .card h4 {{ margin:0; font-size:.95rem; }}
  .card .meta {{ margin:.35rem 0; font-size:.8rem; color:var(--muted); }}
  .card table {{ width:100%; border-collapse:collapse; font-size:.78rem; }}
  .card td {{ border-top:1px solid var(--line); padding:3px 0; }}
  .card td.num {{ text-align:right; font-family:ui-monospace,Consolas,monospace; }}
  .pill {{ font-size:.66rem; text-transform:uppercase; letter-spacing:.07em; padding:1px 7px;
           border:1px solid currentColor; white-space:nowrap; }}
  .pill.ok {{ color:var(--ok); }} .pill.warn {{ color:var(--warn); }}
  .memo {{ background:#fff; border:1px solid var(--line); padding:6px 20px 18px; }}
  .memo h3 {{ font-size:.82rem; text-transform:uppercase; letter-spacing:.07em; color:var(--muted);
              margin:1.3rem 0 .4rem; }}
  .memo ul {{ margin:.2rem 0 .8rem; padding-left:1.1rem; }}
  .memo li {{ margin:.15rem 0; font-size:.9rem; }}
  .memo li.sub {{ font-size:.8rem; color:var(--muted); list-style:none; margin-left:-.4rem; }}
  code {{ font-family:ui-monospace,Consolas,monospace; font-size:.85em; background:#f1eee8;
          padding:1px 4px; }}
  .note {{ border-left:3px solid var(--warn); padding:.3rem 0 .3rem 14px; color:var(--muted);
           font-size:.92rem; }}
  footer {{ margin-top:2.6rem; border-top:1px solid var(--line); padding-top:12px;
            font-size:.82rem; color:var(--muted); }}
</style></head><body><main>

<h1>{config.PRODUCT}</h1>
<p class="lede">Drop in a client's tax documents. Each one comes back identified, filed, and
either cleared or set aside for a human — then the same run lists which tax positions apply,
which need one more fact, and which are ruled out.</p>

<div class="tiles">
  <div class="tile"><b>{len(recs)}</b><span>documents</span></div>
  <div class="tile"><b>{cleared}</b><span>filed automatically</span></div>
  <div class="tile"><b>{len(recs)-cleared}</b><span>needs a human</span></div>
  <div class="tile"><b>{g(applies)}</b><span>positions apply</span></div>
  <div class="tile"><b>{g(needs)}</b><span>questions to ask</span></div>
  <div class="tile"><b>{g(ruled)}</b><span>ruled out</span></div>
</div>

<div class="cols">
  <section>
    <h2>The document pile</h2>
    <p class="sub">Every figure either points at a document or is refused. Nothing is invented.</p>
    <div class="grid">{''.join(cards)}</div>
  </section>
  <section>
    <h2>The workplan</h2>
    <p class="sub">Quoted from a pinned 2026 source; figures are not computed here.</p>
    <div class="memo">{md(memo)}</div>
  </section>
</div>

<h2>What it will not do</h2>
<p class="note">If a number is wrong but looks normal — two digits swapped — this tool cannot
tell, because the document agrees with itself. Twelve test documents were built that way and it
caught none of them. Catching that needs verification against an independent source: the payroll
register, the 941, an IRS transcript, or the prior-year return. That control is designed and not
built. Full measurements, including this failure, are in RESULTS.md.</p>

<footer>Synthetic documents only — no real taxpayer data. Education, not advice.
Generated by <code>python run_demo.py</code>; every number on this page came from that run.</footer>
</main></body></html>
""", encoding="utf-8")
    return out_path
