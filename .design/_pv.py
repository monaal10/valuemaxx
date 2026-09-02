import pathlib
import sys

src, out = sys.argv[1], sys.argv[2]
s = pathlib.Path(src).read_text()
body = s.split("<x-dc>", 1)[1].split("</x-dc>", 1)[0]
helmet = body.split("<helmet>", 1)[1].split("</helmet>", 1)[0]
markup = body.split("</helmet>", 1)[1]

extra = ""
if 'id="lg-root"' in markup:
    lg = pathlib.Path("_lg.js").read_text()
    extra = (
        f"<script>{lg}</script><script>requestAnimationFrame(()=>"
        "requestAnimationFrame(()=>mountLiquidGlass(document.getElementById('lg-root'))));</script>"
    )

# The preview drops the <script data-dc-script> block, so componentDidMount is lifted
# out and run directly. Hand-copying it into the preview instead is what let the two
# drift last time — the preview animated and the artboard did not.
if "componentDidMount() {" in s:
    rest = s.split("componentDidMount() {", 1)[1]
    depth, end = 1, None
    for i, ch in enumerate(rest):
        depth += (ch == "{") - (ch == "}")
        if depth == 0:
            end = i
            break
    extra += f"<script>(function(){{{rest[:end]}}})();</script>"

pathlib.Path(out).write_text(
    f"<!doctype html><html><head><meta charset='utf-8'>{helmet}</head>"
    f"<body style='margin:0'>{markup}{extra}</body></html>"
)
print("ok", out)
