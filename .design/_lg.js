/* Liquid glass: refraction, not blur.
 *
 * feDisplacementMap moves each backdrop pixel by the R/G channels of a map image —
 * R>128 samples from the right, G>128 from below, 128 is neutral. So a map whose
 * vectors point toward the panel centre, rising toward the rim, pulls the background
 * inward at the edges exactly the way a thick lens does. That edge distortion is the
 * whole effect; blur on its own is the 2013 frosted material.
 *
 * Chromium only: SVG filters as backdrop-filter are not interoperable yet.
 */
function displacementMap(w, h, r, bezel) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  const ctx = c.getContext("2d");
  const img = ctx.createImageData(w, h);
  const d = img.data;
  const cx = w / 2, cy = h / 2;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      // signed distance to a rounded rectangle; positive inside
      const qx = Math.abs(x - cx) - (cx - r);
      const qy = Math.abs(y - cy) - (cy - r);
      const outside = Math.hypot(Math.max(qx, 0), Math.max(qy, 0));
      const dist = -(outside + Math.min(Math.max(qx, qy), 0) - r);

      let t = 0;
      if (dist < bezel) t = 1 - Math.max(dist, 0) / bezel;
      const m = t * t; // ease the bend toward the rim

      let nx = cx - x, ny = cy - y;
      const len = Math.hypot(nx, ny) || 1;
      nx /= len; ny /= len;

      const i = (y * w + x) * 4;
      d[i]     = 128 + nx * 127 * m;
      d[i + 1] = 128 + ny * 127 * m;
      d[i + 2] = 128;
      d[i + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  return c.toDataURL();
}

function mountLiquidGlass(root) {
  const NS = "http://www.w3.org/2000/svg";
  let defs = root.querySelector("#lg-defs");
  if (!defs) {
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("id", "lg-defs");
    svg.setAttribute("width", "0");
    svg.setAttribute("height", "0");
    svg.style.cssText = "position:absolute;width:0;height:0;pointer-events:none";
    svg.setAttribute("color-interpolation-filters", "sRGB");
    root.appendChild(svg);
    defs = svg;
  }
  root.querySelectorAll("[data-lg]").forEach((el, n) => {
    const rect = el.getBoundingClientRect();
    const w = Math.round(rect.width), h = Math.round(rect.height);
    if (!w || !h) return;
    const radius = parseFloat(getComputedStyle(el).borderTopLeftRadius) || 16;
    const bezel = Math.max(10, Math.min(radius * 1.6, 34));
    const id = "lg-" + n;

    const filter = document.createElementNS(NS, "filter");
    filter.setAttribute("id", id);
    filter.setAttribute("x", "0"); filter.setAttribute("y", "0");
    filter.setAttribute("width", "100%"); filter.setAttribute("height", "100%");
    filter.setAttribute("color-interpolation-filters", "sRGB");

    const feImage = document.createElementNS(NS, "feImage");
    feImage.setAttribute("href", displacementMap(w, h, radius, bezel));
    feImage.setAttribute("x", "0"); feImage.setAttribute("y", "0");
    feImage.setAttribute("width", String(w)); feImage.setAttribute("height", String(h));
    feImage.setAttribute("result", "map");

    const blur = document.createElementNS(NS, "feGaussianBlur");
    blur.setAttribute("in", "SourceGraphic");
    blur.setAttribute("stdDeviation", "3");
    blur.setAttribute("result", "soft");

    const disp = document.createElementNS(NS, "feDisplacementMap");
    disp.setAttribute("in", "soft");
    disp.setAttribute("in2", "map");
    disp.setAttribute("scale", String(el.dataset.lg || 46));
    disp.setAttribute("xChannelSelector", "R");
    disp.setAttribute("yChannelSelector", "G");

    filter.append(feImage, blur, disp);
    defs.appendChild(filter);
    el.style.backdropFilter = `url(#${id}) saturate(140%) brightness(1.04)`;
    el.style.webkitBackdropFilter = el.style.backdropFilter;
  });
}
