"""Shared shell for the console artboards — same vocabulary as the landing page."""

GROUND, INK, DIM, FAINT = "#d7d7d0", "#16161a", "#55565c", "#83848a"
PAPER, RULE, PASS, RUST = "#f3f0e9", "rgba(22,22,26,0.13)", "#1f7a52", "#b3502c"
HAIR = "rgba(22,22,26,0.09)"
FONTS = ("family=Instrument+Serif:ital@0;1&family=Geist:wght@400;500"
         "&family=Geist+Mono:wght@400;500")

BASE = f"""    body {{ margin:0; }}
    .k {{ font-family:'Geist Mono',ui-monospace,monospace; font-size:9.5px; letter-spacing:0.1em;
         text-transform:uppercase; color:{FAINT}; }}
    .m {{ font-family:'Geist Mono',ui-monospace,monospace; font-variant-numeric:tabular-nums; }}
    .fig {{ font-family:'Instrument Serif',Georgia,serif; font-weight:400; letter-spacing:-0.035em; }}
    .pill {{ border-radius:999px; border:0; font:inherit; font-size:12.5px; padding:8px 17px;
            cursor:pointer; font-family:'Geist',system-ui,sans-serif; }}
    .pill-solid {{ background:{INK}; color:{GROUND}; }}
    .pill-ghost {{ background:transparent; color:{INK}; position:relative; padding:8px 19px; }}
    .pill-ghost::before, .pill-ghost::after {{
      content:""; position:absolute; width:8px; height:8px; border:1px solid {INK}; opacity:0.42; }}
    .pill-ghost::before {{ left:0; top:0; border-right:0; border-bottom:0; }}
    .pill-ghost::after {{ right:0; bottom:0; border-left:0; border-top:0; }}

    /* No cards. Rows are separated by a hairline and nothing else — the same move
       the landing page makes, and it is what keeps a dense table from reading as a
       stack of boxes. */
    .row {{ display:grid; align-items:center; gap:18px; padding:12px 0;
           border-bottom:1px solid {HAIR}; }}
    .row:last-child {{ border-bottom:0; }}
    .head {{ padding-bottom:9px; border-bottom:1px solid {RULE}; }}
    .name {{ font-family:'Instrument Serif',Georgia,serif; font-size:19px; letter-spacing:-0.02em;
            line-height:1.15; }}
    .path {{ font-family:'Geist Mono',ui-monospace,monospace; font-size:10.5px; color:{FAINT};
            margin-top:3px; }}
    .num {{ font-family:'Geist Mono',ui-monospace,monospace; font-size:13px;
           font-variant-numeric:tabular-nums; }}
    .tag {{ font-family:'Geist Mono',ui-monospace,monospace; font-size:9.5px; letter-spacing:0.08em;
           text-transform:uppercase; padding:3px 8px; border-radius:999px; white-space:nowrap; }}
    .tag-live {{ color:{PASS}; background:rgba(31,122,82,0.11); }}
    .tag-ramp {{ color:{INK}; background:rgba(22,22,26,0.07); }}
    .tag-idle {{ color:{FAINT}; background:rgba(22,22,26,0.05); }}
    .tag-warn {{ color:{RUST}; background:rgba(179,80,44,0.11); }}
    .navlink {{ font-family:'Geist',system-ui,sans-serif; font-size:13.5px; color:{DIM};
               text-decoration:none; display:block; padding:7px 12px; border-radius:8px; }}
    .navlink.on {{ color:{INK}; background:rgba(22,22,26,0.06); }}
    .mark i {{ position:absolute; width:3px; height:3px; border-radius:50%; background:{INK}; }}

    /* Panels lift off the ground the way the landing page's dashboard does: a warm
       near-white, a large radius, and one long soft shadow rather than a border. */
    .panel {{ background:{PAPER}; border-radius:18px; padding:22px 26px;
             box-shadow:0 1px 2px rgba(22,22,26,0.05), 0 26px 48px -30px rgba(22,22,26,0.40);
             border:1px solid rgba(255,255,255,0.55); box-sizing:border-box; }}
    .panel + .panel {{ margin-top:20px; }}
    .panel-title {{ display:flex; align-items:baseline; justify-content:space-between;
                   gap:20px; padding-bottom:12px; border-bottom:1px solid {HAIR}; }}"""


def shell(title: str, caption: str, current: str, body: str, extra_css: str = "",
          action: str = "") -> str:
    nav = "".join(
        f'<a class="navlink{" on" if n == current else ""}" href="#">{n}</a>'
        for n in ("Tasks", "Outcomes", "Setup"))
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><script src="./support.js"></script></head><body><x-dc>
<helmet>
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?{FONTS}&display=swap">
  <style>
{BASE}
{extra_css}
  </style>
</helmet>
<div style="width:1440px;height:900px;display:flex;background:{GROUND};color:{INK};
  font-family:'Geist',system-ui,sans-serif;overflow:hidden;">

  <aside style="width:196px;flex:none;padding:24px 14px;display:flex;flex-direction:column;
    box-sizing:border-box;">
    <div style="display:flex;align-items:center;gap:9px;padding:0 12px 26px;">
      <span class="mark" style="position:relative;display:block;width:16px;height:16px;flex:none;">
        <i style="left:0;top:6px"></i><i style="left:6px;top:0"></i><i style="left:6px;top:6px"></i>
        <i style="left:6px;top:12px"></i><i style="left:12px;top:3px"></i><i style="left:12px;top:9px"></i>
      </span>
      <span class="m" style="font-size:13px;">valuemaxx</span>
    </div>
    {nav}
    <div style="margin-top:auto;padding:0 12px;">
      <div class="k" style="margin-bottom:6px;">Workspace</div>
      <div style="font-size:13px;">Northwind</div>
      <div class="k" style="margin-top:16px;">Sign out</div>
    </div>
  </aside>

  <main style="flex:1;min-width:0;padding:26px 34px 0;box-sizing:border-box;overflow:hidden;">
    <header style="display:flex;align-items:flex-end;justify-content:space-between;gap:24px;
      padding-bottom:20px;">
      <div>
        <div class="k" style="margin-bottom:7px;">{caption}</div>
        <h1 class="fig" style="margin:0;font-size:40px;line-height:1;">{title}</h1>
      </div>
      {action}
    </header>
    {body}
  </main>
</div>
</x-dc>
<script data-dc-script data-props='{{"$preview":{{"width":1440,"height":900}}}}'>
class Component extends DCLogic {{}}
</script>
</body></html>
"""
