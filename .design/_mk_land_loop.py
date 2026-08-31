import _land as L
from _viz import *

hero = f"""<div style="position:absolute;inset:0;padding:126px 56px 50px;box-sizing:border-box;
    display:grid;grid-template-columns:minmax(0,400px) minmax(0,1fr);gap:50px;align-items:center;">
    <div>
      <div class="k" style="margin-bottom:6px;">Cost per resolved ticket</div>
      <div style="display:flex;align-items:baseline;gap:18px;">
        <span id="fall" class="fig" style="font-size:104px;line-height:0.9;">$2.10</span>
        <div id="delta" style="display:flex;flex-direction:column;gap:1px;padding-bottom:15px;">
          <span class="fig" style="font-size:29px;line-height:1;color:{PASS};">&minus;23%</span>
          <span class="k" style="font-size:9.5px;letter-spacing:0.05em;">quality &amp; speed held</span></div>
      </div>
      <h1 class="fig" style="margin:20px 0 0;font-size:35px;line-height:1.05;">Your AI got cheaper<br>while you read this.</h1>
      <p style="font-family:'Instrument Serif',Georgia,serif;font-size:18px;line-height:1.45;
        color:{DIM};margin:14px 0 0;max-width:42ch;">
        It runs on its own, and it never stops looking. Every call is priced by the result it
        earned &mdash; then a cheaper setup is found, held to the quality and the speed you set,
        and rolled out a fraction at a time.</p>
      <div style="display:flex;gap:10px;margin-top:24px;">
        <button class="pill pill-solid">Start free</button>
        <button class="pill pill-ghost">See the integration</button>
      </div>
      <div class="k" style="margin-top:19px;">No card &middot; five minutes to your first number</div>
    </div>
    {viz}
  </div>"""

art = L.shell(css, hero)
art = art.replace("class Component extends DCLogic {}",
"""class Component extends DCLogic {
  componentDidMount() {
    const viz = document.getElementById("viz");
    const fall = document.getElementById("fall");
    const delta = document.getElementById("delta");
    // Step, then how long to hold it. Steps that eliminate get longer than steps that
    // only add, because the reader has to find what changed.
    // The number runs off its own clock across the whole cycle rather than stepping
    // with one phase, so it is always moving while the search is on screen.
    const SPAN = 17800, TOP = 2.10, LOW = 1.62;
    let t0 = performance.now();
    setInterval(() => {
      const t = Math.min((performance.now() - t0) / SPAN, 1);
      fall.textContent = "$" + (TOP - (TOP - LOW) * (1 - Math.pow(1 - t, 1.25))).toFixed(2);
    }, 140);

    const beats = [[1, 2700], [2, 3300], [3, 4400], [4, 3400], [5, 4200], [0, 900]];
    let i = 0;
    const tick = () => {
      const [p, hold] = beats[i];
      viz.dataset.phase = String(p);
      if (p === 5) setTimeout(() => delta.classList.add("on"), 2300);
      // The wrap is the one moment the figure jumps back up, so it goes out with the
      // graph rather than snapping in place beside it.
      if (p === 0) { delta.classList.remove("on"); fall.classList.add("rewind"); }
      else fall.classList.remove("rewind");
      if (p === 1) t0 = performance.now();
      i = (i + 1) % beats.length;
      setTimeout(tick, hold);
    };
    tick();
  }
}""")
open("LandLoop.dc.html", "w").write(art)
print(f"wrote — {len(raw)} candidates, {len(above)} above floor, "
      f"{len(slow)} slow, winner x={win[0]:.0f} y={win[1]:.0f}")
