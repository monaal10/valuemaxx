ROWS = [("Ticket resolved","1,204","$1.62","Support reply"),
        ("Deal closed won","38","$41.90","Outreach draft"),
        ("Candidate screened","512","$0.94","Résumé screener"),
        ("Invoice paid","806","$0.31","Dunning email")]
TASKS = [("Support reply","workers/support/reply.py:41","47%","$3,910"),
         ("Résumé screener","hiring/screen.py:88","26%","$2,140"),
         ("Outreach draft","crm/outreach/compose.ts:210","19%","$1,590"),
         ("Dunning email","billing/dunning.py:16","8%","$600")]
H = [34,52,41,60,48,55,38,66,58,44,71,62,50,68,57,74,49,63,55,70,46,59,67,52,61,73,58,64,69,77]

def head(fonts, css):
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><script src="./support.js"></script></head><body><x-dc>
<helmet>
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?{fonts}&display=swap">
  <style>
    body {{ margin: 0; }}
{css}
  </style>
</helmet>
"""

TAIL = """</x-dc>
<script data-dc-script data-props='{"$preview":{"width":1440,"height":900}}'>
class Component extends DCLogic {}
</script>
</body></html>
"""

def bars(fill, gap, radius="2px 2px 0 0", h=62, gapw="5px"):
    inner = "".join(
        f'<div style="flex:1 1 0;height:{v}%;border-radius:{radius};background:{gap if i==11 else fill};"></div>'
        for i, v in enumerate(H))
    return f'<div style="display:flex;align-items:flex-end;gap:{gapw};height:{h}px;">{inner}</div>'
