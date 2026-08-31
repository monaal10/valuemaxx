import re, sys
src, out = sys.argv[1], sys.argv[2]
s = open(src).read()
body = s.split("<x-dc>",1)[1].split("</x-dc>",1)[0]
helmet = body.split("<helmet>",1)[1].split("</helmet>",1)[0]
m = re.search(r"fill: i === 11 \? '([^']+)' : '([^']+)'", s)
gap, bar = m.group(1), m.group(2)
markup = body.split("</helmet>",1)[1]
H=[34,52,41,60,48,55,38,66,58,44,71,62,50,68,57,74,49,63,55,70,46,59,67,52,61,73,58,64,69,77]
bars="".join(f'<div style="flex:1 1 0;height:{h}%;border-radius:3px 3px 0 0;background:{gap if i==11 else bar};"></div>' for i,h in enumerate(H))
markup = re.sub(r'<sc-for list="\{\{bars\}\}".*?</sc-for>', bars, markup, flags=re.S)
line = re.search(r'border-top: 1px solid ([^;]+); font-size: 13.5px', markup)
LINE = line.group(1) if line else "rgba(27,42,69,0.10)"
MUT = re.search(r"color: ([^;]+);\">\{\{r.volume\}\}", markup)
MUT = MUT.group(1) if MUT else "#5d6473"
rows=[("Ticket resolved","1,204","$1.62","Support reply"),("Deal closed won","38","$41.90","Outreach draft"),("Candidate screened","512","$0.94","Résumé screener"),("Invoice paid","806","$0.31","Dunning email")]
rh="".join(f'<div style="display:grid;grid-template-columns:1.6fr 0.9fr 0.9fr 1.1fr;align-items:center;padding:11px 21px;border-top:1px solid {LINE};font-size:13.5px;"><span>{n}</span><span style="font-family:\'JetBrains Mono\',monospace;color:{MUT};">{v}</span><span style="font-family:\'JetBrains Mono\',monospace;">{c}</span><span style="font-size:12.5px;color:{MUT};">{t}</span></div>' for n,v,c,t in rows)
markup = re.sub(r'<sc-for list="\{\{rows\}\}".*?</sc-for>', rh, markup, flags=re.S)
tk=[("Support reply","workers/support/reply.py:41","47%","$3,910"),("Résumé screener","hiring/screen.py:88","26%","$2,140"),("Outreach draft","crm/outreach/compose.ts:210","19%","$1,590"),("Dunning email","billing/dunning.py:16","8%","$600")]
th="".join(f'<div style="display:grid;grid-template-columns:1.25fr 2.4fr 0.6fr;align-items:center;gap:18px;padding:9px 21px;border-top:1px solid {LINE};"><div style="display:flex;flex-direction:column;gap:1px;min-width:0;"><span style="font-size:13px;">{n}</span><span style="font-family:\'JetBrains Mono\',monospace;font-size:10.5px;color:#918876;">{p}</span></div><div style="height:7px;border-radius:4px;background:rgba(27,42,69,0.09);overflow:hidden;"><div style="width:{pc};height:100%;border-radius:4px;background:#8d5b3b;"></div></div><span style="font-family:\'JetBrains Mono\',monospace;font-size:12.5px;text-align:right;">{sp}</span></div>' for n,p,pc,sp in tk)
markup = re.sub(r'<sc-for list="\{\{tasks\}\}".*?</sc-for>', th, markup, flags=re.S)
open(out,"w").write(f"<!doctype html><html><head><meta charset='utf-8'>{helmet}</head><body style='margin:0'>{markup}</body></html>")
print("rendered", out)
