import pathlib

import _app as app

INK, DIM, FAINT, PASS, RUST, HAIR, RULE = (
    app.INK,
    app.DIM,
    app.FAINT,
    app.PASS,
    app.RUST,
    app.HAIR,
    app.RULE,
)

BRAND = {"stripe": "#635BFF", "hubspot": "#FF7A59", "salesforce": "#00A1E0"}
CONN = [
    ("stripe", "invoice_paid · charge_succeeded", "1,204 last 30 days", "live"),
    ("hubspot", "deal → closedwon", "68 last 30 days", "live"),
    ("salesforce", "opportunity → won", "waiting for the first event", "idle"),
]

# The marks come from their own files rather than being scraped back out of a
# generated page — that coupling broke the moment the page's generator went.
paths = {n: pathlib.Path(f"_icon_{n}.txt").read_text().strip() for n in BRAND}

conn_rows = "".join(
    f'<div class="row conn">'
    f'<div style="display:flex;align-items:center;gap:12px;">'
    f'<svg viewBox="0 0 24 24" width="19" height="19" fill="{BRAND[n]}"><path '
    f'd="{paths[n]}"/></svg>'
    f'<span style="font-size:14px;">{n}</span></div>'
    f'<div class="m" style="font-size:12px;color:{DIM};">{ev}</div>'
    f'<div class="m" style="font-size:12px;color:{FAINT};">{vol}</div>'
    f'<div><span class="tag tag-{t}">{"receiving" if t == "live" else "no events yet"}</span></div>'
    f"</div>"
    for n, ev, vol, t in CONN
)

KEYS = [
    ("openai", "prod", "sk-…7f2a", "12 Aug"),
    ("anthropic", "prod", "sk-ant-…9c14", "12 Aug"),
    ("google", "staging", "AIza…b8", "27 Aug"),
]
key_rows = "".join(
    f'<div class="row key"><span style="font-size:14px;">{p}</span>'
    f'<span class="m" style="font-size:12px;color:{DIM};">{lab}</span>'
    f'<span class="m" style="font-size:12px;color:{FAINT};">{k}</span>'
    f'<span class="m" style="font-size:12px;color:{FAINT};">{d}</span>'
    f'<span class="k" style="text-align:right;color:{INK};">Replace</span></div>'
    for p, lab, k, d in KEYS
)

css = f"""
    .conn {{ grid-template-columns: 170px minmax(0,1fr) 190px 130px; }}
    .conn > div:last-child {{ text-align:right; }}
    .key {{ grid-template-columns: 150px 110px minmax(0,1fr) 90px 80px; }}
    .code {{ font-family:'Geist Mono',ui-monospace,monospace; font-size:11.5px; line-height:1.8;
            background:rgba(22,22,26,0.045); border:1px solid {HAIR}; border-radius:10px;
            padding:15px 17px; margin:0; color:{INK};
            white-space:pre-wrap; overflow-wrap:anywhere; }}
    .swap {{ background:rgba(31,122,82,0.16); border-radius:3px; padding:1px 3px; }}
"""

body = f"""
    <div style="display:grid;grid-template-columns:minmax(0,1fr) 404px;gap:44px;">
      <div>
        <div class="panel">
        <div class="row head conn"><span class="k">Connected app</span>
          <span class="k">What we listen for</span><span class="k">Volume</span>
          <span class="k" style="text-align:right;">State</span></div>
        {conn_rows}
        <div style="padding-top:14px;">
          <button class="pill pill-ghost">Connect another app</button>
        </div></div>

        <div class="panel">
          <div class="row head key"><span class="k">Provider key</span><span class="k">Label</span>
            <span class="k">Key</span><span class="k">Added</span><span class="k"></span></div>
          {key_rows}
          <div style="padding-top:14px;">
            <button class="pill pill-ghost">Add a key</button>
          </div>
        </div>
      </div>

      <div>
        <div class="panel">
        <div class="k" style="margin-bottom:10px;">Point your calls at us</div>
        <pre class="code">client = OpenAI(
  base_url=<span class="swap">"https://gw.valuemaxx.dev/openai/v1"</span>,
  api_key=VMX_KEY,
  default_headers={{"x-vmx-run-id": ticket_id}},
)</pre>

        <div class="k" style="margin:24px 0 10px;">Tell us when it worked</div>
        <pre class="code">POST /v1/outcome
{{ "name": "ticket_resolved",
  "run_id": ticket_id, "value": 129.00 }}</pre>

        <div style="margin-top:24px;padding-top:18px;border-top:1px solid {RULE};">
          <div class="k" style="margin-bottom:6px;">Your key</div>
          <div class="m" style="font-size:12.5px;">vmx_live_8f31…c04a</div>
          <div style="font-size:12.5px;color:{DIM};line-height:1.5;margin-top:10px;">
            Your provider keys never leave your request. We forward on them and
            keep the cost, not the content.</div>
        </div>
        </div>
      </div>
    </div>
"""

pathlib.Path("AppSetup.dc.html").write_text(
    app.shell("Setup", "Keys, connections, and the two calls", "Setup", body, css)
)
print("wrote AppSetup.dc.html")
