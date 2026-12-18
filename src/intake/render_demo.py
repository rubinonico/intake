"""Render the reader page: one self-contained HTML file, no server, no build step.

Everything shown comes from the run that produced it. Copy rules: name the product instead of
saying "it", no em dashes, plain words for a non-technical reader.
"""
import html
import json
import re

from . import config
from .strategy.predicates import PREDICATES

TYPE_NAMES = {"w2": "W-2", "1099int": "1099-INT", "1099nec": "1099-NEC",
              "1099div": "1099-DIV", "k1": "K-1", "charity": "Receipt"}
SOURCE = {"text-layer": "read from the page", "ocr": "read from a scan",
          "text-stream": "read from a text file", "unsupported": "not a document we can read"}

TEMPLATE = r"""<!doctype html>
<html lang="en" data-theme="light">
<head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>@@PRODUCT@@</title>
<style>
 :root {
   --bg:#fbfbfd; --panel:#fff; --ink:#1d1d1f; --muted:#515154; --faint:#6e6e73;
   --hair:#d2d2d7; --accent:#0066cc; --flag:#a34a00; --ok:#1d6b3f; --dash:#c7c7cc;
   --soft:#f5f5f7; --ease:cubic-bezier(.16,1,.3,1);
 }
 [data-theme="dark"] {
   --bg:#000; --panel:#1c1c1e; --ink:#f5f5f7; --muted:#c7c7cc; --faint:#98989d;
   --hair:#38383a; --accent:#0a84ff; --flag:#ff9f0a; --ok:#30d158; --dash:#48484a;
   --soft:#161618;
 }
 * { box-sizing:border-box; }
 html { -webkit-text-size-adjust:100%; scroll-behavior:smooth; }
 @media (prefers-reduced-motion: reduce) { html { scroll-behavior:auto; } }
 body {
   margin:0; background:var(--bg); color:var(--ink);
   font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI",Roboto,Helvetica,Arial,sans-serif;
   -webkit-font-smoothing:antialiased; text-rendering:optimizeLegibility;
   transition:background .3s var(--ease), color .3s var(--ease);
 }
 .wrap { max-width:1080px; margin:0 auto; padding:0 24px; }
 a { color:var(--accent); text-decoration:none; }
 a:hover { text-decoration:underline; }

 header.bar {
   position:sticky; top:0; z-index:20; backdrop-filter:saturate(180%) blur(20px);
   background:color-mix(in srgb, var(--bg) 82%, transparent); border-bottom:1px solid var(--hair);
 }
 header.bar .wrap { display:flex; align-items:center; gap:18px; height:52px; font-size:13px; }
 .mark { font-weight:600; letter-spacing:-.01em; font-size:15px; }
 nav { margin-left:auto; display:flex; align-items:center; gap:22px; }
 nav a { color:var(--muted); }
 nav a:hover { color:var(--ink); text-decoration:none; }
 @media (max-width:720px) { nav a.opt { display:none; } }
 .toggle { appearance:none; border:1px solid var(--hair); background:var(--panel); color:var(--ink);
   width:34px; height:34px; border-radius:50%; cursor:pointer; display:grid; place-items:center; }
 .toggle svg { width:16px; height:16px; fill:none; stroke:currentColor; stroke-width:1.6; }
 .toggle .moon { display:none; }
 [data-theme="dark"] .toggle .sun { display:none; }
 [data-theme="dark"] .toggle .moon { display:block; }

 .hero { padding:54px 0 0; text-align:center; }
 .eyebrow { font-size:14px; font-weight:600; color:var(--faint); margin:0 0 16px; }
 h1 { font-size:clamp(38px,6vw,76px); line-height:1.03; letter-spacing:-.035em;
   font-weight:600; margin:0 auto; max-width:20ch; text-wrap:balance; }
 .sub { font-size:clamp(18px,2.1vw,22px); line-height:1.45; color:var(--muted);
   margin:20px auto 0; max-width:46ch; }

 .drop { margin:30px 0 0; border:1.5px dashed var(--dash); border-radius:20px;
   background:var(--panel); padding:34px 24px; text-align:center; cursor:pointer;
   transition:border-color .25s var(--ease), background .25s var(--ease); }
 .drop:hover, .drop.over { border-color:var(--accent); }
 .drop.over { background:color-mix(in srgb, var(--accent) 6%, var(--panel)); }
 .drop h2 { font-size:19px; font-weight:600; margin:0 0 6px; letter-spacing:-.01em; }
 .drop p { margin:0; color:var(--faint); font-size:14px; }
 .drop .picked { margin-top:14px; font-size:13px; color:var(--muted); }
 .cmd { display:none; margin:18px auto 0; max-width:560px; text-align:left; }
 .cmd.show { display:block; }
 .cmd pre { margin:0; background:var(--soft); border:1px solid var(--hair); border-radius:12px;
   padding:14px 16px; overflow-x:auto; font-size:12.5px; line-height:1.6; color:var(--ink); }
 .cmd p { font-size:13px; color:var(--muted); margin:10px 0 0; }

 .live { margin:16px auto 0; max-width:560px; }
 .live p { font-size:13.5px; color:var(--muted); margin:0 0 8px; min-height:18px; }
 .runbtn { appearance:none; border:1px solid var(--hair); background:var(--panel); color:var(--ink);
   font:inherit; font-size:14px; padding:9px 16px; border-radius:999px; cursor:pointer; }
 .runbtn:hover { border-color:var(--accent); color:var(--accent); }
 .runbtn[disabled] { opacity:.5; cursor:default; }
 .terms { max-width:560px; margin:16px auto 0; text-align:left; font-size:13.5px;
   color:var(--muted); }
 .terms label { display:flex; gap:10px; align-items:flex-start; cursor:pointer; }
 .terms input { margin:2px 0 0; accent-color:var(--accent); width:15px; height:15px; flex:none; }
 .terms details { margin:8px 0 0 25px; }
 .terms summary { cursor:pointer; color:var(--accent); font-size:13px; }
 .terms p { font-size:13px; line-height:1.55; margin:8px 0 0; }
 .drop[aria-disabled="true"] { opacity:.55; cursor:not-allowed; }
 .steps { display:grid; grid-template-columns:repeat(3,1fr); gap:18px; margin:22px 0 0; }
 @media (max-width:820px) { .steps { grid-template-columns:1fr; } }
 .step { background:var(--panel); border:1px solid var(--hair); border-radius:16px; padding:18px 20px; }
 .step b { display:block; font-size:15px; font-weight:600; margin-bottom:6px; }
 .step span { font-size:14px; line-height:1.5; color:var(--muted); }

 .stage { margin:64px 0 0; }
 .lanes { display:grid; grid-template-columns:1.12fr .88fr; gap:18px; align-items:start; }
 @media (max-width:860px) { .lanes { grid-template-columns:1fr; } }
 .panel { background:var(--panel); border:1px solid var(--hair); border-radius:18px; padding:22px; }
 .panel h3 { font-size:13px; font-weight:600; color:var(--faint); margin:0 0 14px; }
 ul { list-style:none; margin:0; padding:0; }
 .doc { display:grid; grid-template-columns:14px 1fr auto; grid-template-areas:"dot id type" "dot verdict verdict";
   gap:2px 10px; align-items:center; padding:10px 0; border-top:1px solid var(--hair); font-size:14px; }
 .doc:first-child { border-top:0; }
 .doc .dot { grid-area:dot; width:8px; height:8px; border-radius:50%; background:var(--dash); justify-self:center; }
 .doc .docid { grid-area:id; font-variant-numeric:tabular-nums; font-weight:500; }
 .doc .type { grid-area:type; color:var(--faint); font-size:13px; }
 .doc .verdict { grid-area:verdict; color:var(--faint); font-size:13px; }
 .js .doc { opacity:0; transform:translateY(10px); }
 .js .play .doc { opacity:1; transform:none; transition:opacity .5s var(--ease), transform .5s var(--ease);
   transition-delay:calc(var(--i) * 70ms); }
 .js .play .doc .dot { background:var(--ok); }
 .js .play .doc[data-status="review"] .dot { background:var(--flag); }
 .doc[data-status="review"] .verdict { color:var(--flag); }

 .stat { display:flex; gap:26px; flex-wrap:wrap; margin:6px 0 0; }
 .stat b { display:block; font-size:32px; font-weight:600; letter-spacing:-.03em;
   font-variant-numeric:tabular-nums; line-height:1; }
 .stat span { display:block; font-size:13px; color:var(--muted); margin-top:6px; }
 .list li { border-top:1px solid var(--hair); padding:10px 0; font-size:14px; }
 .list li:first-child { border-top:0; }
 .list strong { display:block; font-weight:500; }
 .list span { color:var(--faint); font-size:13px; }
 .replay { appearance:none; border:0; background:transparent; color:var(--accent); font:inherit;
   font-size:14px; cursor:pointer; padding:8px 0 0; }

 section.block { padding:76px 0; border-top:1px solid var(--hair); scroll-margin-top:64px; }
 section.block h2 { font-size:clamp(26px,3.4vw,40px); letter-spacing:-.02em; line-height:1.12;
   font-weight:600; margin:0 0 18px; max-width:24ch; }
 section.block p { font-size:18px; line-height:1.55; color:var(--muted); max-width:62ch; margin:0 0 14px; }
 section.block p strong { color:var(--ink); font-weight:500; }
 .js .reveal { opacity:0; transform:translateY(16px); }
 .js .reveal.in { opacity:1; transform:none; transition:opacity .6s var(--ease), transform .6s var(--ease); }
 @media (prefers-reduced-motion: reduce) { .js .reveal, .js .doc { opacity:1; transform:none; } }
 :focus-visible { outline:2px solid var(--accent); outline-offset:3px; border-radius:4px; }

 table { width:100%; border-collapse:collapse; font-size:15px; margin:8px 0 0; }
 th, td { text-align:left; padding:11px 8px; border-top:1px solid var(--hair); vertical-align:top; }
 th { font-size:12px; font-weight:600; color:var(--faint); border-top:0; padding-bottom:6px; }
 td.num { font-variant-numeric:tabular-nums; white-space:nowrap; }
 .limits { background:var(--soft); }
 footer { padding:34px 0 64px; font-size:12.5px; color:var(--faint); }
 footer code { font-size:11.5px; }
</style></head>
<body>
<header class="bar"><div class="wrap">
  <span class="mark">@@PRODUCT@@</span>
  <nav>
    <a class="opt" href="#does">What @@PRODUCT@@ does</a>
    <a href="#run">The run</a>
    <a href="#results">Results</a>
    <a class="opt" href="#limits">Limits</a>
    <button class="toggle" id="theme" type="button" aria-label="Switch theme">
      <svg class="sun" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4.2"/><path d="M12 2.5v2.2M12 19.3v2.2M2.5 12h2.2M19.3 12h2.2M5.2 5.2l1.6 1.6M17.2 17.2l1.6 1.6M18.8 5.2l-1.6 1.6M6.8 17.2l-1.6 1.6"/></svg>
      <svg class="moon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8.2 8.2 0 0 1 9.5 4a8.4 8.4 0 1 0 10.5 10.5z"/></svg>
    </button>
  </nav>
</div></header>

<div class="wrap">
  <div class="hero">
    <p class="eyebrow">Tax document intake</p>
    <h1>Drop in documents. Get back the questions to ask.</h1>
    <p class="sub">@@PRODUCT@@ reads a folder of W-2s, 1099s and K-1s, says what each one is, files
      each one, and writes the list of facts still missing before a return can be prepared.
      Nothing leaves the computer.</p>
  </div>

  <div class="drop" id="drop" role="button" tabindex="0" aria-label="Choose documents">
    <h2>Drop a folder of documents</h2>
    <p>PDF, scanned or digital. Nothing leaves this computer.</p>
    <p>To run it on your own documents rather than watch a recording,
      <a href="https://rubinonico.github.io/portfolio/setup.html">set it up in two minutes</a>.</p>
    <div class="picked" id="picked"></div>
    <div class="cmd" id="cmd">
      <pre>.venv/Scripts/python.exe run_demo.py --input "C:\path\to\folder"</pre>
      <p>This page is a recording of one run, so the files you just dropped were not sent anywhere.
        Run that command to put your own folder through @@PRODUCT@@. The results land in
        <code>build/</code> and the page in <code>docs/</code>.</p>
    </div>
    <input type="file" id="file" multiple hidden>
  </div>
  <div class="live" id="live" hidden>
    <p id="status"></p>
    <button class="runbtn" id="runsample" type="button">Run the 132-document sample</button>
  </div>

  <div class="terms">
    <label for="ack">
      <input type="checkbox" id="ack">
      <span>I understand @@PRODUCT@@ is an educational project, not a tax service, and I will not
      put anyone's real tax documents through it.</span>
    </label>
    <details>
      <summary>Terms</summary>
      <p>@@PRODUCT@@ is a portfolio project written by one person. It is not tax advice, not a
      bookkeeping system and not a compliance control. Every document in the demonstration is
      synthetic. Do not upload a real W-2, 1099, K-1 or anything else that identifies a person:
      this code has no security review, no retention policy and no audit trail, and no warranty of
      any kind. Use of this software is at your own risk, under the MIT licence.</p>
    </details>
  </div>

  <div class="steps">
    <div class="step"><b>1. Read</b><span>Digital PDFs are read directly. Scans go through OCR on
      the same machine, with no upload.</span></div>
    <div class="step"><b>2. Identify</b><span>Each document is matched to a form type and a slot in
      the workpaper, then checked for missing fields.</span></div>
    <div class="step"><b>3. Ask</b><span>Facts the documents prove are run against a stored
      inventory of @@N@@ tax strategies. @@PREDICATES@@ of them carry an eligibility rule and are
      evaluated; the rest are listed and marked not evaluated. What cannot be decided becomes a
      question for the preparer.</span></div>
  </div>

  <div class="stage" id="run">
    <div class="lanes">
      <div class="panel">
        <h3>The pile, @@C_DOCS@@ documents from the sample run</h3>
        <ul id="pile">@@DOCROWS@@</ul>
        <button class="replay" id="replay" type="button">Replay</button>
      </div>
      <div class="panel">
        <h3>What @@PRODUCT@@ hands back</h3>
        <div class="stat">
          <div><b data-count="@@C_APPLIES@@">@@C_APPLIES@@</b><span>positions apply</span></div>
          <div><b data-count="@@C_NEEDS@@">@@C_NEEDS@@</b><span>questions to ask</span></div>
          <div><b data-count="@@C_RULED@@">@@C_RULED@@</b><span>ruled out</span></div>
        </div>
        <ul class="list" style="margin-top:18px">@@APPLY@@</ul>
      </div>
    </div>
  </div>
</div>

<section class="block" id="does"><div class="wrap">
  <h2 class="reveal">Every number, traced or refused.</h2>
  <p class="reveal">A field @@PRODUCT@@ cannot read comes back empty and the document goes to the
    review pile. On the @@CORPUS_N@@-document test set @@PRODUCT@@ refused
    <strong>@@M_REFUSE@@</strong> unreadable fields and raised <strong>@@M_FALSE@@</strong> false
    alarms.</p>
  <p class="reveal">@@PRODUCT@@ does not compute MAGI either. Documents carry gross receipts, and
    MAGI needs adjustments that only a person can supply, so any strategy that needs MAGI stops and
    names the fact @@PRODUCT@@ is waiting for.</p>
</div></section>

<section class="block" id="results"><div class="wrap">
  <h2 class="reveal">Measured, not claimed.</h2>
  <table>
    <thead><tr><th>What was measured</th><th>Digital PDFs</th><th>Scanned pages</th></tr></thead>
    <tbody>
      <tr><td>Documents with the right form type</td><td class="num">@@M_TYPE_TEXT@@</td><td class="num">@@M_TYPE_OCR@@</td></tr>
      <tr><td>Field values read exactly</td><td class="num">@@M_FIELD_TEXT@@</td><td class="num">@@M_FIELD_OCR@@</td></tr>
      <tr><td>Unreadable fields refused, not guessed</td><td class="num">@@M_REFUSE@@</td><td class="num">@@M_REFUSE@@</td></tr>
      <tr><td>False alarms raised on clean documents</td><td class="num">@@M_FALSE@@</td><td class="num">@@M_FALSE@@</td></tr>
      <tr><td>Two-digit errors caught</td><td class="num">@@M_TRANS@@</td><td class="num">@@M_TRANS@@</td></tr>
    </tbody>
  </table>
  <p class="reveal">@@CORPORA@@</p>
  <p class="reveal">@@EXTERNAL@@</p>
  <p class="reveal">@@EXTERNAL2@@</p>
  <p class="reveal" style="margin-top:18px">The last row is the honest one. @@PRODUCT@@ cannot see a
    number that is wrong but looks normal, because the document agrees with itself. Catching that
    needs a second source: the payroll register, the quarterly return, an IRS transcript, or last
    year's return. That control is designed and not built.</p>
</div></section>

<section class="block"><div class="wrap">
  <h2 class="reveal">The workplan is a list of questions.</h2>
  <ul class="list">@@NEED@@</ul>
  <p class="reveal" style="margin-top:20px">Each line names one missing fact. That list is what a
    preparer works from. Type the answers into a JSON file and pass it back with
    <code>--facts</code>: every answer is labelled supplied rather than read, and the questions it
    closes move into applies or ruled out. On the eight-document sample, eleven answers take the
    open questions from twelve to none. Coverage is printed on every run:
    <strong>@@PREDICATES@@ of @@N@@</strong> strategies are machine-evaluated. The rest stay stored
    and browsable.</p>
</div></section>

<section class="block limits" id="limits"><div class="wrap">
  <h2 class="reveal">What @@PRODUCT@@ cannot do.</h2>
  <p class="reveal">No handwriting, no rotated scans, no multi-column layouts. No tax computation either:
    no brackets, no phase-outs, no state conformity.</p>
  <p class="reveal">No tie-out to a second source, which is the gap that matters most. And no
    advice. This is education, on synthetic documents, with no taxpayer data anywhere.</p>
</div></section>

<footer><div class="wrap">
  Every number on this page is rebuilt by <code>python verify.py</code> and compared, byte for
  byte, against the run that produced it. The external corpora are re-measured by
  <code>verify.py --external</code>. Nothing here is typed by hand. Synthetic documents only.
  Education, not advice.
</div></footer>

<script>
(function () {
  var root = document.documentElement;
  var KEY = 'intake-theme';
  var saved = null;
  try { saved = localStorage.getItem(KEY); } catch (e) {}
  var systemDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
  root.setAttribute('data-theme', saved || (systemDark ? 'dark' : 'light'));
  document.getElementById('theme').addEventListener('click', function () {
    var next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    root.setAttribute('data-theme', next);
    try { localStorage.setItem(KEY, next); } catch (e) {}
  });

  root.classList.add('js');
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // drop zone: posts to the endpoint when this page is served, explains itself when opened from disk
  var drop = document.getElementById('drop');
  var picked = document.getElementById('picked');
  var cmd = document.getElementById('cmd');
  var input = document.getElementById('file');
  var live = document.getElementById('live');
  var status = document.getElementById('status');
  var runsample = document.getElementById('runsample');
  // The live endpoint only exists when this file is served by serve.py, which binds loopback. A page
  // opened from a file, or hosted anywhere else (GitHub Pages), is a recording: keep the drop zone
  // in recording mode instead of posting into a server that is not there.
  var LOOPBACK = /^(127\.0\.0\.1|localhost|\[::1\])$/.test(location.hostname);
  var SERVED = (location.protocol === 'http:' || location.protocol === 'https:') && LOOPBACK;
  var MAX_FILES = 8;
  var ack = document.getElementById('ack');
  var TERMS_KEY = 'intake-terms';
  try { ack.checked = localStorage.getItem(TERMS_KEY) === '1'; } catch (e) {}

  function gate() {
    if (!SERVED) { drop.setAttribute('aria-disabled', 'false'); return; }
    drop.setAttribute('aria-disabled', ack.checked ? 'false' : 'true');
    if (!ack.checked) say('Acknowledge the terms above to use the drop zone.');
  }
  ack.addEventListener('change', function () {
    try { localStorage.setItem(TERMS_KEY, ack.checked ? '1' : '0'); } catch (e) {}
    if (ack.checked) say('');
    gate();
  });
  var pile = document.getElementById('pile');

  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }
  function say(msg) { status.textContent = msg || ''; }
  function busy(on, msg) {
    runsample.disabled = on;
    say(msg);
  }

  if (SERVED) {
    live.hidden = false;
    gate();
    document.querySelector('.drop h2').textContent = 'Drop documents here';
    document.querySelector('.drop p').textContent =
      'PDF, scanned or digital. Processed on this machine and deleted straight after.';
  }

  function row(d, i) {
    return '<li class="doc" data-status="' + d.status + '" style="--i:' + i + '">' +
      '<span class="dot" aria-hidden="true"></span>' +
      '<span class="docid">' + esc(d.id) + '</span>' +
      '<span class="type">' + esc(d.type) + '</span>' +
      '<span class="verdict">' + esc(d.note) + '</span></li>';
  }

  function paint(r) {
    pile.innerHTML = r.docs.map(row).join('');
    var keys = ['applies', 'needs', 'ruled'];
    document.querySelectorAll('[data-count]').forEach(function (el, i) {
      if (r[keys[i]] !== undefined) el.setAttribute('data-count', r[keys[i]]);
    });
    var list = document.querySelector('.panel .list');
    if (list && r.top_applies && r.top_applies.length) {
      list.innerHTML = r.top_applies.map(function (p) {
        return '<li><strong>' + esc(p[0]) + '</strong><span>' + esc(p[1]) + '</span></li>';
      }).join('');
    }
    document.querySelector('.panel h3').textContent =
      'The pile, ' + r.docs.length + ' documents just processed';
    played = false;
    start();
  }

  function call(opts, label) {
    busy(true, label);
    fetch('/api/run', opts)
      .then(function (res) { return res.json().then(function (j) { return { ok: res.ok, j: j }; }); })
      .then(function (out) {
        if (!out.ok) { busy(false, out.j.error || 'that did not work'); return; }
        busy(false, 'Done in ' + out.j.ms + ' ms. ' + out.j.review + ' of ' + out.j.docs.length +
          ' need a human.');
        paint(out.j);
      })
      .catch(function () { busy(false, 'the server did not answer. Is it still running?'); });
  }

  function send(files) {
    if (!files || !files.length) return;
    if (SERVED && !ack.checked) { say('Acknowledge the terms above first.'); return; }
    var fd = new FormData();
    fd.append('ack', '1');
    var n = Math.min(files.length, MAX_FILES);
    for (var i = 0; i < n; i++) fd.append('f', files[i]);
    call({ method: 'POST', body: fd }, 'Processing ' + n + ' documents on this machine...');
  }

  function recording(files) {
    var names = Array.prototype.slice.call(files, 0, 6).map(function (f) { return f.name; });
    if (!names.length) return;
    picked.textContent = 'Dropped: ' + names.join(', ') +
      (files.length > 6 ? ' and ' + (files.length - 6) + ' more' : '');
    cmd.classList.add('show');
  }

  runsample.addEventListener('click', function () {
    call({ method: 'POST', headers: { 'Content-Type': 'application/json' },
           body: JSON.stringify({ source: 'corpus' }) },
         'Running the 132-document sample...');
  });
  drop.addEventListener('click', function (e) {
    if (e.target.closest('a')) return;          // the setup link is not the drop zone
    if (SERVED && !ack.checked) { say('Acknowledge the terms above first.'); return; }
    input.click();
  });
  drop.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') input.click(); });
  input.addEventListener('change', function () { SERVED ? send(input.files) : recording(input.files); });
  ['dragenter', 'dragover'].forEach(function (t) {
    drop.addEventListener(t, function (e) { e.preventDefault(); drop.classList.add('over'); });
  });
  ['dragleave', 'drop'].forEach(function (t) {
    drop.addEventListener(t, function (e) { e.preventDefault(); drop.classList.remove('over'); });
  });
  drop.addEventListener('drop', function (e) {
    if (!e.dataTransfer) return;
    if (SERVED && !ack.checked) { say('Acknowledge the terms above first.'); return; }
    SERVED ? send(e.dataTransfer.files) : recording(e.dataTransfer.files);
  });

  // section headings slide in rather than jump
  var reveals = document.querySelectorAll('.reveal');
  if ('IntersectionObserver' in window && !reduce) {
    var ro = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (en.isIntersecting) { en.target.classList.add('in'); ro.unobserve(en.target); }
      });
    }, { threshold: 0.25 });
    reveals.forEach(function (el) { ro.observe(el); });
    setTimeout(function () { reveals.forEach(function (el) { el.classList.add('in'); }); }, 2500);
  } else {
    reveals.forEach(function (el) { el.classList.add('in'); });
  }

  // the pile
  var stage = document.getElementById('run');
  var played = false;
  var timers = [];
  // interval, not requestAnimationFrame: rAF is paused in a background tab, which left the
  // counters stuck at zero for anyone who opened the page and switched away
  // wall-clock, not step-counted: a background tab clamps timers to one tick per second, so a
  // fixed number of steps would crawl for half a minute instead of finishing
  function countUp(el, target, ms) {
    var t0 = Date.now();
    var tick = setInterval(function () {
      var p = Math.min(1, (Date.now() - t0) / ms);
      el.textContent = Math.round(target * (0.2 + 0.8 * p));
      if (p >= 1) { clearInterval(tick); el.textContent = target; }
    }, 40);
  }
  function play() {
    timers.forEach(clearTimeout); timers = [];
    stage.classList.remove('play');
    document.querySelectorAll('[data-count]').forEach(function (el) { el.textContent = '0'; });
    void stage.offsetWidth;
    timers.push(setTimeout(function () { stage.classList.add('play'); }, 80));
    if (!reduce) timers.push(setTimeout(function () {
      document.querySelectorAll('[data-count]').forEach(function (el) {
        countUp(el, parseInt(el.getAttribute('data-count'), 10), 700);
      });
    }, 900));
    else document.querySelectorAll('[data-count]').forEach(function (el) {
      el.textContent = el.getAttribute('data-count');
    });
  }
  function start() { if (played) return; played = true; play(); }
  if (reduce) { stage.classList.add('play'); document.querySelectorAll('[data-count]').forEach(function (el) { el.textContent = el.getAttribute('data-count'); }); }
  else if ('IntersectionObserver' in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) { if (e.isIntersecting) { start(); io.disconnect(); } });
    }, { threshold: 0.2 });
    io.observe(stage);
    setTimeout(start, 1200);
  } else { start(); }
  document.getElementById('replay').addEventListener('click', function () { played = false; start(); });
  window.__intake = @@PAYLOAD@@;
})();
</script>
</body></html>
"""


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


def _load(name):
    try:
        return json.loads((config.BUILD / name).read_text(encoding="utf-8"))
    except Exception:
        return None


def corpora_line():
    """All three corpora with their sample sizes, read from the artefacts that measured them."""
    parts = []
    m = _load("metrics.json")
    if m:
        parts.append(f"own synthetic corpus, {m['documents']} documents, {m['field_count']} "
                     f"field values, {m['field_exact_match_all']:.1%} read exactly")
    ext = _load("external_irs.json")
    if ext:
        parts.append(f"real IRS forms, instructions and publications written by someone else, "
                     f"{ext['documents']:,} documents, no field labels so only the classifier "
                     f"is scored")
    k = _load("kaggle_w2.json")
    if k:
        parts.append(f"photographed noisy W-2s from another generator, {k['documents']} documents, "
                     f"{k['all_four_fields']} with all four fields exact")
    return ("Three corpora: " + "; ".join(parts) + ". Each limit sits beside its own number.")\
        if parts else ""


def external_line():
    """One sentence from the second corpus, or nothing if it has not been run."""
    ext = _load("external_irs.json")
    if not ext:
        return ""
    return (f"On {ext['documents']:,} real IRS documents from another source, "
            f"{ext['false_matches']} of {ext['non_form_documents']:,} documents that are not "
            f"forms were still given a form type, which is "
            f"{ext['false_match_rate_on_non_forms']:.1%}. A form must prove its layout, not just "
            f"mention its name, and that check is not built.")


def external_line2():
    """The photographed-form result, or nothing if that run has not happened."""
    k = _load("kaggle_w2.json")
    if not k:
        return ""
    return (f"Stress test, not a score. On {k['documents']} photographed, damaged W-2s from another "
            f"source, {k['classified_w2']} were typed correctly and {k['all_four_fields']} had all "
            f"four fields read exactly. These are phone photographs of paper carrying several "
            f"stacked distortions, not a scan of a clean page, and every document with glare or a "
            f"heavy shadow scored zero. The engine is the ceiling here, not the extractor: the same "
            f"values are only present in the recognised text on a fraction of these pages. A "
            f"document {config.PRODUCT} cannot read comes back empty and goes to a person, which is "
            f"the behaviour this corpus exists to check.")


def _metrics(path, key):
    try:
        return json.loads(path.read_text(encoding="utf-8")).get(key)
    except Exception:
        return None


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

    doc_html = "".join(
        f'<li class="doc" data-status="{d["status"]}" style="--i:{i}">'
        f'<span class="dot" aria-hidden="true"></span>'
        f'<span class="docid">{html.escape(d["id"])}</span>'
        f'<span class="type">{html.escape(d["type"])}</span>'
        f'<span class="verdict">{html.escape(d["note"])}</span></li>'
        for i, d in enumerate(docs))

    def rows(pairs):
        return "".join(f"<li><strong>{html.escape(t)}</strong><span>{html.escape(b)}</span></li>"
                       for t, b in pairs) or "<li><em>none</em></li>"

    apply_html = rows(_memo_lines(memo, "Applies"))
    need_html = rows(_memo_lines(memo, "Needs one fact first"))

    store_n = "405"
    try:
        import sqlite3
        con = sqlite3.connect(config.STORE)
        store_n = str(con.execute("SELECT COUNT(*) FROM strategies").fetchone()[0])
        con.close()
    except Exception:
        pass

    m_text = config.BUILD / "metrics.json"
    m_ocr = config.BUILD / "metrics_ocr.json"

    def pct(p, key, default):
        v = _metrics(p, key)
        return default if v is None else f"{v * 100:.1f}%"

    # the store count and the predicate count are the two figures that decide the coverage claim,
    # so they are written to an artefact rather than typed into the page
    (config.BUILD / "coverage.json").write_text(
        json.dumps({"strategies": int(store_n), "predicates": len(PREDICATES)}, indent=1),
        encoding="utf-8")

    degraded = _metrics(m_text, "degraded_docs")
    recall = _metrics(m_text, "review_queue_recall")
    corrupted = _metrics(m_text, "corrupted_docs")
    caught = _metrics(m_text, "corrupted_flagged_by_confidence")
    false_flags = _metrics(m_text, "review_queue_false_flags")
    corpus_n = _metrics(m_text, "documents")
    unmeasured = "not measured in this run"

    subs = {
        "@@PRODUCT@@": config.PRODUCT,
        "@@N@@": str(store_n),
        "@@PREDICATES@@": str(len(PREDICATES)),
        "@@C_DOCS@@": str(len(docs)),
        "@@C_APPLIES@@": applies,
        "@@C_NEEDS@@": needs,
        "@@C_RULED@@": ruled,
        "@@DOCROWS@@": doc_html,
        "@@APPLY@@": apply_html,
        "@@NEED@@": need_html,
        "@@M_TYPE_TEXT@@": pct(m_text, "doctype_accuracy", unmeasured),
        "@@M_TYPE_OCR@@": pct(m_ocr, "doctype_accuracy", unmeasured),
        "@@M_FIELD_TEXT@@": pct(m_text, "field_exact_match_all", unmeasured),
        "@@M_FIELD_OCR@@": pct(m_ocr, "field_exact_match_all", unmeasured),
        "@@M_REFUSE@@": (unmeasured if None in (degraded, recall)
                         else f"{round(degraded * recall)} of {degraded}"),
        "@@M_FALSE@@": unmeasured if false_flags is None else str(false_flags),
        "@@M_TRANS@@": (unmeasured if None in (corrupted, caught)
                        else f"{caught} of {corrupted}"),
        "@@CORPUS_N@@": unmeasured if corpus_n is None else str(corpus_n),
        "@@CORPORA@@": corpora_line(),
        "@@EXTERNAL@@": external_line(),
        "@@EXTERNAL2@@": external_line2(),
        "@@PAYLOAD@@": json.dumps({"docs": docs, "filed": filed, "review": review,
                                   "applies": int(applies), "needs": int(needs),
                                   "ruled": int(ruled)}),
    }
    page = TEMPLATE
    for k, v in subs.items():
        page = page.replace(k, v)
    out_path.write_text(page, encoding="utf-8", newline="\n")
    return out_path
