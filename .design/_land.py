GROUND, INK, DIM, FAINT = "#d7d7d0", "#16161a", "#55565c", "#83848a"
RULE, PAPER, PASS, RUST = "rgba(22,22,26,0.14)", "#e6e6e0", "#1f7a52", "#b3502c"
FONTS = ("family=Instrument+Serif:ital@0;1&family=Geist:wght@400;500"
         "&family=Geist+Mono:wght@400;500")

BASE = f"""    body {{ margin:0; }}
    a {{ color:{INK}; }}
    .k {{ font-family:'Geist Mono',ui-monospace,monospace; font-size:10.5px; letter-spacing:0.09em;
         text-transform:uppercase; color:{FAINT}; }}
    .m {{ font-family:'Geist Mono',ui-monospace,monospace; }}
    /* Weight 400 with tight negative tracking is what makes a display serif read as
       confident rather than decorative. */
    .fig {{ font-family:'Instrument Serif',Georgia,serif; font-weight:400; letter-spacing:-0.037em; }}
    .pill {{ border-radius:999px; border:0; font:inherit; font-size:13.5px; padding:11px 22px;
            cursor:pointer; font-family:'Geist',system-ui,sans-serif; }}
    .pill-solid {{ background:{INK}; color:{GROUND}; }}
    /* Corner brackets instead of a border: the secondary action reads as a drafting mark
       rather than a second button competing with the first. */
    .pill-ghost {{ background:transparent; color:{INK}; position:relative; padding:11px 24px; }}
    .pill-ghost::before, .pill-ghost::after {{
      content:""; position:absolute; width:9px; height:9px; border:1px solid {INK}; opacity:0.45; }}
    .pill-ghost::before {{ left:0; top:0; border-right:0; border-bottom:0; }}
    .pill-ghost::after {{ right:0; bottom:0; border-left:0; border-top:0; }}
    .navpill {{ background:rgba(255,255,255,0.42); border-radius:999px; padding:9px 8px;
               display:flex; align-items:center; gap:4px; }}
    .navlink {{ font-family:'Geist',system-ui,sans-serif; font-size:13px; color:{DIM};
               padding:5px 13px; border-radius:999px; text-decoration:none; }}
    @media (prefers-reduced-motion: reduce) {{ * {{ animation: none !important; }} }}"""

def shell(extra_css, hero, title_note=""):
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><script src="./support.js"></script></head><body><x-dc>
<helmet>
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?{FONTS}&display=swap">
  <style>
{BASE}
{extra_css}
  </style>
</helmet>
<div style="width:1440px;height:900px;position:relative;overflow:hidden;background:{GROUND};
  color:{INK};font-family:'Geist',system-ui,sans-serif;">

  <header style="position:absolute;top:22px;left:0;right:0;display:flex;align-items:center;
    justify-content:space-between;padding:0 34px;z-index:5;">
    <div class="navpill">
      <a class="navlink" href="#">The problem</a>
      <a class="navlink" href="#">How it works</a>
      <a class="navlink" href="#">Turning it on</a>
    </div>
    <div class="navpill" style="padding:7px 7px 7px 16px;gap:10px;">
      <a class="navlink" href="#" style="padding:0;">Sign in</a>
      <button class="pill pill-solid" style="font-size:12.5px;padding:8px 16px;">Start free</button>
    </div>
  </header>

  {hero}
</div>
</x-dc>
<script data-dc-script data-props='{{"$preview":{{"width":1440,"height":900}}}}'>
class Component extends DCLogic {{}}
</script>
</body></html>
"""
